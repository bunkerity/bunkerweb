# Upgrading

## Upgrade from 1.6.X

### Two-factor authentication replay protection

Upgrade every Web UI replica together: replay protection for two-factor codes is now stored in the shared database and only covers replicas running this version. During the migration, an already displayed authentication code may be rejected for up to 33 seconds; use a newer code after that interval. Keep the existing TOTP encryption keys available to every UI replica, as described in [Web UI troubleshooting](https://docs.bunkerweb.io/1.6.21~rc1/troubleshooting/#web-ui). The replay counter does not replace those keys. While the database is read-only, codes are accepted without replay protection until it becomes writable again.

### User field of the default access log

The default `LOG_FORMAT` now prints `$bw_log_user` where it printed `$remote_user`. The line keeps the same fields, but the value changes: a name set by a login plugin (authentication basic, PRO login plugins) now appears, and a name sent in an `Authorization: Basic` header that holds anything but letters, digits and `. @ + _ % -`, or is longer than 256 characters, prints `-` instead of the raw text. A custom `LOG_FORMAT` is not changed. Names of PRO logins now reach your access logs, syslog and SIEM pipelines. See [Access and Error Logs](https://docs.bunkerweb.io/1.6.21~rc1/advanced/#access-and-error-logs).

### Changes that can break an upgrade to 1.6.21

- Every API request carrying HTTP Basic credentials counts toward both the route limit and `API_RATE_LIMIT_AUTH` (default `10r/m`), which each client shares across all routes. For scripts that use Basic auth on every call, raise `API_RATE_LIMIT_AUTH` or call `POST /auth` once and use the returned [Biscuit token](https://docs.bunkerweb.io/1.6.21~rc1/api/#authentication-and-authorization) as a Bearer token on subsequent calls.
- At startup, the Web UI now replaces its key files with the `BISCUIT_PUBLIC_KEY` and `BISCUIT_PRIVATE_KEY` pair supplied through environment variables or Docker secrets, as the API does. The UI cannot start if only one key is set, either key is malformed, or the keys do not match. Leave both unset to keep using existing valid key files.
- **ModSecurity 3.0.19 and ModSecurity-nginx 1.0.6** (upstream security releases): XML with a `DOCTYPE` internal subset, a version other than `1.0` or an ASCII-incompatible encoding, and ambiguous multipart bodies (an unquoted boundary with `=`, `:` or `/`, a nested multipart part such as an `.mht` file, a `;` after the file name) are now rejected with 400. For a denied request, a custom `error_page` to a named location without `modsecurity off;` is replaced by NGINX's own page, unless that location answers with `return` or a redirect. Add `modsecurity off;` inside that location only if it serves the page itself: with `proxy_pass`, denied requests would reach that backend. Custom rules see `SERVER_NAME` in lower case and `FILES_TMPNAMES` keyed by field name. Test uploads and XML clients after upgrading.
    - `Range` is ignored for static and cached responses (to opt a path out, see [ModSecurity](https://docs.bunkerweb.io/1.6.21~rc1/features/#modsecurity)). In custom rules, a regex exclusion now covers only its own collection, and phase 2 rules run even with `SecRequestBodyAccess Off`.
    - An external `@inspectFile` approver that gives no verdict (it cannot start, its output cannot be read, or it prints nothing) now counts as a match, so a `deny` rule blocks the request.
    - With `SecParseXmlIntoArgs`, XML attributes now become arguments, and a body that uses a named entity from an external DTD (such as `&nbsp;` in XHTML) is refused with 400.
    - Among the `modsecurity_rules` and `modsecurity_rules_file` directives of one block, the later `SecRuleEngine`, `SecDefaultAction` or limit now wins. Until now, the first `SecRuleEngine` and limit were kept. Check your own directives:
        - In a `server-http` custom configuration, your directive is read before BunkerWeb's rules. A `modsecurity_rules 'SecRuleEngine Off';` there no longer turns inspection off, so requests that passed there can now be blocked. Put `SecRuleEngine Off` in a custom configuration of type `modsec` instead.
        - In an `http` custom configuration with the global CRS, your directive is read after BunkerWeb's rules. A `modsecurity_rules 'SecRuleEngine Off';` there was ignored. It now turns inspection off on the default server, so requests that were blocked there pass.
- **OWASP CRS 4.32.0** expects every entry of `tx.allowed_methods` and `tx.allowed_http_versions` between pipes (`|GET| |POST|`). BunkerWeb writes the method list from `ALLOWED_METHODS`, so only your own `modsec-crs` and `crs-plugins-before` custom configurations are concerned. A list separated by spaces is still read, so you do not have to rewrite yours. While the components run different versions, requests are still inspected with the configuration BunkerWeb generated before the upgrade. If you have custom ModSecurity configurations, upgrade the scheduler and the instances together. CRS version 3 keeps the old format.
    - `ALLOWED_METHODS` now wins over a `tx.allowed_methods` of your own, with `USE_MODSECURITY_GLOBAL_CRS=yes` too, as it already did per service. Delete your setting and use `ALLOWED_METHODS`. BunkerWeb's rule is now `9800400`, so an existing `SecRuleRemoveById 900200` has no effect on it.
    - If you excluded rule `942190` to fix a false positive, exclude `942570` too: part of its checks moved there.
    - Newly blocked: URLs ending in `.lock` (rule `920440`), a User-Agent that is exactly `useragent` (`913100`), a response carrying PHP's `Session object destruction failed` (`953100`), a path with a Unicode line terminator (`921290`) and the output page of `phpinfo()` (`953130`). To serve a `.lock` file, add this `modsec-crs` custom configuration (`yarn.lock` and `composer.lock` were already refused by rule `930130`, which this does not remove):

        ```apache
        SecRule REQUEST_BASENAME "@streq flake.lock" "id:1000,phase:1,pass,t:none,nolog,ctl:ruleRemoveById=920440"
        ```

- **PRO SAML with Redis sessions:** a login in progress during the upgrade fails once and has to be started again.

### Changes that can break an upgrade to 1.6.19

Check these before upgrading from 1.6.18 or earlier:

- **API Biscuit keys:** `BISCUIT_PRIVATE_KEY` and `BISCUIT_PUBLIC_KEY` now replace the stored key files. If the values you set differ from the files, tokens issued before the upgrade stop working. See [Authentication and authorization](https://docs.bunkerweb.io/1.6.21~rc1/api/#authentication-and-authorization).
- **API ACL bootstrap file:** an entry set to `false` now revokes the permission and `"admin": false` removes the admin flag. Values that are not JSON booleans are ignored with a warning, whereas 1.6.18 read `"admin": "false"` as true: check your file and the stored rights. See [Permissions and ACL](https://docs.bunkerweb.io/1.6.21~rc1/api/#permissions-and-acl).
- **mTLS and plain HTTP:** requests that mTLS should protect are now redirected to HTTPS instead of being served. Set `MTLS_HTTP_POLICY=allow` to restore the old behavior. See [Mutual TLS](https://docs.bunkerweb.io/1.6.21~rc1/features/#mutual-tls).
- **mTLS and the whitelist:** a whitelisted client now needs a client certificate where mTLS requires one. Set `PLUGINS_ORDER_ACCESS=ssl whitelist mtls` to restore the old order. Reordering affects the Lua path check only; it cannot waive the client certificate that NGINX requires server-wide. See [Mutual TLS](https://docs.bunkerweb.io/1.6.21~rc1/features/#mutual-tls).
- **Web UI and Redis TLS:** the Web UI now honors `REDIS_SSL_VERIFY` (default `no`) for all its Redis TLS connections. To keep verifying the certificate, set `REDIS_SSL_VERIFY=yes` before upgrading and make sure the Web UI trusts the issuing CA. See [Redis](https://docs.bunkerweb.io/1.6.21~rc1/features/#redis).

### Procedure

=== "Docker"

    === "Easy upgrade using the install script"

        The same script used for fresh Docker installs also upgrades a stack it
        generated. Run it from the directory holding your `docker-compose.yml`
        and `.env` (or point it there with `--compose-dir`):

        ```bash
        # Download the script and its checksum
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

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
                * Recovers the secrets, host ports, worker list and Compose project name from `.env`, so an upgrade cannot rotate the database password, invalidate stored 2FA secrets, or move your published ports; when a key is repeated the last assignment wins. Optional `export` prefixes are accepted, and explicit command-line values still take precedence. Quoting, interpolation, escaping, and other unsupported dotenv syntax are rejected before the file is rewritten; use the manual upgrade path for those files.
                * Keeps the database engine the stack was installed with (a stack created before the `--database` choice existed is read as MariaDB). Asking for another engine with `--database` stops the script before it changes anything, because the data is not migrated.
                * Reads the version actually running from the container rather than trusting the image tag, so a floating tag ([all tags](https://docs.bunkerweb.io/1.6.21~rc1/integrations/#docker-image-tags): `latest`, `testing`, `1.6`, the newest 1.6.x release, which stays on 1.6 when 1.7 ships, or `1.6-edge`, the newest 1.6.x release candidate or release) and an interrupted previous upgrade are both detected correctly.
            2. Upgrade decision
                * Same version already running: prints the stack status and exits.
                * Older target version: **refuses**. BunkerWeb has no downgrade migration, so the scheduler would fail to start and restart in a loop. See [Rollback](#rollback) for the supported way back.
                * Otherwise: asks for confirmation (or proceeds directly with `-y`).
            3. Pre-upgrade backup
                * Runs `bwcli plugin backup save` inside the scheduler container and copies the archive to the host.
                * Destination: `--backup-dir`, or a generated path like `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Aborts the upgrade if the backup fails, unless you pass `--no-auto-backup`.
                * Skipped for `worker`, `ui` and `api` stacks, which own no database.
            4. File updates
                * `.env` is rewritten with the new image tag; any entry you added by hand is carried over.
                * `docker-compose.yml` is regenerated only when it still matches what the script produced, so local edits survive. Pass `--overwrite-compose` to regenerate a regular file anyway. Symlinked Compose files are always preserved. A `.bak.<timestamp>` copy is kept either way.
            5. Apply and verify
                * `docker compose pull`, then `docker compose up -d` — only the containers whose image changed are recreated, so downtime is shorter than a full `down`/`up` cycle.
                * If a step fails before recreation, both the previous `.env` and `docker-compose.yml` are restored. Once recreation starts, the script does not automatically roll back binaries because the database schema may already have changed.
                * Afterwards the script checks the expected image IDs, container health, and changes to restart counters. It requires two healthy observations at least ten seconds apart before reporting success; historical restarts of a reused container do not by themselves fail an upgrade.
                * When the services are not confirmed healthy within the wait timeout, the stack is left running, nothing is rolled back, and the script exits with status 2 instead of reporting a failed upgrade; give a slow first start more room with `--docker-wait-timeout N`.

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
            | `--docker-wait-timeout N` | Seconds to wait for the stack to become healthy (default: 600)      |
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
                1. **Update the Docker Compose file**: Update the Docker Compose file to use the new version of the BunkerWeb image.
                    ```yaml
                    services:
                        bunkerweb:
                            image: bunkerity/bunkerweb:1.6.21-rc1
                            ...
                        bw-scheduler:
                            image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
                            ...
                        bw-autoconf:
                            image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
                            ...
                        bw-ui:
                            image: bunkerity/bunkerweb-ui:1.6.21-rc1
                            ...
                    ```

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

=== "All-in-one"

    The [All-In-One image](https://docs.bunkerweb.io/1.6.21~rc1/integrations/#all-in-one-aio-image) bundles BunkerWeb, the Scheduler, the Web UI and (optionally) the API, Redis and CrowdSec in a **single container** named `bunkerweb-aio` by default. All persistent state — the SQLite database, cache, custom configs, plugins, backups, and the Redis/CrowdSec data — lives in the `/data` volume, so upgrading is a matter of replacing the container while keeping that volume.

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
                docker pull bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                ```

            5. **Re-create the container** with the same options, reusing the same `/data` volume, ports and environment variables as before:
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                ```

        === "Docker Compose"

            6. **Update the Docker Compose file**: Update the Docker Compose file to use the new version of the All-In-One image.
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:1.6.21-rc1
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
            # Download the script and its checksum
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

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
                * If the requested version equals the installed one it exits without changing anything (interactive runs offer to show the status).
                * If the requested version is older than the installed one it refuses, before touching any package, lock or service, because the database is not rolled back. To go back, restore a backup as described in the Rollback section below.
                * If the requested version is newer it flags an upgrade.
            3. Package check
                * Reads the BunkerWeb and NGINX versions the target package requires.
                * Saves, then removes, the `apt-mark hold` / `dnf versionlock` on `bunkerweb` and `nginx` so the targeted versions can be installed.
                * Runs a download-only check of both packages, so a missing or unresolvable package stops the upgrade before anything is stopped.
            4. (Optional) Automatic pre‑upgrade backup
                * If `bwcli` and the scheduler are available and auto‑backup is enabled, it creates a backup via the built‑in backup plugin.
                * Destination: either the directory you supplied with `--backup-dir` or a generated path like `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * You can disable this with `--no-auto-backup` (manual backup then becomes your responsibility).
                * If the backup command fails, the script stops before replacing packages. An interactive run can choose to continue without a backup. If `bwcli` is not found or the backup directory cannot be created, it prints a warning, skips the backup and carries on with the upgrade.
            5. Service quiescing
                * Stops `bunkerweb`, `bunkerweb-api`, `bunkerweb-ui`, and `bunkerweb-scheduler` (those that are running) to ensure a consistent upgrade (matches the manual procedure recommendations).
            6. Upgrade execution
                * Installs the new BunkerWeb package and the NGINX version it requires, even when NGINX was held or version-locked.
                * Re‑applies holds/versionlocks to freeze the upgraded versions.
                * Restarts the services that were running before the upgrade.
            7. Finalization & status
                * Displays systemd status for core services and next steps.
                * Replaces the application code and managed files. Your configuration files stay in place, and the scheduler migrates the database schema to the new version when it starts.

            Key behaviors / notes:

            * The script does not edit your `/etc/bunkerweb/variables.env`, but the scheduler runs the database migration (`alembic upgrade head`) when it starts on the new version, and the schema is never rolled back.
            * Rolling back needs a verified pre-upgrade backup. If the automatic backup was skipped, failed or disabled, take and check a manual backup before you upgrade, then restore from it with the Rollback section below.
            * If the package install fails, the script restarts the services it stopped and restores your original holds or versionlocks when it can verify the package state. Otherwise it leaves them as they are and prints the recovery commands.
            * Logs for troubleshooting remain in `/var/log/bunkerweb/`.

        * **Mode-aware behavior**:

            - The upgrade keeps your install type. It reads the marker `/usr/share/bunkerweb/INSTALL_TYPE` and, on older hosts without it, infers the type from the systemd units. To select a type explicitly, use `--full`, `--manager`, `--worker`, `--scheduler-only`, `--ui-only` or `--api-only`. Selecting a different type requires `--force-type-change`.
            - The installer validates arguments before detecting an upgrade. For example, an explicit `--worker` requires `--manager-ip` in non-interactive mode. The upgrade then skips fresh-install configuration and restarts the services that were active beforehand.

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
            # Upgrade to 1.6.21~rc1 interactively (will prompt for backup)
            sudo ./install-bunkerweb.sh --version 1.6.21~rc1

            # Non-interactive upgrade with automatic backup to custom directory
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --backup-dir /var/backups/bw-2025-01 -y

            # Silent unattended upgrade (logs suppressed) – relies on default auto-backup
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 -y -q

            # Perform a dry run (plan) without applying changes
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --dry-run

            # Upgrade skipping automatic backup (NOT recommended)
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --no-auto-backup -y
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
                        sudo apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
                        ```

                        To prevent the BunkerWeb package from upgrading when executing `apt upgrade`, you can use the following command :

                        ```shell
                        sudo apt-mark hold bunkerweb nginx
                        ```

                        More details in the [integration Linux page](https://docs.bunkerweb.io/1.6.21~rc1/integrations/#__tabbed_1_1).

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
                        sudo dnf install -y --allowerasing bunkerweb-1.6.21~rc1
                        ```

                        To prevent the BunkerWeb package from upgrading when executing `dnf upgrade`, you can use the following command :

                        ```shell
                        sudo dnf versionlock add bunkerweb && \
                        sudo dnf versionlock add nginx
                        ```

                        More details in the [integration Linux page](https://docs.bunkerweb.io/1.6.21~rc1/integrations/#__tabbed_1_3).

                3. **Start the services**:
                        ```bash
                        sudo systemctl start bunkerweb
                        sudo systemctl start bunkerweb-ui
                        sudo systemctl start bunkerweb-scheduler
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

=== "All-in-one"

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
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler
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
        sudo systemctl start bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    8. **Downgrade BunkerWeb**.
        - Downgrade BunkerWeb to the previous version by following the same steps as when upgrading BunkerWeb in the [integration Linux page](https://docs.bunkerweb.io/1.6.21~rc1/integrations/#linux)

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

Since the `1.6`, the Scheduler also have a new [built-in healthcheck system](https://docs.bunkerweb.io/1.6.21~rc1/concepts/), that will check the health of the instances. If an instance becomes unhealthy, the scheduler will stop sending the configuration to it. If the instance becomes healthy again, the scheduler will start sending the configuration to it again.

#### BunkerWeb container

Another important change is that the **settings** that were previously declared on the BunkerWeb container **are now declared on the scheduler**. This means that you'll have to move your settings from the BunkerWeb container to the Scheduler container.

While the settings are now declared on the Scheduler container, **you'll still need to declare API-related mandatory settings on the BunkerWeb container** like the `API_WHITELIST_IP` setting which is used to whitelist the Scheduler's IP address, so that it can send the configuration to the instance. If you use `API_TOKEN`, you must also set it on the BunkerWeb container (and mirror it on the Scheduler) to allow authenticated API calls.

!!! warning "BunkerWeb's container settings"

    Every API related setting that you declare on the BunkerWeb container **have to be mirrored on the Scheduler container** so that it keeps working, as the configuration will be overwritten by the Scheduler's generated configuration.

#### Default values and new settings

We tried our best not to change default value but we have added many other settings. It's highly recommended to read the [security tuning](https://docs.bunkerweb.io/1.6.21~rc1/advanced/#security-tuning) and [settings](https://docs.bunkerweb.io/1.6.21~rc1/features/) sections of the documentation.

!!! warning "`MODSECURITY_CRS_PLUGIN_URLS` was renamed to `MODSECURITY_CRS_PLUGINS`"

    If you set `MODSECURITY_CRS_PLUGIN_URLS` and upgraded to 1.6 on PostgreSQL, MariaDB or MySQL before 1.6.18, the stored value was lost. Check `MODSECURITY_CRS_PLUGINS` and set it again if it is empty. From 1.6.18, the values are kept on upgrade.

#### Templates

We added a new feature called **templates**. Templates provide a structured and standardized approach to defining settings and custom configurations, check the [concepts/templates](https://docs.bunkerweb.io/1.6.21~rc1/concepts/#templates) section for more information.

#### Autoconf namespaces

We added a **namespace** feature to the autoconf integrations. Namespaces allow you to group your instances and apply settings only to them. Check the following sections according to your Integration for more information:

- [Autoconf/namespaces](https://docs.bunkerweb.io/1.6.21~rc1/integrations/#namespaces)
- [Kubernetes/namespaces](https://docs.bunkerweb.io/1.6.21~rc1/integrations/#namespaces_1)
- [Swarm/namespaces](https://docs.bunkerweb.io/1.6.21~rc1/integrations/#namespaces_2)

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
                        image: bunkerity/bunkerweb:1.6.21-rc1
                        ...
                    bw-scheduler:
                        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
                        ...
                    bw-autoconf:
                        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
                        ...
                    bw-ui:
                        image: bunkerity/bunkerweb-ui:1.6.21-rc1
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
                    sudo apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
                    ```

                    To prevent the BunkerWeb package from upgrading when executing `apt upgrade`, you can use the following command :

                    ```shell
                    sudo apt-mark hold bunkerweb nginx
                    ```

                    More details in the [integration Linux page](https://docs.bunkerweb.io/1.6.21~rc1/integrations/#__tabbed_1_1).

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
                    sudo dnf install -y --allowerasing bunkerweb-1.6.21~rc1
                    ```

                    To prevent the BunkerWeb package from upgrading when executing `dnf upgrade`, you can use the following command :

                    ```shell
                    sudo dnf versionlock add bunkerweb && \
                    sudo dnf versionlock add nginx
                    ```

                    More details in the [integration Linux page](https://docs.bunkerweb.io/1.6.21~rc1/integrations/#__tabbed_1_3).

            5. **Start the services**:
                    ```bash
                    sudo systemctl start bunkerweb
                    sudo systemctl start bunkerweb-ui
                    sudo systemctl start bunkerweb-scheduler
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
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler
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
        sudo systemctl start bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    8. **Downgrade BunkerWeb**.
        - Downgrade BunkerWeb to the previous version by following the same steps as when upgrading BunkerWeb in the [integration Linux page](https://docs.bunkerweb.io/1.6.21~rc1/integrations/#linux)

## Verify a release

Check what you download before you install or upgrade. A release is signed at three levels:

- the Git tag is signed with the GPG key of a release owner, and the release workflow refuses to build a tag GitHub cannot verify;
- the container images and the Linux packages carry a signed build provenance attestation, created by the release workflow itself;
- the GitHub release lists the SHA-256 checksum of every package.

Attestations are keyless: they use [Sigstore](https://www.sigstore.dev/) and the identity of the GitHub Actions workflow, so no private signing key exists anywhere. A verifier checks that the artifact was built by `.github/workflows/release.yml` of `bunkerity/bunkerweb`, for the release tag, from the tagged commit.

!!! info "Attestations start with 1.6.18 rc2"
    Earlier releases only have a signed tag. The commands below need the [GitHub CLI](https://cli.github.com/) 2.68 or later, signed in with `gh auth login`.

The commands share two variables. Set them to the release you want to verify:

```bash
VERSION=1.6.21~rc1
TAG="v${VERSION//\~/-}"
```

### Tag signature

The public keys of the release owners are published on their GitHub accounts. A GPG warning that the key is not certified is expected: compare the fingerprint it prints with the two below instead.

```bash
curl -fsSL https://github.com/TheophileDiot.gpg | gpg --import
curl -fsSL https://github.com/fl0ppy-d1sk.gpg | gpg --import

git init -q bunkerweb-verify && cd bunkerweb-verify
git fetch --depth 1 https://github.com/bunkerity/bunkerweb.git tag "$TAG"
git verify-tag "$TAG"
```

The output must contain `Good signature` and the primary key fingerprint of the release owner who cut the tag: `4821 439D 531B 030E 5DCC  F1F7 7C44 E4D7 7426 28F8` for Théophile Diot, `BBB2 5DF4 31F9 C568 D56C  748D D34B 4FF9 11F7 40D1` for Florian Pitance.

### Container images

The attestation belongs to the image index digest, so it is the same on Docker Hub, GitHub Container Registry and the GitLab mirror. Print the digest of the image you pulled, then verify it:

```bash
docker buildx imagetools inspect "bunkerity/bunkerweb:${TAG#v}" --format '{{json .Manifest.Digest}}'

gh attestation verify "oci://docker.io/bunkerity/bunkerweb:${TAG#v}" \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref "refs/tags/$TAG"
```

`Verification succeeded!` means the digest was signed by the release workflow for this tag. The command fails when the image has no attestation or when another workflow or repository signed it. Replace the image name to check `bunkerweb-scheduler`, `bunkerweb-autoconf`, `bunkerweb-ui`, `bunkerweb-api` or `bunkerweb-all-in-one`, and use `ghcr.io/bunkerity/...` or `registry.gitlab.com/bunkerity/bunkerweb/...` for the other registries. Pin `oci://docker.io/bunkerity/bunkerweb@sha256:<digest>` to verify exactly the image you run.

### Linux packages

Packages are published on packagecloud. Download the `.deb` or `.rpm` file you intend to install and verify it:

```bash
gh attestation verify ./bunkerweb_${VERSION}-1_amd64.deb \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref "refs/tags/$TAG"
```

The release also lists the SHA-256 checksum of every package in `release-manifest.json`. Check the manifest against its own checksum, then the package against the manifest, choosing the entry of your distribution (`ubuntu`, `ubuntu-noble`, `ubuntu-jammy`, `debian-bookworm`, `debian-trixie`, `fedora-44`, `fedora-45`, `rhel-8`, `rhel-9` or `rhel-10`) and platform (`linux/amd64` or `linux/arm64`):

```bash
curl -fsSL -O "https://github.com/bunkerity/bunkerweb/releases/download/${TAG}/release-manifest.json" \
  -O "https://github.com/bunkerity/bunkerweb/releases/download/${TAG}/release-manifest.json.sha256"
sha256sum -c release-manifest.json.sha256

jq -r '.packages[] | select(.distro == "debian-bookworm" and .platform == "linux/amd64") | "\(.sha256)  \(.filename)"' release-manifest.json | sha256sum -c
```

Run the last command in the directory that holds the package. The manifest only lists checksums: the attestation is what proves who built the package.

The GitHub release also carries `bunkerweb-${TAG#v}.intoto.jsonl`, the attestation bundles of every image and package. `gh attestation verify <file> --bundle bunkerweb-${TAG#v}.intoto.jsonl --repo bunkerity/bunkerweb` verifies a downloaded package against it without fetching its attestation from GitHub. <!-- codespell:ignore intoto -->