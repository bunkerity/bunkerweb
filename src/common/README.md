The General plugin provides the core configuration framework for BunkerWeb, allowing you to define essential settings that control how your web services are protected and delivered. This foundational plugin manages fundamental aspects like security modes, server defaults, logging behavior, and critical operational parameters for the entire BunkerWeb ecosystem.

**How it works:**

1. When BunkerWeb starts, the General plugin loads and applies your core configuration settings.
2. Security modes are set either globally or per-site, determining the level of protection applied.
3. Default server settings establish fallback values for any unspecified multisite configurations.
4. Logging parameters control what information is recorded and how it's formatted.
5. These settings create the foundation upon which all other BunkerWeb plugins and functionality operate.

### Multisite Mode {#multisite-mode}

When `MULTISITE` is set to `yes`, BunkerWeb can host and protect multiple websites, each with its own unique configuration. This feature is particularly useful for scenarios such as:

- Hosting multiple domains with distinct configurations
- Running multiple applications with varying security requirements
- Applying tailored security policies to different services

In multisite mode, each site is identified by a unique `SERVER_NAME`. To apply settings specific to a site, prepend the primary `SERVER_NAME` to the setting name. For example:

- `www.example.com_USE_ANTIBOT=captcha` enables CAPTCHA for `www.example.com`.
- `myapp.example.com_USE_GZIP=yes` enables GZIP compression for `myapp.example.com`.

This approach ensures that settings are applied to the correct site in a multisite environment.

### Multiple Settings {#multiple-settings}

Some settings in BunkerWeb support multiple configurations for the same feature. To define multiple groups of settings, append a numeric suffix to the setting name. For example:

- `REVERSE_PROXY_URL_1=/subdir` and `REVERSE_PROXY_HOST_1=http://myhost1` configure the first reverse proxy.
- `REVERSE_PROXY_URL_2=/anotherdir` and `REVERSE_PROXY_HOST_2=http://myhost2` configure the second reverse proxy.

This pattern allows you to manage multiple configurations for features like reverse proxies, ports, or other settings that require distinct values for different use cases.

### Plugin Execution Order {#plugin-order}

You can reorder plugin execution with space-separated lists:

- Global phases: `PLUGINS_ORDER_INIT`, `PLUGINS_ORDER_INIT_WORKER`, `PLUGINS_ORDER_SSL_CLIENT_HELLO`, `PLUGINS_ORDER_TIMER`.
- Per-site phases: `PLUGINS_ORDER_SET`, `PLUGINS_ORDER_ACCESS`, `PLUGINS_ORDER_SSL_CERTIFICATE`, `PLUGINS_ORDER_HEADER`, `PLUGINS_ORDER_LOG`, `PLUGINS_ORDER_PREREAD`, `PLUGINS_ORDER_LOG_STREAM`, `PLUGINS_ORDER_LOG_DEFAULT`.
- Semantics: listed plugins run first for that phase; all remaining plugins still run afterward in their normal sequence. Separate IDs with spaces only.

### Security Modes {#security-modes}

The `SECURITY_MODE` setting determines how BunkerWeb handles detected threats. This flexible feature allows you to choose between monitoring or actively blocking suspicious activity, depending on your specific needs:

- **`detect`**: Logs potential threats without blocking access. This mode is useful for identifying and analyzing false positives in a safe, non-disruptive manner.
- **`block`** (default): Actively blocks detected threats while logging incidents to prevent unauthorized access and protect your application.

Switching to `detect` mode can help you identify and resolve potential false positives without disrupting legitimate clients. Once these issues are addressed, you can confidently switch back to `block` mode for full protection.

### Dropping Bans at the TLS Handshake {#bans-tls-drop}

A banned client normally completes the TLS handshake and then receives the ban page (403). `BANS_TLS_DROP_REASONS` lists the ban reasons for which BunkerWeb closes the connection at the very start of the handshake instead, before any certificate or key exchange work. The client sees a TLS error, not a page. This saves CPU when banned addresses keep reconnecting.

The value is a list of reasons separated by spaces, among `crowdsec`, `bad_behavior`, `manual`, `ui` and `api`. The default is empty, which keeps the 403 page for every ban. We suggest `crowdsec`.

- Only the reason of the ban that applies counts. For an IP that has a `manual` ban and a CrowdSec ban, an explicit ban is judged before a CrowdSec ban, so listing only `crowdsec` drops nothing, and the client gets the 403 page.
- The drop is skipped, and the 403 page stays, when `USE_REAL_IP` is `yes` with a header-based source, or when `USE_PROXY_PROTOCOL` is `yes` without `USE_REAL_IP` set to `yes` and `REAL_IP_HEADER` set to `proxy_protocol`, because the client address is not known at that point. With all three set, the drop uses the PROXY protocol address when the connecting peer is in `REAL_IP_FROM`, and the peer address otherwise.
- IPs allowed by a whitelist of IP addresses or networks are not dropped. The other types of whitelist (reverse DNS, ASN, user agent) cannot be evaluated at that point and are ignored.
- With Redis enabled, a handshake is dropped only while the instance holds a local copy of the ban. An instance caches a Redis ban for up to 30 seconds after a request from the IP, so the first request still gets the 403 page, and the handshakes are dropped for the next 30 seconds at most.
- With `SECURITY_MODE` set to `detect`, the handshake continues and a warning is logged.
- HTTP/3 (QUIC) connections are never dropped. They get the 403 page.

Limits to know:

- The default server reads the global `BANS_TLS_DROP_REASONS` and the global ban only.
- TCP and UDP (stream) services have no TLS handshake hook: the setting does not apply to them.
- The warning is logged at most once a minute for each IP and each worker process, not once a minute for the whole fleet.

### Configuration Settings

=== "Core Settings"

    | Setting               | Default           | Context   | Multiple | Description                                                                                         |
    | --------------------- | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------------------- |
    | `SERVER_NAME`         | `www.example.com` | multisite | No       | **Primary Domain:** The main domain name (or IP address) for this site. Required in multisite mode. |
    | `BUNKERWEB_INSTANCES` | `127.0.0.1`       | global    | No       | **BunkerWeb Instances:** List of BunkerWeb instances separated with spaces.                         |
    | `MULTISITE`           | `no`              | global    | No       | **Multiple Sites:** Set to `yes` to enable hosting multiple websites with different configurations. |
    | `SECURITY_MODE`       | `block`           | multisite | No       | **Security Level:** Controls the level of security enforcement. Options: `detect` or `block`.       |
    | `BANS_TLS_DROP_REASONS` |  | multisite | No | **Bans Dropped at TLS:** Ban reasons (`crowdsec`, `bad_behavior`, `manual`, `ui`, `api`, separated by spaces) whose banned IPs are dropped at the TLS handshake instead of getting the 403 page. Skipped behind header-based real IP, and behind PROXY protocol unless real IP uses `proxy_protocol`. Never applied to HTTP/3. |
    | `SERVER_TYPE`         | `http`            | multisite | No       | **Server Type:** Defines if the server is `http` or `stream` type.                                  |

=== "API Settings"

    | Setting            | Default       | Context | Multiple | Description                                                                                             |
    | ------------------ | ------------- | ------- | -------- | ------------------------------------------------------------------------------------------------------- |
    | `USE_API`          | `yes`         | global  | No       | **Activate API:** Activate the API to control BunkerWeb.                                                |
    | `API_HTTP_PORT`    | `5000`        | global  | No       | **API Port:** Listen port number for the API.                                                           |
    | `API_HTTPS_PORT`   | `5443`        | global  | No       | **API HTTPS Port:** Listen port number (TLS) for the API.                                               |
    | `API_LISTEN_HTTP`  | `yes`         | global  | No       | **API Listen HTTP:** Enable HTTP listener for the API.                                                  |
    | `API_LISTEN_HTTPS` | `no`          | global  | No       | **API Listen HTTPS:** Enable HTTPS (TLS) listener for the API.                                          |
    | `API_LISTEN_IP`    | `0.0.0.0`     | global  | No       | **API Listen IP:** Listen IP address for the API.                                                       |
    | `API_SERVER_NAME`  | `bwapi`       | global  | No       | **API Server Name:** Server name (virtual host) for the API.                                            |
    | `API_WHITELIST_IP` | `127.0.0.0/8` | global  | No       | **API Whitelist IP:** List of IP/network allowed to contact the API.                                    |
    | `API_TOKEN`        |               | global  | No       | **API Access Token (optional):** If set, all API requests must include `Authorization: Bearer <token>`. |

    Note: for bootstrap reasons, if you enable `API_TOKEN` you must set it in the environment of BOTH the BunkerWeb instance and the Scheduler. The Scheduler automatically includes the `Authorization` header when `API_TOKEN` is present in its environment. If not set, no header is sent and BunkerWeb will not enforce token auth. You can expose the API over HTTPS by setting `API_LISTEN_HTTPS=yes` (port: `API_HTTPS_PORT`, default `5443`).

    With `API_LISTEN_HTTPS=yes`, BunkerWeb creates a persistent, per-instance self-signed certificate under `/var/lib/bunkerweb` before the first configuration render. Internal-certificate private keys stay on the instance and never transit through a worker, the database or the API. Startup aborts without falling back to plaintext if the required certificate cannot be created. A valid pair is reused across restarts; a missing, corrupt or expiring (within 30 days) pair is replaced, changing its fingerprint. Clients that pin the certificate must then update the pin manually.

    Example test with curl (replace token and host):

    ```bash
    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         http://<bunkerweb-host>:5000/ping

    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         --insecure \
         https://<bunkerweb-host>:5443/ping
    ```

=== "Network & Port Settings"

    | Setting                 | Default      | Context   | Multiple | Description                                                                            |
    | ----------------------- | ------------ | --------- | -------- | -------------------------------------------------------------------------------------- |
    | `HTTP_PORT`             | `8080`       | multisite | Yes      | **HTTP Port:** Port number for HTTP traffic. Leave empty to disable HTTP listening.    |
    | `HTTPS_PORT`            | `8443`       | multisite | Yes      | **HTTPS Port:** Port number for HTTPS traffic. Leave empty to disable HTTPS listening. |
    | `USE_IPV6`              | `no`         | global    | No       | **IPv6 Support:** Enable IPv6 connectivity.                                            |
    | `DNS_RESOLVERS`         | `127.0.0.11` | global    | No       | **DNS Resolvers:** DNS addresses of resolvers to use.                                  |
    | `DNS_FAILURE_CACHE_TIME` | `60` | global    | No       | **DNS Failure Cache Time:** Seconds a failed DNS lookup is remembered before it is sent again (1 to 3600). |
    | `CLIENT_BODY_TIMEOUT`   | `10s`        | multisite | No       | **Client Body Timeout:** Timeout for reading the client request body.                  |
    | `CLIENT_HEADER_TIMEOUT` | `10s`        | multisite | No       | **Client Header Timeout:** Timeout for reading the client request header.              |
    | `KEEPALIVE_TIMEOUT`     | `15s`        | global    | No       | **Keepalive Timeout:** Timeout for keep-alive client connections.                      |
    | `SEND_TIMEOUT`          | `10s`        | global    | No       | **Send Timeout:** Timeout for transmitting a response to the client.                   |

    A failed DNS lookup (timeout, SERVFAIL, REFUSED) is remembered for `DNS_FAILURE_CACHE_TIME` seconds, so a resolver outage no longer sends reverse DNS and DNSBL queries on every request. A remembered failure is never treated as a missing record.

    Set `CLIENT_HEADER_TIMEOUT` and `CLIENT_BODY_TIMEOUT` per service for long-lived gRPC streams (for example, `netbird.example.com_CLIENT_HEADER_TIMEOUT=1d`). Keep the global `CLIENT_HEADER_TIMEOUT` short: it also bounds TLS handshakes on the default server and how long incomplete handshakes can keep old workers alive after a reload. Existing `client_header_timeout` or `client_body_timeout` directives in `server-http` custom configurations keep working when the service inherits the global value. Remove the matching custom directive when setting a different per-service timeout to avoid duplicate directives.

=== "Multiple and Per-Service Ports"

    `HTTP_PORT` and `HTTPS_PORT` accept **several ports** and can be set **per service**.

    **Several ports at once** (available since `1.6.0`) — add numbered suffixes:

    ```yaml
    HTTP_PORT: "8080"
    HTTP_PORT_1: "8081"
    HTTPS_PORT: "8443"
    HTTPS_PORT_1: "8444"
    ```

    **A port for one service** (multisite) — prefix the setting with the service name:

    ```yaml
    MULTISITE: "yes"
    SERVER_NAME: "app1.example.com app2.example.com"
    HTTPS_PORT: "8443"
    # app1 answers on 8443 like everybody else, app2 answers on 9443 only
    app2.example.com_HTTPS_PORT: "9443"
    ```

    !!! warning "A service's list replaces the global one, it does not add to it"

        As soon as a service declares any `HTTP_PORT*` (or any `HTTPS_PORT*`), that list becomes
        **the whole list** for that service: the global ports are not inherited on top. In the
        example above `app2.example.com` listens on **9443 only**, not on 8443 and 9443.

        The two settings are independent — declaring an HTTP port for a service leaves its HTTPS
        ports inherited, and the other way round.

        "Declares" means a value that **differs** from the fleet's list. Setting a service's port to
        the value the fleet already uses changes nothing and keeps it tracking the fleet, which is
        what lets the web UI and the API render the current list in a per-service form and post it
        back untouched. To make a service listen on **fewer** ports than the fleet, set the ones it
        should drop to an empty value (`app2.example.com_HTTP_PORT_1: ""`) rather than omitting
        them — an absent key is an inherited one, not a removed one.

        Stream ports behave differently: `LISTEN_STREAM_PORT` and `LISTEN_STREAM_PORT_SSL` have
        merged with the global list since `1.6.0` and still do.

    !!! info "The default server follows automatically"

        BunkerWeb's default server — the one that answers a request whose `Host`/SNI matches no
        service, and that `DISABLE_DEFAULT_SERVER` and `DISABLE_DEFAULT_SERVER_STRICT_SNI` act on —
        listens on **every** port in use, including ports declared by a single service. Nothing to
        configure: an unknown name gets the same treatment on a per-service port as anywhere else.

    **Ports you cannot use.** A few are already taken by BunkerWeb itself and are refused:
    `API_HTTP_PORT` (`5000` by default), `API_HTTPS_PORT` (`5443`), and `6000` for the internal
    healthcheck. In the all-in-one image, `7000` (web UI) and `8888` (API service) are taken too.

    !!! warning "Ports below 1024 need a container that can bind them"

        The Docker, Swarm, Kubernetes and all-in-one images run NGINX as the unprivileged `nginx`
        user, which **cannot bind a port below 1024**. That is why the defaults are `8080`/`8443`
        rather than `80`/`443`: you publish `80:8080` from the host and BunkerWeb never binds a
        privileged port. On a Linux (deb/rpm) install NGINX starts as root and drops privileges, so
        `HTTP_PORT=80` works there.

    **Publishing the port is still your job** — BunkerWeb declares what it listens on, it does not
    open anything on the host:

    | Integration | What to add |
    | ----------- | ----------- |
    | Docker / Autoconf | a `ports:` entry, e.g. `- 9443:9443`. `EXPOSE` in the image is documentation only and publishes nothing |
    | Swarm | the same, on the Swarm service |
    | Kubernetes | a `containerPort`/`hostPort` pair per port on the DaemonSet. A `hostPort` is exclusive to the node and must be free on **every** node, or the pods stay `Pending` |
    | Linux | nothing to publish, but `firewalld`/`ufw` will not open the port for you |

=== "Stream Server Settings"

    | Setting                  | Default | Context   | Multiple | Description                                                                                                 |
    | ------------------------ | ------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------- |
    | `LISTEN_STREAM`          | `yes`   | multisite | No       | **Listen Stream:** Enable listening for non-ssl (passthrough).                                              |
    | `LISTEN_STREAM_PORT`     | `1337`  | multisite | Yes      | **Stream Port:** Listening port for non-ssl (passthrough). Leave empty to disable non-SSL stream listening. |
    | `LISTEN_STREAM_PORT_SSL` | `4242`  | multisite | Yes      | **Stream SSL Port:** Listening port for ssl (passthrough). Leave empty to disable SSL stream listening.     |
    | `USE_TCP`                | `yes`   | multisite | No       | **TCP Listen:** Enable TCP listening (stream).                                                              |
    | `USE_UDP`                | `no`    | multisite | No       | **UDP Listen:** Enable UDP listening (stream).                                                              |

=== "Worker Settings"

    | Setting                   | Default | Context | Multiple | Description                                                                                                                                             |
    | ------------------------- | ------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `WORKER_PROCESSES`        | `auto`  | global  | No       | **Worker Processes:** Number of worker processes. Set to `auto` to use available cores.                                                                 |
    | `WORKER_CONNECTIONS`      | `1024`  | global  | No       | **Worker Connections:** Maximum number of connections per worker.                                                                                       |
    | `WORKER_RLIMIT_NOFILE`    | `2048`  | global  | No       | **File Descriptors Limit:** Maximum number of open files per worker.                                                                                    |
    | `WORKER_SHUTDOWN_TIMEOUT` | `30s`   | global  | No       | **Worker Shutdown Timeout:** After a reload, old worker processes have `WORKER_SHUTDOWN_TIMEOUT` to finish; the connections still open then are closed, WebSocket sessions included. |

=== "Memory Settings"

    | Setting                        | Default | Context | Multiple | Description                                                                     |
    | ------------------------------ | ------- | ------- | -------- | ------------------------------------------------------------------------------- |
    | `WORKERLOCK_MEMORY_SIZE`       | `48k`   | global  | No       | **Workerlock Memory Size:** Size of lua_shared_dict for initialization workers (for example `8192`, `48k`, `16m`). |
    | `DATASTORE_MEMORY_SIZE`        | `64m`   | global  | No       | **Datastore Memory Size:** Size of the internal datastore (for example `8192`, `64k`, `64m`).                      |
    | `DATASTORE_LRU_SIZE`           | `10k`   | global  | No       | **Datastore LRU Size:** Slot count for the shared per-worker datastore LRU. Accepts a plain integer or `k`/`m` shorthand (for example `1k`, `10k`, `1m`). |
    | `CACHESTORE_MEMORY_SIZE`       | `64m`   | global  | No       | **Cachestore Memory Size:** Size of the internal cachestore (for example `8192`, `64k`, `64m`).                    |
    | `CACHESTORE_IPC_MEMORY_SIZE`   | `16m`   | global  | No       | **Cachestore IPC Memory Size:** Size of the internal cachestore (ipc) (for example `8192`, `16k`, `16m`).         |
    | `CACHESTORE_MISS_MEMORY_SIZE`  | `16m`   | global  | No       | **Cachestore Miss Memory Size:** Size of the internal cachestore (miss) (for example `8192`, `16k`, `16m`).       |
    | `CACHESTORE_LOCKS_MEMORY_SIZE` | `16m`   | global  | No       | **Cachestore Locks Memory Size:** Size of the internal cachestore (locks) (for example `8192`, `16k`, `16m`).     |
    | `SESSIONS_REVOCATION_MEMORY_SIZE` | `16m` | global  | No       | **Sessions Revocation Memory Size:** Size of the store holding revoked cookie session identifiers (for example `8192`, `16k`, `16m`). |

=== "Logging Settings"

    | Setting            | Default                                                                                                                                    | Context | Multiple | Description                                                                                                                                      |
    | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
    | `LOG_FORMAT`       | `$host $remote_addr - $request_id $bw_log_user [$time_local] \"$request\" $status $body_bytes_sent \"$http_referer\" \"$http_user_agent\"` | global  | No       | **Log Format:** The format to use for access logs.                                                                                               |
    | `ACCESS_LOG`       | `/var/log/bunkerweb/access.log`                                                                                                            | global  | Yes      | **Access Log Path:** File path, `syslog:server=host[:port][,param=value]`, or shared buffer `memory:name:size`; set to `off` to disable logging. |
    | `ERROR_LOG`        | `/var/log/bunkerweb/error.log`                                                                                                             | global  | Yes      | **Error Log Path:** File path, `stderr`, `syslog:server=host[:port][,param=value]`, or `memory:size`.                                            |
    | `LOG_LEVEL`        | `notice`                                                                                                                                   | global  | Yes      | **Log Level:** Verbosity level for error logs. Options: `debug`, `info`, `notice`, `warn`, `error`, `crit`, `alert`, `emerg`.                    |
    | `TIMERS_LOG_LEVEL` | `debug`                                                                                                                                    | global  | No       | **Timers Log Level:** Log level for timers. Options: `debug`, `info`, `notice`, `warn`, `err`, `crit`, `alert`, `emerg`.                         |

    !!! tip "Logging Best Practices"
        - For production environments, use the `notice`, `warn`, or `error` log levels to minimize log volume.
        - For debugging issues, temporarily set the log level to `debug` to get more detailed information.

    !!! info "Enriched context variables"
        On top of the native NGINX variables, `LOG_FORMAT` accepts the following variables. They are resolved **once per request** (or per stream session) and shared with the plugins, so adding them to your log format costs no extra lookup.

        | Variable           | Value                                                                       |
        | ------------------ | --------------------------------------------------------------------------- |
        | `$bw_kind`         | `http` or `stream`                                                          |
        | `$bw_protocol`     | `http`, `https`, `tcp` or `udp`                                             |
        | `$bw_ip_is_global` | `yes` or `no`                                                               |
        | `$bw_ip_version`   | `4` or `6`                                                                  |
        | `$bw_country`      | ISO 3166-1 alpha-2 code, `local` (private IP) or `unknown` (no GeoIP match) |
        | `$bw_city`         | City name, or empty (requires `GEOIP_CITY=yes`)                             |
        | `$bw_asn_number`   | AS number, or empty                                                         |
        | `$bw_asn_org`      | AS organization, or empty                                                   |

        Example of a JSON access log using them:

        ```
        LOG_FORMAT={"request_id":"$request_id","ip":"$remote_addr","country":"$bw_country","asn":"$bw_asn_number","asn_org":"$bw_asn_org","method":"$request_method","uri":"$request_uri","status":$status}
        ```

        A request served by a server block that does not fill them (default server, internal API) logs `-`. GeoIP data comes from the databases managed by the [GeoIP](#geoip) plugin: when one is missing, `$bw_country` is `unknown`, `$bw_city` is empty, and traffic is served normally.

=== "Integration Settings"

    | Setting                  | Default | Context   | Multiple | Description                                                                                                     |
    | ------------------------ | ------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------- |
    | `AUTOCONF_MODE`          | `no`    | global    | No       | **Autoconf Mode:** Enable Autoconf Docker integration.                                                          |
    | `SWARM_MODE`             | `no`    | global    | No       | **Swarm Mode:** Enable Docker Swarm integration.                                                                |
    | `KUBERNETES_MODE`        | `no`    | global    | No       | **Kubernetes Mode:** Enable Kubernetes integration.                                                             |
    | `KEEP_CONFIG_ON_RESTART` | `yes`   | global    | No       | **Keep Config on Restart:** Keep the current configuration when the instance restarts, instead of falling back to the temporary startup configuration until the Scheduler sends a new one. The instance keeps enforcing while it waits. Set to `no` to regenerate the temporary configuration on every restart. |
    | `USE_TEMPLATE`           |         | multisite | No       | **Use Template:** Config template to use that will override the default values of specific settings.            |

=== "Nginx Settings"

    | Setting                         | Default       | Context | Multiple | Description                                                                               |
    | ------------------------------- | ------------- | ------- | -------- | ----------------------------------------------------------------------------------------- |
    | `NGINX_PREFIX`                  | `/etc/nginx/` | global  | No       | **Nginx Prefix:** Where nginx will search for configurations.                             |
    | `SERVER_NAMES_HASH_BUCKET_SIZE` |               | global  | No       | **Server Names Hash Bucket Size:** Value for the server_names_hash_bucket_size directive. |

### Example Configurations

=== "Basic Production Setup"

    A standard configuration for a production site with strict security:

    ```yaml
    SECURITY_MODE: "block"
    SERVER_NAME: "example.com"
    LOG_LEVEL: "notice"
    ```

=== "Development Mode"

    Configuration for a development environment with extra logging:

    ```yaml
    SECURITY_MODE: "detect"
    SERVER_NAME: "dev.example.com"
    LOG_LEVEL: "debug"
    ```

=== "Multisite Configuration"

    Configuration for hosting multiple websites:

    ```yaml
    MULTISITE: "yes"

    # First site
    site1.example.com_SERVER_NAME: "site1.example.com"
    site1.example.com_SECURITY_MODE: "block"

    # Second site
    site2.example.com_SERVER_NAME: "site2.example.com"
    site2.example.com_SECURITY_MODE: "detect"
    ```

=== "Stream Server Configuration"

    Configuration for a TCP/UDP server:

    ```yaml
    SERVER_TYPE: "stream"
    SERVER_NAME: "stream.example.com"
    LISTEN_STREAM: "yes"
    LISTEN_STREAM_PORT: "1337"
    USE_TCP: "yes"
    USE_UDP: "no"
    ```

=== "Disabling Listening Modes"

    You can disable specific listening modes by leaving port settings empty:

    ```yaml
    # Disable HTTP listening (HTTPS only)
    HTTP_PORT: ""
    HTTPS_PORT: "8443"

    # Disable HTTPS listening (HTTP only)
    HTTP_PORT: "8080"
    HTTPS_PORT: ""

    # Stream: Disable non-SSL listening (SSL only)
    LISTEN_STREAM_PORT: ""
    LISTEN_STREAM_PORT_SSL: "4242"

    # Stream: Disable SSL listening (non-SSL only)
    LISTEN_STREAM_PORT: "1337"
    LISTEN_STREAM_PORT_SSL: ""
    ```
