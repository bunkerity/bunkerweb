<figure markdown>
  ![Overview](assets/img/crowdsec.svg){ align=center, width="600" }
</figure>

The CrowdSec plugin integrates BunkerWeb with the CrowdSec security engine, providing an additional layer of protection against various cyber threats. This plugin acts as a [CrowdSec](https://crowdsec.net/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) bouncer, denying requests based on decisions from the CrowdSec API.

CrowdSec is a modern, open-source security engine that detects and blocks malicious IP addresses based on behavioral analysis and collective intelligence from its community. You can also configure [scenarios](https://docs.crowdsec.net/docs/concepts?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios) to automatically ban IP addresses based on suspicious behavior, benefiting from a crowdsourced blacklist.

**How it works:**

1. The CrowdSec engine analyzes logs and detects suspicious activities on your infrastructure.
2. When malicious activity is detected, CrowdSec creates a decision to block the offending IP address.
3. BunkerWeb, acting as a bouncer, queries the CrowdSec Local API for decisions about incoming requests.
4. If a client's IP address has an active block decision, BunkerWeb denies access to the protected services.
5. Optionally, the Application Security Component can perform deep request inspection for enhanced security.

!!! success "Key benefits"

      1. **Community-Powered Security:** Benefit from threat intelligence shared across the CrowdSec user community.
      2. **Behavioral Analysis:** Detect sophisticated attacks based on behavior patterns, not just signatures.
      3. **Lightweight Integration:** Minimal performance impact on your BunkerWeb instance.
      4. **Multi-Level Protection:** Combine perimeter defense (IP blocking) with application security for in-depth protection.

### Prerequisites

- A CrowdSec Local API that BunkerWeb can reach (typically the agent running on the same host or inside the same Docker network).
- Access to BunkerWeb access logs (`/var/log/bunkerweb/access.log` by default) so the CrowdSec agent can analyse requests.
- `cscli` access on the CrowdSec host to register the BunkerWeb bouncer key.

### Integration workflow

1. Prepare the CrowdSec agent so it ingests BunkerWeb logs.
2. Configure BunkerWeb to query the CrowdSec Local API.
3. Validate the link with the `/crowdsec/ping` API or the admin UI CrowdSec card.

The detailed instructions below follow this sequence.

### Investigation and decision removal

Open **Extra Pages → CrowdSec** in the Web UI to inspect each configured connection, its affected service, Local API connectivity, and decision synchronization. The CrowdSec plugin status card and the **Investigate IP** actions in Reports and Bans open the same page. Investigation links prefill the address. Select the connection when several services or instances use CrowdSec.

An investigation combines current CrowdSec decisions, available CrowdSec alerts, retained BunkerWeb reports, and local BunkerWeb bans. Current decisions and captured report evidence are displayed separately. New CrowdSec reports retain available decision IDs, origins, scenarios, targets, remediation, and expiry information after those decisions expire or are removed. AppSec rejections and denials caused by an AppSec failure policy have distinct sources. Historical evidence follows the existing report retention settings; old reports and evicted optional metadata may have no additional details. Alert inspection exposes bounded event metadata rather than raw request bodies, cookies, or authentication headers.

Local reports and service-specific bans are restricted to the selected connection's service scope; global BunkerWeb bans are also included. If that scope can no longer be established from the instance's loaded configuration, investigation stops rather than returning other services' evidence. Retained reports remain accessible when the Local API is unavailable and the connection configuration is still loaded.

The **CrowdSec allowlists** section displays native engine allowlists, their entries, comments, expiration dates, and whether they are managed locally or through the CrowdSec Console. IP investigations check the engine's current allowlist state and show its matching reason. Reading and checking allowlists requires the management credentials below. An unavailable check is shown separately from an IP that is not allowlisted. Allowlist exceptions apply to the whole CrowdSec engine; they do not remove local BunkerWeb bans. CrowdSec 1.8.0 exposes read/check operations through LAPI, while native allowlist writes require `cscli` on its host or separate Console management access.

The existing `CROWDSEC_API_KEY` is a **bouncer key**: it supports reading decisions, but cannot remove them or inspect alerts. To enable those operations, register a dedicated machine on the relevant CrowdSec engine and configure both of these optional multisite settings:

- `CROWDSEC_MANAGEMENT_LOGIN`: the dedicated machine's login.
- `CROWDSEC_MANAGEMENT_PASSWORD`: that machine's password.

Register the machine using CrowdSec's [Local API authentication procedure](https://doc.crowdsec.net/docs/local_api/authentication/). Store the credentials privately. Leaving either setting empty keeps management unavailable. The same configuration applies to bundled and external engines: requests are sent through the selected BunkerWeb instance, so a bundled Local API can continue listening on localhost. Management HTTPS requests verify the server certificate using BunkerWeb's TLS trust configuration, independently of the AppSec verification setting; only `CROWDSEC_API_SSL_VERIFY=no` turns that check off.

**Remove CrowdSec decision** is separate from BunkerWeb unban. Web UI removal requires an administrator with write access, configured management credentials, and confirmation of the selected decision; the API must not be in read-only mode. Removing a range affects the entire range. Removing a decision on a shared engine also affects the other bouncers that consume it. The selected ID, scope, target, and remediation are checked again before removal; other decisions and local bans are preserved.

A successful response confirms removal at the Local API and displays remaining matching decisions. Bouncers pick up the change through their configured stream refresh or live cache expiry; the UI reports propagation as pending rather than claiming every client is already allowed. Another decision, a local ban, a new detection, or an AppSec rule can still block a request. Removal outcomes are logged with the authenticated actor and selected connection/decision.

The public API exposes the same operations:

- `GET /crowdsec`: connections, synchronization state, and per-instance errors.
- `GET /crowdsec/{connection_id}/decisions`: filter by `ip`, `origin`, or `scenario`; paginate with `offset` and `limit` (maximum 200).
- `GET /crowdsec/{connection_id}/ips/{ip}`: investigation, including up to 200 decisions, 50 alerts, and 50 reports, with totals or limits and explicit unavailable sections.
- `GET /crowdsec/{connection_id}/alerts/{alert_id}`: sanitized alert details.
- `GET /crowdsec/{connection_id}/allowlists`: native allowlists, with `offset` and `limit` pagination; up to 200 entries per list, with the full entry count shown.
- `GET /crowdsec/{connection_id}/allowlists/check?ip={ip}`: current native allowlist membership and matching reason.
- `DELETE /crowdsec/{connection_id}/decisions/{decision_id}`: include the selected `scope`, `value`, and `decision_type` in the JSON body.

Use the returned connection ID verbatim. It includes instance identity, so identical localhost URLs on different instances remain separate. API administrators can use these operations. Delegated API users need the independent `crowdsec_read` or `crowdsec_delete` permission under the existing `bans` resource, either for a returned connection ID or `*`. Listing connections with `GET /crowdsec` requires the permission on `*`. An ordinary `ban_delete` grant does not authorize CrowdSec removal. No database migration is required.

The runtime retains individual decisions per target, so removing one cannot erase another ban on the same IP or range. Optional report metadata uses a separate 24 MiB (`CROWDSEC_METADATA_CACHE_SIZE=24m`) cache and cannot evict enforcement entries. Stream refreshes use a nonblocking process lock in `/var/run/bunkerweb`, held until the update is published and released automatically if the worker exits.

Stream mode retains at most two snapshot slots, switching only after a complete snapshot fits. An unchanged nginx reload keeps the current snapshot and requests deltas. A missing snapshot, changed decision configuration, incomplete startup, or last successful sync older than the greater of 300 seconds and 30 times `CROWDSEC_UPDATE_FREQUENCY` forces a full snapshot. Sync failures emit an error log at most once per minute per cache prefix, followed by a recovery notice. If the decision cache is full, increase `CROWDSEC_CACHE_SIZE` to hold two snapshots and reload BunkerWeb. Resizing the decision zone on reload creates an empty zone and triggers a full synchronization; resizing only the metadata zone clears optional metadata.

During an in-place upgrade from an earlier version, active legacy records keep their original TTL so draining old workers can still enforce them, even if the new shutdown timeout is shorter. Obsolete generations are reclaimed before allocating a snapshot. Allow extra cache space for these active legacy records alongside the two snapshot slots; if allocation fails, the previous enforcement remains active and synchronization reports an error. Size the decision cache from these figures, measured with synthetic distinct IPv4 targets and one-hour TTLs: allow about 1.1 KiB per decision at steady state (two snapshot slots) and about 1.4 KiB per decision during an upgrade while legacy records are active, both rounded up for headroom. For example, 100,000 decisions need about `120m` at steady state and `150m` during an upgrade. At these figures, the default `100m` fits about 90,000 decisions at steady state and about 70,000 during an upgrade. Other target types, such as IPv6 or ranges, may use more, so set `CROWDSEC_CACHE_SIZE` for your list size, ideally before upgrading.

An interrupted or unsuccessful stream request forces the next poll to fetch a full snapshot. A full reconciliation also runs after 3600 seconds since the last successful full sync. During bootstrap, direct Local API results use a separate cache per effective credentials and policy. If a lookup fails, only that policy backs off for `CROWDSEC_UPDATE_FREQUENCY`; unknown IPs are allowed during the outage. Known bans and captchas remain enforced until their own expiry. Neither bootstrap results nor restored records override a newer published snapshot.

Stream mode checkpoints each complete snapshot and changed delta under `/var/lib/bunkerweb/crowdsec-state-*.json`, with absolute decision expiry and service bindings in `crowdsec-binding-*.json`. Checkpoints survive scheduler cache pushes, zone resizing, policy changes (including API URL/key rotation), nginx reloads, and restarts of the same container with its filesystem retained. Until reconciliation publishes a new snapshot, the old published snapshot or restored checkpoint remains the enforcement fallback. Restore runs during initialization. Workers share a checkpoint revision; an outdated worker rereads the checkpoint in a timer before using outage fallback. File writes also run only in timers. If a checkpoint cannot be read or is corrupt, including when a worker starts or after an interrupted update, fallback denies requests until it is readable again or a successful synchronization rewrites it. Checkpoints are written immediately, but a crash during a write can lose the checkpoint, including during a power loss. A checkpoint that belongs to another configuration is ignored; both cases are reported with rate-limited errors. Container re-creation with a fresh filesystem starts empty; unknown IPs remain allowed if LAPI is unavailable.

### CrowdSec bans

By default, BunkerWeb asks CrowdSec about every request. Set `CROWDSEC_BAN_REFRESH` to a duration, for example `5m`, to turn a CrowdSec block into a **CrowdSec ban**: a short BunkerWeb ban, called a lease, that is renewed while the CrowdSec decision lasts. Later requests from the IP are stopped at the ban check, before the other plugins and before the CrowdSec lookup. The ban appears on the Bans page with a **CrowdSec lease** badge and the **Investigate** action. The default `0` keeps the previous behavior and creates no ban.

A lease is an ordinary BunkerWeb ban: it has the reason `crowdsec`, it is stored in the same database table as every other ban, and it is reported as `kind: "crowdsec_lease"` by the API. There is no separate store to size and no schema change. The instance that blocked the request creates the lease, and the one-minute `sync-bans` job learns it into the database. A lease is never restored to an instance after a restart: the next blocked request creates it again.

- **When a lease is created:** only when BunkerWeb itself blocked the request because of a `ban` decision from the Local API, with `SECURITY_MODE` set to `block` and a decision that has not expired. AppSec rejections, failure policies and other remediations, such as a captcha or a challenge, never create a lease.
- **How long it lasts:** the shorter of `CROWDSEC_BAN_REFRESH` and the remaining life of the longest live ban decision, with a minimum of one second. When the lease ends, the next request is checked against CrowdSec again, and a new lease is created if a decision still applies.
- **Explicit bans win:** a lease never replaces a live ban added by hand, from the Web UI, from the API, by Bad behavior or by another plugin, and a ban of one of those kinds is reported before a lease for the same IP.
- **Freshness:** when a decision is removed directly in CrowdSec (with `cscli`, in the Console, by a list refresh or by an allowlist), the IP is let through after at most the sum of `CROWDSEC_BAN_REFRESH`, the CrowdSec cache delay (`CROWDSEC_UPDATE_FREQUENCY` in stream mode, `CROWDSEC_CACHE_EXPIRATION` in live mode) and, when Redis is enabled, up to 30 seconds for the local copies on the other instances. In stream mode, no new lease is created while the last successful synchronization is older than twice `CROWDSEC_UPDATE_FREQUENCY`.
- **Excluded locations:** any `CROWDSEC_EXCLUDE_LOCATION` on a service turns CrowdSec bans off for that service, because a ban would also block the excluded paths. CrowdSec keeps checking each request there. The same applies when the plugin excludes its own challenge location.
- **Scope:** in multisite mode, a lease applies to the service whose request was blocked only; in single-site mode, it applies globally. The default server never asks CrowdSec, so it never creates a lease.
- **TLS handshake:** list `crowdsec` in `BANS_TLS_DROP_REASONS` to close the connection of an IP that holds a lease at the start of the TLS handshake instead of serving the 403 page (see [Dropping Bans at the TLS Handshake](#bans-tls-drop)).

**Unban and CrowdSec.** Removing a CrowdSec ban also removes the CrowdSec decisions behind it, because the IP would otherwise be banned again at the next check. The Web UI, the API and `bwcli unban` follow the same flow:

- It needs the management credentials (`CROWDSEC_MANAGEMENT_LOGIN` and `CROWDSEC_MANAGEMENT_PASSWORD`) for every connection where a selected decision lives. With the API, it also needs the `crowdsec_delete` permission on every connection involved, in addition to `ban_delete`.
- You must confirm the list of decisions (IP or range, type, origin and scenario) before any CrowdSec decision is removed. `bwcli unban` takes `-confirm` for this: without it, the command only prints the list and changes nothing, in CrowdSec or in BunkerWeb. The command works only on a host that has access to the database, usually the scheduler host. Elsewhere, use the Web UI or the API.
- If the connection that saw the block is down or gone, the unban is refused. The lease expires by itself within `CROWDSEC_BAN_REFRESH`.
- The decisions are deleted first. BunkerWeb then asks each connection that serves the IP to refresh it, removes the lease from every instance and from Redis, and revokes the database record last. If a decision cannot be removed, the other selected decisions are still deleted, but the remaining steps are skipped and the lease is kept. The result is reported as partial and lists the decisions that were deleted and the ones that failed. The IP stays blocked until the failed decisions are removed. Retrying is safe: a decision that is already gone counts as removed.
- If an instance is down while the lease is removed, the result is reported as partial, but the database record is revoked, and the removal is replayed on that instance by its lease identifier when it returns.
- If the lease is renewed, or replaced by an explicit ban, while the unban runs, nothing is removed and the result is reported as changed. Retry.
- Decisions that come from the Central API or from lists (the `CAPI` and `lists` origins) may come back at the next refresh. Create a CrowdSec allowlist for a permanent exception.
- Removing a range decision affects the whole range. Leases already created for other IPs of that range stay until their duration ends, at most `CROWDSEC_BAN_REFRESH`.
- Only the lease is removed. An explicit ban on the same IP, in any scope, is a separate row: it stays, and it is unbanned on its own.

**Accepted limits.**

- A lease is built from the decision as it stood when the request was blocked, so a decision removed in the same second can still produce a lease. It lasts at most `CROWDSEC_BAN_REFRESH`, and never longer than the decision had left at that moment.
- When the identifying data of a lease (instance, connection, service scope) is longer than 1024 characters once stored, no lease is created and the request is denied as before. The details kept with a lease are limited to the ten first decisions and 4096 stored characters; the optional details are dropped first, never the identifying data.
- Without Redis, each instance creates and keeps its own lease. The Bans page shows a lease enforced by several instances once, and an unban removes it from each of them.
- The statistics tiles of the Bans page count the bans stored in the database. A lease younger than one minute shows in the table, from the instances, before it is counted there.

### Step&nbsp;1 – Prepare CrowdSec to ingest BunkerWeb logs

Follow one of the environment-specific guides below so the CrowdSec agent ingests BunkerWeb access, error, and ModSecurity audit logs. This is what drives the remediation decisions that the plugin will later enforce.

=== "Docker"
    **Acquisition file**

    You will need to run a CrowdSec instance and configure it to parse BunkerWeb logs. Use the dedicated `bunkerweb` value for the `type` parameter in your acquisition file (assuming that BunkerWeb logs are stored as is without additional data):

    ```yaml
    filenames:
      - /var/log/bunkerweb.log
    labels:
      type: bunkerweb
    ```

    If the collection is not visible from inside the CrowdSec container, execute `docker exec -it <crowdsec-container> cscli hub update` and then restart that container (`docker restart <crowdsec-container>`) so the new assets become available. Replace `<crowdsec-container>` with the name of your CrowdSec container.

    **Application Security Component (*optional*)**

    CrowdSec also provides an [Application Security Component](https://docs.crowdsec.net/docs/appsec/intro?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) that can be used to protect your application from attacks. If you want to use it, you must create another acquisition file for the AppSec Component:

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
      type: appsec
    listen_addr: 0.0.0.0:7422
    source: appsec
    ```

    `appsec_configs` (plural) is a list and appends, so extra AppSec configurations extend `appsec-default` instead of replacing it. The singular `appsec_config` takes a single name and cannot be combined with the plural key — use the plural form if you plan to enable [bot detection](#bot-detection-crowdsec-18).

    **Syslog**

    For container-based integrations, we recommend redirecting the logs of the BunkerWeb container to a syslog service so CrowdSec can access them easily. Here is an example configuration for syslog-ng that will store raw logs coming from BunkerWeb to a local `/var/log/bunkerweb.log` file:

    ```syslog
    @version: 4.10

    source s_net {
        udp(
            ip("0.0.0.0")
        );
    };

    template t_imp {
        template("$MSG\n");
        template_escape(no);
    };

    destination d_file {
        file("/var/log/bunkerweb.log" template(t_imp) logrotate(enable(yes), size(100MB), rotations(7)));
    };

    log {
        source(s_net);
        destination(d_file);
    };
    ```

    **Docker Compose**

    Here is the docker-compose boilerplate that you can use (don’t forget to update the bouncer key):

    ```yaml
    x-bw-env: &bw-env
      # We use an anchor to avoid repeating the same settings for both services
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Make sure to set the correct IP range so the scheduler can send the configuration to the instance
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      API_URL: "http://bw-api:8888"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database

    services:
      bunkerweb:
        # This is the name that will be used to identify the instance in the Scheduler
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # For QUIC / HTTP3 support
        environment:
          <<: *bw-env # We use the anchor to avoid repeating the same settings for all services
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services
        logging:
          driver: syslog # Send logs to syslog
          options:
            syslog-address: "udp://10.20.30.254:514" # The IP address of the syslog service

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Make sure to set the correct instance name
          SERVER_NAME: ""
          MULTISITE: "yes"
          USE_CROWDSEC: "yes"
          CROWDSEC_API: "http://crowdsec:8080" # This is the address of the CrowdSec container API in the same network
          CROWDSEC_APPSEC_URL: "http://crowdsec:7422" # Comment if you don't want to use the AppSec Component
          CROWDSEC_API_KEY: "s3cr3tb0unc3rk3y" # Remember to set a stronger key for the bouncer
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        environment:
          <<: *bw-env
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-worker:
        image: bunkerity/bunkerweb-worker:1.7.0-alpha
        volumes:
          - bw-worker-storage:/data
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb"
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-jobs-broker:
        image: valkey/valkey:8-alpine
        # noeviction and appendonly: an evicting or restarted broker must not drop queued jobs.
        command: ["valkey-server", "--save", "", "--appendonly", "yes", "--maxmemory", "256mb", "--maxmemory-policy", "noeviction"]
        volumes:
          - bw-jobs-broker-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe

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

      crowdsec:
        image: crowdsecurity/crowdsec:v1.8.0 # Use the latest version but always pin the version for a better stability/security
        volumes:
          - cs-data:/var/lib/crowdsec/data # To persist the CrowdSec data
          - bw-logs:/var/log:ro # The logs of BunkerWeb for CrowdSec to parse
          - ./acquis.yaml:/etc/crowdsec/acquis.yaml # The acquisition file for BunkerWeb logs
          - ./appsec.yaml:/etc/crowdsec/acquis.d/appsec.yaml # Comment if you don't want to use the AppSec Component
        environment:
          BOUNCER_KEY_bunkerweb: "s3cr3tb0unc3rk3y" # Remember to set a stronger key for the bouncer
          COLLECTIONS: "bunkerity/bunkerweb crowdsecurity/appsec-virtual-patching crowdsecurity/appsec-generic-rules"
          #   COLLECTIONS: "bunkerity/bunkerweb" # If you don't want to use the AppSec Component use this line instead
        networks:
          - bw-universe

      syslog:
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
        networks:
            bw-universe:
              ipv4_address: 10.20.30.254

    volumes:
      bw-data:
      bw-worker-storage:
      bw-jobs-broker-data:
      bw-storage:
      bw-logs:
      cs-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # Make sure to set the correct IP range so the scheduler can send the configuration to the instance
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Linux"

    You need to install CrowdSec and configure it to parse BunkerWeb logs. Follow the [official documentation](https://doc.crowdsec.net/docs/getting_started/install_crowdsec?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios).

    To enable CrowdSec to parse BunkerWeb logs, add the following lines to your acquisition file located at `/etc/crowdsec/acquis.yaml`:

    ```yaml
    filenames:
      - /var/log/bunkerweb/access.log
      - /var/log/bunkerweb/error.log
      - /var/log/bunkerweb/modsec_audit.log
    labels:
        type: bunkerweb
    ```

    Update the CrowdSec hub and install the BunkerWeb collection:

    ```shell
    sudo cscli hub update
    sudo cscli collections install bunkerity/bunkerweb
    ```

    Now, add your custom bouncer to the CrowdSec API using the `cscli` tool:

    ```shell
    sudo cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6
    ```

    !!! warning "API key"
        Keep the key generated by the `cscli` command; you will need it later.

    Then restart the CrowdSec service:

    ```shell
    sudo systemctl restart crowdsec
    ```

    **Application Security Component (*optional*)**

    If you want to use the AppSec Component, you must create another acquisition file for it located at `/etc/crowdsec/acquis.d/appsec.yaml`:

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
        type: appsec
    listen_addr: 127.0.0.1:7422
    source: appsec
    ```

    You will also need to install the AppSec Component's collections:

    ```shell
    sudo cscli collections install crowdsecurity/appsec-virtual-patching
    sudo cscli collections install crowdsecurity/appsec-generic-rules
    ```

    Finally, restart the CrowdSec service:

    ```shell
    sudo systemctl restart crowdsec
    ```

    **Settings**

    Configure the plugin by adding the following settings to your BunkerWeb configuration file:

    ```env
    USE_CROWDSEC=yes
    CROWDSEC_API=http://127.0.0.1:8080
    CROWDSEC_API_KEY=<The key provided by cscli>
    # Comment if you don't want to use the AppSec Component
    CROWDSEC_APPSEC_URL=http://127.0.0.1:7422
    ```

    Finally, reload the BunkerWeb service:

    ```shell
    sudo systemctl reload bunkerweb
    ```

=== "All-in-one"

    The BunkerWeb All-In-One (AIO) Docker image comes with CrowdSec fully integrated. You don't need to set up a separate CrowdSec instance or manually configure acquisition files for BunkerWeb logs when using the internal CrowdSec agent.

    Refer to the [All-In-One (AIO) Image integration documentation](integrations.md#crowdsec-integration).

### Step&nbsp;2 – Configure BunkerWeb settings

Apply the following environment variables (or values via the scheduler UI/API) so the BunkerWeb instance can talk to the CrowdSec Local API. At a minimum you must set `USE_CROWDSEC`, `CROWDSEC_API`, and a valid `CROWDSEC_API_KEY` that you created with `cscli bouncers add`.

Connection settings are `multisite`: an unprefixed value applies to all services, and a server-name prefix overrides it for that service. `CROWDSEC_CACHE_SIZE` and `CROWDSEC_METADATA_CACHE_SIZE` are `global`; set them without a server-name prefix.

| Setting                     | Default                | Context   | Multiple | Description                                                                                                     |
| --------------------------- | ---------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------- |
| `USE_CROWDSEC`              | `no`                   | multisite | no       | **Enable CrowdSec:** Set to `yes` to enable the CrowdSec bouncer.                                               |
| `CROWDSEC_API`              | `http://crowdsec:8080` | multisite | no       | **CrowdSec API URL:** The address of the CrowdSec Local API service. Leave empty to disable decision lookups.   |
| `CROWDSEC_API_KEY`          |                        | multisite | no       | **CrowdSec API Key:** The API key for authenticating with the CrowdSec API, obtained using `cscli bouncers add`. |
| `CROWDSEC_API_SSL_VERIFY`           |                        | multisite | no       | **CrowdSec API SSL Verify:** Verify the TLS certificate of the CrowdSec Local API when `CROWDSEC_API` is an `https` URL (`yes` or `no`). Leave empty to follow `CROWDSEC_APPSEC_SSL_VERIFY`. Management requests (`CROWDSEC_MANAGEMENT_LOGIN`) verify it unless this is `no`. The certificate must chain to a CA that BunkerWeb trusts.                                                                                                      |
| `CROWDSEC_API_TLS_AUTH`             | `no`                   | multisite | no       | **TLS Client Authentication:** Authenticate to the Local API with a TLS client certificate (mutual TLS) instead of the API key. Needs an `https` `CROWDSEC_API` and the certificate and key below. AppSec still uses the API key.                                                                                                                           |
| `CROWDSEC_API_TLS_CERT_PRIORITY`    | `file`                 | multisite | no       | **Client Certificate Priority:** Source of the client certificate and key: `file` (paths) or `data` (base64/PEM).                                                                                                                                                                                                                                           |
| `CROWDSEC_API_TLS_CERT`             |                        | multisite | no       | **Client Certificate Path:** PEM client certificate presented to the Local API (priority `file`, readable by the scheduler, which caches and distributes it).                                                                                                                                                                                               |
| `CROWDSEC_API_TLS_CERT_DATA`        |                        | multisite | no       | **Client Certificate Data:** Client certificate as base64 or plaintext PEM (priority `data`).                                                                                                                                                                                                                                                               |
| `CROWDSEC_API_TLS_KEY`              |                        | multisite | no       | **Client Key Path:** PEM private key matching the certificate (priority `file`, readable by the scheduler). The key must not be encrypted.                                                                                                                                                                                                                  |
| `CROWDSEC_API_TLS_KEY_DATA`         |                        | multisite | no       | **Client Key Data:** Client private key as base64 or plaintext PEM (priority `data`).                                                                                                                                                                                                                                                                       |
| `CROWDSEC_MODE`             | `live`                 | multisite | no       | **Operation Mode:** Either `live` (query API for each request) or `stream` (periodically cache all decisions).   |
| `CROWDSEC_ENABLE_INTERNAL`  | `no`                   | multisite | no       | **Internal Traffic:** Set to `yes` to check internal traffic against CrowdSec decisions.                         |
| `CROWDSEC_REQUEST_TIMEOUT`  | `1s`                   | multisite | no       | **Request Timeout:** Timeout in milliseconds for HTTP requests to the CrowdSec Local API in live mode. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is milliseconds. |
| `CROWDSEC_STREAM_REQUEST_TIMEOUT`   | `15s`                  | multisite | no       | **Stream Request Timeout:** Timeout for the requests that pull decisions from the Local API in stream mode. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is milliseconds.                                                                                                                                                                 |
| `CROWDSEC_EXCLUDE_LOCATION` |                        | multisite | no       | **Excluded Locations:** Comma-separated list of locations (URIs) to exclude from CrowdSec checks.                |
| `CROWDSEC_SCENARIOS_CONTAINING`     |                        | multisite | no       | **Scenarios Containing:** Only enforce the decisions whose scenario contains one of these comma-separated substrings (e.g. `http-,wordpress`). The Local API does the matching. Empty enforces every decision.                                                                                                                                              |
| `CROWDSEC_SCENARIOS_NOT_CONTAINING` |                        | multisite | no       | **Scenarios Not Containing:** Ignore the decisions whose scenario contains one of these comma-separated substrings (e.g. `ssh-bf`). Empty ignores none.                                                                                                                                                                                                     |
| `CROWDSEC_CACHE_SIZE`          | `100m`                 | global    | no       | **Decision cache size:** Shared memory for all services; stream mode needs two snapshots. Positive whole megabytes (`m`/`M`), minimum `1m`. Resizing clears this zone; known decisions restore from disk until reconciliation. Unknown IPs query LAPI; an outage allows unknown IPs.                                                                        |
| `CROWDSEC_METADATA_CACHE_SIZE` | `24m`                  | global    | no       | **Metadata cache size:** Separate shared memory for optional report metadata across all services. Positive whole number of megabytes (`m`/`M`), minimum `1m`. Resizing on reload clears this metadata.                                                                                                                                                      |
| `CROWDSEC_CACHE_EXPIRATION` | `1s`                   | multisite | no       | **Cache Expiration:** The cache expiration time in seconds for IP decisions in live mode. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `CROWDSEC_UPDATE_FREQUENCY` | `10s`                  | multisite | no       | **Update Frequency:** How often (in seconds) to pull new/expired decisions from the CrowdSec API in stream mode. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `CROWDSEC_BAN_REFRESH` | `0`                    | multisite | no       | **Ban Refresh:** Turn CrowdSec blocks into short BunkerWeb bans that are renewed while the CrowdSec decision lasts. The value is the longest a ban lasts before CrowdSec is asked again. `0` disables it. A service with a `CROWDSEC_EXCLUDE_LOCATION` never gets CrowdSec bans. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `CROWDSEC_USAGE_METRICS`            | `yes`                  | multisite | no       | **Usage Metrics:** Send usage metrics (requests checked and blocked, active decisions, bouncer version and operating system) to the CrowdSec API every 15 minutes, so they show in `cscli metrics`. Set to `no` to send nothing.                                                                                                                            |

!!! info "How `CROWDSEC_EXCLUDE_LOCATION` matches"
    Each comma-separated entry excludes the URI itself **and everything below it**: `/health` skips `/health` and `/health/live`, but not `/healthcheck` — a separator is always required before the rest of the path. Exclusion is total: an excluded request reaches neither the Local API nor the AppSec Component, so do not exclude a path you still want inspected. In particular, never exclude `/crowdsec-internal`: [bot detection](#bot-detection-crowdsec-18) serves its challenge assets from there and excluding it silently disables the challenge.

#### Application Security Component Settings

| Setting                           | Default       | Context   | Multiple | Description                                                                                           |
| --------------------------------- | ------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------- |
| `CROWDSEC_APPSEC_URL`             |               | multisite | no       | **AppSec URL:** The URL of the CrowdSec Application Security Component. Leave empty to disable AppSec. |
| `CROWDSEC_APPSEC_FAILURE_ACTION`  | `passthrough` | multisite | no       | **Failure Action:** Action to take when AppSec returns an error. Can be `passthrough` or `deny`.       |
| `CROWDSEC_APPSEC_CONNECT_TIMEOUT` | `100ms`       | multisite | no       | **Connect Timeout:** The timeout in milliseconds for connecting to the AppSec Component. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is milliseconds. |
| `CROWDSEC_APPSEC_SEND_TIMEOUT`    | `100ms`       | multisite | no       | **Send Timeout:** The timeout in milliseconds for sending data to the AppSec Component. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is milliseconds. |
| `CROWDSEC_APPSEC_PROCESS_TIMEOUT` | `500ms`       | multisite | no       | **Process Timeout:** The timeout in milliseconds for processing the request in the AppSec Component. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is milliseconds. |
| `CROWDSEC_ALWAYS_SEND_TO_APPSEC`  | `no`          | multisite | no       | **Always Send:** Set to `yes` to always send requests to AppSec, even if there's an IP-level decision. |
| `CROWDSEC_APPSEC_DROP_UNREADABLE_BODY` | `no`          | multisite | no       | **Drop Unreadable Body:** Set to `yes` to deny a request whose body cannot be read (gRPC, or HTTP/2+ without `Content-Length` on lua-nginx-module 0.10.26) instead of sending it to AppSec without the body. |
| `CROWDSEC_APPSEC_SSL_VERIFY`      | `no`          | multisite | no       | **SSL Verify:** Set to `yes` to verify the AppSec Component's SSL certificate.                         |

!!! info "About Operation Modes"
    - **Live mode** queries the CrowdSec API for each incoming request, providing real-time protection at the cost of higher latency.
    - **Stream mode** downloads an initial snapshot, then polls for new and deleted decisions to keep its local cache current, reducing latency with a slight delay in applying new decisions.

#### Mutual TLS and decision filters

- **TLS to the Local API:** `CROWDSEC_API_SSL_VERIFY` verifies the certificate of an `https` `CROWDSEC_API` against the CAs BunkerWeb trusts. Empty by default: it follows `CROWDSEC_APPSEC_SSL_VERIFY` (default `no`). Management requests (`CROWDSEC_MANAGEMENT_LOGIN`) verify it unless this is `no`. Set `yes` or `no` to decide for the Local API alone; `no` is for a Local API with a self-signed certificate.
- **Client certificate:** with `CROWDSEC_API_TLS_AUTH=yes` the bouncer presents a client certificate to the Local API instead of the API key. Give the certificate and its unencrypted key as files the scheduler can read (`CROWDSEC_API_TLS_CERT`, `CROWDSEC_API_TLS_KEY`) or as base64/PEM data (`CROWDSEC_API_TLS_CERT_DATA`, `CROWDSEC_API_TLS_KEY_DATA`); `CROWDSEC_API_TLS_CERT_PRIORITY` selects which pair is used. The scheduler checks that the two belong together and caches them for the instances. If the pair is missing or invalid, the error is logged and the Local API requests of that service fail like those to an unreachable Local API, while AppSec keeps checking: it never falls back to the API key. Changing a CrowdSec setting regenerates the cached copy. The AppSec Component keeps using the API key.
- **Scenario filters:** `CROWDSEC_SCENARIOS_CONTAINING` and `CROWDSEC_SCENARIOS_NOT_CONTAINING` narrow the decisions the bouncer pulls (stream mode) or asks for (live mode) to those whose scenario does, or does not, contain one of the comma-separated substrings. Both are empty by default: every decision is enforced. The Local API keeps one stream position per key and address: services that share a key but use different filters download every decision at each synchronization. Give each set of filters its own `CROWDSEC_API_KEY` to keep incremental synchronizations.

#### Per-service endpoints

Because the endpoints are `multisite`, services on the same instance can use different CrowdSec components, or only some of them. The two features are independent:

- **Decision lookups** are active when `CROWDSEC_API` is set. Set it to an empty string for a service to skip the Local API entirely.
- **AppSec inspection** is active when `CROWDSEC_APPSEC_URL` is set. Set it to an empty string for a service to skip deep request inspection.

A service with `USE_CROWDSEC` set to `yes` and both URLs empty checks nothing, and the instance logs that neither endpoint is defined.

!!! warning "One decision cache per instance"
    Cached decisions live in a single shared memory zone for the whole instance, keyed by the Local API they came from. Services pointing at the same `CROWDSEC_API` reuse each other's cached decisions, which is what keeps the lookup cheap. Services pointing at different Local APIs never see each other's decisions. Sizing that zone is instance-wide, so a fleet with many distinct Local APIs and large decision lists shares one budget.

!!! info "Bouncer key per Local API"
    `CROWDSEC_API_KEY` is resolved per service like every other setting. When services target different Local APIs, give each one the key registered with `cscli bouncers add` on its own CrowdSec host, otherwise the lookups are rejected as unauthenticated.

### Bot detection (CrowdSec 1.8+)

CrowdSec 1.8 adds bot detection to the AppSec Component. Instead of banning a suspicious client outright, the AppSec Component can answer with a **challenge**: a self-contained page that fingerprints the browser and makes it solve a proof of work, then scores the result on the CrowdSec side. BunkerWeb serves that page exactly as CrowdSec produced it — same status, same headers, same cookie, on the original URI — and never forwards the request to your application. A client that fails is still denied by BunkerWeb's own ban page, so nothing about the blocking experience changes.

Bot detection is **not enabled by default**: the bouncer relays a challenge as soon as the engine issues one, but the engine only issues one once you install the collection and load its configuration.

**Enabling it on a standalone CrowdSec engine**

```shell
cscli collections install crowdsecurity/appsec-bot-challenge
```

Then add the configurations it installed to the AppSec acquisition file, next to `appsec-default`:

```yaml
appsec_configs:
  - crowdsecurity/appsec-default
  - crowdsecurity/appsec-bot-*
labels:
  type: appsec
listen_addr: 0.0.0.0:7422
source: appsec
```

Restart CrowdSec, then confirm the rejections with `cscli alerts list --kind bot-detection`.

Three ready-made bundles set the rejection threshold: `crowdsecurity/appsec-bot-challenge` rejects at a score of 75, `crowdsecurity/appsec-bot-challenge-strict` at 45, and `crowdsecurity/appsec-bot-challenge-permissive` at 100. Install the one you want — they are alternatives, not layers.

**Enabling it on the All-In-One image**

Set `CROWDSEC_EXTRA_COLLECTIONS` on the container and restart it; the entrypoint installs the collection and adds its configurations to the AppSec acquisition file for you:

```shell
docker run -d --name bunkerweb-aio \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_APPSEC_URL=http://127.0.0.1:7422 \
  -e CROWDSEC_EXTRA_COLLECTIONS="crowdsecurity/appsec-bot-challenge" \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

The entrypoint also derives a stable `master_secret` for the challenge runtime the first time bot detection is enabled, and persists it under `/var/lib/bunkerweb` (the same volume as everything else the all-in-one image keeps). Without it, CrowdSec generates a new one on every restart and invalidates every outstanding challenge cookie; give the container a persistent volume for `/data` so the secret — and the rest of the instance's identity — survives a recreation.

!!! warning "Challenged clients need JavaScript and cookies"
    The challenge page runs a script and stores its result in a cookie. Any legitimate client that has neither — API consumers, monitoring probes, feed readers, most command-line tools — cannot solve it and will keep being challenged. Exclude or allowlist them **on the CrowdSec side** (the bundle ships exclusions for search engines, monitoring, feeds, static files and API paths), not with `CROWDSEC_EXCLUDE_LOCATION`, which switches off every CrowdSec check for that path rather than just the challenge.

!!! warning "The CrowdSec host needs an executable-memory mapping"
    The challenge is obfuscated server-side by a WebAssembly runtime that CrowdSec only runs in compiler mode — there is no interpreter fallback. The **host running CrowdSec** therefore needs SSE4.1 on amd64 (arm64 has no such requirement) and a kernel that allows a writable mapping to be turned executable. A host hardened with W^X, or a restrictive seccomp or SELinux policy, makes CrowdSec log `failed to create wasm runtime in compiler mode` or `the kernel likely denied an executable memory mapping` at startup and bot detection stays off. This is a requirement of the engine's host, not of your visitors' browsers.

!!! tip "Keep the challenge page's Content-Security-Policy"
    CrowdSec always attaches a Content-Security-Policy to the challenge page, and the page needs it to run. BunkerWeb keeps it because `Content-Security-Policy` is in the default `KEEP_UPSTREAM_HEADERS`. Two settings bypass that list and would break the challenge: a `CUSTOM_HEADER` that sets `Content-Security-Policy` yourself, and listing it in `REMOVE_HEADERS`. If you use either, the instance logs a warning at startup naming the setting.

**Reading CrowdSec's verdict in the Reports page**

Every CrowdSec remediation is recorded as a report, and the report now names the verdict instead of only saying `crowdsec`. The **Reports** page reads it as a sentence — *CrowdSec AppSec: bot-detection challenge*, *CrowdSec LAPI: request blocked (scenario: crowdsecurity/http-probing)* — and the report details keep the raw fields underneath: `source` (`appsec` or `lapi`), `action` (`ban`, `captcha` or `challenge`), `http_status` (the status the remediation *declared*, which is not always the one served — a LAPI ban carries none, and an AppSec ban declares 403 while BunkerWeb answers with `DENY_HTTP_STATUS`), plus `scenario`, `origin` and `duration` when the decision came from the Local API.

A served challenge answers with a 200 rather than a block code, and the report filter keeps 4xx, `detect` and stream rows — so on its status alone the challenge would be dropped. The filter now keeps a CrowdSec remediation on its **reason** instead, whatever status it ended on, so the challenge is shown. Under `SECURITY_MODE=detect` nothing is served and the verdict names the remediation that *would* have been applied, which is otherwise invisible — the bouncer's own alert lines only fire on the paths that render a response.

!!! info "The scenario is only there on a fresh decision"
    A Local API decision carries its scenario only on a live query. Once the remediation is cached the cache stores the remediation and nothing else, so the following requests from the same client report the action without a scenario. AppSec verdicts never carry one: they do not come from a decision at all.

### Captcha remediation (rendered by BunkerWeb's antibot)

A CrowdSec `captcha` decision means *prove you are human*, not *go away*. BunkerWeb answers it with its **own antibot challenge** rather than with CrowdSec's captcha page: one look and feel for every challenge your site serves, no second set of captcha keys to manage, and the providers CrowdSec does not offer — `javascript`, `cookie`, `mcaptcha`, `capjs` — become available for a CrowdSec decision too.

| Setting                     | Default   | Context   | Multiple | Description                                                                                                                        |
| --------------------------- | --------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_CAPTCHA_PROVIDER` | `captcha` | multisite | no       | **Captcha challenge:** Which antibot challenge to show when CrowdSec asks for a captcha. Set to `no` to ignore captcha decisions.   |

It takes the same values as `USE_ANTIBOT`: `cookie`, `javascript`, `captcha`, `recaptcha`, `hcaptcha`, `turnstile`, `mcaptcha`, `capjs`. The third-party ones read their keys from the antibot's own `ANTIBOT_*` settings, so there is nothing to configure twice.

!!! warning "The antibot must be enabled on the service"
    The challenge page only exists on a service whose `USE_ANTIBOT` is set to something other than `no` (or that has a workflow challenge rule). On a service without it, a `captcha` decision is **banned** instead of challenged and the instance logs one line naming both settings. `USE_ANTIBOT: "cookie"` is the cheapest way to switch it on: an ordinary visitor is let through in one round trip, while a client CrowdSec flagged is shown the `CROWDSEC_CAPTCHA_PROVIDER` challenge instead.

!!! warning "This changes behaviour on upgrade"
    Until now BunkerWeb bounced on `ban` decisions only, so a `captcha` decision from your Local API was never fetched and had no effect at all. It is now fetched, cached and honoured, and renders the challenge described above. To keep the previous behaviour, set `CROWDSEC_CAPTCHA_PROVIDER: "no"`: captcha decisions are then ignored exactly as before. Note that the widened filter is `BOUNCING_ON_TYPE=all` and not a `ban`+`captcha` pair — the bouncer accepts only one value — so a decision of any **other** type your CrowdSec profiles emit is now honoured as well and, being unknown to the bouncer, applied as a ban. And the opt-out only restores the previous behaviour **fully when every service sharing the same CrowdSec Local API sets it**: the decision cache is partitioned per Local API, not per service (`cache_partition.lua`), so a sibling service left on the default caches the captcha decision and the opting-out service reads it back and bans on it.

!!! tip "`cookie` proves nothing here"
    The `cookie` provider resolves itself without asking the visitor anything. It is a fine cheap value for `USE_ANTIBOT`, but as a `CROWDSEC_CAPTCHA_PROVIDER` it costs two redirects and grants a session-long pass on a decision that means *prove you are human*. Prefer `captcha`, `javascript` or `capjs`.

!!! info "CrowdSec never learns that the captcha was solved"
    The challenge is solved against BunkerWeb, not against the engine, so `cscli metrics` counts no captcha, `CAPTCHA_EXPIRATION` does not apply, and another bouncer on the same Local API still challenges the same client. What holds the answer is the visitor's BunkerWeb session: once solved, that browser is not challenged again for the lifetime of its session — including if a **new** captcha decision lands for the same address in the meantime. Any client without that session (another browser, another device, a cleared cookie jar) is challenged normally.

### Handing the verdict to a security workflow

A CrowdSec verdict can be answered by your own **security workflows** instead of by CrowdSec's own remediation: a rule holding a *CrowdSec verdict* condition can challenge, redirect or block a flagged request on your terms.

| Setting                       | Default | Context   | Multiple | Description                                                                                                                    |
| ----------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `CROWDSEC_DEFER_TO_WORKFLOWS` | `no`    | multisite | no       | **Let security workflows decide:** hand the verdict to the workflows attached to this service instead of applying it here.      |

The condition reads two facts: the verdict **source** (`appsec` or `lapi`) and the **remediation** CrowdSec asked for (`ban` or `captcha`; a `challenge` is served by CrowdSec itself before the workflows run, so it is not offered). A request CrowdSec did not judge leaves the condition undecided, which never matches; a request CrowdSec judged and had nothing against makes it false.

!!! warning "Nothing is opened by default"
    With `no` — the default — CrowdSec applies its verdict itself, exactly as before. With `yes`, the verdict is applied unchanged whenever no workflow rule matched, and the instance logs one line naming both settings when the service has no workflow attached at all.

!!! info "Three answers still come from BunkerWeb while the verdict waits"
    The CORS preflight (`204`), `/robots.txt` and `/security.txt` are generated by BunkerWeb before the workflows run, so a flagged client can still receive those three. None of them reaches your application, and every request that would is checked by the workflow ladder first.

### Example Configurations

=== "Basic Configuration"

    This is a simple configuration for when CrowdSec runs on the same host:

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "live"
    ```

=== "Advanced Configuration with AppSec"

    A more comprehensive configuration including the Application Security Component:

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "stream"
    CROWDSEC_UPDATE_FREQUENCY: "30"
    CROWDSEC_EXCLUDE_LOCATION: "/health,/metrics"

    # AppSec Configuration
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_APPSEC_FAILURE_ACTION: "deny"
    CROWDSEC_ALWAYS_SEND_TO_APPSEC: "yes"
    CROWDSEC_APPSEC_SSL_VERIFY: "yes"
    ```

=== "Per-service Configuration"

    AppSec on every public service, decision lookups on a subset, and one service left out entirely. The unprefixed values are the fleet-wide baseline and each service overrides only what differs:

    ```yaml
    MULTISITE: "yes"
    SERVER_NAME: "app1.example.com app2.example.com intranet.example.com"

    # Baseline for every service
    USE_CROWDSEC: "yes"
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_API: "" # No decision lookup unless a service asks for it
    CROWDSEC_API_KEY: ""

    # app1 adds the Local API decision lookup on top of AppSec
    app1.example.com_CROWDSEC_API: "http://crowdsec:8080"
    app1.example.com_CROWDSEC_API_KEY: "your-api-key-here"

    # app2 keeps AppSec only, inheriting the empty CROWDSEC_API baseline

    # intranet is not checked at all
    intranet.example.com_USE_CROWDSEC: "no"
    ```

    A service can also point at a different CrowdSec host altogether, with its own bouncer key:

    ```yaml
    app2.example.com_CROWDSEC_API: "http://crowdsec-dmz:8080"
    app2.example.com_CROWDSEC_API_KEY: "dmz-bouncer-key"
    app2.example.com_CROWDSEC_APPSEC_URL: "http://crowdsec-dmz:7422"
    ```

### Step&nbsp;3 – Validate the integration

- In the scheduler logs, look for `CrowdSec configuration successfully generated` and `CrowdSec bouncer denied request` entries to verify that the plugin is active.
- In the BunkerWeb instance logs, the init phase reports how many bouncers were built and how many services they cover. Services sharing an identical configuration share one bouncer, so the two counts differ when a fleet uses several distinct endpoints.
- On the CrowdSec side, monitor `cscli metrics show` or the CrowdSec Console to ensure BunkerWeb decisions appear as expected.
- In the BunkerWeb UI, open the CrowdSec plugin page to see the status of the integration.
