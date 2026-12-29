# Web UI

## Role of the Web UI

The Web UI is the visual control plane for BunkerWeb. It drives services, global settings, bans, plugins, jobs, cache, logs, and upgrades without touching the CLI. It is a Flask app served by Gunicorn and normally sits behind a BunkerWeb reverse proxy.

!!! warning "Keep it behind BunkerWeb"
    The UI can change configuration, run jobs, and deploy custom snippets. Keep it on a trusted network, route it through BunkerWeb, and gate it with strong credentials and 2FA.

!!! info "Quick facts"
    - Default listener: `0.0.0.0:7000` in containers, `127.0.0.1:7000` in packages (change with `UI_LISTEN_ADDR`/`UI_LISTEN_PORT`)
    - Reverse-proxy aware: honors `X-Forwarded-*` via `UI_FORWARDED_ALLOW_IPS`; set `PROXY_NUMBERS` when multiple proxies add headers
    - Auth: local admin account (password policy enforced), optional roles, TOTP 2FA backed by `TOTP_ENCRYPTION_KEYS`
    - Sessions: signed with `FLASK_SECRET`, default lifetime 12h, pinned to IP and User-Agent; `ALWAYS_REMEMBER` controls persistent cookies
    - Logs: `/var/log/bunkerweb/ui.log` (+ access log when captured), UID/GID 101 inside the container
    - Health: optional `GET /healthcheck` when `ENABLE_HEALTHCHECK=yes`
    - Dependencies: reads and writes configuration through the API; the Scheduler, Worker, job broker and database must be available

## Security checklist

- Run the UI behind BunkerWeb on an internal network; pick a hard-to-guess `REVERSE_PROXY_URL` and restrict source IPs.
- Set strong `ADMIN_USERNAME` / `ADMIN_PASSWORD`; enable `OVERRIDE_ADMIN_CREDS=yes` only when you intentionally want to reset credentials.
- Provide `TOTP_ENCRYPTION_KEYS` and enable TOTP on admin accounts; keep recovery codes safe.
- Prefer passkeys where you can: set `UI_WEBAUTHN_RP_ID` (or a single `UI_ALLOWED_HOSTS` entry) and register at least two per account, so losing one device doesn't lock you out. Phishing-resistant by construction — a passkey will not sign for the wrong origin.
- Use TLS (terminate at BunkerWeb or set `UI_SSL_ENABLED=yes` with cert/key paths); set `UI_FORWARDED_ALLOW_IPS` to trusted proxies.
- Persist secrets: mount `/var/lib/bunkerweb` so `FLASK_SECRET`, Biscuit keys, and TOTP material survive restarts.
- Keep `CHECK_PRIVATE_IP=yes` (default) to bind sessions to the client IP and `ALWAYS_REMEMBER=no` unless you explicitly want long-lived cookies.
- Ensure `/var/log/bunkerweb` is writable by UID/GID 101 (or the mapped ID when running rootless) so the UI can read logs.

## Run it

The UI reaches BunkerWeb through the API. Run it with the Scheduler, Worker, dedicated job broker and database shown in the reference stacks.

=== "Quickstart (wizard)"

    Use the published images and the [quickstart guide](quickstart-guide.md#__tabbed_1_3) layout to bring the stack up, then finish the setup via the wizard in your browser.

    Until an administrator exists, anyone who reaches `/setup` can create that account: see [how to protect the setup wizard](quickstart-guide.md#protect-the-setup-wizard).

=== "Advanced (preseeded env)"

    Skip the wizard by seeding credentials and network settings up front; example Compose with a syslog sidecar:

    ```yaml
    x-service-env: &service-env
      # We anchor the environment variables to avoid duplication
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
      API_URL: "http://bw-api:8888"
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      LOG_TYPES: "stderr syslog" # Service logs from supporting components
      LOG_SYSLOG_ADDRESS: "udp://bw-syslog:514"

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # QUIC
        environment:
          <<: *service-env
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
        volumes:
          - bw-instance-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        restart: "unless-stopped"
        environment:
          <<: *service-env
          API_USERNAME: "changeme"
          API_PASSWORD: "Ch@ngeme1234"
        networks:
          - bw-universe
          - bw-db

      bw-worker:
        image: bunkerity/bunkerweb-worker:1.7.0-alpha
        restart: "unless-stopped"
        depends_on:
          - bw-api
          - bw-jobs-broker
        volumes:
          # Its own volume, not the scheduler's: this /data holds the recovery copy of every
          # instance (all its services' settings, private keys included). Keep it across
          # recreations, and treat it and its backups as secret. The SQLite stack (docker.yml) does share it, because there
          # the database IS a file under /data.
          - bw-worker-storage:/data
        environment:
          <<: *service-env
          BUNKERWEB_INSTANCES: "bunkerweb"
        networks:
          - bw-universe
          - bw-db

      bw-jobs-broker:
        image: valkey/valkey:8-alpine
        # noeviction on purpose: a broker that evicts under memory pressure drops queued
        # jobs on the floor, and nothing upstream would notice.
        # appendonly on purpose: a broker restart must not vaporise queued jobs.
        # AOF, not RDB ("--save" stays empty) — a 60s RDB loss window on a job queue
        # means silently dropped work, which is what the at-least-once acks exist to stop.
        command:
          [
            "valkey-server",
            "--save",
            "",
            "--appendonly",
            "yes",
            "--maxmemory",
            "256mb",
            "--maxmemory-policy",
            "noeviction",
          ]
        volumes:
          - bw-jobs-broker-data:/data
        healthcheck:
          test: ["CMD", "valkey-cli", "ping"]
          interval: 5s
          timeout: 3s
          retries: 10
          start_period: 5s
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *service-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Make sure to set the correct instance name
          SERVER_NAME: "www.example.com"
          MULTISITE: "yes"
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
          ACCESS_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb_access"
          ERROR_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb"
          DISABLE_DEFAULT_SERVER: "yes"
          www.example.com_USE_TEMPLATE: "ui"
          www.example.com_USE_REVERSE_PROXY: "yes"
          www.example.com_REVERSE_PROXY_URL: "/changeme" # Change it to a hard-to-guess URI
          www.example.com_REVERSE_PROXY_HOST: "http://bw-ui:7000"
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.7.0-alpha
        environment:
          <<: *service-env
          ADMIN_USERNAME: "admin"
          ADMIN_PASSWORD: "Str0ng&P@ss!" # Remember to set a stronger password for the admin user
          # TOTP_ENCRYPTION_KEYS: "changeme" # Optional: generated in the bw-ui-data volume when unset; a key must be 43 characters
          UI_FORWARDED_ALLOW_IPS: "10.20.30.0/24"
        volumes:
          - bw-logs:/var/log/bunkerweb # This is the volume used to store the logs
          - bw-ui-data:/data # This is used to persist the UI secrets (Flask secret, TOTP encryption keys, Biscuit keys)
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-db:
        image: mariadb:11
        # We set the max allowed packet size to avoid issues with large queries
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Remember to set a stronger password for the database
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      bw-syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # Bind to low ports
          - NET_BROADCAST  # Send broadcasts
          - NET_RAW  # Use raw sockets
          - DAC_READ_SEARCH  # Read files bypassing permissions
          - DAC_OVERRIDE  # Override file permissions
          - CHOWN  # Change ownership
          - SYSLOG  # Write to system logs
        volumes:
          - bw-logs:/var/log/bunkerweb # This is the volume used to store the logs
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # This is the syslog-ng configuration file
        restart: "unless-stopped"
        networks:
          - bw-universe

    volumes:
      bw-instance-data:
      bw-worker-storage:
      bw-jobs-broker-data:
      bw-data:
      bw-storage:
      bw-logs:
      bw-ui-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Docker Autoconf"


    Add `bunkerweb-autoconf` and apply labels on the UI container instead of explicit `BUNKERWEB_INSTANCES`. The scheduler still reverse-proxies the UI through the `ui` template and a secret `REVERSE_PROXY_URL`.

=== "Linux"

    The package ships a `bunkerweb-ui` systemd service. It is activated automatically when using the easy-install flow (the wizard also auto-starts by default). To adjust or reconfigure, edit `/etc/bunkerweb/ui.env`, then:

    ```bash
    sudo systemctl enable --now bunkerweb-ui
    sudo systemctl restart bunkerweb-ui  # after changes
    ```

    Reverse-proxy it from BunkerWeb (`ui` template, `REVERSE_PROXY_URL=/changeme`, upstream `http://127.0.0.1:7000`). Mount `/var/lib/bunkerweb` and `/var/log/bunkerweb` so secrets and logs persist.

### Linux vs Docker specifics

- Bind defaults: Docker images listen on `0.0.0.0:7000`; Linux packages bind to `127.0.0.1:7000`. Override with `UI_LISTEN_ADDR` / `UI_LISTEN_PORT`.
- Proxy headers: `UI_FORWARDED_ALLOW_IPS` defaults to `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16`; `UI_PROXY_ALLOW_IPS` defaults to the value of `FORWARDED_ALLOW_IPS`. On Linux installations set them to your reverse proxy IPs for tighter defaults.
- Secrets and state: `/var/lib/bunkerweb` stores `FLASK_SECRET`, Biscuit keys, and TOTP material. Mount it in Docker; on Linux it is created and managed by the package scripts.
- Logs: `/var/log/bunkerweb` must be readable by UID/GID 101 (or the mapped UID in rootless Docker). Packages create the path; containers need a volume with correct ownership.
- Wizard behavior: easy-install on Linux starts the UI and wizard automatically; Docker users reach the wizard via the reverse-proxied URL unless they preseed env vars.

## Authentication and sessions

- Admin account: create via setup wizard or `ADMIN_USERNAME` / `ADMIN_PASSWORD`. Passwords must include lowercase, uppercase, digit, and special chars. `OVERRIDE_ADMIN_CREDS=yes` forces reseeding even if an account exists.
- Password length limit: bcrypt only uses the first **72 bytes** of a secret, so passwords are capped at 72 bytes everywhere they are set (setup wizard, profile page, `ADMIN_PASSWORD` / `API_PASSWORD`). A longer value is rejected with an explanatory error/log rather than being silently truncated. Note that non-ASCII characters (accents, emoji) consume several bytes each, so a "72-character" passphrase made of such characters can exceed the limit. Pre-hashed bcrypt values are exempt (the hash already encodes the limit).
- Roles: `admin`, `writer`, and `reader` are created automatically; accounts live in the database.
- Secrets: `FLASK_SECRET` is stored at `/var/lib/bunkerweb/.flask_secret`; Biscuit keys live next to it. A `BISCUIT_PUBLIC_KEY` / `BISCUIT_PRIVATE_KEY` pair in the environment replaces the stored key files, as it does in the API: set both or neither (one alone, or two keys that do not match, stops the web UI with an error in its log), and use the same pair on the API and the web UI.


    ```bash
    python3 -c "from passlib import totp; print(totp.generate_secret())"
    ```

    Recovery codes are shown once in the UI; losing the encryption keys wipes stored TOTP secrets.
- Passkeys (WebAuthn / FIDO2): once `UI_WEBAUTHN_RP_ID` resolves (see below), the profile page's **Security** tab gains a **Passkeys** card. A registered passkey signs you in from the login page with no username and no password — the authenticator verifies you locally, so no TOTP prompt follows either. Register as many as you like (one per device is common); each is named, and shows its creation date and last use. An older non-discoverable FIDO2 security key cannot open a session on its own, but works as an alternative to TOTP after the password step.

    A passkey is an *alternative* way in, not an extra hurdle: registering one does **not** start demanding it after a password, because passkeys have no recovery codes and a lost device would otherwise lock the account permanently. Password and TOTP keep working exactly as before, and accounts without a passkey see no change at all. Use TOTP (with its recovery codes) when you want to *require* a second factor.
- Sessions: default idling lifetime is 12h (`SESSION_LIFETIME_HOURS`), refreshed on every request. A hard absolute cap is enforced by `SESSION_ABSOLUTE_HOURS` (default `168` = 7 days) — past it, users are logged out regardless of activity. Optional session ID rotation (`SESSION_ROLLING_HOURS`, default `0` = disabled) regenerates the session ID at that interval. Sessions are pinned to IP and User-Agent; `CHECK_PRIVATE_IP=no` relaxes the IP check for private ranges only. `ALWAYS_REMEMBER=yes` always sets persistent cookies.
- Remember me: a login with "Remember me" unticked (and `ALWAYS_REMEMBER=no`) gets a session cookie without an expiry date, which the browser drops when it closes; the user logs in again after restarting the browser. The server-side lifetime above is unchanged. Sessions stored before an upgrade and PRO SSO logins keep their cookie. The session ID is renewed once the TOTP code or the security key is accepted.
- A `TOTP_ENCRYPTION_KEYS` value that is rejected (no key of 43 characters) is reported in the web UI log. A two-factor secret that the current keys cannot read no longer blocks the recovery codes: sign in with a recovery code, then enroll again.
- Session storage: sessions live in Redis when `USE_REDIS` is `yes` and Redis answers, and in a local file store otherwise. If Redis stops answering or refuses writes after the Web UI started, the sessions it affects fall back to the local store of that host and return to Redis once it recovers, instead of failing every request until the workers restart. With several Web UI replicas, the others stop seeing a session that moved to a local store and ask for a login. A silent eviction by Redis is not covered. A session revoked while Redis is down stays revoked: the marker is also kept in the local store. Set `UI_USE_REDIS=no` in the Web UI environment (for the Linux install, `/etc/bunkerweb/ui.env`) to keep the Web UI sessions off Redis on that instance only; `USE_REDIS` still applies to everything else. Default `yes`.
- Login throttle: failed logins (wrong password, TOTP code or recovery code) are counted per client IP and per username in the database, so every worker and UI replica shares the count. `LOGIN_MAX_ATTEMPTS` failures (default `5`) within `LOGIN_WINDOW_MINUTES` (default `15`) lock that IP, or that username, until `LOGIN_LOCKOUT_MINUTES` (default `15`) after its last failure. A locked attempt gets a `429` with the generic invalid-credentials message plus the wait, and the password is not checked. Completing a login clears the count of that username. The *current password* prompts of the profile page (password change, 2FA and passkey management, wiping other sessions) feed the same counters and obey the same lock, so a stolen session cannot guess the password there. A passkey or security key is possession, not a guessable secret: it is neither counted nor blocked, and a passkey login clears the count of its username. Unknown usernames are counted too, so a lock never tells whether an account exists; the flip side is that anyone can lock a known username by failing on it. The client IP is the one resolved from `X-Forwarded-*` through `PROXY_NUMBERS`: if users reach the UI directly with no proxy in front, set `PROXY_NUMBERS=0`, otherwise a client can forge its IP and only the per-username limit holds. These settings are read from the Web UI's own environment. The throttle fails closed: if the Web UI cannot reach the API's throttle endpoint, it answers `503` and does not check the password, rather than letting attempts through uncounted. If you are locked out, wait for the lockout to end, or set `LOGIN_THROTTLE=no` in the Web UI environment (for the Linux install, `/etc/bunkerweb/ui.env`) and restart it; `LOGIN_THROTTLE=no` turns the throttle off. On a read-only database failures cannot be recorded, so no new lock appears. Failure rows are pruned each time a new one is recorded, and any left over (for instance after turning the throttle off) are removed by the daily `cleanup-expired-ui-sessions` job after `DATABASE_MAX_SESSION_AGE_DAYS`.
- Remember to set `PROXY_NUMBERS` if multiple proxies append `X-Forwarded-*` headers.

!!! tip "Pre-hashed admin password"
    `ADMIN_PASSWORD` accepts a **bcrypt hash** (`$2a$`/`$2b$`/`$2y$`) and stores it as-is, keeping the plaintext out of your env files and secrets. The strength policy is skipped (you own the source password), but a cost factor below `10` is **rejected**; `10`–`11` logs a warning (`12`+ recommended). Env create and `OVERRIDE_ADMIN_CREDS` only; the wizard and profile page still need plaintext.

    Generate a hash:

    ```bash
    python3 -c "import bcrypt; print(bcrypt.hashpw(b'Str0ng&P@ss!', bcrypt.gensalt(rounds=13)).decode())"
    ```

!!! warning "A wrong hash locks you out"
    Use a hash only if you know its plaintext. A valid-but-wrong hash on first creation can't be reversed and a restart won't fix it. Recover with a different `ADMIN_PASSWORD` plus `OVERRIDE_ADMIN_CREDS=yes`.

!!! warning "2FA is gone after recreating the container"
    TOTP secrets are stored encrypted in the database, and the keys that decrypt them live **on disk**, not in the database. At every start the UI takes the first source available: `/var/lib/bunkerweb/.totp_encryption_keys.json`, then the legacy `.totp_secrets.json`, then `TOTP_ENCRYPTION_KEYS` (alias `TOTP_SECRETS`). When none is usable it generates a new random set, the stored secrets can no longer be decrypted, the admin enrollment is removed from the database, and every user has to enroll again.

    Restarting a container is harmless. What loses the keys is losing the container filesystem: `docker compose down` then `up`, a recreation after an image or environment change, `docker rm`, or a new pod. Mounting a persistent volume on `/data` in the `bw-ui` container is enough, and every example on this page does it — `/var/lib/bunkerweb` is a symlink to `/data/lib` in the image — which leaves `TOTP_ENCRYPTION_KEYS` optional.

    Set the variable yourself only when that volume cannot be persisted, or to control rotation. If you do, mind the length: a placeholder like `changeme` is **not** a valid key — keys are 43 characters, as produced by `passlib`'s `generate_secret()`. An invalid value is discarded and replaced by a random key, and unlike an unset variable it also stops the admin enrollment from being reset, so 2FA stays unusable until it is cleared manually. Rotating is possible with a JSON map: keep the old keys next to the new one and existing enrollments stay valid.

## Configuration sources and precedence

1. Environment variables (including Docker/Compose `environment:`)
2. Secrets in `/run/secrets/<VAR>` (Docker)
3. Env file at `/etc/bunkerweb/ui.env` (Linux packages)
4. Built-in defaults

## Drafts in the RAW editor

The RAW editor marks every refused line (a key that is not a setting, a line without `=`, or a key that appears twice) with a tinted row and a red mark in the gutter, lists them under the editor with a jump link to each line, and turns the Save button into a refusal that names them. The search box counts matches (`2 / 7`). The RAW editor of a service or of the global settings can keep a setting as a **draft**: the value is stored but not applied, and the effective value stays the inherited (global), template or default one. Put the cursor at the start of a `KEY=value` line and press `#` to toggle the draft state, or `Backspace` on a drafted line to activate it, then save. Drafted lines are highlighted and keep their value across saves, so a change can be prepared and activated later in one save; deleting a drafted line deletes the draft. The other editors show the effective value of a drafted setting and leave the draft untouched. A setting that is not editable from the UI (managed by autoconf, or a plugin default that cannot be overridden) cannot change draft state, and the structural settings (`SERVER_NAME`, `MULTISITE`, `USE_TEMPLATE`) can never be drafts. This is separate from making the whole service a draft.

Drafts created with 1.6.15 stay drafts after the upgrade. If the drafts cannot be read from the API, the RAW page refuses to open instead of showing the effective values. The API exposes the same state: `PUT /global_settings/config` accepts a `draft_settings` map (`true` drafts a key, `false` activates it, `null` deletes the draft), and `GET /global_settings` and `GET /services/{service}` return drafts with their stored value only when asked with `with_setting_drafts=true`.

## Configuration reference

### Runtime & time zone

| Setting | Description                                 | Accepted values                                | Default                                |
| ------- | ------------------------------------------- | ---------------------------------------------- | -------------------------------------- |
| `TZ`    | Time zone for UI logs and scheduled actions | TZ database name (e.g., `UTC`, `Europe/Paris`) | unset (container default, usually UTC) |

### Listener & TLS

| Setting                             | Description                                | Accepted values                 | Default                                               |
| ----------------------------------- | ------------------------------------------ | ------------------------------- | ----------------------------------------------------- |
| `UI_LISTEN_ADDR`                    | Bind address for the UI                    | IP or hostname                  | `0.0.0.0` (Docker) / `127.0.0.1` (package)            |
| `UI_LISTEN_PORT`                    | Bind port for the UI                       | Integer                         | `7000`                                                |
| `LISTEN_ADDR`, `LISTEN_PORT`        | Fallbacks when UI-specific vars are unset  | IP/hostname, integer            | `0.0.0.0`, `7000`                                     |
| `UI_SSL_ENABLED`                    | Enable TLS in the UI container             | `yes` or `no`                   | `no`                                                  |
| `UI_SSL_CERTFILE`, `UI_SSL_KEYFILE` | PEM cert and key paths when TLS is enabled | File paths                      | unset                                                 |
| `UI_SSL_CA_CERTS`                   | Optional CA/chain                          | File path                       | unset                                                 |
| `UI_FORWARDED_ALLOW_IPS`            | Trusted proxy IPs for `X-Forwarded-*`      | Comma/space-separated IPs/CIDRs | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `UI_PROXY_ALLOW_IPS`                | Trusted proxy IPs for PROXY protocol       | Comma/space-separated IPs/CIDRs | `FORWARDED_ALLOW_IPS`                                 |

### Auth, sessions, and cookies

| Setting                                     | Description                                                                                              | Accepted values          | Default                   |
| ------------------------------------------- | -------------------------------------------------------------------------------------------------------- | ------------------------ | ------------------------- |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD`          | Seed admin account (password policy enforced; `ADMIN_PASSWORD` also accepts a bcrypt hash, stored as-is) | Strings / bcrypt hash    | unset                     |
| `OVERRIDE_ADMIN_CREDS`                      | Force updating admin credentials from env                                                                | `yes` or `no`            | `no`                      |
| `FLASK_SECRET`                              | Session signing secret (persisted to `/var/lib/bunkerweb/.flask_secret`)                                 | Hex/base64/opaque string | auto-generated            |
| `TOTP_ENCRYPTION_KEYS` (`TOTP_SECRETS`)     | Encryption keys for TOTP secrets (space-separated or JSON map)                                           | Strings / JSON           | auto-generated if missing |
| `BISCUIT_PUBLIC_KEY`, `BISCUIT_PRIVATE_KEY` | Optional Biscuit keys (hex) used to mint UI tokens                                                       | Hex strings              | auto-generated & stored   |
| `SESSION_LIFETIME_HOURS`                    | Idling session lifetime (sliding TTL, refreshed on every request)                                        | Number (hours)           | `12`                      |
| `SESSION_ABSOLUTE_HOURS`                    | Absolute session cap regardless of activity (logout after this many hours since login)                   | Number (hours)           | `168`                     |
| `SESSION_ROLLING_HOURS`                     | Session ID rotation interval (`0` disables rotation)                                                     | Number (hours)           | `0`                       |
| `ALWAYS_REMEMBER`                           | Always enable "remember me" cookies                                                                      | `yes` or `no`            | `no`                      |
| `CHECK_PRIVATE_IP`                          | Enforce IP pinning (skips change inside private ranges when `no`)                                        | `yes` or `no`            | `yes`                     |
| `UI_USE_REDIS` | Keep the Web UI sessions off Redis on this instance only (`USE_REDIS` still applies to everything else) | `yes` or `no` | `yes` |
| `PROXY_NUMBERS`                             | Number of proxy hops to trust for `X-Forwarded-*`                                                        | Integer                  | `1`                       |
| `LOGIN_THROTTLE` | Count failed logins and lock an IP or username that fails too often | `yes` or `no` | `yes` |
| `LOGIN_MAX_ATTEMPTS` | Failures within the window that lock an IP or a username | Integer | `5` |
| `LOGIN_WINDOW_MINUTES` | Window in which failures are counted | Integer (minutes) | `15` |
| `LOGIN_LOCKOUT_MINUTES` | Lock duration, counted from the last failure | Integer (minutes) | `15` |
| `UI_WEBAUTHN_RP_ID`                         | WebAuthn Relying Party ID (bare domain, no scheme or port). Defaults to the single non-wildcard `UI_ALLOWED_HOSTS` entry | Domain name              | derived, else disabled    |
| `UI_WEBAUTHN_ORIGINS`                       | Exact origins accepted during a ceremony                                                                 | Space/comma-separated URLs | `https://<RP ID>`       |

!!! warning "The RP ID is part of the security boundary"
    WebAuthn credentials are cryptographically bound to the Relying Party ID, so it is never
    derived from the request `Host` header — an attacker controls that, and a wrong RP ID silently
    invalidates every passkey. Resolution order:

    1. `UI_WEBAUTHN_RP_ID`, when set;
    2. the sole entry of `UI_ALLOWED_HOSTS`, when there is exactly one and it is not a wildcard
       (any `:port` is stripped);
    3. nothing — passkeys stay off, and the UI logs why at startup.

    **Changing the UI's domain invalidates every enrolled passkey.** Users must register new ones
    on the new domain; the old credentials cannot be migrated, because the RP ID is baked into
    them by the authenticator. Keep TOTP or a password fallback in place before any domain move.

    Ceremonies also require a secure context: HTTPS everywhere except `localhost`, which the
    specification exempts (this is what makes the dev stack on `http://localhost:7000` usable).

### Certificate manager

| Setting                                | Description                                                                 | Accepted values                         | Default |
| -------------------------------------- | --------------------------------------------------------------------------- | --------------------------------------- | ------- |
| `CERTIFICATE_ENCRYPTION_KEYS`          | Keyring used to encrypt stored certificate private keys with AES-256-GCM    | JSON object of key IDs to base64 32-byte keys | unset   |
| `CERTIFICATE_ENCRYPTION_ACTIVE_KEY`    | Key ID used for newly imported or generated private keys                    | A key present in the keyring            | unset   |

Both variables are required for certificate create, import, and self-signed renewal operations. Keep old key IDs in the keyring while any stored certificate still uses them, and provide the same keyring to every API or worker process that handles certificates. Private keys are never available through certificate download endpoints.

The API keeps shared inventory operations under `/certificates` (list, metadata, assignments, unmanaged deletion, and public downloads). Certificate lifecycle operations are owned by their provider plugins: `/selfsigned/certificates` creates and renews self-signed certificates, `/customcert/certificates/upload` imports PEM material, and `/letsencrypt/certificates` schedules ACME work and exposes read-only orphan-state inspection. This keeps provider behavior extensible without letting the UI bypass the API.

Service assignments in the certificate manager organise the central inventory; they do not replace the existing per-service Let's Encrypt or custom-certificate settings that control live TLS deployment.

Let's Encrypt inventory records are synchronized from the certbot cache. Provider-owned deletion is intentionally unavailable until the certificate worker can durably confirm and retry targeted cache operations; removing ACME state therefore does not yet delete its managed inventory record automatically.

### Logging

| Setting                         | Description                                                   | Accepted values                                 | Default                                       |
| ------------------------------- | ------------------------------------------------------------- | ----------------------------------------------- | --------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Base log level / override                                     | `debug`, `info`, `warning`, `error`, `critical` | `info`                                        |
| `LOG_TYPES`                     | Destinations                                                  | Space-separated `stderr`/`file`/`syslog`        | `stderr`                                      |
| `LOG_FILE_PATH`                 | Path for file logging (`file` or `CAPTURE_OUTPUT=yes`)        | File path                                       | `/var/log/bunkerweb/ui.log` when file/capture |
| `CAPTURE_OUTPUT`                | Send Gunicorn stdout/stderr to log handlers                   | `yes` or `no`                                   | `no`                                          |
| `LOG_SYSLOG_ADDRESS`            | Syslog target (`udp://host:514`, `tcp://host:514`, or socket) | Host:port / URL / socket path                   | unset                                         |
| `LOG_SYSLOG_TAG`                | Syslog ident/tag                                              | String                                          | `bw-ui`                                       |

### Misc runtime

| Setting                         | Description                                                           | Accepted values                          | Default                                               |
| ------------------------------- | --------------------------------------------------------------------- | ---------------------------------------- | ----------------------------------------------------- |
| `MAX_WORKERS`, `MAX_THREADS`    | Gunicorn workers/threads                                              | Integer                                  | `cpu_count()-1` (min 1), `workers*2`                  |
| `MAX_REQUESTS`                  | Requests before a Gunicorn worker is recycled (prevents memory bloat); the recycle waits while a change is being applied | Integer                                  | `1000`                                                |
| `ENABLE_HEALTHCHECK`            | Expose `GET /healthcheck`                                             | `yes` or `no`                            | `no`                                                  |
| `FORWARDED_ALLOW_IPS`           | Alias for proxy allowlist                                             | IPs/CIDRs                                | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `PROXY_ALLOW_IPS`               | Alias for PROXY allowlist                                             | IPs/CIDRs                                | `FORWARDED_ALLOW_IPS`                                 |
| `DISABLE_CONFIGURATION_TESTING` | Skip test reloads when pushing config to instances                    | `yes` or `no`                            | `no`                                                  |
| `IGNORE_REGEX_CHECK`            | Skip regex validation on settings                                     | `yes` or `no`                            | `no`                                                  |
| `MAX_CONTENT_LENGTH`            | Maximum upload size (Flask `MAX_CONTENT_LENGTH`)                      | Size with unit (`50M`, `1G`, `52428800`) | `50MB`                                                |

The Web UI compresses its static assets (CSS, JavaScript, JSON, SVG, fonts) and JSON replies above 1 KiB with Brotli or gzip, depending on what the browser accepts. It never compresses HTML pages: they carry the CSRF token and echo request values, which would expose them to BREACH-style attacks. The API gzips JSON replies above 1 KiB the same way. When BunkerWeb sits in front of the UI, its own `USE_GZIP` and `USE_BROTLI` settings stay in charge of what it compresses for that service.

## Log access

The UI reads NGINX/service logs from `/var/log/bunkerweb`. Feed that directory from a syslog daemon or volume:

- Container UID/GID is 101. On the host, set permissions so files are readable: `chown root:101 bw-logs && chmod 770 bw-logs` (adjust for rootless mappings).
- Send BunkerWeb access/error logs via `ACCESS_LOG` / `ERROR_LOG` to the syslog sidecar; send component logs with `LOG_TYPES=syslog`.


```conf
@version: 4.10

# Source configuration to receive logs from Docker containers
source s_net {
  udp(
    ip("0.0.0.0")
  );
};

# Template to format log messages
template t_imp {
  template("$MSG\n");
  template_escape(no);
};

# Destination configuration to write logs to dynamically named files
destination d_dyna_file {
  file(
    "/var/log/bunkerweb/${PROGRAM}.log"
    template(t_imp)
    owner("101")
    group("101")
    dir_owner("root")
    dir_group("101")
    perm(0440)
    dir_perm(0770)
    create_dirs(yes)
    logrotate(
      enable(yes),
      size(100MB),
      rotations(7)
    )
  );
};

# Log path to direct logs to dynamically named files
log {
  source(s_net);
  destination(d_dyna_file);
};
```

## Capabilities

- Dashboard for requests, bans, cache, and jobs; restart/reload instances.
- Create/update/delete services and global settings with validation against plugin schemas.
- Upload and manage custom configs (NGINX/ModSecurity) and plugins (external or PRO).
- View logs, search reports, and inspect cached artefacts.
- Manage UI users, roles, sessions, TOTP with recovery codes, and passkeys (WebAuthn / FIDO2) for passwordless sign-in.
- Upgrade to BunkerWeb PRO and inspect license status from the dedicated page.

### The default server entry

With `MULTISITE=yes`, the services list shows one pinned entry at the top labelled **Default server**, with a one-line explainer under it. It is the reserved `default-server` service: the block that answers requests matching no configured service — an unknown hostname, a raw IP address, a `Host` nobody serves. The reserved entry does not exist in single-site mode.

Open it to configure the certificate it presents, its TLS settings, response headers, error pages and whitelist. Only those apply: reverse proxy, gRPC, redirects, sessions, antibot, mTLS, CORS and HTTP basic auth are not offered on its page, because the block has no hostname to route and no service identity to bind to. It offers no delete, clone or convert action either — it is permanent, and it is never counted against the PRO service quota.

### Creating a service

**Services → New service** opens a four-step page instead of a dialog: **Service** (server names, an existing upstream pool and the redirects to attach), **Templates** (the template layers, added from a searchable list, reordered and removed; none is applied unless it is in the list, and **Use Medium security** adds the `medium` template in one click), **Certificate** (none, an existing one, an automatic Let's Encrypt or ZeroSSL request, or an uploaded PEM pair) and **Review**. The service is always created as a **draft**: it takes no traffic until you put it online from its page. A name already used by a service (drafts included) or by an alias is refused before anything is created. The **Use template** link of the Templates page opens the page with that template as the first layer. **Import services** still opens the import dialog of the Services list, and `/services/new?clone=<service>` still opens the settings form of a clone.

The page creates the service, then attaches the upstream, the redirects and the certificate one after the other, and writes `USE_TEMPLATE` last. If the configuration changed under you, or the name is refused, nothing is created and the page keeps what you typed. If a step after the creation fails, the draft is kept and the page lists which steps were done, which failed with the API's message and which were skipped, with a link to the tab that finishes the job. A service whose templates define steps opens in **Easy** mode, any other in **Compose**.

### Service page

The service page has three modes, next to each other: **Easy**, **Compose** (the default) and **Raw**.

- **Easy** shows the steps of the service's templates one at a time (a native picker chooses the template when there are several). Each field shows where its value comes from (`Set by <template>`, `Overrides`, `Overridden by`, `Plugin default`). When the last template layer wins over an earlier one, the last layer's value is the one shown. A value you change is saved as an ordinary service setting, shown as **Overridden** with the template's value under it, and **Reset to template** removes the override on the next save. Easy is not offered for a service without a template or whose templates have no step, and not on a new service or on the default server. Custom configs and file settings of a step are not editable in Easy: use the Configs page or Compose mode.
- The header switches the service between **Block** and **Detect** (`SECURITY_MODE`) after a confirmation. The button saves the whole Compose form, so any other unsaved change on the page is saved with it. It is disabled with the reason when `SECURITY_MODE` is owned by another method, and hidden for a read-only account and for the default server. A searchable picker in the header jumps to another service; drafts are marked.
- The **Template** tab lists the layers of `USE_TEMPLATE` in order. Drag a layer by its grip (or use the up and down buttons) to reorder it, and open its details to see its settings count, which later layers override it and which earlier layers it wins over. The **Execution order** tab reorders ordered plugins the same way.
- The **Attachments** tab opens on **All**, one table of every attached upstream, redirect and certificate, with a Detach button per row. A **Plugins** view lists the enabled plugins; detaching one asks for a confirmation, switches it off and saves the Compose form. The upstream rows open a dialog with each server's address, weight and role. With more than eight redirects the tab adds a search box, a status filter, a pager (10 per page) and bulk selection with **Detach selected**; the bulk detach runs one API call per redirect and stops at the first refusal, keeping the earlier detachments.

The Compose shelf lists, per plugin, how many settings the service or the global configuration sets: the service page adds the winning template (the last layer of `USE_TEMPLATE` that sets the plugin, with `+N` when several do), the global page the number of services that override the plugin (Active, Overridden or Inherit, and *Global only* for a plugin without a multisite setting).

A save is refused with a message and saves nothing (the API answers `409`) when another save lands between the moment the request reads the configuration token and the moment it saves: repeat it. A page that was opened before the other save is not refused for that reason. This covers the service form, bulk convert and bulk delete.

### Service mode

A service is either `standard` or `redirect_only`. A redirect-only service does nothing but redirect — it carries no reverse proxy, no file serving, no custom NGINX snippet, no template and no attached upstream or workflow — and it will stop counting against the PRO service quota once redirect-only billing goes live. Everywhere else it stays an ordinary service: it keeps its own page, its metrics and its place in the services list.

The declaration is explicit. It is never inferred from the redirect settings, and it is made from the **Service mode** card on the service's settings page, not from the settings form. If the service still carries something a redirect-only service may not — or is missing something it must have, such as a `REDIRECT_TO` target, or `SERVE_FILES` explicitly set to `no` since it otherwise defaults to `yes` — the card lists each reason and the action stays disabled until they are gone. The card is not offered on a draft service — a draft is never counted either way — though converting one through the API still works.

The services list badges every service that would qualify, so the saving can be found without opening each page.

### Instance enrollment

An instance shown on the **Instances** page can be given its own control-plane credential instead of sharing the global `API_TOKEN`. The row's key button issues a single-use enrollment code, shown once, that the instance redeems at boot with `INSTANCE_ENROLLMENT_CODE`; from then on it answers only to the credential the control plane minted for it. Full mechanics, including the API endpoints and the `manual` vs `autoconf` split, are in the [API reference](api.md#enrollment-an-alternative-to-setting-credential-by-hand).

Enrollment works for a row created through the UI or the API, and for a row declared through the environment (`BUNKERWEB_INSTANCES` / `BUNKERWEB_INSTANCE_*`) — the default shape of a Docker or Linux deployment. It does **not** work for a row discovered by autoconf: that row is re-sourced from a live orchestrator on every reconcile, which would put the environment's token back over a minted credential, so the enroll, rotate and revoke buttons are disabled on it.

An instance that declares its own `BUNKERWEB_INSTANCE_API_TOKEN_<n>` shows the same **Enrolled** chip as one enrolled from a code, because the page reads "has a per-instance credential" and a declared token is stored as one. The buttons are not dangerous there, but they are close to no-ops: the next scheduler configuration save re-sources the declared token, which overwrites a minted credential and lifts a revocation either way. Pick one or the other for a given instance — enroll it, or declare a token for it, not both.

!!! warning "Give the instance a persistent volume"
    The credential lives under `/var/lib/bunkerweb`, which the Docker image symlinks to `/data`. A container recreated with **no** volume for `/data` loses the credential and the marker that would otherwise detect the loss: it comes back as a fresh, unenrolled instance while the control plane still believes it is enrolled, and every configuration push to it is refused with nothing to explain why. With a volume mounted, the instance detects the loss itself and **refuses to start**, naming the cause and the fix instead. Linux packages persist `/var/lib/bunkerweb` already, so this is a container-only caveat — see the compose files in the [quickstart guide](quickstart-guide.md) and under `misc/integrations/`, which all mount one.

!!! note "A `manual` row still can't be deleted from here"
    Enrolling, rotating or revoking a row declared in the environment works from this page, but deleting it does not — the next configuration save re-creates it from `BUNKERWEB_INSTANCES` / `BUNKERWEB_INSTANCE_*`. Remove the hostname from the environment instead, which also drops its enrollment.

### Resource groups

Open **Configure → Resource groups** to maintain reusable lists of IP addresses or CIDRs, countries, ASNs, reverse-DNS suffixes, user-agent patterns, and URI patterns. Each entry has one type and can carry a comment. The editor works kind by kind: each kind is a card with its own values field (separate values with a comma, a semicolon, a tab or a new line, or import a `.txt` or `.csv` file), every value is a chip with a remove button, and **Add kind** adds a card. A value the server would refuse is named in the card and never added, and a group needs at least one value to be saved. A comment already stored on a value is kept (shown on the chip) but cannot be edited from the card. You can clone groups, export them as JSON, and inspect every reference before changing one.

Reference a group from a supported list setting with its `@alias`, for example `@office 203.0.113.5`. Whitelist, Blacklist, Greylist, Real IP, DNSBL, and Antibot list fields accept these references. BunkerWeb keeps the token in the database and expands entries of the setting's type when it generates the configuration, so editing the group updates every consumer on the next configuration push. Workflows select groups through the editor and keep a stable group ID.

The alias contains 1 to 64 letters, digits, underscores, or dashes. Built-in country aliases such as `@EU`, `@G7`, and `@SCHENGEN` are reserved. BunkerWeb refuses a reference when the group does not exist or has no entries of the required type. It also prevents deleting a group while a setting or workflow uses it.

#### Built-in resource groups

| ID | Kind | Purpose |
| --- | --- | --- |
| `ai-search-crawlers` | `user_agent` | Declared User-Agent tokens for crawlers that index content for AI-assisted search; tokens are spoofable. |
| `ai-training-crawlers` | `user_agent` | Declared User-Agent tokens for crawlers collecting content for AI training or reusable datasets; tokens are spoofable. |
| `ai-user-fetchers` | `user_agent` | Declared User-Agent tokens for AI services fetching content at a user’s request; tokens are spoofable. |
| `good-bots` | `rdns` / `asn` | Legitimate crawlers identified by reverse-DNS suffixes and crawler ASN. |
| `private-ranges` | `ip` | Private, loopback, and link-local IP ranges for non-public networks. |

### Upstreams

Open **Configure → Upstreams** to maintain reusable HTTP, gRPC, or stream backend pools, attachable to several services at once instead of re-typing the same backend list on each one. Each pool has a name, a protocol (`http`, `grpc`, or `stream`), a load-balancing method (`round_robin`, `least_conn`, or `ip_hash`), up to 64 member servers (each with a weight, a max-fails count, a fail-timeout, and a primary/backup/down role), an optional keepalive connection count, and a `backend_ssl` switch. Attaching a pool to a service records the reverse-proxy path it answers under (`/` by default); a pool can be attached to up to 100 services.

A server is entered as an **address** and a **port** in two fields (an IPv6 address in brackets, such as `[2001:db8::1]`, keeps its brackets, and a port is 1 to 65535 or empty). The protocol is chosen from a picker of five choices: HTTP, HTTPS, gRPC, gRPCs and Stream (TCP/UDP). HTTPS and gRPCs are the HTTP and gRPC protocols with TLS to the backend, so TLS follows the protocol and there is no separate switch.

The page calls the `/upstreams` family of the API: `GET /upstreams` to list, `POST /upstreams` to create, `PATCH /upstreams/{id}` to edit, `DELETE /upstreams/{id}` to remove, and `POST/DELETE /upstreams/{id}/attachments[/{service}]` to attach or detach a service.

### Templates

Open **Configure → Templates** to browse, create, and manage reusable service templates — settings, ordered configuration steps, and custom configs that a service adopts through `USE_TEMPLATE`. The gallery page shows each template's usage count (how many services, including drafts, currently reference it) and derived feature badges; the editor builds a template's settings and steps against the same multisite settings catalogue services use, and can start from a blank template or clone an existing one. The **Available** tab offers curated, pre-built community templates; installing one requires the `admin` role rather than plain `write`, because a catalogue template can carry custom-config text — served as NGINX configuration on the instances — that is stored without content validation. Every setting in an installed or saved template is still checked against this build's live settings table, so a template naming an unknown setting is refused.

The editor has the **Template ID** and **Name** fields above its tabs (**Settings**, **Custom configs**, **Steps**, **Review**). The Settings tab has a plugin sidebar with the number of settings per plugin, a quick-add box for a setting, **Remove defaults** and **Reset all**. The Steps tab has undo, a search box, a **Not in any step** block with bulk assignment, and a step select on every setting row. Problems are listed in a banner before saving, each with a link to its field. The Review tab can show a read-only **Easy mode** preview of the template. While you edit, the editor keeps a draft in the browser every 10 seconds and offers to restore or discard it when you reopen the page; the draft keeps only the structure (ID, name, setting keys and values, steps, the type and name of each config), never a config body and never the value of a password, token, secret or key setting. A restore takes those back from the saved page when the template still matches, and warns that they are empty otherwise. There is no description field: templates have no description column.

Since 1.7, `USE_TEMPLATE` accepts several templates per service, applied in the order given, with the last one winning on a conflicting setting — the Templates page is where those reusable building blocks are authored.

Any template — a UI-authored one, or a copy of a plugin-owned or catalogue one — can be exported to a `bunkerweb-template/1` JSON file and imported back, from the gallery's Export/Import actions or `GET /templates/{id}/export` and `POST /templates/import` on the API. An import always lands as a plain UI template regardless of the exported template's original ownership; importing over an existing id needs an explicit "replace" confirmation and only ever replaces a UI-owned template. Once a catalogue template is installed, the gallery shows an **Update** action as soon as the catalogue's copy differs from the installed one — it previews what changed (settings, steps, and configs) before you apply it, the same catalogue-refresh cadence the Plugins page uses.

### Plugins

The **Plugins** page lists the installed and the available plugins. Its **Upload** menu has **From a file**, which opens the upload dialog (`.zip`, `.tar.gz` or `.tar.xz`), and **From a URL**, which is shown greyed because installing from a URL is not available. **Browse marketplace**, shown when the catalogue is reachable, scrolls to the catalogue grid. Uploaded archives wait in a folder that belongs to your login until you confirm with **Add plugins**: another administrator opening the page, or you opening a plugin page, no longer empties them, and an archive left in the old shared folder by an earlier version must be uploaded again. A plugin is packaged under the ID declared in its `plugin.json`, whatever the archive is named.

**Configure → Plugins usage** (`/plugin-usage`) answers "who uses this plugin": pick a plugin in the list, then read the **Services** tab (one row per service, with filters for *Overridden*, *Own on/off* and *Disabled*, sorting and paging at 10, 25, 50 or 100 rows) or the **Global** tab. A service counts as overriding when it stored its own value for a setting of the plugin; a value that comes from a template is not an override. The row's cog opens the plugin settings of that service. The page only reads: it changes nothing. A plugin without an on/off setting is *Always on*, and a plugin with only global settings shows *Global*.

### Web cache management

The **Web Cache** page manages the NGINX response cache used by Reverse Proxy. It shows each instance's reporting state, on-disk entry count and size, the services whose effective `USE_PROXY_CACHE` value is enabled, and cache-status counters such as `HIT`, `MISS`, `BYPASS`, and `STALE` when the Metrics plugin reports them.

You can purge one absolute HTTP(S) URL or the complete cache. URL purges reconstruct the exact `PROXY_CACHE_KEY`; provide the service's custom key template when it differs from the default. The API accepts at most 100 URLs in one request.

!!! warning "A complete purge affects every cached service"
    `scope: "all"` clears the shared `proxycache` zone on every reachable instance. It does not target one service and does not trigger an NGINX reload. An unreachable instance is skipped and nothing is queued for it, so check the per-instance result before assuming a fleet-wide purge completed.

### Home dashboard

The **Home** page is the landing page after sign-in. Its header carries a **Refresh** button, a date-range picker (last 7 days by default) that drives the trend chip and the blocked-requests timeline, and a **Get support** link.

- **Status band**: the plan (Free or PRO, with the renewal date and licensed service count on PRO), the **System RAM** card and the share of requests blocked over the last 7 days, with a trend against the previous period of the selected range.
- **Instances**, **Services**, **Upstreams** and **Certificates** tiles: instances up, down and loading (an instance in `failover` counts as down), services online and in draft, the number of upstream pools, and certificates expired or expiring within 30 days.
- **Bans active**, **Blocked unique IPs**, **Scheduled jobs** and **Total requests** mini-tiles. The ban count comes from the database, so it does not drop to zero after an instance restart. A red banner appears above the page when a job failed on its last run.
- Charts: blocked requests over the selected range, the HTTP status distribution, the top 10 blocked IPs, the top report reasons, a world map of blocked requests by country (with a link to the live [Threatmap](#threatmap)), blocked requests over time, and the BunkerWeb news feed. The heavy aggregates load after the page is shown, so a slow metrics backend delays the charts, not the page.

The **System RAM** card reads the memory limit of the container the Web UI runs in when one is set, and the host's memory otherwise. Reclaimable page cache is not counted as used, the same way `docker stats` does it. Its colour depends only on the percentage used:

| Used     | Colour  |
| -------- | ------- |
| < 70 %   | green   |
| 70-85 %  | neutral |
| 85-95 %  | warning |
| >= 95 %  | danger  |

The chart cards (except the top blocked IPs) and the news card can be hidden from their own menu. The choice is saved per account, so it follows you across browsers, and a **Restore hidden cards** button appears in the header only while at least one card is hidden.

### Bans

The **Bans** page lists every active ban. The list is read from the database, the source of truth described in [Persistence of bans and reports](advanced.md#persistence-of-bans-and-reports): a ban added from here, the API, `bwcli` or an automatic decision is stored first and then sent to the instances, and the `sync-bans` job reconciles the instances with the database every minute.

- The page has two tabs. **Active bans** shows the counters (**Active bans**, **Expiring ≤ 1 h**, **Global scope**, **Manual**) and the table. **Trends** shows **Countries**, **Top reason**, **Single IPs**, **Permanent bans**, the **Active bans per interval** chart over the selected range, **Bans by reason**, **Bans by country** and **Time left**. A re-ban rewrites a ban's start date, so that chart shows occupancy, not a history of ban events.
- The table can be searched and filtered by ban date, scope (global or one service), end date and service, and exported to CSV or Excel. The scope button of the toolbar (**All scopes** at first) narrows the list to **Global** or **Services** bans; the filtered actions and the exports follow it. **Unban all** (in the page header) asks you to type the phrase it displays, in the language of the interface (`unban all` in English), and removes every ban, whatever scope is selected.
- **Add bans** takes one or more IP addresses, an end date or **Permanent**, a reason (`ui` by default) and a scope: every service, or one service picked from the list.
- The **Actions** menu works on the selected rows. **Unban** removes the bans, each in its own scope. **Set 1 Hour**, **Set 24 Hours**, **Set 1 Week** and **Set Permanent** change their duration, and **Update Ban Duration** also takes a custom end date. A duration change keeps the original reason.
- The **Filtered actions** menu does the same for every ban matching the current filters, with **Unban all matching bans** and **Update duration for all matching bans**.
- Each row of a CrowdSec ban (reason `crowdsec`) carries an **Investigate** button that opens the [CrowdSec](#crowdsec-investigation) page for that IP.
- A ban created from a CrowdSec decision (`CROWDSEC_BAN_REFRESH` above 0) is shown with a **CrowdSec lease** badge, and the CSV and Excel exports gain a `Kind` column. A lease younger than one minute is shown from the instances even before the database has learned it.
- When you unban a CrowdSec ban, BunkerWeb first lists the CrowdSec decisions behind it, with a warning for decisions that come from a community or list source (they return when the list refreshes) and for decisions that cover a network range. Confirm to delete those decisions and remove the ban; without deleting them the ban would come back on the next request. This needs the `crowdsec_delete` permission on every CrowdSec connection involved.

Adding, removing and changing bans needs the write permission and a writable database; in read-only mode the buttons are disabled. The **Reports** page can also ban the offenders it lists.

### CrowdSec investigation

The **CrowdSec** page (`/crowdsec`, also reached from the **Investigate** button of a Bans or Reports row) shows what the CrowdSec engines connected to your instances know, and lets an administrator remove a decision at the source. It needs the `crowdsec` plugin enabled; each instance running it reports its connections.

- **CrowdSec connection**: one card per CrowdSec connection, with its instance, the services it covers, its mode, whether its decision sync is up to date or stale, the last successful sync and, when AppSec is used, the last AppSec observation. Instances that could not be read are listed with their error. The selected connection applies to everything below it.
- **Active decisions**: the decisions currently held by the selected engine, filterable by IP, origin and scenario, 50 per page. This is live state read from CrowdSec, not a copy.
- **Investigate an IP**: one view of an address across the selected engine's current decisions and alert evidence, BunkerWeb's own current bans and its recent reports for the services the connection covers, and the engine's allowlists. Each part is capped (200 decisions, 50 alerts, 50 reports) and says when it was truncated; a part that could not be read is shown as unavailable instead of empty. Reports carry the CrowdSec evidence captured at request time (source, remediation, scenario, service scope), which describes what happened then, not the current decision state.
- **Allowlists**: the engine's allowlists and a check for one IP. The page only reads them; add or remove entries with `cscli` on the CrowdSec engine (CrowdSec 1.7 or later), or in the CrowdSec Console for Console-managed lists.

Alerts, allowlists and decision removal need a dedicated CrowdSec machine account: set `CROWDSEC_MANAGEMENT_LOGIN` and `CROWDSEC_MANAGEMENT_PASSWORD` on the `crowdsec` plugin. Without them the page still lists connections and decisions through the bouncer key, and the other operations report that management credentials are not configured.

!!! warning "Removing a decision affects every bouncer"
    **Remove** deletes the selected decision on the CrowdSec engine itself, so it stops applying for every bouncer connected to that engine, not only BunkerWeb. It is restricted to administrators, needs a writable database and the write permission, and asks for an explicit confirmation naming the scope, target, type, scenario and origin. A removal does not lift a local BunkerWeb ban, another decision on a wider range, or an AppSec match, and instances may keep a cached decision until their next sync. Every removal sent to CrowdSec is logged with the user, the connection, the decision and the outcome. Through the API, removal needs the `crowdsec_delete` permission (see the [API reference](api.md#api-surface-capability-map)).

### Reports dashboard

The **Reports** page covers blocked HTTP requests and blocked STREAM sessions. **Overview** charts activity over the selected range, **Attack patterns** groups ModSecurity rules and attack families, **Top offenders** ranks client IPs, countries, and ASNs, and **Event log** provides server-side search, filters, sortable columns, incident details, and CSV or Excel export. Admins can ban one offender, selected rows, or every IP in the current filtered result.

A report covers every request a plugin blocked (a 4xx), every request it merely detected under `SECURITY_MODE=detect`, and every blocked STREAM session. Three security actions do not end on a block code and are kept anyway, on the reason they carry rather than on their status: a CrowdSec 1.8 bot-detection challenge page, which BunkerWeb serves itself with a 200 instead of forwarding the request to your application; a `workflows` rule whose action is a redirect, which ends on a 3xx; and an antibot challenge page, served the same way as CrowdSec's. Note that an antibot challenge is shown to every unidentified visitor of a protected service, not only to a detected attacker, so enabling antibot on a busy service adds a report per challenge. The setting that fills first is `METRICS_MAX_BLOCKED_REQUESTS` (the per-worker in-memory buffer, `1k` by default, or `METRICS_MAX_BLOCKED_REQUESTS_REDIS` when Redis is in use): once it is full it evicts oldest-first, which discards genuine blocked requests to make room for challenges. Raise it first, then size `METRICS_RETENTION_DAYS` and `METRICS_RETENTION_MAX_ROWS` for the stored history. The analytical tabs are unaffected: **Overview**, **Top offenders** and the threat map count blocked and detected requests only, never a served challenge.

Where a plugin records what it decided, the **Reason** column shows it as a sentence instead of a bare plugin name: *CrowdSec AppSec: bot-detection challenge*, *CrowdSec LAPI: request blocked (scenario: …)*, *Antibot challenge (captcha) served* or *Security workflow “api-shield”: request redirected* rather than just `crowdsec`, `antibot` or `workflows`, and the incident details keep the raw fields underneath. Sorting and the Reason filter still work on the underlying value, so a saved filter does not change meaning.

`METRICS_PERSIST_TO_DB=yes` is the default and gives the event log a durable, centrally queryable source. `METRICS_RETENTION_DAYS` and `METRICS_RETENTION_MAX_ROWS` bound that history. When persistence is disabled, reports remain in instance memory or Redis and can expire sooner. If the Metrics API is unavailable, the UI falls back to the legacy instance/Redis query for the event log; the analytical dashboard tabs show an empty state until metrics are available again.

### Threatmap

The **Threatmap** page is a personal, wall-display-oriented view of the same stored reports the Reports page reads: a world map with arcs drawn from each blocked request's country of origin to a symbolic center (an illustration of origin, not a geolocated strike — no coordinates are collected, and a service name has no position), a choropleth of blocked-traffic volume by country, top-offender panels, and a ticker of recent events. It requires `METRICS_PERSIST_TO_DB=yes`; with persistence off the page explains that rather than showing an empty map. A fullscreen toggle drops the application chrome for a screen meant to be left running, and figures are refreshed from `GET /threatmap/data`, trailing real traffic by roughly one to two minutes — the interval of the scrape job that fills the underlying reports.

### Timings

The **Timings** page shows `METRICS_COLLECT_TIMINGS` data: how much of each request's time each plugin's phases consumed, aggregated by plugin and phase across the fleet, sorted by total cost. Every row's percentage share is computed against the whole-request duration that the Metrics plugin's own `request` phase records unconditionally; a handful of phases that do not run once per request (`init`, `init_worker(s)`, `timer`, the internal API) show no percentage, since a request cannot be charged a fair share of something with no defined per-request cost. If no instance is currently reporting, the page distinguishes "the feature is off" (checked against `METRICS_COLLECT_TIMINGS` when there is nothing to show) from "the API is unreachable" rather than presenting an empty table as an idle fleet.

### Deferred job runs

The **Jobs** page can show a third run outcome besides the ordinary green Success and red Failed pills: **Deferred**, in the warning color, with a clock icon. It appears when a job deliberately stops before its delivery is complete, rather than failing: the change is not applied yet, nothing is wrong with the job itself, and the delivery is retried automatically. The cause varies. The common one is `push-configs` finding every registered instance unreachable, and a refused or failed cache push is recorded the same way. Hover the pill for the specific reason (`Delivery deferred: <reason>`); the short label is what the page's status filter matches on too.

The first deferral after a successful run also raises a dismissible warning banner at the top of every page, distinct from the existing (and more serious) "push failed" banner. It reads "Configuration not applied yet — delivery is deferred and will be retried automatically." and links to the Jobs page for the reason, so a change that is merely waiting for its delivery does not read as broken.

### Instances: last reload error

The **Instances** page has a **Last reload error** column, visible by default and empty when the last reload of the instance was accepted. It shows what the instance answered when it refused a reload. Each message is cut at 8192 characters, and the stored state of all instances at 65000 bytes, so one instance with a huge refusal cannot hide the others.

### NGINX failover banner

The web UI shows a banner when an instance rejected its configuration and NGINX fell back to the previous one (failover). The banner is tracked **per instance**: a refused reload raises it, whether it came from the worker's cache push, the API or the web UI, and an accepted reload of that same instance clears it. An instance that is busy or unreachable leaves it unchanged, so it is never reported as a failover. The banner lists one block per instance and keeps NGINX's line breaks. A banner raised by an older release keeps its text until a reload succeeds across the whole fleet.

### Profile preferences

The **Profile** page has a **Preferences** card with the theme, **Code editors and logs** (Auto follows the page theme, or force Light or Dark), the language and **Countries** (show a country as its flag or as its ISO code, in every table and in the threat map and Top offenders views; the default is the flag). They are stored per user. A read-only database refuses the change and says so.

The **Sessions** tab lists each session with its operating system and browser. **Revoke** ends one other session after you re-enter your password (the current session cannot be revoked this way; **Wipe other sessions** still ends them all). The recovery codes of the Security tab are shown masked, with **Show**, **Hide**, **Copy** and **Download**, and the TOTP setup key is displayed in groups of four characters (an authenticator app accepts it with the spaces). **Delete account** is shown greyed: the API has no route to delete a user.

### Certificates, Logs and other lists

- **Certificates** separates **Plugin** (the source that manages the certificate, with an explanation on hover) from **Issuer** (the certification authority). The row actions are grouped: at most two buttons and a **⋯** menu, with **Delete** last and disabled, with the reason, while the certificate is attached to a service. On the Community edition, **Schedule ACME issuance** in the **New certificate** menu is greyed with a PRO tag and its dialog cannot submit.
- **Services** list shows the **Upstream** and **Certificate** attached to each service (several are shown as `first +1`); the cells open the Upstreams and Certificates pages.
- **Logs** keeps the oldest line first and follows the bottom; the **Oldest first / Newest first** button reverses the order and follows the top, and the choice lasts for the browser tab.
- **Web Cache** filters the instances table by type and by cache state. **Timings** shows the time spent per request and filters runs (once per request, or at startup, on a timer or through the API).
- **Workflows**: in the list view of the rule editor, on a wide page, selecting a rule opens its If/Then editor in a side panel next to the cards (select it again or press `Escape` to close it). A narrower page expands the card inline, as before.
- **Home**: the **Details** table of the map lists every country with its flag (or code), count and share.

## Guided walkthrough

A new install opens a **Getting started** drawer from the rocket icon in the top bar. It lists what
is left to do, ticks each item off on its own, and disappears once everything is done — or as soon
as you dismiss it.

Nothing is stored about what you have *seen*: each item is re-derived from the running
configuration every time the drawer opens. Register a service from the API, or from a Docker label,
and the matching item is already ticked the next time you look. Conversely, deleting your last
service brings its item back.

What you are shown depends on your role:

| Role | What the walkthrough offers |
| --- | --- |
| Admin | Install, first service, HTTPS, first blocked request, MFA, plus optional workflow and PRO items |
| Writer | The same, minus the admin-only PRO item |
| Reader | Orientation instead of tasks: where the dashboard, reports, bans and logs are, and how to read them |

Readers get one short hint on each of those four pages the first time they visit; acknowledging it
with **Got it** is what ticks the matching item. Any item pointing at a place in the interface also
carries a **Show me** button that highlights it in the navigation.

Optional items — a security workflow, PRO — never hold the counter back: a Community install reaches
"all done" without them.

!!! info "Dismissed by accident?"
    **Profile → Getting started → Restart walkthrough** brings the drawer back. On a read-only
    database the button is disabled, since nothing could be saved.

## What's new after an upgrade

After an upgrade, the first page you open shows a recap of what changed between the version you
last used and the one now running. It is built from the `CHANGELOG.md` shipped inside the
image — nothing is fetched from the internet, so an air-gapped installation shows the same
recap as a connected one.

The recap is per user and per version: closing it marks that version as seen for your account
only. Everything stays available at **/whats-new**, reachable by clicking the version number at
the bottom of the sidebar — dismissing the recap loses nothing.

Two behaviours worth knowing:

- **An account that has never seen a recap is marked as up to date silently.** Enabling this
  feature does not greet existing users with the entire history; you start seeing recaps from
  your next upgrade onwards.
- **Downgrades show nothing.** Running an older build than the one recorded shows no recap,
  rather than announcing releases the running binary does not contain.

On a read-only database nothing can be stored, so the recap reappears at the next sign-in.

## Upgrade to PRO {#upgrade-to-pro}

!!! tip "BunkerWeb PRO free trial"
    Start a 30-day BunkerWeb PRO free trial from the [BunkerWeb panel](https://panel.bunkerweb.io/store/bunkerweb-pro?utm_campaign=self&utm_source=doc): order a plan, then keep **Free 30 Days Trial** as the payment method at checkout ([step-by-step guide](index.md#pro-version)).


<figure markdown>
  ![PRO upgrade](assets/img/ui-pro.png){ align=center, width="700" }
</figure>

## Translations (i18n)

The Web UI is available in multiple languages thanks to community contributions. Translation strings are stored as per-locale JSON files (for example `en.json`, `fr.json`, …). Each locale has a clear provenance indicating whether it was translated manually or generated using AI, as well as its review status.

### Available languages and contributors

| Language              | Locale | Created by                    | Reviewed by              |
| --------------------- | ------ | ----------------------------- | ------------------------ |
| Arabic                | `ar`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |
| Bengali               | `bn`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |
| Breton                | `br`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |
| German                | `de`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |
| English               | `en`   | Manual (@TheophileDiot)       | Manual (@TheophileDiot)  |
| Spanish               | `es`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |
| French                | `fr`   | Manual (@TheophileDiot)       | Manual (@TheophileDiot)  |
| Hindi                 | `hi`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |
| Italian               | `it`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |
| Korean                | `ko`   | Manual (@rayshoo)             | Manual (@rayshoo)        |
| Polish                | `pl`   | Manual (@tomkolp) via Weblate | Manual (@tomkolp)        |
| Portuguese            | `pt`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |
| Russian               | `ru`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |
| Turkish               | `tr`   | Manual (@wiseweb-works)       | Manual (@wiseweb-works)  |
| Chinese (Traditional) | `tw`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |
| Urdu                  | `ur`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |
| Chinese (Simplified)  | `zh`   | AI (Google:Gemini-2.5-pro)    | AI (Google:Gemini-3-pro) |

> 💡 Some translations may be partial. Manual review is encouraged, especially for critical UI elements.

### How to contribute

Translation contributions follow the standard BunkerWeb contribution workflow:

1. **Create or update the locale file**
   - Copy `src/ui/app/static/locales/en.json` and rename it to your locale code (for example `de.json`).
   - Translate **values only**; keys must remain unchanged.

2. **Register the language**
   - Add or update the language entry in `src/ui/app/lang_config.py` (locale code, display name, flag, English name).
     This file is the single source of truth for supported languages.

3. **Update documentation and provenance**
   - `src/ui/app/static/locales/README.md` → add the new language to the provenance table (created by / reviewed by).
   - `README.md` → ensure the project-level documentation reflects the new supported language.
   - `docs/web-ui.md` → update the Web UI documentation (this Translations section).
   - `docs/*/web-ui.md` → update the corresponding translated Web UI documentation with the same Translations section.

4. **Open a pull request**
   - Clearly state whether the translation was done manually or with an AI tool.
   - For non-trivial additions (new language or major updates), consider opening an issue first to discuss the change.

By contributing translations, you help make BunkerWeb accessible to a broader, international audience.
