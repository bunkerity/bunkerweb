# Features

This section contains the full list of settings supported by BunkerWeb. If you are not yet familiar with BunkerWeb, you should first read the [concepts](concepts.md) section of the documentation. Please follow the instructions for your own [integration](integrations.md) on how to apply the settings.

## Global settings


STREAM support :warning:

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

## ACME <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


For a more detailed guide, see the [advanced usages](advanced.md#acme) documentation.

STREAM support :white_check_mark:

Advanced ACME certificate management with custom CA support, certificate monitoring dashboard, expiry alerting, CT log monitoring, and enhanced OCSP stapling. Complements the built-in Let's Encrypt plugin.

| Setting                             | Default     | Context   | Multiple | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| ----------------------------------- | ----------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `USE_ACME`                          | `no`        | multisite | no       | Enable ACME certificate management for this service using a custom ACME-compatible Certificate Authority.                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_PASSTHROUGH`                  | `no`        | multisite | no       | Pass through ACME HTTP-01 challenge requests to the upstream server.                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_DIRECTORY_URL`                |             | multisite | no       | ACME directory URL of the Certificate Authority (e.g. https://ca.example.com/acme/directory for Step CA, https://vault.example.com/v1/pki/acme/directory for Vault PKI).                                                                                                                                                                                                                                                                                                                         |
| `ACME_EMAIL`                        |             | multisite | no       | Email address for ACME account registration and notifications.                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `ACME_EAB_KID`                      |             | multisite | no       | External Account Binding Key ID (required by some CAs like Sectigo, Google Trust Services).                                                                                                                                                                                                                                                                                                                                                                                                      |
| `ACME_EAB_HMAC_KEY`                 |             | multisite | no       | External Account Binding HMAC key (base64-encoded, required when EAB Key ID is set).                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_CA_CERT_PATH`                 |             | multisite | no       | File path to the root CA certificate for private ACME servers (Step CA, Vault PKI). Required when the CA root is not in the system trust store.                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_CHALLENGE`                    | `http`      | multisite | no       | ACME challenge type. HTTP-01 is simplest; DNS-01 is required for wildcard certificates; TLS-ALPN-01 works when port 80 is unavailable.                                                                                                                                                                                                                                                                                                                                                           |
| `ACME_DNS_PROVIDER`                 |             | multisite | no       | DNS provider for DNS-01 challenges.                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `ACME_DNS_CREDENTIAL_ITEM`          |             | multisite | yes      | Configuration item for the DNS provider credentials (e.g. 'cloudflare_api_token 123456'). Values can be base64 encoded.                                                                                                                                                                                                                                                                                                                                                                          |
| `ACME_DNS_CREDENTIAL_DECODE_BASE64` | `yes`       | multisite | yes      | Automatically decode base64 encoded DNS provider credentials.                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `ACME_DNS_PROPAGATION`              | `default`   | multisite | no       | Time to wait for DNS propagation in seconds for DNS challenges.                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_DNS_ALIAS`                    |             | multisite | no       | Target zone for DNS-01 CNAME delegation. ACME PRO writes a per-cert domain alias JSON map and passes it to certbot with --dns-<provider>-domain-aliases-file, so DNS credentials only need to control the alias zone. Prerequisite: each cert domain must already have a CNAME `_acme-challenge.<domain>` -> `_acme-challenge.<target>` (and the target zone must resolve). Example: 'alias.acmeplay.org'. Silently ignored on older runtimes or with incompatible DNS providers (e.g. route53). |
| `ACME_KEY_TYPE`                     | `ecdsa`     | multisite | no       | Key type for the certificate. ECDSA is smaller and faster; RSA has broader compatibility.                                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_KEY_SIZE`                     | `256`       | multisite | no       | Key size in bits. For ECDSA: 256 or 384. For RSA: 2048 or 4096.                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_PREFERRED_CHAIN`              |             | multisite | no       | Preferred certificate chain issuer CN. Selects the preferred chain when the CA provides multiple.                                                                                                                                                                                                                                                                                                                                                                                                |
| `ACME_RENEWAL_DAYS`                 | `30`        | multisite | no       | Renew the certificate when it has fewer than this many days until expiry.                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_SSL_VERIFY`                   | `yes`       | multisite | no       | Verify SSL certificates when communicating with the ACME server. Disable only for testing with self-signed CA certs.                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_WILDCARD`                     | `no`        | multisite | no       | Request wildcard certificate (requires DNS-01 challenge). The base domain is the parent of each server name, so www.example.com yields example.com and *.example.com.                                                                                                                                                                                                                                                                                                                            |
| `ACME_DISABLE_PUBLIC_SUFFIXES`      | `yes`       | multisite | no       | Refuse certificate requests for domains matching the Public Suffix List (recommended, default: yes).                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_MUST_STAPLE`                  | `no`        | multisite | no       | Request the OCSP Must-Staple extension in the certificate.                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_MAX_RETRIES`                  | `3`         | multisite | no       | Number of times to retry certificate generation on failure (0 disables retries).                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `USE_ACME_MONITORING`               | `yes`       | global    | no       | Enable certificate expiry monitoring and status tracking for all managed certificates (including OSS Let's Encrypt certificates).                                                                                                                                                                                                                                                                                                                                                                |
| `ACME_ALERT_DAYS`                   | `30 14 7 1` | global    | no       | Space-separated list of day thresholds that trigger expiry alerts.                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `USE_ACME_ALERT_WEBHOOK`            | `no`        | global    | no       | Send certificate alerts via webhook.                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_ALERT_WEBHOOK_URLS`           |             | global    | no       | Space-separated list of webhook URLs for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `USE_ACME_ALERT_EMAIL`              | `no`        | global    | no       | Send certificate alerts via email.                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `ACME_ALERT_SMTP_EMAILS`            |             | global    | no       | Space-separated list of email recipients for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `ACME_ALERT_SMTP_HOST`              |             | global    | no       | SMTP host for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `ACME_ALERT_SMTP_PORT`              | `465`       | global    | no       | SMTP port for certificate alert emails (SSL=465, TLS=587).                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_ALERT_SMTP_FROM_EMAIL`        |             | global    | no       | Sender email address for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `ACME_ALERT_SMTP_FROM_USER`         |             | global    | no       | SMTP authentication user for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `ACME_ALERT_SMTP_FROM_PASSWORD`     |             | global    | no       | SMTP authentication password for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_ALERT_SMTP_SSL`               | `SSL`       | global    | no       | Connection type for certificate alert SMTP.                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `USE_ACME_CT_MONITORING`            | `no`        | global    | no       | Enable Certificate Transparency log monitoring. Queries crt.sh to detect unauthorized certificate issuance for your domains.                                                                                                                                                                                                                                                                                                                                                                     |
| `ACME_CT_MONITORED_DOMAINS`         |             | global    | no       | Space-separated list of domains to monitor in CT logs. Leave empty to auto-detect from configured services.                                                                                                                                                                                                                                                                                                                                                                                      |
| `USE_ACME_OCSP_STAPLING`            | `no`        | multisite | no       | Enable enhanced OCSP stapling with proactive response fetching and caching.                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `ACME_OCSP_CACHE_SIZE`              | `1m`        | global    | no       | Size of the shared dictionary for OCSP response caching.                                                                                                                                                                                                                                                                                                                                                                                                                                         |

## Anti DDoS <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


For a more detailed guide, see the [advanced usages](advanced.md#anti-ddos-pro) documentation.

STREAM support :x:

Provides enhanced protection against DDoS attacks by analyzing and filtering suspicious traffic.

| Setting                      | Default       | Context | Multiple | Description                                                             |
| ---------------------------- | ------------- | ------- | -------- | ----------------------------------------------------------------------- |
| `USE_ANTIDDOS`               | `no`          | global  | no       | Enable or disable anti DDoS protection to mitigate high traffic spikes. |
| `ANTIDDOS_METRICS_DICT_SIZE` | `10M`         | global  | no       | Size of in-memory storage for DDoS metrics (e.g., 10M, 500k).           |
| `ANTIDDOS_THRESHOLD`         | `100`         | global  | no       | Maximum suspicious requests allowed from a single IP before blocking.   |
| `ANTIDDOS_WINDOW_TIME`       | `10`          | global  | no       | Time window (seconds) to detect abnormal request patterns.              |
| `ANTIDDOS_STATUS_CODES`      | `429 403 444` | global  | no       | HTTP status codes treated as suspicious for DDoS analysis.              |
| `ANTIDDOS_DISTINCT_IP`       | `5`           | global  | no       | Minimum distinct IP count before enabling anti DDoS measures.           |

## Antibot

STREAM support :x:

Attackers often use automated tools (bots) to try and exploit your website. To protect against this, BunkerWeb includes an "Antibot" feature that challenges users to prove they are human. If a user successfully completes the challenge, they are granted access to your website. This feature is disabled by default.

**How it works:**

1.  When a user visits your site, BunkerWeb checks if they've already passed the antibot challenge.
2.  If not, the user is redirected to a challenge page.
3.  The user must complete the challenge (e.g., solve a CAPTCHA, run JavaScript).
4.  If the challenge is successful, the user is redirected back to the page they were originally trying to visit and can browse your website normally.

### How to Use

Follow these steps to enable and configure the Antibot feature:

1. **Choose a challenge type:** Decide which type of antibot challenge to use (e.g., [captcha](#__tabbed_3_3), [hcaptcha](#__tabbed_3_5), [capjs](#__tabbed_3_8), [javascript](#__tabbed_3_2)).
2. **Enable the feature:** Set the `USE_ANTIBOT` setting to your chosen challenge type in your BunkerWeb configuration.
3. **Configure the settings:** Adjust the other `ANTIBOT_*` settings as needed. For reCAPTCHA, hCaptcha, and Turnstile, create an account with the respective service and obtain API keys. For mCaptcha and Cap.js, you can either self-host the provider or use a hosted service, then configure the required sitekey and secret.
4. **Important:** Ensure the `ANTIBOT_URI` is a unique URL on your site that is not in use.

!!! important "About the `ANTIBOT_URI` Setting"
    Ensure the `ANTIBOT_URI` is a unique URL on your site that is not in use.

!!! info "A solved challenge is bound to what issued it"
    A solved challenge is accepted only for the service, the provider and the verifier settings that issued it: the JavaScript difficulty, or the credentials and URLs of the provider. Changing one of them, or presenting the session to another service, asks for a new solve. A session solved before an upgrade carries none of them, so each visitor solves the challenge once more after the upgrade.

!!! warning "Session Configuration in Clustered Environments"
    The antibot feature uses cookies to track whether a user has completed the challenge. If you are running BunkerWeb in a clustered environment (multiple BunkerWeb instances), you **must** configure session management properly. This involves setting the `SESSIONS_SECRET` and `SESSIONS_NAME` settings to the **same values** across all BunkerWeb instances. If you don't do this, users may be repeatedly prompted to complete the antibot challenge. You can find more information about session configuration [here](#sessions).

### Common Settings

The following settings are shared across all challenge mechanisms:

| Setting                | Default      | Context   | Multiple | Description                                                                                                                                         |
| ---------------------- | ------------ | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTIBOT_URI`          | `/challenge` | multisite | no       | **Challenge URL:** The URL where users will be redirected to complete the challenge. Make sure this URL is not used for anything else on your site. |
| `ANTIBOT_TIME_RESOLVE` | `1m`         | multisite | no       | **Challenge Time Limit:** The maximum time (in seconds) a user has to complete the challenge. After this time, a new challenge will be generated. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `ANTIBOT_TIME_VALID`   | `1d`         | multisite | no       | **Challenge Validity:** How long (in seconds) a completed challenge is valid. After this time, users will have to solve a new challenge. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `ANTIBOT_SUCCESS_URI`  |              | multisite | no       | **Success Redirect URL:** A fixed URL to redirect users to after they successfully solve the challenge, instead of the page they originally requested. Leave empty to return users to their original destination. |

### Excluding Traffic from Challenges

BunkerWeb allows you to specify certain users, IPs, or requests that should bypass the antibot challenge completely. This is useful for whitelisting trusted services, internal networks, or specific pages that should always be accessible without challenge:

| Setting                       | Default | Context   | Multiple | Description                                                                                                                                                                           |
| ----------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTIBOT_IGNORE_URI`          |         | multisite | no       | **Excluded URLs:** List of URI regex patterns separated by spaces that should bypass the challenge. Patterns are matched against the normalized path, alone or followed by `?` and the query string. |
| `ANTIBOT_INCLUDE_URI`          |         | multisite | no       | **Included URLs:** Space-separated PCRE patterns for the only URIs to challenge. Empty means all URIs. Match the normalized path, alone or with `?` and query string. `ANTIBOT_IGNORE_URI` takes precedence. |
| `ANTIBOT_IGNORE_IP`           |         | multisite | no       | **Excluded IPs:** List of IP addresses or CIDR ranges separated by spaces that should bypass the challenge.                                                                           |
| `ANTIBOT_IGNORE_RDNS`         |         | multisite | no       | **Excluded Reverse DNS:** List of reverse DNS suffixes separated by spaces that should bypass the challenge.                                                                          |
| `ANTIBOT_RDNS_GLOBAL`         | `yes`   | multisite | no       | **Global IPs Only:** If set to `yes`, only perform reverse DNS checks on public IP addresses.                                                                                         |
| `ANTIBOT_IGNORE_ASN`          |         | multisite | no       | **Excluded ASNs:** List of ASN numbers separated by spaces that should bypass the challenge.                                                                                          |
| `ANTIBOT_IGNORE_USER_AGENT`   |         | multisite | no       | **Excluded User Agents:** List of User-Agent regex patterns separated by spaces that should bypass the challenge.                                                                     |
| `ANTIBOT_IGNORE_HEADER_NAME`  |         | multisite | yes      | **Header name:** Name of a request header that makes the request bypass the antibot challenge. Numbered pairs: `_NAME_1` goes with `_VALUE_1`.                                        |
| `ANTIBOT_IGNORE_HEADER_VALUE` |         | multisite | yes      | **Header value:** PCRE regex the header value must match. Leave empty to match on the header being present, whatever it carries.                                                      |
| `ANTIBOT_IGNORE_COUNTRY`      |         | multisite | no       | **Excluded Countries:** List of ISO 3166-1 alpha-2 country codes separated by spaces that should bypass the challenge.                                                                |
| `ANTIBOT_ONLY_COUNTRY`        |         | multisite | no       | **Only Challenge Countries:** List of ISO 3166-1 alpha-2 country codes that must solve the challenge. All other countries are skipped.                                                |

!!! warning "A header rule is a shared secret"
    Any client can send a header, so a header rule is a bearer token, not a network control. Serve it over HTTPS only, anchor the regex with `^` and `$` (the match is not anchored by default, so `abc` also matches `xabcx`), and rotate the value. When BunkerWeb sits behind a proxy, that proxy must overwrite any client-supplied copy of the header. These rules are HTTP only: a stream service carries no request headers, so nothing matches there.

!!! note "Behavior of Country-Based Settings"
      - When both `ANTIBOT_IGNORE_COUNTRY` and `ANTIBOT_ONLY_COUNTRY` are set, the ignore list takes precedence—countries listed in both will bypass the challenge.
      - Private or unknown IP addresses bypass the challenge when `ANTIBOT_ONLY_COUNTRY` is set because no country code can be determined.

!!! tip "Sharing challenge state across subdomains"
    The antibot state (including `turnstile`, `hcaptcha`, `recaptcha`, `mcaptcha`, `captcha`, `javascript` and `cookie`) is persisted in the BunkerWeb [session cookie](#sessions). By default that cookie is scoped to the exact host that served it, so a user who solves the challenge on `a.example.com` will be challenged again on `b.example.com`. To solve the challenge once for every sibling subdomain of the same registrable domain, set [`SESSIONS_DOMAIN`](#sessions) to the parent domain (for example `example.com`) **for each relevant server**. `SESSIONS_DOMAIN` is a multisite setting — configure it per-server so unrelated tenants hosted on the same BunkerWeb instance never receive a cross-tenant `Domain` attribute.

!!! warning "Anchor ignore patterns at the start of the path"
    `ANTIBOT_IGNORE_URI` is matched twice: against the normalized path, then against that path joined with `?` and the query string the client sent. A pattern that is not anchored at the start, such as `\.css$` or `/static/`, can therefore match inside a crafted query (`/login?a=x.css`, `/login?next=/static/`) and bypass the challenge. Start the pattern with `^`, and keep it from reaching past the path with `[^?]*`: `^/static/` or `^[^?]*\.css$`.

**Examples:**

- `ANTIBOT_INCLUDE_URI=^/search(/|$) ^/login(/|$)`
  Challenges only `/search`, `/login` and their subpaths; an empty list challenges every URI. Patterns are unanchored, so `^/search` alone also matches `/searchengine`.

- `ANTIBOT_IGNORE_URI: "^/api/ ^/webhook/ ^/assets/"`
  This will exclude all URIs starting with `/api/`, `/webhook/`, or `/assets/` from the antibot challenge.

- `ANTIBOT_IGNORE_URI: "^/index[.]php[?]a=b&c=d$"`
  This will exclude the exact `/index.php?a=b&c=d` request from the antibot challenge.

- `ANTIBOT_IGNORE_IP: "192.168.1.0/24 10.0.0.1"`
  This will exclude the internal network `192.168.1.0/24` and the specific IP `10.0.0.1` from the antibot challenge.

- `ANTIBOT_IGNORE_RDNS: ".googlebot.com .bingbot.com"`
  This will exclude requests from hosts with reverse DNS ending with `googlebot.com` or `bingbot.com` from the antibot challenge.

!!! info "Forward-confirmed reverse DNS (FCrDNS)"
    `ANTIBOT_IGNORE_RDNS` suffixes are forward-confirmed: the matching PTR hostname is resolved back to an IP and the challenge is skipped only when it matches the client IP. A PTR that cannot be forward-confirmed is treated as a possible spoof and the challenge is still enforced. This prevents an attacker who controls their own PTR record from setting it to an ignored suffix (for example `.googlebot.com`) to bypass the challenge.

- `ANTIBOT_IGNORE_ASN: "15169 8075"`
  This will exclude requests from ASN 15169 (Google) and ASN 8075 (Microsoft) from the antibot challenge.

- `ANTIBOT_IGNORE_USER_AGENT: "^Mozilla.+Chrome.+Safari"`
  This will exclude requests with User-Agents matching the specified regex pattern from the antibot challenge.

- `ANTIBOT_IGNORE_COUNTRY: "US CA"`
  This will bypass the antibot challenge for visitors located in the United States or Canada.

- `ANTIBOT_ONLY_COUNTRY: "CN RU"`
  This will only challenge visitors from China or Russia. Requests from other countries (or private IP ranges) skip the challenge.

### Supported Challenge Mechanisms

=== "Cookie"

    The Cookie challenge is a lightweight mechanism that relies on setting a cookie in the user's browser. When a user accesses the site, the server sends a cookie to the client. On subsequent requests, the server checks for the presence of this cookie to verify that the user is legitimate. This method is simple and effective for basic bot protection without requiring additional user interaction.

    **How it works:**

    1. The server generates a unique cookie and sends it to the client.
    2. The client must return the cookie in subsequent requests.
    3. If the cookie is missing or invalid, the user is redirected to the challenge page.

    **Configuration Settings:**

    | Setting       | Default | Context   | Multiple | Description                                                         |
    | ------------- | ------- | --------- | -------- | ------------------------------------------------------------------- |
    | `USE_ANTIBOT` | `no`    | multisite | no       | **Enable Antibot:** Set to `cookie` to enable the Cookie challenge. |

    Refer to the [Common Settings](#common-settings) for additional configuration options.

=== "JavaScript"

    The JavaScript challenge requires the client to solve a computational task using JavaScript. This mechanism ensures that the client has JavaScript enabled and can execute the required code, which is typically beyond the capability of most bots.

    **How it works:**

    1. The server sends a JavaScript script to the client.
    2. The script performs a computational task (e.g., hashing) and submits the result back to the server.
    3. The server verifies the result to confirm the client's legitimacy.

    **Key Features:**

    - The challenge dynamically generates a unique task for each client.
    - The computational task involves hashing with specific conditions (e.g., finding a hash with a certain prefix).

    The cost of the challenge is set by `ANTIBOT_JAVASCRIPT_DIFFICULTY`, in leading zero bits (16 to 28, default 16); each extra bit doubles the average solve time. If you run PRO custom JavaScript challenge pages, regenerate them before raising this setting above the default, otherwise they keep proving the old, lower difficulty and are rejected.

    **Configuration Settings:**

    | Setting       | Default | Context   | Multiple | Description                                                                 |
    | ------------- | ------- | --------- | -------- | --------------------------------------------------------------------------- |
    | `USE_ANTIBOT` | `no`    | multisite | no       | **Enable Antibot:** Set to `javascript` to enable the JavaScript challenge. |
    | `ANTIBOT_JAVASCRIPT_DIFFICULTY`  | `16`    | multisite | no       | **JavaScript difficulty:** Proof-of-work difficulty in leading zero bits (16 to 28).       |

    Refer to the [Common Settings](#common-settings) for additional configuration options.

=== "Captcha"

    The Captcha challenge is a homemade mechanism that generates image-based challenges hosted entirely within your BunkerWeb environment. It tests users' ability to recognize and interpret randomized characters, ensuring automated bots are effectively blocked without relying on external services.

    **How it works:**

    1. The server generates a CAPTCHA image containing randomized characters.
    2. The user must enter the characters displayed in the image into a text field.
    3. The server validates the user's input against the generated CAPTCHA.

    **Key Features:**

    - Fully self-hosted, eliminating the need for third-party APIs.
    - Dynamically generated challenges ensure uniqueness for each user session.
    - Uses a customizable character set for CAPTCHA generation.

    **Supported Characters:**

    The CAPTCHA system supports the following character types:

    - **Letters:** All lowercase (a-z) and uppercase (A-Z) letters
    - **Numbers:** 2, 3, 4, 5, 6, 7, 8, 9 (excludes 0 and 1 to avoid confusion)
    - **Special characters:** ```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„```

    To have the complete set of supported characters, refer to the [Font charmap](https://www.dafont.com/moms-typewriter.charmap?back=theme) of the font used for the CAPTCHA.

    **Configuration Settings:**

    | Setting                    | Default                                                | Context   | Multiple | Description                                                                                                                                                                                                                    |
    | -------------------------- | ------------------------------------------------------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
    | `USE_ANTIBOT`              | `no`                                                   | multisite | no       | **Enable Antibot:** Set to `captcha` to enable the Captcha challenge.                                                                                                                                                          |
    | `ANTIBOT_CAPTCHA_ALPHABET` | `abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ` | multisite | no       | **Captcha Alphabet:** A string of characters to use for generating the CAPTCHA. Supported characters: all letters (a-z, A-Z), numbers 2-9 (excludes 0 and 1), and special characters: ```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„``` |

    Refer to the [Common Settings](#common-settings) for additional configuration options.

=== "reCAPTCHA"

    When enabled, reCAPTCHA runs in the background (v3) to assign a score based on user behavior. A score lower than the configured threshold will prompt further verification or block the request. For visible challenges (v2), users must interact with the reCAPTCHA widget before continuing.

    There are now two ways to integrate reCAPTCHA:
    - The classic version (site/secret keys, v2/v3 verify endpoint)
    - The new version using Google Cloud (Project ID + API key). The classic version remains available and can be toggled with `ANTIBOT_RECAPTCHA_CLASSIC`.

    For the classic version, obtain your site and secret keys from the [Google reCAPTCHA admin console](https://www.google.com/recaptcha/admin).
    For the new version, create a reCAPTCHA key in your Google Cloud project and use the Project ID and an API key (see the [Google Cloud reCAPTCHA console](https://console.cloud.google.com/security/recaptcha)). A site key is still required.

    **Configuration Settings:**

    | Setting                        | Default | Context   | Multiple | Description                                                                                        |
    | ------------------------------ | ------- | --------- | -------- | -------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                  | `no`    | multisite | no       | Enable antibot; set to `recaptcha` to enable reCAPTCHA.                                            |
    | `ANTIBOT_RECAPTCHA_CLASSIC`    | `yes`   | multisite | no       | Use classic reCAPTCHA. Set to `no` to use the new Google Cloud-based version.                      |
    | `ANTIBOT_RECAPTCHA_SITEKEY`    |         | multisite | no       | reCAPTCHA site key. Required for both classic and new versions.                                    |
    | `ANTIBOT_RECAPTCHA_SECRET`     |         | multisite | no       | reCAPTCHA secret key. Required for the classic version only.                                       |
    | `ANTIBOT_RECAPTCHA_PROJECT_ID` |         | multisite | no       | Google Cloud Project ID. Required for the new version only.                                        |
    | `ANTIBOT_RECAPTCHA_API_KEY`    |         | multisite | no       | Google Cloud API key used to call the reCAPTCHA Enterprise API. Required for the new version only. |
    | `ANTIBOT_RECAPTCHA_JA3`        |         | multisite | no       | Optional JA3 TLS fingerprint to include in Enterprise assessments.                                 |
    | `ANTIBOT_RECAPTCHA_JA4`        |         | multisite | no       | Optional JA4 TLS fingerprint to include in Enterprise assessments.                                 |
    | `ANTIBOT_RECAPTCHA_SCORE`      | `0.7`   | multisite | no       | Minimum score required to pass (applies to both classic v3 and the new version).                   |

    Refer to the [Common Settings](#common-settings) for additional configuration options.

=== "hCaptcha"

    When enabled, hCaptcha provides an effective alternative to reCAPTCHA by verifying user interactions without relying on a scoring mechanism. It challenges users with a simple, interactive test to confirm their legitimacy.

    To integrate hCaptcha with BunkerWeb, you must obtain the necessary credentials from the hCaptcha dashboard at [hCaptcha](https://www.hcaptcha.com). These credentials include a site key and a secret key.

    **Configuration Settings:**

    | Setting                    | Default | Context   | Multiple | Description                                                                 |
    | -------------------------- | ------- | --------- | -------- | --------------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`    | multisite | no       | **Enable Antibot:** Set to `hcaptcha` to enable the hCaptcha challenge.     |
    | `ANTIBOT_HCAPTCHA_SITEKEY` |         | multisite | no       | **hCaptcha Site Key:** Your hCaptcha site key (get this from hCaptcha).     |
    | `ANTIBOT_HCAPTCHA_SECRET`  |         | multisite | no       | **hCaptcha Secret Key:** Your hCaptcha secret key (get this from hCaptcha). |

    Refer to the [Common Settings](#common-settings) for additional configuration options.

=== "Turnstile"

    Turnstile is a modern, privacy-friendly challenge mechanism that leverages Cloudflare’s technology to detect and block automated traffic. It validates user interactions in a seamless, background manner, reducing friction for legitimate users while effectively discouraging bots.

    To integrate Turnstile with BunkerWeb, ensure you obtain the necessary credentials from [Cloudflare Turnstile](https://www.cloudflare.com/turnstile).

    **Configuration Settings:**

    | Setting                     | Default | Context   | Multiple | Description                                                                     |
    | --------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`               | `no`    | multisite | no       | **Enable Antibot:** Set to `turnstile` to enable the Turnstile challenge.       |
    | `ANTIBOT_TURNSTILE_SITEKEY` |         | multisite | no       | **Turnstile Site Key:** Your Turnstile site key (get this from Cloudflare).     |
    | `ANTIBOT_TURNSTILE_SECRET`  |         | multisite | no       | **Turnstile Secret Key:** Your Turnstile secret key (get this from Cloudflare). |

    Refer to the [Common Settings](#common-settings) for additional configuration options.

=== "mCaptcha"

    mCaptcha is an alternative CAPTCHA challenge mechanism that verifies the legitimacy of users by presenting an interactive test similar to other antibot solutions. When enabled, it challenges users with a CAPTCHA provided by mCaptcha, ensuring that only genuine users bypass the automated security checks.

    mCaptcha is designed with privacy in mind. It is fully GDPR compliant, ensuring that all user data involved in the challenge process adheres to strict data protection standards. Additionally, mCaptcha offers the flexibility to be self-hosted, allowing organizations to maintain full control over their data and infrastructure. This self-hosting capability not only enhances privacy but also optimizes performance and customization to suit specific deployment needs.

    To integrate mCaptcha with BunkerWeb, you must obtain the necessary credentials from the [mCaptcha](https://mcaptcha.org/) platform or your own provider. These credentials include a site key and a secret key for verification.

    **Configuration Settings:**

    | Setting                    | Default                     | Context   | Multiple | Description                                                                 |
    | -------------------------- | --------------------------- | --------- | -------- | --------------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                        | multisite | no       | **Enable Antibot:** Set to `mcaptcha` to enable the mCaptcha challenge.     |
    | `ANTIBOT_MCAPTCHA_SITEKEY` |                             | multisite | no       | **mCaptcha Site Key:** Your mCaptcha site key (get this from mCaptcha).     |
    | `ANTIBOT_MCAPTCHA_SECRET`  |                             | multisite | no       | **mCaptcha Secret Key:** Your mCaptcha secret key (get this from mCaptcha). |
    | `ANTIBOT_MCAPTCHA_URL`     | `https://demo.mcaptcha.org` | multisite | no       | **mCaptcha Domain:** The domain to use for the mCaptcha challenge.          |

    Refer to the [Common Settings](#common-settings) for additional configuration options.

=== "Cap.js"

    [Cap.js](https://capjs.js.org/) is a self-hosted, open-source, privacy-friendly proof-of-work CAPTCHA. Instead of delegating verification to a third-party service, you run the Cap.js server yourself and BunkerWeb verifies tokens against that server.

    Use the frontend URL for the browser-facing endpoint that serves the widget. If BunkerWeb can reach the Cap.js server through an internal address, set the backend URL to that internal endpoint; otherwise leave it empty and BunkerWeb will use the frontend URL for `/siteverify`.

    **Configuration Settings:**

    | Setting                       | Default | Context   | Multiple | Description                                                                                                               |
    | ----------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                 | `no`    | multisite | no       | **Enable Antibot:** Set to `capjs` to enable the Cap.js challenge.                                                        |
    | `ANTIBOT_CAPJS_FRONTEND_URL`  |         | multisite | no       | **Cap.js Frontend URL:** Browser-facing URL of the Cap.js server that serves the widget.                                  |
    | `ANTIBOT_CAPJS_BACKEND_URL`   |         | multisite | no       | **Cap.js Backend URL:** Optional internal URL BunkerWeb uses for `/siteverify`; falls back to the frontend URL if empty.   |
    | `ANTIBOT_CAPJS_SITEKEY`       |         | multisite | no       | **Cap.js Sitekey:** The sitekey for the Cap.js challenge.                                                                 |
    | `ANTIBOT_CAPJS_SECRET`        |         | multisite | no       | **Cap.js Secret:** The secret key BunkerWeb uses to verify Cap.js tokens.                                                  |

    !!! note "Operator requirements"
        - Use HTTPS for `ANTIBOT_CAPJS_FRONTEND_URL` in production. The browser worker requires `crypto.subtle` in a secure context, and HTTPS prevents MITM changes to the widget.
        - Configure CORS on the Cap.js sitekey to allow the protected origin.
        - Set both `ANTIBOT_CAPJS_FRONTEND_URL` and `ANTIBOT_CAPJS_BACKEND_URL` to origins only: scheme, host, and optional port, with no path.
        - Use the Cap.js widget **0.1.48 or later**. BunkerWeb serves a strict nonce-based CSP; earlier widgets break instrumentation challenges because the sandboxed `srcdoc` iframe's inline script does not propagate the nonce. If you self-host `tiago2/cap`, pin a recent tag (e.g. `tiago2/cap:3.1.2` or newer) or set `WIDGET_VERSION` to `0.1.48` or later.
        - Self-hosting `hashwx.wasm` under a strict CSP requires the Cap.js widget **0.1.58 or later**.
        - Cap.js **instrumentation challenges** (on by default) run server-supplied JavaScript via `eval`, which a nonce cannot authorize. BunkerWeb runs the widget in an isolated same-origin iframe that carries the needed `'unsafe-eval'`, so the main challenge page keeps a strict, eval-free CSP — no configuration required.

    Refer to the [Common Settings](#common-settings) for additional configuration options.

### Challenges in the Reports page

Every challenge page Antibot serves is recorded as a report and reads as *Antibot challenge (captcha) served* in the **Reason** column of the Reports page, with the provider that was used. BunkerWeb answers a challenge itself with a 200 instead of forwarding the request to your application, so the report is kept on the reason it carries rather than on its status — the Reports filter otherwise keeps only blocks (4xx), detections and blocked stream sessions.

Antibot challenges every unidentified visitor of a protected service, not only visitors it suspects, so this is one report per challenge served — a far higher volume than a blacklist hit or a CrowdSec decision. The setting that fills first is `METRICS_MAX_BLOCKED_REQUESTS` — the per-worker in-memory buffer, `1k` by default (`METRICS_MAX_BLOCKED_REQUESTS_REDIS`, `10k`, when Redis is in use). Once full it evicts oldest-first, discarding genuine blocked requests to make room for challenges, so raise it first; then size `METRICS_RETENTION_DAYS` and `METRICS_RETENTION_MAX_ROWS` for the stored history, or set `METRICS_PERSIST_TO_DB=no` if you do not want that history kept at all. The Reports page's analytical tabs are unaffected: a served challenge is listed in the event log but never counted as a block, so it does not appear in **Top offenders** or on the threat map.

### Example Configurations

=== "Cookie Challenge"

    Example configuration for enabling the Cookie challenge:

    ```yaml
    USE_ANTIBOT: "cookie"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "JavaScript Challenge"

    Example configuration for enabling the JavaScript challenge:

    ```yaml
    USE_ANTIBOT: "javascript"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Captcha Challenge"

    Example configuration for enabling the Captcha challenge:

    ```yaml
    USE_ANTIBOT: "captcha"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ANTIBOT_CAPTCHA_ALPHABET: "23456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ```

    Note: The example above uses numbers 2-9 and all letters, which are the most commonly used characters for CAPTCHA challenges. You can customize the alphabet to include special characters as needed.

=== "reCAPTCHA Classic"

    Example configuration for the classic reCAPTCHA (site/secret keys):

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "yes"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "reCAPTCHA (new)"

    Example configuration for the new Google Cloud-based reCAPTCHA (Project ID + API key):

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "no"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_PROJECT_ID: "your-gcp-project-id"
    ANTIBOT_RECAPTCHA_API_KEY: "your-gcp-api-key"
    # Optional fingerprints to improve Enterprise assessments
    # ANTIBOT_RECAPTCHA_JA3: "<ja3-fingerprint>"
    # ANTIBOT_RECAPTCHA_JA4: "<ja4-fingerprint>"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "hCaptcha Challenge"

    Example configuration for enabling the hCaptcha challenge:

    ```yaml
    USE_ANTIBOT: "hcaptcha"
    ANTIBOT_HCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_HCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Turnstile Challenge"

    Example configuration for enabling the Turnstile challenge:

    ```yaml
    USE_ANTIBOT: "turnstile"
    ANTIBOT_TURNSTILE_SITEKEY: "your-site-key"
    ANTIBOT_TURNSTILE_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "mCaptcha Challenge"

    Example configuration for enabling the mCaptcha challenge:

    ```yaml
    USE_ANTIBOT: "mcaptcha"
    ANTIBOT_MCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_MCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_MCAPTCHA_URL: "https://demo.mcaptcha.org"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Cap.js Challenge"

    Example configuration for enabling the Cap.js challenge:

    ```yaml
    USE_ANTIBOT: "capjs"
    ANTIBOT_CAPJS_FRONTEND_URL: "https://cap.example.com"
    ANTIBOT_CAPJS_BACKEND_URL: "http://cap-server:3000"
    ANTIBOT_CAPJS_SITEKEY: "your-site-key"
    ANTIBOT_CAPJS_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

## Auth basic

STREAM support :x:

The Auth Basic plugin provides HTTP basic authentication to protect your website or specific resources. This feature adds an extra layer of security by requiring users to enter a username and password before accessing protected content. This type of authentication is simple to implement and widely supported by browsers.

**How it works:**

1. When a user tries to access a protected area of your website, the server sends an authentication challenge.
2. The browser displays a login dialog box prompting the user for a username and password.
3. The user enters their credentials, which are sent to the server.
4. If the credentials are valid, the user is granted access to the requested content.
5. If the credentials are invalid, the user is served an error message with the 401 Unauthorized status code.

### How to Use

Follow these steps to enable and configure Auth Basic authentication:

1. **Enable the feature:** Set the `USE_AUTH_BASIC` setting to `yes` in your BunkerWeb configuration.
2. **Choose protection scope:** Decide whether to protect your entire site or just specific URLs by configuring the `AUTH_BASIC_LOCATION` setting.
3. **Define credentials:** Set up at least one username and password pair using the `AUTH_BASIC_USER` and `AUTH_BASIC_PASSWORD` settings.
4. **Customize the message:** Optionally change the `AUTH_BASIC_TEXT` to display a custom message in the login prompt.

### Configuration Settings

| Setting               | Default           | Context   | Multiple | Description                                                                                                                                                                                               |
| --------------------- | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_AUTH_BASIC`      | `no`              | multisite | no       | **Enable Auth Basic:** Set to `yes` to enable basic authentication.                                                                                                                                       |
| `AUTH_BASIC_LOCATION` | `sitewide`        | multisite | no       | **Protection Scope:** Set to `sitewide` to protect the entire site, or specify a URL path (e.g., `/admin`) to protect only specific areas. You can also use Nginx-style modifiers (`=`, `~`, `~*`, `^~`). |
| `AUTH_BASIC_USER`     | `changeme`        | multisite | yes      | **Username:** The username required for authentication. You can define multiple username/password pairs. Colons and line breaks are not allowed in usernames. |
| `AUTH_BASIC_PASSWORD` | `changeme`        | multisite | yes      | **Password:** The password required for authentication. Passwords are hashed using scrypt for maximum security.                                                                                           |
| `AUTH_BASIC_TEXT`     | `Restricted area` | multisite | no       | **Prompt Text:** The message displayed in the authentication prompt shown to users.                                                                                                                       |

!!! warning "Security Considerations"
    HTTP Basic Authentication transmits credentials encoded (not encrypted) in Base64. While this is acceptable when used over HTTPS, it should not be considered secure over plain HTTP. Always enable SSL/TLS when using basic authentication.

!!! tip "Using Multiple Credentials"
    You can configure multiple username/password pairs for access. Each `AUTH_BASIC_USER` setting should have a corresponding `AUTH_BASIC_PASSWORD` setting. The default `changeme` / `changeme` pair is ignored as soon as another pair is configured; set the unsuffixed `AUTH_BASIC_USER` and `AUTH_BASIC_PASSWORD` to your own values to keep it.

### Example Configurations

=== "Site-wide Protection"

    To protect your entire website with a single set of credentials:

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "sitewide"
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "secure_password"
    AUTH_BASIC_TEXT: "Admin Access Only"
    ```

=== "Protecting Specific Areas"

    To only protect a specific path, such as an admin panel:

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "/admin"
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "secure_password"
    AUTH_BASIC_TEXT: "Admin Access Only"
    ```

=== "Multiple Users"

    To set up multiple users with different credentials:

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "sitewide"
    AUTH_BASIC_TEXT: "Staff Area"

    # First user
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "admin_password"

    # Second user
    AUTH_BASIC_USER_2: "editor"
    AUTH_BASIC_PASSWORD_2: "editor_password"

    # Third user
    AUTH_BASIC_USER_3: "viewer"
    AUTH_BASIC_PASSWORD_3: "viewer_password"
    ```

## Backup

STREAM support :white_check_mark:

The Backup plugin provides an automated backup solution to protect your BunkerWeb data. This feature ensures the safety and availability of your important database by creating regular backups according to your preferred schedule. Backups are stored in a designated location and can be easily managed through both automated processes and manual commands.

**How it works:**

1. Your database is automatically backed up according to the schedule you set (daily, weekly, or monthly).
2. Backups are stored in a specified directory on your system.
3. Old backups are automatically rotated based on your retention settings.
4. You can manually create backups, list existing backups, or restore from a backup at any time.
5. Before any restore operation, the current state is automatically backed up as a safety measure.

### How to Use

Follow these steps to configure and use the Backup feature:

1. **Enable the feature:** The backup feature is enabled by default. If needed, you can control this with the `USE_BACKUP` setting.
2. **Configure backup schedule:** Choose how often backups should occur by setting the `BACKUP_SCHEDULE` parameter.
3. **Set retention policy:** Specify how many backups to keep using the `BACKUP_ROTATION` setting. Which ones are kept is decided by `BACKUP_ROTATION_STRATEGY`, `hanoi` by default.
4. **Define storage location:** Choose where backups will be stored using the `BACKUP_DIRECTORY` setting.
5. **Use CLI commands:** Manage backups manually with the `bwcli plugin backup` commands when needed.

### Configuration Settings

| Setting            | Default                      | Context | Multiple | Description                                                                                                               |
| ------------------ | ---------------------------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------- |
| `USE_BACKUP`       | `yes`                        | global  | no       | **Enable Backup:** Set to `yes` to enable automatic backups.                                                              |
| `BACKUP_SCHEDULE`  | `daily`                      | global  | no       | **Backup Frequency:** How often to perform backups. Options: `daily`, `weekly`, or `monthly`.                             |
| `BACKUP_ROTATION`  | `7`                          | global  | no       | **Backup Retention:** The number of backup files to keep. Older backups beyond this number will be automatically deleted. |
| `BACKUP_ROTATION_STRATEGY` | `hanoi`              | global  | no       | **Rotation Strategy:** How backups are picked for deletion once the limit is reached. `hanoi` keeps a Tower of Hanoi ladder — fine near the present, exponentially coarser further back; `fifo` keeps the most recent ones. Both keep the same number of files. |
| `BACKUP_DIRECTORY` | `/var/lib/bunkerweb/backups` | global  | no       | **Backup Location:** The directory where backup files will be stored.                                                     |

### Command Line Interface

The Backup plugin provides several CLI commands to manage your backups:

```bash
# List all available backups
bwcli plugin backup list

# Create a manual backup
bwcli plugin backup save

# Create a backup in a custom location
bwcli plugin backup save --directory /path/to/custom/location

# Restore from the most recent backup
bwcli plugin backup restore

# Restore from a specific backup file
bwcli plugin backup restore /path/to/backup/backup-sqlite-2023-08-15_12-34-56.zip
```

!!! tip "Safety First"
    Before any restore operation, the Backup plugin automatically creates a backup of your current database state in a temporary location. This provides an extra safeguard in case you need to revert the restore operation. The path of that safety dump is logged. A restore that fails leaves SQLite and PostgreSQL as they were: with SQLite the dump is imported into a private copy first and replaces the database only when the import succeeds, and with PostgreSQL the tables are dropped inside the restore transaction, which rolls back on failure. MariaDB and MySQL cannot roll back a drop: the database is cleared, then the safety dump is replayed, and that replay can fail too, which leaves the database incomplete. A run of the backup job that only prunes archives older than `BACKUP_ROTATION` refreshes the backup list and keeps the date of the last backup.

!!! warning "Database Compatibility"
    The Backup plugin supports SQLite, MySQL/MariaDB, and PostgreSQL databases. Oracle databases are not currently supported for backup and restore operations.

    A backup can only be restored into the same database engine it was taken from — the engine is part of the file name (`backup-mariadb-…`), and a restore into a different one is refused before anything is touched. If you migrated between engines, both sets of backups stay in the directory: `restore` without an argument takes the most recent file of any engine, so pass the path explicitly to restore an older backup of your current one.

    Before clearing any table, restore checks the engine tag (MariaDB and MySQL are distinct), the expected SQL member and the integrity of every archive member. Missing, renamed or damaged archives, and an SQL member with no statement the engine would run in it (only comments), are refused without changing the database.

### Controlled Downgrade

Going back to an older BunkerWeb release is **not** the reverse of an upgrade. Some 1.7 tables have
nowhere to go in 1.6.x, and on some database engines the migration cannot be replayed backwards at
all. Three commands make that decidable instead of a gamble, and only the last of them changes
anything:

```bash
# 1. Can this installation go back? Read-only: no schema, no data, no database is created.
bwcli plugin backup preflight 1.6.14

# 2. Hold the writers still. Foreground: it keeps holding until you stop it with Ctrl-C.
bwcli plugin backup quiesce 1.6.14

# 3. In another shell, while step 2 is holding: report what would happen, then do it.
bwcli plugin backup downgrade 1.6.14
bwcli plugin backup downgrade 1.6.14 --execute
```

Whether a version pair can be downgraded in place is read from a **compatibility manifest** shipped
with the release (`downgrade-manifest.json`, overridable with `DOWNGRADE_MANIFEST`); it is never
guessed from the version number. For 1.7.0 back to 1.6.14 the manifest records, from measured
upgrade/downgrade runs on real databases:

| Engine | Downgrade in place | Why |
| ------ | ------------------ | --- |
| SQLite | ✅ tested | The schema comes back exactly as 1.6.14 declares it, with no baseline row lost. |
| PostgreSQL | ✅ tested | Same, plus two unused enum types left behind that 1.6.14 never looks at. |
| MariaDB | ❌ restore from backup | The migration aborts partway (error 1553, on an index a foreign key needs) and leaves a hybrid schema. |
| MySQL | ❌ restore from backup | Same abort, error 1553, measured on MySQL 8 too. |

A freshly installed 1.7 has no Alembic revision stamped — only an upgrade stamps one — so on such an
installation the preflight reports ⚠️ *No Alembic revision is stamped*. That is a warning, not a refusal:
the in-place path needs the stamp to know which migrations ran, restoring from a backup does not, and it
stays available.

!!! danger "An in-place downgrade destroys 1.7-only data"
    Every centrally stored certificate, every attachable resource (redirects, upstream pools,
    workflows, resource groups), all request metrics and the threat map, every registered passkey,
    and every stored instance credential — enrolled instances have to be re-registered afterwards.
    Bans are the one exception: the `sync-bans` job relearns them, losing only their remaining
    durations. The preflight counts the tables it can count — including resource groups you built
    yourself, but not the ones BunkerWeb ships — and refuses while any of them still holds
    something. What it cannot count it reads out instead, right before the confirmation prompt:
    the columns dropped from tables that survive, and the data excluded because it is never empty
    (request metrics, UI preferences). Read that list; nothing refuses on your behalf for it.

    Individual setting drafts (values saved as drafts in the RAW editor) are refused rather than lost:
    1.6.14 has no draft flag and would apply them, so its migration refuses while any exists, and the
    preflight refuses first. Activate or delete them before going back, or target 1.6.15, which keeps them.

    Two more things are answered with *restore from a backup* instead of an in-place downgrade, because no
    earlier release can read them: plugins installed from `EXTERNAL_PLUGIN_URLS` (they carry the `download`
    method, a label 1.6.x does not know) and plugin archives, plugin pages or job caches stored in chunks
    (the `bw_blob_chunks` table: on MySQL and MariaDB when they are larger than one statement can carry, and
    on every engine in the rare case where their content begins with the bytes BunkerWeb uses to flag a
    chunked value). The preflight refuses while either exists and no conversion is offered.

!!! tip "Every failure leaves something startable"
    `downgrade --execute` refuses unless a quiescence hold is in place for that same target, the
    preflight it re-runs itself comes back clean, and the manifest marks the pair as tested. That re-run
    reads the primary — the database it is about to migrate — even when `DATABASE_URI_READONLY` points at a
    read-only replica, so a replica that lags cannot answer for rows the downgrade would destroy. It then
    takes its own backup immediately before migrating, and restores it if anything goes wrong — so a
    failed downgrade puts you back where you started rather than on a half-migrated schema. In the rare
    case where the rollback itself cannot land, it stops and reports `manual_recovery_required`, naming
    the backup file and the exact `bwcli plugin backup restore` command to finish by hand.

### Example Configurations

=== "Daily Backups with 7-File Retention"

    Default configuration: daily backups, 7 files kept, spread by the Tower of Hanoi ladder.

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "7"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Daily Backups, Last 7 Days (FIFO)"

    The previous default: the 7 most recent files and nothing older.

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "7"
    BACKUP_ROTATION_STRATEGY: "fifo"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Weekly Backups with Extended Retention"

    Configuration for less frequent backups with longer retention:

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "weekly"
    BACKUP_ROTATION: "12"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Daily Backups with Deeper Retention"

    24 files spread out by the default ladder instead of covering only the last 24 days. The most
    recent backups are kept at full granularity and older ones are thinned exponentially, so the
    oldest restore point moves further back every time the install doubles in age — a problem
    noticed late is still recoverable:

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "24"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Monthly Backups to Custom Location"

    Configuration for monthly backups stored in a custom location:

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "monthly"
    BACKUP_ROTATION: "24"
    BACKUP_DIRECTORY: "/mnt/backup-drive/bunkerweb-backups"
    ```

!!! info "Which backups are kept"
    `hanoi` is the default. Both strategies delete the same **number** of files — `hanoi` never
    removes more backups than `fifo` would — but they do not delete the same ones, and the
    difference is not only at the old end. The ladder buys its depth by thinning the recent window
    too: with a daily schedule at the default `BACKUP_ROTATION: "7"`, an established archive keeps
    one backup from each of roughly the last 1, 2, 4, 8, 16 and 32-day windows — ages of about
    0, 1, 2–3, 4–7, 8–15, 16–31 and 32–63 days, the exact ages depending on where the current day
    falls on the ladder's fixed grid — where `fifo` keeps the last 7 days. **Three or four of the
    last seven days are given up** in exchange for those older restore points.
    The most recent backup is always kept; with one backup per day and `BACKUP_ROTATION` of at
    least 2, so are the two most recent days. The trade is milder the larger `BACKUP_ROTATION` is —
    at `"24"` roughly the last three weeks stay contiguous, a span that shrinks slowly as the
    archive ages.

    **Several backups in the same day count as one restore point, and the extras are the first
    files a rotation gives up** — ahead of anything older. Only the newest backup of each day
    survives once the file budget is spent. So a manual save taken before a risky change is safe
    only until the next backup of that same day, and by becoming that day's newest it displaces the
    day's scheduled backup, which is then the one deleted. Under `fifo` you would have kept both.

    Nothing already on disk is deleted by the upgrade itself — the change takes effect at the next
    rotation. Set `BACKUP_ROTATION_STRATEGY: "fifo"` for the previous behaviour. Every deletion is
    logged with the reason it was picked.

!!! info "How the ladder is built"
    The ladder counts in **periods**, and a period is one `BACKUP_SCHEDULE`: one day for `daily`,
    seven for `weekly`, twenty-eight (four weeks, not a calendar month) for `monthly`. Every backup
    taken inside one period is the same restore point, and the newest of them is the one that
    represents it.

    `BACKUP_ROTATION` is both the file budget and the depth of the ladder: it builds
    `BACKUP_ROTATION - 1` levels, level `k` cutting the timeline into fixed blocks of `2^k` periods
    and keeping the oldest backup of its two most recent non-empty blocks, with the newest backup
    always pinned on top. Each level costs at most one file more than the one below it, so the
    whole ladder fits in the budget — while its reach doubles at every level. Its deepest blocks are
    `2^(BACKUP_ROTATION - 2)` periods wide, so on a daily schedule the oldest restore point sits
    between **32 and 63 days** back at the default `BACKUP_ROTATION: "7"`, and between **1024 and
    2047 days** at `"12"` — the number of files grows linearly, the depth exponentially. `fifo` at
    the same budget never reaches further back than `BACKUP_ROTATION` periods.

    The blocks sit on an absolute grid rather than on windows measured back from today, which is
    what makes a deletion safe: a backup the ladder lets go can never be wanted again, so the deep
    levels do not empty out over time. It also means the ladder **fills in as the archive ages** —
    reaching level `k` takes `2^k` periods, so a young install keeps everything it has and the deep
    restore points appear as it gets older. Until then the unspent budget goes to the most recent
    backups, at full granularity.

!!! info "How backups are dated"
    Rotation reads the timestamp in each archive's name. An archive whose name does not carry a
    usable one — a file copied in by hand, or renamed — is dated by its modification time instead,
    under both strategies.

## Backup S3 <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM support :white_check_mark:

Automatically backup your data to an S3 bucket

| Setting                       | Default | Context | Multiple | Description                                  |
| ----------------------------- | ------- | ------- | -------- | -------------------------------------------- |
| `USE_BACKUP_S3`               | `no`    | global  | no       | Enable or disable the S3 backup feature      |
| `BACKUP_S3_SCHEDULE`          | `daily` | global  | no       | The frequency of the backup                  |
| `BACKUP_S3_ROTATION`          | `7`     | global  | no       | The number of backups to keep                |
| `BACKUP_S3_ENDPOINT`          |         | global  | no       | The S3 endpoint                              |
| `BACKUP_S3_BUCKET`            |         | global  | no       | The S3 bucket                                |
| `BACKUP_S3_DIR`               |         | global  | no       | The S3 directory                             |
| `BACKUP_S3_REGION`            |         | global  | no       | The S3 region                                |
| `BACKUP_S3_ACCESS_KEY_ID`     |         | global  | no       | The S3 access key ID                         |
| `BACKUP_S3_ACCESS_KEY_SECRET` |         | global  | no       | The S3 access key secret                     |
| `BACKUP_S3_COMP_LEVEL`        | `6`     | global  | no       | The compression level of the backup zip file |

## Bad behavior

STREAM support :white_check_mark:

The Bad Behavior plugin protects your website by automatically detecting and banning IP addresses that generate too many errors or "bad" HTTP status codes within a specified period of time. This helps defend against brute force attacks, web scrapers, vulnerability scanners, and other malicious activities that might generate numerous error responses.

Attackers often generate "suspicious" HTTP status codes when probing for or exploiting vulnerabilities—codes that a typical user is unlikely to trigger within a given time frame. By detecting this behavior, BunkerWeb can automatically ban the offending IP address, forcing the attacker to use a new IP address to continue their attempts.

**How it works:**

1. The plugin monitors HTTP responses from your site.
2. When a visitor receives a "bad" HTTP status code (like 400, 401, 403, 404, etc.), the counter for that IP address is incremented.
3. If an IP address exceeds the configured threshold of bad status codes within the specified time period, the IP is automatically banned.
4. Banned IPs can be blocked either at the service level (just for the specific site) or globally (across all sites), depending on your configuration.
5. Bans automatically expire after the configured ban duration, or remain permanent if configured with `0`.

!!! success "Key benefits"

      1. **Automatic Protection:** Detects and blocks potentially malicious clients without requiring manual intervention.
      2. **Customizable Rules:** Fine-tune what constitutes "bad behavior" based on your specific needs.
      3. **Resource Conservation:** Prevents malicious actors from consuming server resources with repeated invalid requests.
      4. **Flexible Scope:** Choose whether bans should apply just to the current service or globally across all services.
      5. **Ban Duration Control:** Set temporary bans that automatically expire after the configured duration, or permanent bans that remain until manually removed.

### How to Use

Follow these steps to configure and use the Bad Behavior feature:

1. **Enable the feature:** The Bad Behavior feature is enabled by default. If needed, you can control this with the `USE_BAD_BEHAVIOR` setting.
2. **Configure status codes:** Define which HTTP status codes should be considered "bad" using the `BAD_BEHAVIOR_STATUS_CODES` setting.
3. **Set threshold values:** Determine how many "bad" responses should trigger a ban using the `BAD_BEHAVIOR_THRESHOLD` setting.
4. **Configure time periods:** Specify the duration for counting bad responses and the ban duration using the `BAD_BEHAVIOR_COUNT_TIME` and `BAD_BEHAVIOR_BAN_TIME` settings.
5. **Choose ban scope:** Decide whether the bans should apply only to the current service or globally across all services using the `BAD_BEHAVIOR_BAN_SCOPE` setting. When traffic hits the default server (server name `_`), bans are always enforced globally so the offending IP is blocked everywhere.

!!! tip "Stream Mode"
    In **stream mode**, only the `444` status code is considered "bad" and will trigger this behavior.

### Configuration Settings

| Setting                     | Default                       | Context   | Multiple | Description                                                                                                                                                                           |
| --------------------------- | ----------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BAD_BEHAVIOR`          | `yes`                         | multisite | no       | **Enable Bad Behavior:** Set to `yes` to enable the bad behavior detection and banning feature.                                                                                       |
| `BAD_BEHAVIOR_STATUS_CODES` | `400 401 403 404 405 429 444` | multisite | no       | **Bad Status Codes:** List of HTTP status codes that will be counted as "bad" behavior when returned to a client.                                                                     |
| `BAD_BEHAVIOR_THRESHOLD`    | `10`                          | multisite | no       | **Threshold:** The number of "bad" status codes an IP can generate within the counting period before being banned.                                                                    |
| `BAD_BEHAVIOR_COUNT_TIME`   | `1m`                          | multisite | no       | **Count Period:** The time window (in seconds) during which bad status codes are counted toward the threshold. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `BAD_BEHAVIOR_BAN_TIME`     | `1d`                          | multisite | no       | **Ban Duration:** How long (in seconds) an IP will remain banned after exceeding the threshold. Default is 24 hours (86400 seconds). Set to `0` for permanent bans that never expire. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `BAD_BEHAVIOR_BAN_SCOPE`    | `service`                     | global    | no       | **Ban Scope:** Determines whether bans apply only to the current service (`service`) or to all services (`global`). Bans triggered on the default server (`_`) are always global.     |
| `BAD_BEHAVIOR_REPORT_MAX_EVENTS` | `100` | multisite | no | Maximum recent events kept as ban evidence in reports, also limited by `BAD_BEHAVIOR_THRESHOLD`. Range: `1` to `10000`. |
| `BAD_BEHAVIOR_REPORT_MAX_STRING_SIZE` | `512` | multisite | no | Maximum bytes per URL or method in report evidence, including the `...` marker. Range: `4` to `65536`. |

Ban evidence keeps the newest matching events. These limits affect only stored evidence, not ban enforcement or `MAX_LRU_HISTORY`. UTF-8 strings are truncated without splitting a character. Raising either limit increases report storage use. The total request count remains the actual ban counter, even when fewer events are retained.

HTTP-origin bans store live evidence once; reports load details on demand. Stream-origin bans retain capped inline evidence. Persisted reports keep bounded snapshots. If evidence is lost before capture, report details explicitly show that it is unavailable.


!!! warning "False Positives"
    Be careful when setting the threshold and count time. Setting these values too low may inadvertently ban legitimate users who encounter errors while browsing your site.

!!! tip "Tuning Your Configuration"
    Start with conservative settings (higher threshold, shorter ban time) and adjust based on your specific needs and traffic patterns. Monitor your logs to ensure that legitimate users are not mistakenly banned.

### Example Configurations

=== "Default Configuration"

    The default configuration provides a balanced approach suitable for most websites:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "86400"
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "Strict Configuration"

    For high-security applications where you want to be more aggressive in banning potential threats:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444 500 502 503"
    BAD_BEHAVIOR_THRESHOLD: "5"
    BAD_BEHAVIOR_COUNT_TIME: "120"
    BAD_BEHAVIOR_BAN_TIME: "604800"  # 7 days
    BAD_BEHAVIOR_BAN_SCOPE: "global" # Ban across all services
    ```

=== "Lenient Configuration"

    For sites with high legitimate traffic where you want to avoid false positives:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "401 403 429"  # Only count unauthorized, forbidden, and rate limited
    BAD_BEHAVIOR_THRESHOLD: "20"
    BAD_BEHAVIOR_COUNT_TIME: "30"
    BAD_BEHAVIOR_BAN_TIME: "3600"  # 1 hour
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "Permanent Ban Configuration"

    For scenarios where you want detected attackers permanently banned until manually unbanned:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "0"  # Permanent ban (never expires)
    BAD_BEHAVIOR_BAN_SCOPE: "global" # Ban across all services
    ```

## Blacklist

STREAM support :warning:

The Blacklist plugin provides robust protection for your website by blocking access based on various client attributes. This feature defends against known malicious entities, scanners, and suspicious visitors by denying access based on IP addresses, networks, reverse DNS entries, ASNs, user agents, and specific URI patterns.

**How it works:**

1. The plugin checks incoming requests against multiple blacklist criteria (IP addresses, networks, rDNS, ASN, User-Agent, or URI patterns).
2. Blacklists can be specified directly in your configuration or loaded from external URLs.
3. If a visitor matches any blacklist rule (and does not match any ignore rule), access is denied.
4. Blacklists are automatically updated on a regular schedule from configured URLs.
5. You can customize exactly which criteria are checked and ignored based on your specific security needs.

### How to Use

Follow these steps to configure and use the Blacklist feature:

1. **Enable the feature:** The Blacklist feature is enabled by default. If needed, you can control this with the `USE_BLACKLIST` setting.
2. **Configure block rules:** Define which IPs, networks, rDNS patterns, ASNs, User-Agents, or URIs should be blocked.
3. **Set up ignore rules:** Specify any exceptions that should bypass the blacklist checks.
4. **Add external sources:** Configure URLs for automatically downloading and updating blacklist data.
5. **Monitor effectiveness:** Check the [web UI](web-ui.md) to see statistics on blocked requests.

!!! info "stream mode"
    When using stream mode, only IP, rDNS, and ASN checks will be performed.

### Configuration Settings

**General**

| Setting                     | Default                                                 | Context   | Multiple | Description                                                                                             |
| --------------------------- | ------------------------------------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------- |
| `USE_BLACKLIST`             | `yes`                                                   | multisite | no       | **Enable Blacklist:** Set to `yes` to enable the blacklist feature.                                     |
| `BLACKLIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | no | **URL refresh interval:** Minimum cache age before downloading again. Accepts bare seconds or time suffixes (`ms`, `s`, `m`, `h`, `d`, `w`, `M`, `y`). |
| `BLACKLIST_COMMUNITY_LISTS` | `ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents` | multisite | no       | **Community Blacklists:** Select pre-configured community-maintained blacklists to include in blocking. |

=== "Community Blacklists"
    **What this does:** Enables you to quickly add well-maintained, community-sourced blacklists without having to manually configure URLs.

    The `BLACKLIST_COMMUNITY_LISTS` setting allows you to select from curated blacklist sources. Available options include:

    | ID                                        | Description                                                                                                                                                                                                              | Source                                                                                                                                |
    | ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------- |
    | `ip:danmeuk-tor-exit`                     | Tor Exit Nodes IPs (dan.me.uk)                                                                                                                                                                                           | `https://www.dan.me.uk/torlist/?exit`                                                                                                 |
    | `ua:mitchellkrogza-bad-user-agents`       | Nginx Block Bad Bots, Spam Referrer Blocker, Vulnerability Scanners, User-Agents, Malware, Adware, Ransomware, Malicious Sites, with anti-DDOS, Wordpress Theme Detector Blocking and Fail2Ban Jail for Repeat Offenders | `https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list`        |
    | `ip:laurent-minne-data-shield-aggressive` | Data-Shield IPv4 Blocklist (Community Standard) - Laurent M.                                                                                                                                                             | `https://raw.githubusercontent.com/duggytuxy/Data-Shield_IPv4_Blocklist/refs/heads/main/prod_data-shield_ipv4_blocklist.txt`          |

    !!! info "Data-Shield Pro"
        [Data-Shield Pro](https://data-shield.eu/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) is a paid subscription that includes the Critical profile: the Standard list plus additional blocked sources, for stricter inbound filtering with a higher risk of blocking legitimate traffic. The former `ip:laurent-minne-data-shield-critical` preset is retired and now downloads the free Community Standard list.

        The Pro feed requires authentication, and BunkerWeb has no separate setting for a feed credential. Credentials embedded in a URL setting (`http://user:pass@url`) are stored in that setting and shown in the web UI and in the logs, so follow the [vendor guidance](https://data-shield.eu/docs/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs): keep the device token out of URLs and use a relay on your own network, a service that authenticates upstream and serves the file only to your BunkerWeb instances, then add the relay URL to `BLACKLIST_IP_URLS`. The HTTP Basic option takes the Device ID as user and the token as password, but it puts the token in the setting. Subscribers manage their devices in the [subscriber portal](https://feeds.data-shield.eu/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs).

    **Configuration:** Specify multiple lists separated by spaces. For example:
    ```yaml
    BLACKLIST_COMMUNITY_LISTS: "ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents"
    ```

    !!! tip "Community vs Manual Configuration"
        Community blacklists provide a convenient way to get started with proven blacklist sources. You can use them alongside manual URL configurations for maximum flexibility.

=== "IP Address"
    **What this does:** Blocks visitors based on their IP address or network.

    | Setting                    | Default                               | Context   | Multiple | Description                                                                                            |
    | -------------------------- | ------------------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------ |
    | `BLACKLIST_IP`             |                                       | multisite | no       | **IP Blacklist:** List of IP addresses or networks (CIDR notation) to block, separated by spaces.      |
    | `BLACKLIST_IGNORE_IP`      |                                       | multisite | no       | **IP Ignore List:** List of IP addresses or networks that should bypass IP blacklist checks.           |
    | `BLACKLIST_IP_URLS`        | `https://www.dan.me.uk/torlist/?exit` | multisite | no       | **IP Blacklist URLs:** List of URLs containing IP addresses or networks to block, separated by spaces. |
    | `BLACKLIST_IGNORE_IP_URLS` |                                       | multisite | no       | **IP Ignore List URLs:** List of URLs containing IP addresses or networks to ignore.                   |
    !!! info "List formats"
        URL lists can hold one entry per line (lines starting with `#` or `;` are comments, and only the first word of a line is read), CSV, a JSON document, or JSON lines. In IP lists, commas also separate fields, and JSON lists keep every string that is an IP or network. Add a fragment to keep only part of a JSON list: `#key` keeps the values under `key`, `#key=value` keeps the objects whose `key` equals or contains `value`, and `&` combines terms. Example: `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. A URL with a fragment keeps only what the fragment selects, so it keeps nothing if the list is not JSON.


    The default `BLACKLIST_IP_URLS` setting includes a URL that provides a **list of known Tor exit nodes**. This is a common source of malicious traffic and is a good starting point for many sites.

=== "Reverse DNS"
    **What this does:** Blocks visitors based on their reverse domain name. This is useful for blocking known scanners and crawlers based on their organization domains.

    | Setting                      | Default                 | Context   | Multiple | Description                                                                                          |
    | ---------------------------- | ----------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_RDNS`             | `.shodan.io .censys.io` | multisite | no       | **rDNS Blacklist:** List of reverse DNS suffixes to block, separated by spaces.                      |
    | `BLACKLIST_RDNS_GLOBAL`      | `yes`                   | multisite | no       | **rDNS Global Only:** Only perform rDNS checks on global IP addresses when set to `yes`.             |
    | `BLACKLIST_IGNORE_RDNS`      |                         | multisite | no       | **rDNS Ignore List:** List of reverse DNS suffixes that should bypass rDNS blacklist checks.         |
    | `BLACKLIST_RDNS_URLS`        |                         | multisite | no       | **rDNS Blacklist URLs:** List of URLs containing reverse DNS suffixes to block, separated by spaces. |
    | `BLACKLIST_IGNORE_RDNS_URLS` |                         | multisite | no       | **rDNS Ignore List URLs:** List of URLs containing reverse DNS suffixes to ignore.                   |

    The default `BLACKLIST_RDNS` setting includes common scanner domains like **Shodan** and **Censys**. These are often used by security researchers and scanners to identify vulnerable sites.

    !!! info "Forward-confirmed reverse DNS (FCrDNS)"
        `BLACKLIST_IGNORE_RDNS` suffixes are forward-confirmed: the matching PTR hostname is resolved back to an IP and the bypass only applies when it matches the client IP. A PTR that cannot be forward-confirmed is treated as a possible spoof and the bypass is not granted. This prevents an attacker who controls their own PTR record from setting it to an ignored suffix (for example `.googlebot.com`) to skip rDNS blacklist checks.

=== "ASN"
    **What this does:** Blocks visitors from specific network providers. ASNs are like ZIP codes for the Internet—they identify which provider or organization an IP belongs to.

    | Setting                     | Default | Context   | Multiple | Description                                                                         |
    | --------------------------- | ------- | --------- | -------- | ----------------------------------------------------------------------------------- |
    | `BLACKLIST_ASN`             |         | multisite | no       | **ASN Blacklist:** List of Autonomous System Numbers to block, separated by spaces. |
    | `BLACKLIST_IGNORE_ASN`      |         | multisite | no       | **ASN Ignore List:** List of ASNs that should bypass ASN blacklist checks.          |
    | `BLACKLIST_ASN_URLS`        |         | multisite | no       | **ASN Blacklist URLs:** List of URLs containing ASNs to block, separated by spaces. |
    | `BLACKLIST_IGNORE_ASN_URLS` |         | multisite | no       | **ASN Ignore List URLs:** List of URLs containing ASNs to ignore.                   |

=== "User Agent"
    **What this does:** Blocks visitors based on the browser or tool they claim to be using. This is effective against bots that honestly identify themselves (such as "ScannerBot" or "WebHarvestTool").

    | Setting                            | Default                                                                                                                        | Context   | Multiple | Description                                                                                             |
    | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | --------- | -------- | ------------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_USER_AGENT`             |                                                                                                                                | multisite | no       | **User-Agent Blacklist:** List of User-Agent patterns (PCRE regex) to block, separated by spaces.       |
    | `BLACKLIST_IGNORE_USER_AGENT`      |                                                                                                                                | multisite | no       | **User-Agent Ignore List:** List of User-Agent patterns that should bypass User-Agent blacklist checks. |
    | `BLACKLIST_USER_AGENT_URLS`        | `https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list` | multisite | no       | **User-Agent Blacklist URLs:** List of URLs containing User-Agent patterns to block.                    |
    | `BLACKLIST_IGNORE_USER_AGENT_URLS` |                                                                                                                                | multisite | no       | **User-Agent Ignore List URLs:** List of URLs containing User-Agent patterns to ignore.                 |

    The default `BLACKLIST_USER_AGENT_URLS` setting includes a URL that provides a **list of known bad user agents**. These are often used by malicious bots and scanners to identify vulnerable sites.

=== "URI"
    **What this does:** Blocks requests to specific URLs on your site. This is helpful for blocking attempts to access admin pages, login forms, or other sensitive areas that might be targeted.

    | Setting                     | Default | Context   | Multiple | Description                                                                                 |
    | --------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------- |
    | `BLACKLIST_URI`             |         | multisite | no       | **URI Blacklist:** List of URI patterns (PCRE regex) to block, separated by spaces.         |
    | `BLACKLIST_IGNORE_URI`      |         | multisite | no       | **URI Ignore List:** List of URI patterns that should bypass URI blacklist checks.          |
    | `BLACKLIST_URI_URLS`        |         | multisite | no       | **URI Blacklist URLs:** List of URLs containing URI patterns to block, separated by spaces. |
    | `BLACKLIST_IGNORE_URI_URLS` |         | multisite | no       | **URI Ignore List URLs:** List of URLs containing URI patterns to ignore.                   |

=== "Composite rules (AND)"
    **What this does:** require several criteria *at once*. Each flat list above is an OR — any single one matching is enough to deny a visitor. A rule is an AND: it denies only a visitor that matches every one of its terms, which is how you block a pattern without blocking a whole network.

    | Setting | Default | Context | Multiple | Description |
    | ------- | ------- | ------- | -------- | ----------- |
    | `BLACKLIST_RULE` |  | multisite | yes | **Blacklist rule:** Terms joined with ` AND `; every one must match. |

    A rule is a list of terms separated by the literal ` AND ` — uppercase, one space on each
    side. Every term must match for the rule to match:

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` is accepted as an alias of `ua`. A `<value>` may be a resource-group token such
    as `@office`, resolved against that term's kind. Rules are declared with the usual
    numeric-suffix form: `BLACKLIST_RULE_1`, `BLACKLIST_RULE_2`, and so on.

    ```yaml
    USE_BLACKLIST: "yes"
    # a scraper, but only when it hits the expensive endpoint
    BLACKLIST_RULE_1: "ua:^ScrapyBot AND uri:^/search"
    # a hosting provider's ASN, except its own monitoring range
    BLACKLIST_RULE_2: "asn:64500 AND NOT ip:198.51.100.0/24"
    ```

    !!! warning "OR between rules, AND inside one"
        This is the distinction readers get wrong. **Rules are OR'd** — with each other and with
        the flat lists above: a visitor matching `BLACKLIST_IP`, or any single rule, is denied.
        **Terms inside one rule are AND'd**: the rule above denies nobody unless every one of its
        terms matches. Two criteria written as two rules is an OR; the same two written as two
        terms of one rule is an AND.

    !!! info "Limits"
        * A term whose subject the request cannot supply is **unknown**, and a rule holding an
          unknown term never matches — `NOT` does not rescue it. `ua:` and `uri:` are always
          unknown in stream mode, and a `ua:` term is unknown on a request that sends no
          `User-Agent` header. A failed lookup (no GeoIP database, a resolver error) is unknown
          too; a private client IP is **not** — it definitely has no ASN and its country is
          `local`, so `NOT asn:…` legitimately matches it.
        * A rule containing a `ua:` or `uri:` term therefore cannot match in a stream service.
          It is not refused — the same service configuration may serve HTTP too — but a warning
          naming the rule is logged when the configuration loads, so it is never *silently* dead.
        * A rule made only of `NOT` terms is valid but matches almost every request. Same
          warning channel.
        * There is no escaping syntax. Because ` AND ` is the separator, a `ua:` or `uri:` regex
          may not contain " and " in any casing; such a rule is refused when it is saved.
        * An `rdns:` term matches the PTR record **without** forward confirmation, exactly like
          the flat `BLACKLIST_RDNS` pass: spoofing a PTR *into* a deny list is not an attack,
          and requiring the forward lookup would let a client with no A record out of the rule.
          Greylist and whitelist rules do forward-confirm, matching theirs.

    !!! info "Ignore lists apply to rules too — per kind"
        A `BLACKLIST_IGNORE_*` entry waives a rule verdict exactly as it waives a flat-list one,
        and with the same scope: **per kind**. `BLACKLIST_IGNORE_IP` shields the IP check in the
        flat pass, and waives a rule only if that rule has an `ip:` term. An ignore whose kind
        the rule never tests does nothing to it.

        The scope is deliberate. With
        `BLACKLIST_RULE_1: "ip:203.0.113.0/24 AND country:CN"` and
        `BLACKLIST_IGNORE_URI: "^/static"`, waiving on any ignore would let every request to
        `/static` walk past the rule — and the URI is chosen by the client, so the rule would be
        one path away from switched off.

        The mapping is the obvious one: `ip:` ↔ `BLACKLIST_IGNORE_IP`, `rdns:` ↔
        `BLACKLIST_IGNORE_RDNS`, `asn:` ↔ `BLACKLIST_IGNORE_ASN`, `ua:` ↔
        `BLACKLIST_IGNORE_USER_AGENT`, `uri:` ↔ `BLACKLIST_IGNORE_URI`. `country:` has no ignore
        list, so a rule made only of `country:` terms cannot be waived by anything — add an
        `ip:` or `asn:` term if you need an exception path for it.

=== "Header"
    **What this does:** Blocks, or conversely exempts, requests carrying a given request header, matched by name and, optionally, by a PCRE regex on its value. An ignore rule wins over every blacklist match, cached verdicts included.

    | Setting                         | Default | Context   | Multiple | Description                                                                                                                            |
    | ------------------------------- | ------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_HEADER_NAME`         |         | multisite | yes      | **Header name:** Name of a request header that makes the request be blacklisted. Numbered pairs: `_NAME_1` goes with `_VALUE_1`.       |
    | `BLACKLIST_HEADER_VALUE`        |         | multisite | yes      | **Header value:** PCRE regex the header value must match. Leave empty to match on the header being present, whatever it carries.       |
    | `BLACKLIST_IGNORE_HEADER_NAME`  |         | multisite | yes      | **Header name:** Name of a request header that makes the request bypass the blacklist. Numbered pairs: `_NAME_1` goes with `_VALUE_1`. |
    | `BLACKLIST_IGNORE_HEADER_VALUE` |         | multisite | yes      | **Header value:** PCRE regex the header value must match. Leave empty to match on the header being present, whatever it carries.       |

    !!! warning "A header rule is a shared secret"
        Any client can send a header, so a header rule is a bearer token, not a network control. Serve it over HTTPS only, anchor the regex with `^` and `$` (the match is not anchored by default, so `abc` also matches `xabcx`), and rotate the value. When BunkerWeb sits behind a proxy, that proxy must overwrite any client-supplied copy of the header. These rules are HTTP only: a stream service carries no request headers, so nothing matches there.

!!! info "URL Format Support"
    All `*_URLS` settings support HTTP/HTTPS URLs as well as local file paths using the `file:///` prefix. Basic authentication is supported using the `http://user:pass@url` format.

!!! tip "Regular Updates"
    The job runs hourly. `BLACKLIST_URLS_REFRESH_INTERVAL` sets the minimum age of a cached URL before downloading again (default: `1h`). Use `24h` for providers allowing at most one download per day, or `0` to download on every job run. Fresh caches and failed downloads keep their last valid entries. Within this plugin, URL caches are shared across services: the shortest interval can trigger a download, so use the same interval on every service sharing a provider-limited URL.

### Example Configurations

=== "Basic IP and User-Agent Protection"

    A simple configuration that blocks known Tor exit nodes and common bad user agents using community blacklists:

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_COMMUNITY_LISTS: "ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents"
    ```

    Alternatively, you can use manual URL configuration:

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_IP_URLS: "https://www.dan.me.uk/torlist/?exit"
    BLACKLIST_USER_AGENT_URLS: "https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list"
    ```

=== "Advanced Protection with Custom Rules"

    A more comprehensive configuration with custom blacklist entries and exceptions:

    ```yaml
    USE_BLACKLIST: "yes"

    # Custom blacklist entries
    BLACKLIST_IP: "192.168.1.100 203.0.113.0/24"
    BLACKLIST_RDNS: ".shodan.io .censys.io .scanner.com"
    BLACKLIST_ASN: "16509 14618"  # AWS and Amazon ASNs
    BLACKLIST_USER_AGENT: "(?:\b)SemrushBot(?:\b) (?:\b)AhrefsBot(?:\b)"
    BLACKLIST_URI: "^/wp-login\.php$ ^/administrator/"

    # Custom ignore rules
    BLACKLIST_IGNORE_IP: "192.168.1.200 203.0.113.42"

    # External blacklist sources
    BLACKLIST_IP_URLS: "https://www.dan.me.uk/torlist/?exit https://www.spamhaus.org/drop/drop.txt"
    BLACKLIST_USER_AGENT_URLS: "https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list"
    ```

=== "Using Local Files"

    Configuration using local files for blacklists:

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_IP_URLS: "file:///path/to/ip-blacklist.txt"
    BLACKLIST_RDNS_URLS: "file:///path/to/rdns-blacklist.txt"
    BLACKLIST_ASN_URLS: "file:///path/to/asn-blacklist.txt"
    BLACKLIST_USER_AGENT_URLS: "file:///path/to/user-agent-blacklist.txt"
    BLACKLIST_URI_URLS: "file:///path/to/uri-blacklist.txt"
    ```

### Working with local list files

The `*_URLS` settings provided by the whitelist, greylist, and blacklist plugins all use the same downloader. When you reference a `file:///` URL:

- The path is resolved inside the **scheduler** container (for Docker deployments this is typically `bunkerweb-scheduler`). Mount the files there and ensure they are readable by the scheduler user.
- Each file is plain text encoded in UTF-8 with one entry per line. Empty lines are ignored and comment lines must begin with `#` or `;`. `//` comments are not supported.
- Expected value per list type:
  - **IP lists** accept IPv4/IPv6 addresses or CIDR networks (for example `192.0.2.10` or `2001:db8::/48`).
  - **rDNS lists** expect a suffix without spaces (for example `.search.msn.com`). Values are normalised to lowercase automatically.
  - **ASN lists** may contain just the number (`32934`) or the number prefixed with `AS` (`AS15169`).
  - **User-Agent lists** are treated as PCRE patterns and the whole line is preserved (including spaces). Keep comments on their own line so they are not interpreted as part of the pattern.
  - **URI lists** must start with `/` and may use PCRE tokens such as `^` or `$`.

Example files that match the expected format:

```text
# /etc/bunkerweb/lists/ip-blacklist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-blacklist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## Brotli

STREAM support :x:

The Brotli plugin enables efficient compression of HTTP responses using the Brotli algorithm. This feature helps reduce bandwidth usage and improve page load times by compressing web content before it is sent to the client's browser.

Compared to other compression methods like gzip, Brotli typically achieves higher compression ratios, resulting in smaller file sizes and faster content delivery.

**How it works:**

1. When a client requests content from your website, BunkerWeb checks if the client supports Brotli compression.
2. If supported, BunkerWeb compresses the response using the Brotli algorithm at your configured compression level.
3. The compressed content is sent to the client with appropriate headers indicating Brotli compression.
4. The client's browser decompresses the content before rendering it to the user.
5. Both bandwidth usage and page load times are reduced, improving overall user experience.

### How to Use

Follow these steps to configure and use the Brotli compression feature:

1. **Enable the feature:** The Brotli feature is disabled by default. Enable it by setting the `USE_BROTLI` setting to `yes`.
2. **Configure MIME types:** Specify which content types should be compressed using the `BROTLI_TYPES` setting.
3. **Set minimum size:** Define the minimum response size for compression with `BROTLI_MIN_LENGTH` to avoid compressing tiny files.
4. **Choose compression level:** Select your preferred balance between speed and compression ratio with `BROTLI_COMP_LEVEL`.
5. **Let BunkerWeb handle the rest:** Once configured, compression happens automatically for eligible responses.

### Configuration Settings

| Setting             | Default                                                                                                                                                                                                                                                                                                                                                                                                                          | Context   | Multiple | Description                                                                                                                  |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `USE_BROTLI`        | `no`                                                                                                                                                                                                                                                                                                                                                                                                                             | multisite | no       | **Enable Brotli:** Set to `yes` to enable Brotli compression.                                                                |
| `BROTLI_TYPES`      | `application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml` | multisite | no       | **MIME Types:** List of content types that will be compressed with Brotli.                                                   |
| `BROTLI_MIN_LENGTH` | `1000`                                                                                                                                                                                                                                                                                                                                                                                                                           | multisite | no       | **Minimum Size:** The minimum response size (in bytes) for Brotli compression to be applied.                                 |
| `BROTLI_COMP_LEVEL` | `6`                                                                                                                                                                                                                                                                                                                                                                                                                              | multisite | no       | **Compression Level:** Level of compression from 0 (no compression) to 11 (maximum compression). Higher values use more CPU. |

!!! tip "Optimizing Compression Level"
    The default compression level (6) offers a good balance between compression ratio and CPU usage. For static content or when server CPU resources are plentiful, consider increasing to 9-11 for maximum compression. For dynamic content or when CPU resources are limited, you might want to use 4-5 for faster compression with reasonable size reduction.

!!! info "Browser Support"
    Brotli is supported by all modern browsers including Chrome, Firefox, Edge, Safari, and Opera. Older browsers will automatically receive uncompressed content, ensuring compatibility.

### Example Configurations

=== "Basic Configuration"

    A standard configuration that enables Brotli with default settings:

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/javascript application/json application/xml application/xhtml+xml text/css text/html text/javascript text/plain text/xml"
    BROTLI_MIN_LENGTH: "1000"
    BROTLI_COMP_LEVEL: "6"
    ```

=== "Maximum Compression"

    Configuration optimized for maximum compression savings:

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml"
    BROTLI_MIN_LENGTH: "500"
    BROTLI_COMP_LEVEL: "11"
    ```

=== "Balanced Performance"

    Configuration that balances compression ratio with CPU usage:

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/javascript application/json text/css text/html text/javascript text/plain"
    BROTLI_MIN_LENGTH: "1000"
    BROTLI_COMP_LEVEL: "4"
    ```

## BunkerNet

STREAM support :white_check_mark:

The BunkerNet plugin enables collective threat intelligence sharing between BunkerWeb instances, creating a powerful network of protection against malicious actors. By participating in BunkerNet, your instance both benefits from and contributes to a global database of known threats, enhancing security for the entire BunkerWeb community.

**How it works:**

1. Your BunkerWeb instance automatically registers with the BunkerNet API to receive a unique identifier.
2. When your instance detects and blocks a malicious IP address or behavior, it reports the threat to BunkerNet. The fields of a report are listed in the "What a report contains" note below.
3. BunkerNet aggregates threat intelligence from all participating instances and distributes the consolidated database.
4. Your instance regularly downloads an updated database of known threats from BunkerNet.
5. This collective intelligence allows your instance to proactively block IP addresses that have exhibited malicious behavior on other BunkerWeb instances.

!!! success "Key benefits"

      1. **Collective Defense:** Leverage the security findings from thousands of other BunkerWeb instances globally.
      2. **Proactive Protection:** Block malicious actors before they can target your site based on their behavior elsewhere.
      3. **Community Contribution:** Help protect other BunkerWeb users by sharing threat data about attackers.
      4. **Zero Configuration:** Works out of the box with sensible defaults, requiring minimal setup.
      5. **Controlled Sharing:** A report carries a fixed set of fields, and `BUNKERNET_FILTER_HEADERS` can limit its request headers to a short allowlist (see below).

### How to Use

Follow these steps to configure and use the BunkerNet feature:

1. **Enable the feature:** The BunkerNet feature is enabled by default. If needed, you can control this with the `USE_BUNKERNET` setting.
2. **Initial registration:** Upon first startup, your instance will automatically register with the BunkerNet API and receive a unique identifier.
3. **Automatic updates:** Your instance will automatically download the latest threat database on a regular schedule.
4. **Automatic reporting:** When your instance blocks a malicious IP address, it will automatically contribute this data to the community.
5. **Monitor protection:** Check the [web UI](web-ui.md) to see statistics on threats blocked by BunkerNet intelligence.

### Configuration Settings

| Setting                    | Default                    | Context   | Multiple | Description                                                                                                                                                                                                                           |
| -------------------------- | -------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BUNKERNET`            | `yes`                      | multisite | no       | **Enable BunkerNet:** Set to `yes` to enable the BunkerNet threat intelligence sharing.                                                                                                                                               |
| `BUNKERNET_FILTER_HEADERS` | `no`                       | multisite | no       | **Filter Reported Headers:** Set to `yes` to send only a short allowlist of request headers and blank the values ModSecurity matched in headers and cookies. When `no`, a report carries every request header except `Cookie`, `Authorization` and `Proxy-Authorization`, and the matched values except those found in them and in cookies. |
| `BUNKERNET_SERVER`         | `https://api.bunkerweb.io` | global    | no       | **BunkerNet Server:** The address of the BunkerNet API server for sharing threat intelligence.                                                                                                                                        |
| `USE_BUNKERNET_STATS` | `yes` | global | no | **BunkerNet Effectiveness Stats:** Persist BunkerNet effectiveness statistics (contribution, blocklist size, connectivity) to the database. |
| `BUNKERNET_STATS_RETENTION_DAYS` | `30` | global | no | **Stats Retention:** Maximum age (in days) of persisted BunkerNet effectiveness statistics. |

!!! tip "Network Protection"
    When BunkerNet detects that an IP address has been involved in malicious activity across multiple BunkerWeb instances, it adds that IP to a collective blacklist. This provides a proactive defense layer, protecting your site from threats before they can target you directly.

!!! info "What a report contains"
    Each report sent to BunkerNet carries these fields, and nothing else:

    - the instance metadata sent with each request: the BunkerNet instance ID, the BunkerWeb version, the integration, and the OS name, version, version ID, codename, ID and architecture;
    - the client IP address, the reason for blocking and the date;
    - the HTTP method, the URL **including its query string**, and the service name (`server_name`);
    - the request headers, with their values: every header received (up to `MAX_HEADERS`) except `Cookie`, `Authorization` and `Proxy-Authorization`, or only `User-Agent`, `Accept`, `Accept-Encoding`, `Accept-Language`, `Content-Type` and `Content-Length` when `BUNKERNET_FILTER_HEADERS` is `yes`;
    - the details attached to the blocking reason. Depending on the plugin that blocked the client, they can include the IDs and messages of the ModSecurity rules that matched together with the request values that matched them (parts of arguments, body, headers or cookies, each cut to 512 bytes; values matched in cookies and in the `Cookie`, `Authorization` and `Proxy-Authorization` headers are always blanked, and with `BUNKERNET_FILTER_HEADERS` set to `yes` so are values matched in any other header; only the variable name is sent), or, for Bad Behavior, the method and URL of the recent requests that led to the ban.

    By default (`BUNKERNET_FILTER_HEADERS` set to `no`) a report carries every request header received (up to `MAX_HEADERS`) except `Cookie`, `Authorization` and `Proxy-Authorization`, which are never sent, and the values ModSecurity matched except those found in cookies and in these headers. Set `BUNKERNET_FILTER_HEADERS` to `yes` to send only the six headers listed above and blank the values matched in headers and cookies. Reports still waiting to be sent are cleaned the same way before they go out (credentials always, the allowlist when it is `yes`).

    The URL and the matched values come from the request, so they contain whatever the client sent. Set `USE_BUNKERNET` to `no` on services whose URLs carry sensitive values.

!!! info "Effectiveness stats"
    When `USE_BUNKERNET_STATS` is enabled, the `bunkernet-stats` job persists deployment-level contribution and health metrics (blocklist size, pending reports, registration status) to the database once per run, and `bunkernet-cleanup-stats` prunes rows older than `BUNKERNET_STATS_RETENTION_DAYS`. Both jobs skip entirely — and log why — when `USE_BUNKERNET_STATS` is `no`.

### Example Configurations

=== "Default Configuration (Recommended)"

    The default configuration enables BunkerNet with the official BunkerWeb API server:

    ```yaml
    USE_BUNKERNET: "yes"
    BUNKERNET_SERVER: "https://api.bunkerweb.io"
    ```

=== "Disabled Configuration"

    If you prefer not to participate in the BunkerNet threat intelligence network:

    ```yaml
    USE_BUNKERNET: "no"
    ```

=== "Custom Server Configuration"

    For organizations running their own BunkerNet server (uncommon):

    ```yaml
    USE_BUNKERNET: "yes"
    BUNKERNET_SERVER: "https://bunkernet.example.com"
    ```

### CrowdSec Console integration

If you aren’t already familiar with CrowdSec Console integration, [CrowdSec](https://www.crowdsec.net/?utm_campaign=bunkerweb&utm_source=doc) leverages crowdsourced intelligence to combat cyber threats. Think of it as the "Waze of cybersecurity"—when one server is attacked, other systems worldwide are alerted and protected from the same attackers. You can learn more about it [here](https://www.crowdsec.net/about?utm_campaign=bunkerweb&utm_source=blog).

Through our partnership with CrowdSec, you can enroll your BunkerWeb instances into your [CrowdSec Console](https://app.crowdsec.net/signup?utm_source=external-blog&utm_medium=cta&utm_campaign=bunker-web-integration). This means that attacks blocked by BunkerWeb will be visible in your CrowdSec Console alongside attacks blocked by CrowdSec Security Engines, giving you a unified view of threats.

Importantly, CrowdSec does not need to be installed for this integration (though we highly recommend trying it out with the [CrowdSec plugin for BunkerWeb](https://docs.bunkerweb.io/latest/features/#crowdsec) to further enhance the security of your web services). Additionally, you can enroll your CrowdSec Security Engines into the same Console account for even greater synergy.

**Step #1: Create your CrowdSec Console account**

Go to the [CrowdSec Console](https://app.crowdsec.net/signup?utm_source=external-blog&utm_medium=cta&utm_campaign=bunker-web-integration) and register if you don’t already have an account. Once done, note the enroll key found under "Security Engines" after clicking on "Add Security Engine":

<figure markdown>
  ![Overview](assets/img/crowdity1.png){ align=center }
  <figcaption>Get your Crowdsec Console enroll key</figcaption>
</figure>

**Step #2: Get your BunkerNet ID**

Activating the BunkerNet feature (enabled by default) is mandatory if you want to enroll your BunkerWeb instance(s) in your CrowdSec Console. Enable it by setting `USE_BUNKERNET` to `yes`.

For Docker, get your BunkerNet ID using:

```shell
docker exec my-bw-scheduler cat /var/cache/bunkerweb/bunkernet/instance.id
```

For Linux, use:

```shell
cat /var/cache/bunkerweb/bunkernet/instance.id
```

**Step #3: Enroll your instance using the Panel**

Once you have your BunkerNet ID and CrowdSec Console enroll key, [order the free product "BunkerNet / CrowdSec" on the Panel](https://panel.bunkerweb.io/store/bunkernet?utm_campaign=self&utm_source=doc). You may be prompted to create an account if you haven’t already.

You can now select the "BunkerNet / CrowdSec" service and fill out the form by pasting your BunkerNet ID and CrowdSec Console enroll key:

<figure markdown>
  ![Overview](assets/img/crowdity2.png){ align=center }
  <figcaption>Enroll your BunkerWeb instance into the CrowdSec Console</figcaption>
</figure>

**Step #4: Accept the new security engine on the Console**

Then, go back to your CrowdSec Console and accept the new Security Engine:

<figure markdown>
  ![Overview](assets/img/crowdity3.png){ align=center }
  <figcaption>Accept enroll into the CrowdSec Console</figcaption>
</figure>

**Congratulations, your BunkerWeb instance is now enrolled in your CrowdSec Console!**

Pro tip: When viewing your alerts, click the "columns" option and check the "context" checkbox to access BunkerWeb-specific data.

<figure markdown>
  ![Overview](assets/img/crowdity4.png){ align=center }
  <figcaption>BunkerWeb data shown in the context column</figcaption>
</figure>

## Cache <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


For a more detailed guide, see the [advanced usages](advanced.md#cache-pro) documentation.

STREAM support :x:

Provides caching functionality at the reverse proxy level.

| Setting                     | Default                           | Context   | Multiple | Description                                                                    |
| --------------------------- | --------------------------------- | --------- | -------- | ------------------------------------------------------------------------------ |
| `CACHE_PATH`                |                                   | global    | yes      | Path and parameters for a cache.                                               |
| `CACHE_ZONE`                |                                   | multisite | no       | Name of cache zone to use (specified in a CACHE_PATH setting).                 |
| `CACHE_HEADER`              | `X-Cache`                         | multisite | no       | Add header about cache status.                                                 |
| `CACHE_BACKGROUND_UPDATE`   | `no`                              | multisite | no       | Enable or disable background update of the cache.                              |
| `CACHE_BYPASS`              |                                   | multisite | no       | List of variables to determine if the cache should be bypassed or not.         |
| `CACHE_NO_CACHE`            | `$http_pragma$http_authorization` | multisite | no       | Disable caching if variables are set.                                          |
| `CACHE_KEY`                 | `$scheme$proxy_host$request_uri`  | multisite | no       | Key used to identify cached elements.                                          |
| `CACHE_CONVERT_HEAD_TO_GET` | `yes`                             | multisite | no       | Convert HEAD requests to GET when caching.                                     |
| `CACHE_LOCK`                | `no`                              | multisite | no       | Lock concurrent requests when populating the cache.                            |
| `CACHE_LOCK_AGE`            | `5s`                              | multisite | no       | Pass request to upstream if cache is locked for that time (possible cache).    |
| `CACHE_LOCK_TIMEOUT`        | `5s`                              | multisite | no       | Pass request to upstream if cache is locked for that time (no cache).          |
| `CACHE_METHODS`             | `GET HEAD`                        | multisite | no       | Only cache response if corresponding method is present.                        |
| `CACHE_MIN_USES`            | `1`                               | multisite | no       | Number of requests before we put the corresponding response in cache.          |
| `CACHE_REVALIDATE`          | `no`                              | multisite | no       | Revalidate expired items using conditional requests to upstream.               |
| `CACHE_USE_STALE`           | `off`                             | multisite | no       | Determines the use of staled cache response (proxy_cache_use_stale directive). |
| `CACHE_VALID`               | `10m`                             | multisite | yes      | Defines default caching with optional status code.                             |

## Client cache

STREAM support :x:

The Client Cache plugin optimizes website performance by controlling how browsers cache static content. It reduces bandwidth usage, lowers server load, and improves page load times by instructing browsers to store and reuse static assets—such as images, CSS, and JavaScript files—locally instead of requesting them on every page visit.

**How it works:**

1. When enabled, BunkerWeb adds Cache-Control headers to responses for static files.
2. These headers tell browsers how long they should cache the content locally.
3. For files with specified extensions (like images, CSS, JavaScript), BunkerWeb applies the configured caching policy.
4. Optional ETag support provides an additional validation mechanism to determine whether cached content is still fresh.
5. When visitors return to your site, their browsers can use locally cached files instead of downloading them again, resulting in faster page load times.

### How to Use

Follow these steps to configure and use the Client Cache feature:

1. **Enable the feature:** The Client Cache feature is disabled by default; set the `USE_CLIENT_CACHE` setting to `yes` to enable it.
2. **Configure file extensions:** Specify which file types should be cached using the `CLIENT_CACHE_EXTENSIONS` setting.
3. **Set cache control directives:** Customize how clients should cache content using the `CLIENT_CACHE_CONTROL` setting.
4. **Configure ETag support:** Decide whether to enable ETags for validating cache freshness with the `CLIENT_CACHE_ETAG` setting.
5. **Let BunkerWeb handle the rest:** Once configured, caching headers are applied automatically to eligible responses.

### Configuration Settings

| Setting                   | Default                                                                   | Context   | Multiple | Description                                                                                                 |
| ------------------------- | ------------------------------------------------------------------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------- |
| `USE_CLIENT_CACHE`        | `no`                                                                      | multisite | no       | **Enable Client Cache:** Set to `yes` to enable client-side caching of static files.                        |
| `CLIENT_CACHE_EXTENSIONS` | `jpg\|jpeg\|png\|bmp\|ico\|svg\|tif\|css\|js\|otf\|ttf\|eot\|woff\|woff2` | global    | no       | **Cacheable Extensions:** List of file extensions (separated by pipes) that should be cached by the client. |
| `CLIENT_CACHE_CONTROL`    | `public, max-age=15552000`                                                | multisite | no       | **Cache-Control Header:** Value for the Cache-Control HTTP header to control caching behavior.              |
| `CLIENT_CACHE_ETAG`       | `yes`                                                                     | multisite | no       | **Enable ETags:** Set to `yes` to send the HTTP ETag header for static resources.                           |

!!! tip "Optimizing Cache Settings"
    For frequently updated content, consider using shorter max-age values. For content that rarely changes (like versioned JavaScript libraries or logos), use longer cache times. The default value of 15552000 seconds (180 days) is appropriate for most static assets.

!!! info "Browser Behavior"
    Different browsers implement caching slightly differently, but all modern browsers honor standard Cache-Control directives. ETags provide an additional validation mechanism that helps browsers determine if cached content is still valid.

### Example Configurations

=== "Basic Configuration"

    A simple configuration that enables caching for common static assets:

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|gif|css|js|svg|woff|woff2"
    CLIENT_CACHE_CONTROL: "public, max-age=86400"  # 1 day
    CLIENT_CACHE_ETAG: "yes"
    ```

=== "Aggressive Caching"

    Configuration optimized for maximum caching, suitable for sites with infrequently updated static content:

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|gif|css|js|otf|ttf|eot|woff|woff2|pdf|xml|txt"
    CLIENT_CACHE_CONTROL: "public, max-age=31536000, immutable"  # 1 year
    CLIENT_CACHE_ETAG: "yes"
    ```

=== "Mixed Content Strategy"

    For sites with a mix of frequently and infrequently updated content, consider using file versioning in your application and a configuration like this:

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|gif|css|js|otf|ttf|eot|woff|woff2"
    CLIENT_CACHE_CONTROL: "public, max-age=604800"  # 1 week
    CLIENT_CACHE_ETAG: "yes"
    ```

## CORS

STREAM support :x:

The CORS plugin enables Cross-Origin Resource Sharing for your website, allowing controlled access to your resources from different domains. This feature helps you safely share your content with trusted third-party websites while maintaining security by explicitly defining which origins, methods, and headers are permitted.

**How it works:**

1. When a browser makes a cross-origin request to your website, it first sends a preflight request with the `OPTIONS` method.
2. BunkerWeb checks if the requesting origin is permitted based on your configuration.
3. If allowed, BunkerWeb responds with the appropriate CORS headers that define what the requesting site can do.
4. For non-permitted origins, the request can be either completely denied or served without CORS headers.
5. Additional cross-origin policies, such as [COEP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Embedder-Policy), [COOP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Opener-Policy), and [CORP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Resource-Policy), can be configured to further enhance security.

### How to Use

Follow these steps to configure and use the CORS feature:

1. **Enable the feature:** The CORS feature is disabled by default. Set the `USE_CORS` setting to `yes` to enable it.
2. **Configure allowed origins:** Specify which domains can access your resources using the `CORS_ALLOW_ORIGIN` setting.
3. **Set permitted methods:** Define which HTTP methods are allowed for cross-origin requests with `CORS_ALLOW_METHODS`.
4. **Configure allowed headers:** Specify which headers can be used in requests with `CORS_ALLOW_HEADERS`.
5. **Control credentials:** Decide whether cross-origin requests can include credentials using `CORS_ALLOW_CREDENTIALS`.

### Configuration Settings

| Setting                        | Default                                                                              | Context   | Multiple | Description                                                                                                                        |
| ------------------------------ | ------------------------------------------------------------------------------------ | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `USE_CORS`                     | `no`                                                                                 | multisite | no       | **Enable CORS:** Set to `yes` to enable Cross-Origin Resource Sharing.                                                             |
| `CORS_ALLOW_ORIGIN`            | `self`                                                                               | multisite | no       | **Allowed Origins:** PCRE regular expression representing allowed origins; use `*` for any origin, or `self` for same-origin only. |
| `CORS_ALLOW_METHODS`           | `GET, POST, OPTIONS`                                                                 | multisite | no       | **Allowed Methods:** HTTP methods that can be used in cross-origin requests.                                                       |
| `CORS_ALLOW_HEADERS`           | `DNT,User-Agent,X-Requested-With,If-Modified-Since,Cache-Control,Content-Type,Range` | multisite | no       | **Allowed Headers:** HTTP headers that can be used in cross-origin requests.                                                       |
| `CORS_ALLOW_CREDENTIALS`       | `no`                                                                                 | multisite | no       | **Allow Credentials:** Set to `yes` to allow credentials (cookies, HTTP authentication) in CORS requests. The header is sent on preflight and real responses, only to an allowed origin, and never with `CORS_ALLOW_ORIGIN` set to `*`.                          |
| `CORS_EXPOSE_HEADERS`          | `Content-Length,Content-Range`                                                       | multisite | no       | **Exposed Headers:** HTTP headers that browsers are permitted to access from cross-origin responses.                               |
| `CROSS_ORIGIN_OPENER_POLICY`   | `same-origin`                                                                        | multisite | no       | **Cross-Origin-Opener-Policy:** Controls communication between browsing contexts.                                                  |
| `CROSS_ORIGIN_EMBEDDER_POLICY` | `require-corp`                                                                       | multisite | no       | **Cross-Origin-Embedder-Policy:** Controls whether a document can load resources from other origins.                               |
| `CROSS_ORIGIN_RESOURCE_POLICY` | `same-site`                                                                          | multisite | no       | **Cross-Origin-Resource-Policy:** Controls which websites can embed your resources.                                                |
| `CORS_MAX_AGE`                 | `1d`                                                                                 | multisite | no       | **Preflight Cache Duration:** How long (in seconds) browsers should cache the preflight response. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `CORS_DENY_REQUEST`            | `yes`                                                                                | multisite | no       | **Deny Unauthorized Origins:** When `yes`, requests from unauthorized origins are denied with an error code.                       |

!!! tip "Optimizing Preflight Requests"
    The `CORS_MAX_AGE` setting determines how long browsers will cache the results of a preflight request. Setting this to a higher value (like the default 86400 seconds/24 hours) reduces the number of preflight requests, improving performance for frequently accessed resources.

!!! warning "Security Considerations"
    Be cautious when setting `CORS_ALLOW_ORIGIN` to `*` (all origins) or `CORS_ALLOW_CREDENTIALS` to `yes` because these configurations may introduce security risks if not properly managed. It's generally safer to explicitly list trusted origins and limit the allowed methods and headers.

### Example Configurations

Here are examples of possible values for the `CORS_ALLOW_ORIGIN` setting, along with their behavior:

- **`*`**: Allows requests from all origins.
- **`self`**: Automatically allows requests from the same origin as the configured server_name.
- **`^https://www\.example\.com$`**: Allows requests only from `https://www.example.com`.
- **`^https://.+\.example\.com$`**: Allows requests from any subdomain ending with `.example.com`.
- **`^https://(www\.example1\.com|www\.example2\.com)$`**: Allows requests from either `https://www.example1.com` or `https://www.example2.com`.
- **`^https?://www\.example\.com$`**: Allows requests from both `https://www.example.com` and `http://www.example.com`.

In regex mode, anchor the pattern with `^` and `$` to match the entire origin; the response reflects the request's `Origin` in `Access-Control-Allow-Origin` only when it matches, and an origin that does not match gets no `Access-Control-Allow-Origin` header. With `self`, the `Origin` must equal the service's own origin exactly; it is not treated as a pattern.

=== "Basic Configuration"

    A simple configuration allowing cross-origin requests from the same domain:

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "self"
    CORS_ALLOW_METHODS: "GET, POST, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_DENY_REQUEST: "yes"
    ```

=== "Public API Configuration"

    Configuration for a public API that needs to be accessible from any origin:

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "*"
    CORS_ALLOW_METHODS: "GET, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, X-API-Key"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "3600"
    CORS_DENY_REQUEST: "no"
    ```

=== "Multiple Trusted Domains"

    Configuration for allowing multiple specific domains with a single PCRE regular expression pattern:

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://(app|api|dashboard)\\.example\\.com$"
    CORS_ALLOW_METHODS: "GET, POST, PUT, DELETE, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization, X-Requested-With"
    CORS_ALLOW_CREDENTIALS: "yes"
    CORS_EXPOSE_HEADERS: "Content-Length, Content-Range, X-RateLimit-Remaining"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

=== "Subdomain Wildcard"

    Configuration allowing all subdomains of a primary domain using a PCRE regular expression pattern:

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://.*\\.example\\.com$"
    CORS_ALLOW_METHODS: "GET, POST, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

=== "Multiple Domain Patterns"

    Configuration allowing requests from multiple domain patterns with alternation:

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://(.*\\.example\\.com|.*\\.trusted-partner\\.org|api\\.third-party\\.net)$"
    CORS_ALLOW_METHODS: "GET, POST, PUT, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization, X-Custom-Header"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

## Country

STREAM support :white_check_mark:

The Country plugin enables geo-blocking functionality for your website, allowing you to restrict access based on the geographic location of your visitors. This feature helps you comply with regional regulations, prevent fraudulent activities often associated with high-risk regions, and implement content restrictions based on geographic boundaries.

**How it works:**

1. When a visitor accesses your website, BunkerWeb determines their country based on their IP address.
2. Your configuration specifies either a whitelist (allowed countries) or a blacklist (blocked countries).
3. If you've set up a whitelist, only visitors from countries on that list will be granted access.
4. If you've set up a blacklist, visitors from countries on that list will be denied access.
5. The result is cached to improve performance for repeat visitors from the same IP address.

### How to Use

Follow these steps to configure and use the Country feature:

1. **Define your strategy:** Decide whether you want to use a whitelist approach (allow only specific countries) or a blacklist approach (block specific countries).
2. **Configure countries or groups:** Add ISO 3166-1 alpha-2 country codes (two-letter codes like US, GB, FR) and/or supported group tokens (like `@EU`, `@SCHENGEN`) to either the `WHITELIST_COUNTRY` or `BLACKLIST_COUNTRY` setting.
3. **Apply settings:** Once configured, the country-based restrictions will apply to all visitors to your site.
4. **Monitor effectiveness:** Check the [web UI](web-ui.md) to see statistics on blocked requests by country.

### Configuration Settings

| Setting                       | Default | Context   | Multiple | Description                                                                                                                                                                          |
| ----------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `WHITELIST_COUNTRY`           |         | multisite | no       | **Country Whitelist:** List of country codes and/or country-group tokens separated by spaces. Only these countries are allowed.                                                      |
| `BLACKLIST_COUNTRY`           |         | multisite | no       | **Country Blacklist:** List of country codes and/or country-group tokens separated by spaces. These countries are blocked.                                                           |
| `COUNTRY_IGNORE_URI`          |         | multisite | no       | **Ignored URI:** List of URI regex patterns separated by spaces that should bypass country checks. Patterns are matched against the normalized path, alone or followed by `?` and the query string. |
| `COUNTRY_IGNORE_HEADER_NAME`  |         | multisite | yes      | **Header name:** Name of a request header that makes the request bypass the country check. Numbered pairs: `_NAME_1` goes with `_VALUE_1`.                                           |
| `COUNTRY_IGNORE_HEADER_VALUE` |         | multisite | yes      | **Header value:** PCRE regex the header value must match. Leave empty to match on the header being present, whatever it carries.                                                     |

!!! warning "Anchor ignore patterns at the start of the path"
    `COUNTRY_IGNORE_URI` is matched twice: against the normalized path, then against that path joined with `?` and the query string the client sent. A pattern that is not anchored at the start, such as `\.css$` or `/static/`, can therefore match inside a crafted query (`/login?a=x.css`, `/login?next=/static/`) and bypass the country check. Start the pattern with `^`, and keep it from reaching past the path with `[^?]*`: `^/static/` or `^[^?]*\.css$`.

!!! warning "A header rule is a shared secret"
    Any client can send a header, so a header rule is a bearer token, not a network control. Serve it over HTTPS only, anchor the regex with `^` and `$` (the match is not anchored by default, so `abc` also matches `xabcx`), and rotate the value. When BunkerWeb sits behind a proxy, that proxy must overwrite any client-supplied copy of the header. These rules are HTTP only: a stream service carries no request headers, so nothing matches there.

### Supported Country Groups

You can use group tokens prefixed with `@`. They are expanded server-side into their member countries:

- `@EU`: European Union member states.
- `@SCHENGEN`: Schengen Area countries.
- `@EEA`: European Economic Area (`@EU` + Iceland, Liechtenstein, Norway).
- `@BENELUX`: Belgium, Netherlands, Luxembourg.
- `@DACH`: German-speaking core region (Germany, Austria, Switzerland).
- `@NORDICS`: Nordic countries (Denmark, Finland, Iceland, Norway, Sweden).
- `@USMCA`: North American USMCA trade area (United States, Canada, Mexico).
- `@FIVE_EYES`: Five Eyes intelligence alliance countries.
- `@ASEAN`: ASEAN member states in Southeast Asia.
- `@GCC`: Gulf Cooperation Council member states.
- `@G7`: Group of Seven major advanced economies.
- `@LATAM`: Latin America set used by this plugin.

!!! tip "Whitelist vs. Blacklist"
    Choose the approach that best fits your needs:

    - Use the whitelist when you want to restrict access to a small number of countries.
    - Use the blacklist when you want to block access from specific problematic regions while allowing everyone else.

!!! warning "Precedence Rule"
    If both whitelist and blacklist are configured, the whitelist takes precedence. This means the system first checks if a country is whitelisted; if not, access is denied regardless of the blacklist configuration.

!!! warning "An allowlist denies when the lookup fails"
    With `WHITELIST_COUNTRY` set, a request whose country cannot be resolved (unreadable GeoIP database, address not in the database) is denied, because an allowlist admits only a listed country. The denial is not cached, so the next request looks the address up again. A service that only uses `BLACKLIST_COUNTRY` lets such a request through.

!!! info "Country Detection"
    The country of origin comes from the database managed by the [GeoIP](#geoip) plugin. By default that is the free [DB-IP Lite](https://db-ip.com/db/download/ip-to-country-lite) database, refreshed daily; you can switch it to MaxMind or to your own database without touching this plugin.

### Example Configurations

=== "Whitelist Only"

    Allow access only from the United States, Canada, and the United Kingdom:

    ```yaml
    WHITELIST_COUNTRY: "US CA GB"
    ```

=== "Blacklist Only"

    Block access from specific countries while allowing all others:

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP"
    ```

=== "EU Access Only"

    Allow access only from European Union member states:

    ```yaml
    WHITELIST_COUNTRY: "@EU"
    ```

=== "Group + Explicit Countries"

    Allow Schengen countries plus the United Kingdom:

    ```yaml
    WHITELIST_COUNTRY: "@SCHENGEN GB"
    ```

=== "High-Risk Countries Blocked"

    Block access from countries often associated with certain cyber threats:

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP IR SY"
    ```

## CrowdSec

STREAM support :x:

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

## Custom Pages <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


For a more detailed guide, see the [advanced usages](advanced.md#custom-pages-pro) documentation.

STREAM support :x:

Tweak BunkerWeb error/antibot/default/maintenance pages with custom HTML.

| Setting                          | Default | Context   | Multiple | Description                                                                                                        |
| -------------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------ |
| `CUSTOM_MAINTENANCE_PAGE`        |         | multisite | no       | Full path of the custom Maintenance plugin page (must be readable by the scheduler) (Can be a lua template).       |
| `CUSTOM_ERROR_PAGE`              |         | multisite | no       | Full path of the custom error page (must be readable by the scheduler) (Can be a lua template).                    |
| `CUSTOM_DEFAULT_SERVER_PAGE`     |         | global    | no       | Full path of the custom default server page (must be readable by the scheduler) (Can be a lua template).           |
| `CUSTOM_ANTIBOT_CAPTCHA_PAGE`    |         | multisite | no       | Full path of the custom antibot captcha page (must be readable by the scheduler) (Can be a lua template).          |
| `CUSTOM_ANTIBOT_JAVASCRIPT_PAGE` |         | multisite | no       | Full path of the custom antibot javascript check page (must be readable by the scheduler) (Can be a lua template). |
| `CUSTOM_ANTIBOT_RECAPTCHA_PAGE`  |         | multisite | no       | Full path of the custom antibot recaptcha page (must be readable by the scheduler) (Can be a lua template).        |
| `CUSTOM_ANTIBOT_HCAPTCHA_PAGE`   |         | multisite | no       | Full path of the custom antibot hcaptcha page (must be readable by the scheduler) (Can be a lua template).         |
| `CUSTOM_ANTIBOT_TURNSTILE_PAGE`  |         | multisite | no       | Full path of the custom antibot turnstile page (must be readable by the scheduler) (Can be a lua template).        |
| `CUSTOM_ANTIBOT_MCAPTCHA_PAGE`   |         | multisite | no       | Full path of the custom antibot mcaptcha page (must be readable by the scheduler) (Can be a lua template).         |
| `CUSTOM_ANTIBOT_CAPJS_PAGE`      |         | multisite | no       | Full path of the custom antibot Cap.js page (must be readable by the scheduler) (Can be a lua template).           |

## Custom SSL certificate

STREAM support :white_check_mark:

The Custom SSL certificate plugin allows you to use your own SSL/TLS certificates with BunkerWeb instead of the automatically generated ones. This feature is particularly useful if you have existing certificates from a trusted Certificate Authority (CA), need to use certificates with specific configurations, or want to maintain consistent certificate management across your infrastructure.

**How it works:**

1. You provide BunkerWeb with your certificate and private key files, either by specifying file paths or by providing the data in base64-encoded or plaintext PEM format.
2. BunkerWeb validates your certificate and key to ensure they are properly formatted and usable.
3. When a secure connection is established, BunkerWeb serves your custom certificate instead of the auto-generated one.
4. BunkerWeb automatically monitors your certificate's validity and displays warnings if it is approaching expiration.
5. You have full control over certificate management, allowing you to use certificates from any issuer you prefer.

!!! info "Automatic Certificate Monitoring"
    When you enable custom SSL/TLS by setting `USE_CUSTOM_SSL` to `yes`, BunkerWeb automatically monitors the custom certificate specified in `CUSTOM_SSL_CERT`. It checks for changes daily and sends any modification to your instances, which [apply it without reloading NGINX](concepts.md#applying-a-change), ensuring the latest certificate is always in use.

### How to Use

Follow these steps to configure and use the Custom SSL certificate feature:

1. **Enable the feature:** Set the `USE_CUSTOM_SSL` setting to `yes` to enable custom certificate support.
2. **Choose a method:** Decide whether to provide certificates via file paths or as base64-encoded/plaintext data, and set the priority using `CUSTOM_SSL_CERT_PRIORITY`.
3. **Provide certificate files:** If using file paths, specify the locations of your certificate and private key files.
4. **Or provide certificate data:** If using data, provide your certificate and key as either base64-encoded strings or plaintext PEM format.
5. **Let BunkerWeb handle the rest:** Once configured, BunkerWeb automatically uses your custom certificates for all HTTPS connections.

!!! tip "Stream Mode Configuration"
    For stream mode, you must configure the `LISTEN_STREAM_PORT_SSL` setting to specify the SSL/TLS listening port. This step is essential for proper operation in stream mode.

### Configuration Settings

| Setting                    | Default | Context   | Multiple | Description                                                                                                                   |
| -------------------------- | ------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------- |
| `USE_CUSTOM_SSL`           | `no`    | multisite | no       | **Enable Custom SSL:** Set to `yes` to use your own certificate instead of the auto-generated one.                            |
| `CUSTOM_SSL_CERT_PRIORITY` | `file`  | multisite | no       | **Certificate Priority:** Choose whether to prioritize the certificate from file path or from base64 data (`file` or `data`). |
| `CUSTOM_SSL_CERT`          |         | multisite | no       | **Certificate Path:** Full path to your SSL certificate or certificate bundle file.                                           |
| `CUSTOM_SSL_KEY`           |         | multisite | no       | **Private Key Path:** Full path to your SSL private key file.                                                                 |
| `CUSTOM_SSL_CERT_DATA`     |         | multisite | no       | **Certificate Data:** Your certificate encoded in base64 format or as plaintext PEM.                                          |
| `CUSTOM_SSL_KEY_DATA`      |         | multisite | no       | **Private Key Data:** Your private key encoded in base64 format or as plaintext PEM.                                          |

### Default server certificate

The **default server** is the block that answers requests matching no configured service: an unknown SNI, a connection to a raw IP address, a `Host` nobody serves. The only certificate it could present used to be the internal self-signed one BunkerWeb generates at startup — which is why a browser reaching an unknown hostname on your instance sees a name-mismatch warning.

These four global settings replace it. Leave them empty to keep the internal certificate. Its other settings — TLS, headers, error pages — are edited on the reserved `default-server` service, see [Configuring the Default Server](#miscellaneous).

| Setting                        | Default | Context | Multiple | Description                                                                                                                       |
| ------------------------------ | ------- | ------- | -------- | --------------------------------------------------------------------------------------------------------------------------------- |
| `DEFAULT_SERVER_SSL_CERT`      |         | global  | no       | **Default Server Certificate Path:** Full path to the certificate or bundle served for requests matching no configured service. Served only where a default server block exists: multisite mode (`MULTISITE=yes`), or `DISABLE_DEFAULT_SERVER=yes` in single-site. |
| `DEFAULT_SERVER_SSL_KEY`       |         | global  | no       | **Default Server Key Path:** Full path to the matching private key.                                                              |
| `DEFAULT_SERVER_SSL_CERT_DATA` |         | global  | no       | **Default Server Certificate Data:** The same certificate as base64 or plaintext PEM. Used only when the path setting is empty. Served only where a default server block exists: multisite mode (`MULTISITE=yes`), or `DISABLE_DEFAULT_SERVER=yes` in single-site. |
| `DEFAULT_SERVER_SSL_KEY_DATA`  |         | global  | no       | **Default Server Key Data:** The same private key as base64 or plaintext PEM. Used only when the path setting is empty.          |

The override is consulted **last**, and only inside the default server: a service that resolves its own certificate — through the certificate inventory, `USE_CUSTOM_SSL`, Let's Encrypt or the self-signed provider — always keeps it.

!!! warning "A certificate covering one of your services is refused"
    The default server answers *any* hostname. If its certificate also covered `www.example.com`, a client could open a connection with an unknown SNI, be handed that certificate, and then reuse the same connection for `Host: www.example.com` — a certificate that service never authorized, now usable for it (HTTP/2 connection coalescing). The `custom-cert` job therefore refuses a certificate whose SANs or Common Name cover any hostname of any configured service, wildcards included, and logs the hostname it refused it for. Use a certificate that covers no configured service hostname, or attach it to the service with `USE_CUSTOM_SSL` instead.

!!! info "A refusal never withdraws what is already served"
    Invalid material, a mismatched pair and a covered hostname all fail the job loudly and leave the previously served certificate in place, rather than dropping the default server to nothing. Expiry only warns, for the same reason. Clearing both settings removes the override and brings the internal certificate back.

!!! tip "Inert when strict SNI is on"
    With `DISABLE_DEFAULT_SERVER_STRICT_SNI` set to `yes`, an unknown SNI is closed during the TLS handshake, before any certificate is chosen — so the override is never reached. Keep it off if you want unknown hostnames to be answered with your own certificate.

!!! warning "Security Considerations"
    When using custom certificates, ensure your private key is properly secured and has appropriate permissions. The files must be readable by the BunkerWeb scheduler.

!!! tip "Certificate Format"
    BunkerWeb expects certificates in PEM format. If your certificate is in a different format, you may need to convert it first.

!!! info "Certificate Chains"
    If your certificate includes a chain (intermediates), you should provide the full certificate chain in the correct order, with your certificate first, followed by any intermediate certificates.


### Example Configurations

=== "Using File Paths"

    A configuration using certificate and key files on disk:

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "file"
    CUSTOM_SSL_CERT: "/path/to/your/certificate.pem"
    CUSTOM_SSL_KEY: "/path/to/your/private-key.pem"
    ```

=== "Using Base64 Data"

    A configuration using base64-encoded certificate and key data:

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "data"
    CUSTOM_SSL_CERT_DATA: "LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSUR...base64 encoded certificate...Cg=="
    CUSTOM_SSL_KEY_DATA: "LS0tLS1CRUdJTiBQUklWQVRFIEtFWS0tLS0tCk1JSEV...base64 encoded key...Cg=="
    ```

=== "Using Plaintext PEM Data"

    A configuration using plaintext certificate and key data in PEM format:

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "data"
    CUSTOM_SSL_CERT_DATA: |
      -----BEGIN CERTIFICATE-----
      MIIDdzCCAl+gAwIBAgIUJH...certificate content...AAAA
      -----END CERTIFICATE-----
    CUSTOM_SSL_KEY_DATA: |
      -----BEGIN PRIVATE KEY-----
      MIIEvQIBADAN...key content...AAAA
      -----END PRIVATE KEY-----
    ```

=== "Fallback Configuration"

    A configuration that prioritizes files but falls back to base64 data if files are unavailable:

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "file"
    CUSTOM_SSL_CERT: "/path/to/your/certificate.pem"
    CUSTOM_SSL_KEY: "/path/to/your/private-key.pem"
    CUSTOM_SSL_CERT_DATA: "LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSUR...base64 encoded certificate...Cg=="
    CUSTOM_SSL_KEY_DATA: "LS0tLS1CRUdJTiBQUklWQVRFIEtFWS0tLS0tCk1JSEV...base64 encoded key...Cg=="
    ```

## Database

STREAM support :white_check_mark:

The Database plugin provides a robust database integration for BunkerWeb by enabling centralized storage and management of configuration data, logs, and other essential information.

This core component supports multiple database engines, including SQLite, PostgreSQL, MySQL/MariaDB, and Oracle, allowing you to choose the database solution that best fits your environment and requirements.

**How it works:**

1. BunkerWeb connects to your configured database using the provided URI in the SQLAlchemy format.
2. Critical configuration data, runtime information, and job logs are stored securely in the database.
3. Automatic maintenance processes optimize your database by managing data growth and cleaning up excess records.
4. For high-availability scenarios, you can configure a read-only database URI that serves both as a failover and as a method to offload read operations.
5. Database operations are logged according to your specified log level, providing appropriate visibility into database interactions.

### How to Use

Follow these steps to configure and use the Database feature:

1. **Choose a database engine:** Select from SQLite (default), PostgreSQL, MySQL/MariaDB, or Oracle based on your requirements.
2. **Configure the database URI:** Set the `DATABASE_URI` to connect to your primary database using the SQLAlchemy format.
3. **Optional read-only database:** For high-availability setups, configure a `DATABASE_URI_READONLY` as a fallback or for read operations.

### Configuration Settings

| Setting                  | Default                                   | Context | Multiple | Description                                                                                                           |
| ------------------------ | ----------------------------------------- | ------- | -------- | --------------------------------------------------------------------------------------------------------------------- |
| `DATABASE_URI`                    | `sqlite:////var/lib/bunkerweb/db.sqlite3` | global  | no       | **Database URI:** The primary database connection string in the SQLAlchemy format.                                                                                          |
| `DATABASE_URI_READONLY`           |                                           | global  | no       | **Read-Only Database URI:** Optional database for read-only operations or as a failover if the main database is down.                                                       |
| `DATABASE_LOG_LEVEL`              | `warning`                                 | global  | no       | **Log Level:** The verbosity level for database logs. Options: `debug`, `info`, `warn`, `warning`, or `error`.                                                              |
| `DATABASE_MAX_JOBS_RUNS`          | `10000`                                   | global  | no       | **Maximum Job Runs:** The maximum number of job execution records to retain in the database before automatic cleanup.                                                       |
| `DATABASE_MAX_SESSION_AGE_DAYS` | `14d`                                     | global  | no       | **Session Retention:** The maximum age (in days) for UI user sessions before they are purged automatically. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is days. |
| `DATABASE_POOL_SIZE`              | `40`                                      | global  | no       | **Pool Size:** The number of connections to keep in the database connection pool.                                                                                            |
| `DATABASE_POOL_MAX_OVERFLOW`      | `20`                                      | global  | no       | **Pool Max Overflow:** The maximum number of connections to create above the pool size. Set to `-1` for unlimited overflow.                                                  |
| `DATABASE_POOL_TIMEOUT`  | `5s`                                      | global  | no       | **Pool Timeout:** The number of seconds to wait before giving up on getting a connection from the pool. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `DATABASE_POOL_RECYCLE`  | `30m`                                     | global  | no       | **Pool Recycle:** The number of seconds after which a connection is automatically recycled. Set to `-1` to disable. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `DATABASE_POOL_PRE_PING`          | `yes`                                     | global  | no       | **Pool Pre-Ping:** Whether to test connections for liveness upon each checkout from the pool.                                                                                |
| `DATABASE_POOL_RESET_ON_RETURN`   |                                           | global  | no       | **Pool Reset on Return:** How connections are reset when returned to the pool. Empty for auto (`none` for MySQL/MariaDB, `rollback` for others). Options: `rollback`, `commit`, `none`. |
| `DATABASE_RETRY_TIMEOUT` | `1m`                                      | global  | no       | **Retry Timeout:** The maximum number of seconds to wait for the database to be available on startup. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `DATABASE_CONNECT_TIMEOUT` | `10s` | global  | no       | **Connect Timeout:** The maximum time to wait when opening a connection to a MySQL, MariaDB or PostgreSQL server. It must be greater than `0`: the drivers cannot run without one, and `0` falls back to the default with a warning. A timeout set in the `DATABASE_URI` query string takes precedence. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `DATABASE_READ_TIMEOUT` | `5m` | global  | no       | **Read Timeout:** The maximum time to wait for a MySQL or MariaDB server to answer or accept data before the call fails, so a vanished peer cannot block forever. PostgreSQL relies on TCP keepalives instead. `0` disables it. A timeout set in the `DATABASE_URI` query string takes precedence. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `DATABASE_REQUEST_RETRY_ATTEMPTS` | `2`                                       | global  | no       | **Request Retry Attempts:** The number of retry attempts for transient database errors during operations.                                                                    |
| `DATABASE_REQUEST_RETRY_DELAY` | `250ms`                                   | global  | no       | **Request Retry Delay:** The delay in seconds between retry attempts for transient database errors. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |

!!! tip "Database Selection"
    - **SQLite** (default): Ideal for single-node deployments or testing environments due to its simplicity and file-based nature.
    - **PostgreSQL**: Recommended for production environments with multiple BunkerWeb instances due to its robustness and concurrency support.
    - **MySQL/MariaDB**: A good alternative to PostgreSQL with similar production-grade capabilities.
    - **Oracle**: Suitable for enterprise environments where Oracle is already the standard database platform.

!!! info "SQLAlchemy URI Format"
    The database URI follows the SQLAlchemy format:

    - SQLite: `sqlite:////path/to/database.sqlite3`
    - PostgreSQL: `postgresql://username:password@hostname:port/database`
    - MySQL/MariaDB: `mysql://username:password@hostname:port/database` or `mariadb://username:password@hostname:port/database`
    - Oracle: `oracle://username:password@hostname:port/database`

!!! warning "Database Maintenance"
    The plugin automatically runs daily maintenance jobs:

    - **Cleanup Excess Job Runs:** Purges job execution history beyond the `DATABASE_MAX_JOBS_RUNS` limit.
    - **Cleanup Expired UI Sessions:** Removes UI user sessions older than `DATABASE_MAX_SESSION_AGE_DAYS`.

    Together, these jobs prevent unbounded database growth while preserving useful operational history.

!!! info "Worker and database outages"
    Each worker process connects to the primary database, with write access, before it takes a job. While that database cannot be reached or refuses writes, starting processes keep trying, and jobs stay queued until it answers again. `DATABASE_RETRY_TIMEOUT` does not limit this wait, and a starting process does not use `DATABASE_URI_READONLY`. A process that was already connected when the outage began can still take one job, which may then be skipped until its next schedule.

    The database user must be allowed to create and drop tables. Without these rights, a starting worker process treats the database as read-only and takes no job. Once you grant them, the worker picks up the queued jobs without a restart.

## DNSBL

STREAM support :white_check_mark:

The DNSBL (Domain Name System Blacklist) plugin provides protection against known malicious IP addresses by checking client IP addresses against external DNSBL servers. This feature helps guard your website against spam, botnets, and various types of cyber threats by leveraging community-maintained lists of problematic IP addresses.

**How it works:**

1. When a client connects to your website, BunkerWeb queries the DNSBL servers you have chosen using the DNS protocol.
2. The check is performed by sending a reverse DNS query to each DNSBL server with the client's IP address.
3. If any DNSBL server confirms that the client's IP address is listed as malicious, BunkerWeb will automatically ban the client, preventing potential threats from reaching your application.
4. Results are cached to improve performance for repeat visitors from the same IP address.
5. Lookups are performed efficiently using asynchronous queries to minimize impact on page load times.

### How to Use

Follow these steps to configure and use the DNSBL feature:

1. **Enable the feature:** The DNSBL feature is disabled by default. Set the `USE_DNSBL` setting to `yes` to enable it.
2. **Configure DNSBL servers:** Add the domain names of the DNSBL services you want to use to the `DNSBL_LIST` setting.
3. **Apply settings:** Once configured, BunkerWeb will automatically check incoming connections against the specified DNSBL servers.
4. **Monitor effectiveness:** Check the [web UI](web-ui.md) to see statistics on requests blocked by DNSBL checks.

### Configuration Settings

**General**

| Setting      | Default                                             | Context   | Multiple | Description                                                                 |
| ------------ | --------------------------------------------------- | --------- | -------- | --------------------------------------------------------------------------- |
| `USE_DNSBL`  | `no`                                                | multisite | no       | Enable DNSBL: set to `yes` to enable DNSBL checks for incoming connections. |
| `DNSBL_LIST` | `bl.blocklist.de sbl.spamhaus.org xbl.spamhaus.org` | multisite | no       | DNSBL servers: list of DNSBL server domains to check, separated by spaces.  |

**Ignore Lists**

| Setting                     | Default | Context   | Multiple | Description                                                                                                                               |
| --------------------------- | ------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `DNSBL_IGNORE_IP`           | ``      | multisite | yes      | Space-separated IPs/CIDRs to skip DNSBL checks for (whitelist).                                                                           |
| `DNSBL_IGNORE_HEADER_NAME`  |         | multisite | yes      | **Header name:** Name of a request header that makes the request bypass the DNSBL checks. Numbered pairs: `_NAME_1` goes with `_VALUE_1`. |
| `DNSBL_IGNORE_HEADER_VALUE` |         | multisite | yes      | **Header value:** PCRE regex the header value must match. Leave empty to match on the header being present, whatever it carries.          |
| `DNSBL_IGNORE_IP_URLS`      | ``      | multisite | yes      | Space-separated URLs providing IPs/CIDRs to skip. Supports `http(s)://` and `file://` schemes.                                            |

!!! warning "A header rule is a shared secret"
    Any client can send a header, so a header rule is a bearer token, not a network control. Serve it over HTTPS only, anchor the regex with `^` and `$` (the match is not anchored by default, so `abc` also matches `xabcx`), and rotate the value. When BunkerWeb sits behind a proxy, that proxy must overwrite any client-supplied copy of the header. These rules are HTTP only: a stream service carries no request headers, so nothing matches there.

!!! tip "Choosing DNSBL Servers"
    Choose reputable DNSBL providers to minimize false positives. The default list includes well-established services that are suitable for most websites:

    - **bl.blocklist.de:** Lists IPs that have been detected attacking other servers.
    - **sbl.spamhaus.org:** Focuses on spam sources and other malicious activities.
    - **xbl.spamhaus.org:** Targets infected systems, such as compromised machines or open proxies.

!!! info "How DNSBL Works"
    DNSBL servers work by responding to specially formatted DNS queries. When BunkerWeb checks an IP address, it reverses the IP and appends the DNSBL domain name. If the resulting DNS query returns a "success" response, the IP is considered blacklisted.

!!! warning "Performance Considerations"
    While BunkerWeb optimizes DNSBL lookups for performance, adding a large number of DNSBL servers could potentially impact response times. Start with a few reputable DNSBL servers and monitor performance before adding more.

### Example Configurations

=== "Basic Configuration"

    A simple configuration using the default DNSBL servers:

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "bl.blocklist.de sbl.spamhaus.org xbl.spamhaus.org"
    ```

=== "Minimal Configuration"

    A minimal configuration focusing on the most reliable DNSBL services:

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    ```

    This configuration uses only:

    - **zen.spamhaus.org**: Spamhaus' combined list is often considered sufficient as a standalone solution due to its wide coverage and reputation for accuracy. It combines the SBL, XBL, and PBL lists in a single query, making it efficient and comprehensive.

=== "Excluding Trusted IPs"

    You can exclude specific clients from DNSBL checks using static values and/or remote files:

    - `DNSBL_IGNORE_IP`: Add space-separated IPs and CIDR ranges. Example: `192.0.2.10 203.0.113.0/24 2001:db8::/32`.
    - `DNSBL_IGNORE_IP_URLS`: Provide URLs whose contents list one IP/CIDR per line. Comments starting with `#` or `;` are ignored. Duplicate entries are de-duplicated.

    When an incoming client IP matches the ignore list, BunkerWeb skips DNSBL lookups and caches the result as “ok” for faster subsequent requests.

=== "Using Remote URLs"

    The `dnsbl-download` job downloads and caches ignore IPs hourly:

    - Protocols: `https://`, `http://`, and local `file://` paths.
    - Per-URL cache with checksum prevents redundant downloads (1-hour grace).
    - Per-service merged file: `/var/cache/bunkerweb/dnsbl/<service>/IGNORE_IP.list`.
    - Loaded at startup and merged with `DNSBL_IGNORE_IP`.

    Example combining static and URL sources:

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    DNSBL_IGNORE_IP: "10.0.0.0/8 192.168.0.0/16 2001:db8::/32"
    DNSBL_IGNORE_IP_URLS: "https://example.com/allow-cidrs.txt file:///etc/bunkerweb/dnsbl/ignore.txt"
    ```

=== "Using Local Files"

    Load ignore IPs from local files using `file://` URLs:

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    DNSBL_IGNORE_IP_URLS: "file:///etc/bunkerweb/dnsbl/ignore.txt file:///opt/data/allow-cidrs.txt"
    ```

## Easy Resolve <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/45vX0WJqjxo' title='Easy Resolve' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

For a more detailed guide, see the [advanced usages](advanced.md#easy-resolve-pro) documentation.

STREAM support :x:

Provides a simpler way to fix false positives in reports.

## Errors

STREAM support :x:

The Errors plugin provides customizable error handling for your website, letting you configure how HTTP error responses appear to users. This feature helps you present user-friendly, branded error pages that enhance the user experience during error scenarios, rather than displaying default server error pages, which can seem technical and confusing to visitors.

**How it works:**

1. When a client encounters an HTTP error (for example, 400, 404, or 500), BunkerWeb intercepts the error response.
2. Instead of showing the default error page, BunkerWeb displays a custom, professionally designed error page.
3. Error pages are fully customizable through your configuration, allowing you to specify custom pages for specific error codes. **Custom error page files must be placed in the directory defined by the `ROOT_FOLDER` setting (see the Miscellaneous plugin documentation).**
   - By default, `ROOT_FOLDER` is `/var/www/html/{server_name}` (where `{server_name}` is replaced by the actual server name).
   - In multisite mode, each site can have its own `ROOT_FOLDER`, so custom error pages must be placed in the corresponding directory for each site.
4. The default error pages provide clear explanations, helping users understand what went wrong and what they can do next.

### How to Use

Follow these steps to configure and use the Errors feature:

1. **Define custom error pages:** Specify which HTTP error codes should use custom error pages using the `ERRORS` setting. The custom error page files must be located in the folder specified by the `ROOT_FOLDER` setting for the site. In multisite mode, this means each site/server can have its own folder for custom error pages.
2. **Configure your error pages:** For each error code, you can use the default BunkerWeb error page or provide your own custom HTML page (placed in the appropriate `ROOT_FOLDER`).
3. **Set intercepted error codes:** Select which error codes should always be handled by BunkerWeb with the `INTERCEPTED_ERROR_CODES` setting.
4. **Let BunkerWeb handle the rest:** Once configured, error handling occurs automatically for all specified error codes.

### Configuration Settings

| Setting                   | Default                                           | Context   | Multiple | Description                                                                                                                                 |
| ------------------------- | ------------------------------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `ERRORS`                  |                                                   | multisite | no       | **Custom Error Pages:** Map specific error codes to custom HTML files using the format `ERROR_CODE=/path/to/file.html`.                     |
| `INTERCEPTED_ERROR_CODES` | `400 401 403 404 405 413 429 500 501 502 503 504` | multisite | no       | **Intercepted Errors:** List of HTTP error codes that BunkerWeb should handle with its default error page when no custom page is specified. |

!!! tip "Error Page Design"
    The default BunkerWeb error pages are designed to be informative, user-friendly, and professional in appearance. They include:

    - Clear error descriptions
    - Information about what might have caused the error
    - Suggested actions for users to resolve the issue
    - Visual indicators that help users understand whether the issue is on the client or the server side

!!! info "Error Types"
    Error codes are categorized by type:

    - **4xx errors (client-side):** These indicate issues with the client's request, such as attempting to access non-existent pages or lacking proper authentication.
    - **5xx errors (server-side):** These indicate issues with the server's ability to fulfill a valid request, such as internal server errors or temporary unavailability.

### Example Configurations

=== "Default Error Handling"

    Let BunkerWeb handle common error codes with its default error pages:

    ```yaml
    INTERCEPTED_ERROR_CODES: "400 401 403 404 405 413 429 500 501 502 503 504"
    ```

=== "Custom Error Pages"

    Use custom error pages for specific error codes:

    ```yaml
    ERRORS: "404=/custom/404.html 500=/custom/500.html"
    INTERCEPTED_ERROR_CODES: "400 401 403 404 405 413 429 500 501 502 503 504"
    ```

=== "Selective Error Handling"

    Only handle specific error codes with BunkerWeb:

    ```yaml
    INTERCEPTED_ERROR_CODES: "404 500"
    ```

### Keep upstream API error bodies

By default BunkerWeb replaces upstream 400 responses with its own error page, which can break JSON API or OIDC clients. To pass upstream errors through for one service, either remove the code from that service's list, for example `app.example.com_INTERCEPTED_ERROR_CODES=401 403 404 405 413 429 500 501 502 503 504` (keep the codes you still want), or set `app.example.com_REVERSE_PROXY_INTERCEPT_ERRORS=no` to pass every upstream error through. Errors generated by BunkerWeb itself (for example a WAF denial) are still handled by BunkerWeb.

To keep upstream errors for one location only, add a file that contains `proxy_intercept_errors off;` and list it in that location's `REVERSE_PROXY_INCLUDES` setting (for example `app.example.com_REVERSE_PROXY_INCLUDES=/opt/keep-errors.conf`, using the same numeric suffix as the location's `REVERSE_PROXY_HOST`). The file must exist inside the BunkerWeb containers. Other locations of the service keep intercepting errors.

## GeoIP

STREAM support :white_check_mark:

The GeoIP plugin owns the MaxMind-format databases (`.mmdb`) that BunkerWeb uses to resolve the **country**, **ASN** and optionally the **city** of every client IP. Those lookups feed the [Country](#country) plugin, blacklist and greylist ASN rules, the reports shown in the [web UI](web-ui.md), and the `$bw_country`, `$bw_asn_number`, `$bw_asn_org` and `$bw_city` log variables.

Out of the box no configuration is needed: the country and ASN databases come from the free [DB-IP Lite](https://db-ip.com/db/lite.php) editions, refreshed daily. You only need this plugin's settings when you want a **different provider** — a MaxMind subscription, or a database you supply yourself.

**How it works:**

1. Three daily jobs refresh the country, ASN and city databases.
2. Each job picks its source with a simple priority: your own file wins, then MaxMind, then DB-IP.
3. The downloaded file is unpacked, opened and checked to be the kind of database that was asked for.
4. If it differs from the cached copy, it is stored and shipped to every BunkerWeb instance, which reloads to pick it up.
5. A lookup that fails never blocks a request: the country becomes `unknown` and traffic is served normally.

### Source priority

There is no "source" setting to pick. The priority is simply which settings you filled in:

| Priority | Used when                                             | Source                                                     |
| -------- | ----------------------------------------------------- | ---------------------------------------------------------- |
| 1        | `GEOIP_<KIND>_MMDB` is set                            | Your own file or URL                                        |
| 2        | `MAXMIND_LICENSE_KEY` is set                          | MaxMind (GeoLite2 free, or your GeoIP2 subscription)        |
| 3        | Nothing is set                                        | DB-IP Lite (the default)                                    |

Setting `MAXMIND_LICENSE_KEY` switches **all three** databases to MaxMind. Mixing providers per database is not supported; use `GEOIP_<KIND>_MMDB` if you need one specific database to come from somewhere else.

### Configuration Settings

| Setting                 | Default | Context | Multiple | Description                                                                                                                            |
| ----------------------- | ------- | ------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| `MAXMIND_LICENSE_KEY`   |         | global  | no       | **MaxMind license key:** When set, the country, ASN and city databases are downloaded from MaxMind instead of DB-IP.                    |
| `MAXMIND_ACCOUNT_ID`    |         | global  | no       | **MaxMind account ID:** Optional but recommended: without it the deprecated key-only endpoint is used, which carries the key in the URL. |
| `GEOIP_CITY`            | `no`    | global  | no       | **City database:** Download the city database. Far bigger than the others (125 MB unpacked) and not bundled in the images.              |
| `GEOIP_COUNTRY_MMDB`    |         | global  | no       | **Custom country database:** Absolute path readable by the worker, or `http(s)` URL. Takes priority over MaxMind and DB-IP.             |
| `GEOIP_ASN_MMDB`        |         | global  | no       | **Custom ASN database:** Absolute path readable by the worker, or `http(s)` URL. Takes priority over MaxMind and DB-IP.                 |
| `GEOIP_CITY_MMDB`       |         | global  | no       | **Custom city database:** Absolute path readable by the worker, or `http(s)` URL. Takes priority over MaxMind and DB-IP.                |

!!! warning "The city database is big"
    DB-IP City Lite is a **59 MB download that unpacks to 125 MB**, against 7.8 MB for country and 9.2 MB for ASN. Unlike those two it is **not bundled in the images**: nothing is available until the first successful download, and a failed download simply leaves `$bw_city` empty.

    Because job caches are stored in the database and shipped to every instance, enabling it has real consequences:

    - On MariaDB and MySQL, raise `max_allowed_packet` above 125 MB or the job will fail (the default is 64 MB). The job says so explicitly in its logs when this happens.
    - The worker holds the database in memory while storing it, so raise `WORKER_MAX_MEMORY_KB` and the worker's container memory limit accordingly.
    - Every configuration change re-ships the cache to each instance, so plan for the bandwidth and the disk.

    MaxMind's `GeoLite2-City` is noticeably smaller if you have a license key.

!!! info "Getting a MaxMind license key"
    Create a free account on [maxmind.com](https://www.maxmind.com/en/geolite2/signup), then generate a license key **and** note your account ID. Both are shown in the account portal. GeoLite2 is updated twice a week, against once a month for DB-IP Lite.

    A newly created key can take a moment to become active; until it does, downloads fail with `401`.

!!! warning "Provide the account ID, not just the key"
    The account ID is optional only for backwards compatibility, and going without it is worse for two reasons:

    - MaxMind's key-only endpoint is **deprecated** and can be withdrawn.
    - It carries your license key **in the URL query string**, where it lands in the access logs of any forward proxy on the path. With an account ID the credentials travel in an `Authorization` header instead.

    BunkerWeb strips the key from its own logs either way, including from download error messages, but it cannot strip it from third-party logs.

!!! info "Using your own database"
    Any MaxMind-format `.mmdb` works, including the commercial GeoIP2 editions and internal databases, as long as it uses the standard field names (`country.iso_code`, `autonomous_system_number`, `autonomous_system_organization`, `city.names.en`).

    A local path must be readable by the **worker**, not by the BunkerWeb instances: the worker reads it once and distributes it. Plain `.mmdb`, `.mmdb.gz` and `.tar.gz` files are all accepted.

    The file is opened and its type checked **before** it is stored or sent anywhere, so pointing a setting at the wrong kind of database — or at something that is not a database at all — fails loudly instead of silently returning nothing.

    Prefer `https` for a URL. Geolocation drives allow and block decisions, so a database swapped in transit can make traffic appear to come from a country you allow.

### Example Configurations

=== "Default (DB-IP)"

    Nothing to configure. Country and ASN are refreshed daily from DB-IP Lite:

    ```yaml
    # no settings needed
    ```

=== "MaxMind GeoLite2"

    Switch every database to MaxMind:

    ```yaml
    MAXMIND_ACCOUNT_ID: "123456"
    MAXMIND_LICENSE_KEY: "your-license-key"
    ```

=== "Add City Data"

    Enable the city database on top of the default sources:

    ```yaml
    GEOIP_CITY: "yes"
    ```

=== "Own Database"

    Use a commercial database mounted into the worker, keeping DB-IP for the rest:

    ```yaml
    GEOIP_COUNTRY_MMDB: "/data/geoip/GeoIP2-Country.mmdb"
    ```

=== "Internal Mirror"

    Fetch every database from an internal HTTP mirror:

    ```yaml
    GEOIP_COUNTRY_MMDB: "https://mirror.example.com/geoip/country.mmdb"
    GEOIP_ASN_MMDB: "https://mirror.example.com/geoip/asn.mmdb"
    GEOIP_CITY: "yes"
    GEOIP_CITY_MMDB: "https://mirror.example.com/geoip/city.mmdb.gz"
    ```

### Licensing

- **DB-IP Lite** databases are published under the [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/) license and require attribution to DB-IP.com.
- **GeoLite2** databases are covered by MaxMind's end user license agreement, which you accept when you create your key. BunkerWeb never redistributes them: they are downloaded with your own credentials, which is why no MaxMind database ships inside the images.

## Greylist

STREAM support :warning:

The Greylist plugin provides a flexible security approach that allows visitors access while still maintaining essential security features.

Unlike traditional [blacklist](#blacklist)/[whitelist](#whitelist) approaches—that completely block or allow access—greylisting creates a middle ground by granting access to certain visitors while still subjecting them to security checks.

**How it works:**

1. You define criteria for visitors to be greylisted (*IP addresses, networks, rDNS, ASN, User-Agent, or URI patterns*).
2. When a visitor matches any of these criteria, they are granted access to your site while the other security features remain active.
3. If a visitor does not match any greylist criteria, their access is denied.
4. Greylist data can be automatically updated from external sources on a regular schedule.

### How to Use

Follow these steps to configure and use the Greylist feature:

1. **Enable the feature:** The Greylist feature is disabled by default. Set the `USE_GREYLIST` setting to `yes` to enable it.
2. **Configure greylist rules:** Define which IPs, networks, rDNS patterns, ASNs, User-Agents, or URIs should be greylisted.
3. **Add external sources:** Optionally, configure URLs for automatically downloading and updating greylist data.
4. **Monitor access:** Check the [web UI](web-ui.md) to see which visitors are being allowed or denied.

!!! tip "Access Control Behavior"
    When the greylist feature is enabled with the `USE_GREYLIST` setting set to `yes`:

    1. **Greylisted visitors:** Are allowed access but are still subject to all security checks.
    2. **Non-greylisted visitors:** Are completely denied access.

!!! info "stream mode"
    When using stream mode, only IP, rDNS, and ASN checks are performed.

### Configuration Settings

**General**

| Setting        | Default | Context   | Multiple | Description                                              |
| -------------- | ------- | --------- | -------- | -------------------------------------------------------- |
| `USE_GREYLIST` | `no`    | multisite | no       | **Enable Greylist:** Set to `yes` to enable greylisting. |
| `GREYLIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | no | **URL refresh interval:** Minimum cache age before downloading again. Accepts bare seconds or time suffixes (`ms`, `s`, `m`, `h`, `d`, `w`, `M`, `y`). |

=== "IP Address"
    **What this does:** Greylist visitors based on their IP address or network. These visitors gain access but remain subject to security checks.

    | Setting            | Default | Context   | Multiple | Description                                                                                              |
    | ------------------ | ------- | --------- | -------- | -------------------------------------------------------------------------------------------------------- |
    | `GREYLIST_IP`      |         | multisite | no       | **IP Greylist:** List of IP addresses or networks (in CIDR notation) to greylist, separated by spaces.   |
    | `GREYLIST_IP_URLS` |         | multisite | no       | **IP Greylist URLs:** List of URLs containing IP addresses or networks to greylist, separated by spaces. |
    !!! info "List formats"
        URL lists can hold one entry per line (lines starting with `#` or `;` are comments, and only the first word of a line is read), CSV, a JSON document, or JSON lines. In IP lists, commas also separate fields, and JSON lists keep every string that is an IP or network. Add a fragment to keep only part of a JSON list: `#key` keeps the values under `key`, `#key=value` keeps the objects whose `key` equals or contains `value`, and `&` combines terms. Example: `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. A URL with a fragment keeps only what the fragment selects, so it keeps nothing if the list is not JSON.


=== "Reverse DNS"
    **What this does:** Greylist visitors based on their domain name (in reverse). Useful for allowing conditional access to visitors from specific organizations or networks.

    | Setting                | Default | Context   | Multiple | Description                                                                                            |
    | ---------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------ |
    | `GREYLIST_RDNS`        |         | multisite | no       | **rDNS Greylist:** List of reverse DNS suffixes to greylist, separated by spaces.                      |
    | `GREYLIST_RDNS_GLOBAL` | `yes`   | multisite | no       | **rDNS Global Only:** Only perform rDNS greylist checks on global IP addresses when set to `yes`.      |
    | `GREYLIST_RDNS_URLS`   |         | multisite | no       | **rDNS Greylist URLs:** List of URLs containing reverse DNS suffixes to greylist, separated by spaces. |

    !!! info "Forward-confirmed reverse DNS (FCrDNS)"
        `GREYLIST_RDNS` suffixes are forward-confirmed: the matching PTR hostname is resolved back to an IP and the greylist grant only applies when it matches the client IP. A PTR that cannot be forward-confirmed is treated as a possible spoof and access is not granted. This prevents an attacker who controls their own PTR record from setting it to a greylisted suffix to gain access.

=== "ASN"
    **What this does:** Greylist visitors from specific network providers using Autonomous System Numbers. ASNs identify which provider or organization an IP belongs to.

    | Setting             | Default | Context   | Multiple | Description                                                                           |
    | ------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------- |
    | `GREYLIST_ASN`      |         | multisite | no       | **ASN Greylist:** List of Autonomous System Numbers to greylist, separated by spaces. |
    | `GREYLIST_ASN_URLS` |         | multisite | no       | **ASN Greylist URLs:** List of URLs containing ASNs to greylist, separated by spaces. |

=== "User Agent"
    **What this does:** Greylist visitors based on the browser or tool they claim to be using. This allows controlled access for specific tools while maintaining security checks.

    | Setting                    | Default | Context   | Multiple | Description                                                                                         |
    | -------------------------- | ------- | --------- | -------- | --------------------------------------------------------------------------------------------------- |
    | `GREYLIST_USER_AGENT`      |         | multisite | no       | **User-Agent Greylist:** List of User-Agent patterns (PCRE regex) to greylist, separated by spaces. |
    | `GREYLIST_USER_AGENT_URLS` |         | multisite | no       | **User-Agent Greylist URLs:** List of URLs containing User-Agent patterns to greylist.              |

=== "URI"
    **What this does:** Greylist requests to specific URLs on your site. This allows conditional access to certain endpoints while maintaining security checks.

    | Setting             | Default | Context   | Multiple | Description                                                                                   |
    | ------------------- | ------- | --------- | -------- | --------------------------------------------------------------------------------------------- |
    | `GREYLIST_URI`      |         | multisite | no       | **URI Greylist:** List of URI patterns (PCRE regex) to greylist, separated by spaces.         |
    | `GREYLIST_URI_URLS` |         | multisite | no       | **URI Greylist URLs:** List of URLs containing URI patterns to greylist, separated by spaces. |

=== "Composite rules (AND)"
    **What this does:** require several criteria *at once*. Each flat list above is an OR — any single one matching is enough to greylist a visitor. A rule is an AND: it greylists only a visitor that matches every one of its terms.

    | Setting | Default | Context | Multiple | Description |
    | ------- | ------- | ------- | -------- | ----------- |
    | `GREYLIST_RULE` |  | multisite | yes | **Greylist rule:** Terms joined with ` AND `; every one must match. |

    A rule is a list of terms separated by the literal ` AND ` — uppercase, one space on each
    side. Every term must match for the rule to match:

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` is accepted as an alias of `ua`. A `<value>` may be a resource-group token such
    as `@office`, resolved against that term's kind. Rules are declared with the usual
    numeric-suffix form: `GREYLIST_RULE_1`, `GREYLIST_RULE_2`, and so on.

    ```yaml
    USE_GREYLIST: "yes"
    # a partner's crawler, but only when it comes from the partner's own network
    GREYLIST_RULE_1: "ip:203.0.113.0/24 AND ua:^PartnerCrawler"
    # everything from one ASN, except its scanners
    GREYLIST_RULE_2: "asn:12345 AND NOT ua:(?:nmap|masscan)"
    # a country plus a path, using a resource group for the country list
    GREYLIST_RULE_3: "country:@internal-markets AND uri:^/api/v1/"
    ```

    !!! warning "OR between rules, AND inside one"
        This is the distinction readers get wrong. **Rules are OR'd** — with each other and with
        the flat lists above: a visitor matching `GREYLIST_IP`, or any single rule, is greylisted.
        **Terms inside one rule are AND'd**: the rule above greylists nobody unless every one of its
        terms matches. Two criteria written as two rules is an OR; the same two written as two
        terms of one rule is an AND.

    !!! info "Limits"
        * A term whose subject the request cannot supply is **unknown**, and a rule holding an
          unknown term never matches — `NOT` does not rescue it. `ua:` and `uri:` are always
          unknown in stream mode, and a `ua:` term is unknown on a request that sends no
          `User-Agent` header. A failed lookup (no GeoIP database, a resolver error) is unknown
          too; a private client IP is **not** — it definitely has no ASN and its country is
          `local`, so `NOT asn:…` legitimately matches it.
        * A rule containing a `ua:` or `uri:` term therefore cannot match in a stream service.
          It is not refused — the same service configuration may serve HTTP too — but a warning
          naming the rule is logged when the configuration loads, so it is never *silently* dead.
        * A rule made only of `NOT` terms is valid but matches almost every request. Same
          warning channel.
        * There is no escaping syntax. Because ` AND ` is the separator, a `ua:` or `uri:` regex
          may not contain " and " in any casing; such a rule is refused when it is saved.
        * An `rdns:` term is forward-confirmed, exactly like the flat `GREYLIST_RDNS` pass: the
          matching PTR hostname is resolved back and the term is only true when it resolves to
          the client IP.

=== "Header"
    **What this does:** Greylists requests carrying a given request header, matched by name and, optionally, by a PCRE regex on its value.

    | Setting                 | Default | Context   | Multiple | Description                                                                                                                      |
    | ----------------------- | ------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------- |
    | `GREYLIST_HEADER_NAME`  |         | multisite | yes      | **Header name:** Name of a request header that makes the request be greylisted. Numbered pairs: `_NAME_1` goes with `_VALUE_1`.  |
    | `GREYLIST_HEADER_VALUE` |         | multisite | yes      | **Header value:** PCRE regex the header value must match. Leave empty to match on the header being present, whatever it carries. |

    !!! warning "A header rule is a shared secret"
        Any client can send a header, so a header rule is a bearer token, not a network control. Serve it over HTTPS only, anchor the regex with `^` and `$` (the match is not anchored by default, so `abc` also matches `xabcx`), and rotate the value. When BunkerWeb sits behind a proxy, that proxy must overwrite any client-supplied copy of the header. These rules are HTTP only: a stream service carries no request headers, so nothing matches there.

!!! info "URL Format Support"
    All `*_URLS` settings support HTTP/HTTPS URLs as well as local file paths using the `file:///` prefix. Basic authentication is supported using the `http://user:pass@url` format.

!!! tip "Regular Updates"
    The job runs hourly. `GREYLIST_URLS_REFRESH_INTERVAL` sets the minimum age of a cached URL before downloading again (default: `1h`). Use `24h` for providers allowing at most one download per day, or `0` to download on every job run. Fresh caches and failed downloads keep their last valid entries. Within this plugin, URL caches are shared across services: the shortest interval can trigger a download, so use the same interval on every service sharing a provider-limited URL.


### Example Configurations

=== "Basic Configuration"

    A simple configuration that applies greylisting to a company's internal network and crawler:

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_IP: "192.168.1.0/24 10.0.0.0/8"
    GREYLIST_USER_AGENT: "(?:\b)CompanyCrawler(?:\b)"
    ```

=== "Advanced Configuration"

    A more comprehensive configuration with multiple greylist criteria:

    ```yaml
    USE_GREYLIST: "yes"

    # Company assets and approved crawlers
    GREYLIST_IP: "192.168.1.0/24 203.0.113.0/24"
    GREYLIST_RDNS: ".company.com .partner-company.org"
    GREYLIST_ASN: "12345 67890"  # Company and partner ASNs
    GREYLIST_USER_AGENT: "(?:\b)GoodBot(?:\b) (?:\b)PartnerCrawler(?:\b)"
    GREYLIST_URI: "^/api/v1/"

    # External trusted sources
    GREYLIST_IP_URLS: "https://example.com/trusted-networks.txt"
    GREYLIST_USER_AGENT_URLS: "https://example.com/trusted-crawlers.txt"
    ```

=== "Using Local Files"

    Configuration using local files for greylists:

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_IP_URLS: "file:///path/to/ip-greylist.txt"
    GREYLIST_RDNS_URLS: "file:///path/to/rdns-greylist.txt"
    GREYLIST_ASN_URLS: "file:///path/to/asn-greylist.txt"
    GREYLIST_USER_AGENT_URLS: "file:///path/to/user-agent-greylist.txt"
    GREYLIST_URI_URLS: "file:///path/to/uri-greylist.txt"
    ```

=== "Selective API Access"

    A configuration allowing access to specific API endpoints:

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_URI: "^/api/v1/public/ ^/api/v1/status"
    GREYLIST_IP: "203.0.113.0/24"  # External partner network
    ```

### Working with local list files

The `*_URLS` settings provided by the whitelist, greylist, and blacklist plugins all use the same downloader. When you reference a `file:///` URL:

- The path is resolved inside the **scheduler** container (for Docker deployments this is typically `bunkerweb-scheduler`). Mount the files there and ensure they are readable by the scheduler user.
- Each file is plain text encoded in UTF-8 with one entry per line. Empty lines are ignored and comment lines must begin with `#` or `;`. `//` comments are not supported.
- Expected value per list type:
  - **IP lists** accept IPv4/IPv6 addresses or CIDR networks (for example `192.0.2.10` or `2001:db8::/48`).
  - **rDNS lists** expect a suffix without spaces (for example `.search.msn.com`). Values are normalised to lowercase automatically.
  - **ASN lists** may contain just the number (`32934`) or the number prefixed with `AS` (`AS15169`).
  - **User-Agent lists** are treated as PCRE patterns and the whole line is preserved (including spaces). Keep comments on their own line so they are not interpreted as part of the pattern.
  - **URI lists** must start with `/` and may use PCRE tokens such as `^` or `$`.

Example files that match the expected format:

```text
# /etc/bunkerweb/lists/ip-greylist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-greylist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## gRPC

STREAM support :x:

The gRPC plugin lets BunkerWeb proxy gRPC services through HTTP/2 using `grpc_pass`. It is designed for multisite setups where each virtual host can expose one or more gRPC backends under specific paths.

!!! example "Experimental feature"
    This feature is not production-ready. Feel free to test it and report us any bug using [issues](https://github.com/bunkerity/bunkerweb/issues) in the GitHub repository.

**How it works:**

1. A client sends an HTTP/2 request to BunkerWeb.
2. The gRPC plugin matches a configured `location` (`GRPC_URL`) and forwards the request to the configured upstream (`GRPC_HOST`) with `grpc_pass`.
3. BunkerWeb adds forwarding headers and applies timeout / upstream retry settings.
4. The upstream gRPC server replies and BunkerWeb relays the response back to the client.

### How to Use

1. **Enable the feature:** Set `USE_GRPC` to `yes`.
2. **Configure upstream(s):** Set at least `GRPC_HOST` (and optionally `GRPC_HOST_2`, `GRPC_HOST_3`, ...).
3. **Map path(s):** Set `GRPC_URL` for each upstream (and matching suffixed values for multiple entries).
4. **Tune behavior:** Configure timeouts, retries, headers, and TLS SNI options if needed.

!!! info "Changing a backend address without a reload"
    Changing only the address or port in `GRPC_HOST` can [take effect without an NGINX reload](concepts.md#applying-a-change). It does not apply to a value that holds an NGINX variable or a backslash. Cached DNS answers remain valid until they expire. A request that NGINX redirects internally during the change may reach the new backend. Changes to the scheme, the path, an upstream pool or TLS settings still reload when they change the generated configuration.

!!! tip "Reusable pools of gRPC backends"
    A `GRPC_HOST` points at a single backend. To balance across several backends, or to share the same backends between services, declare a **gRPC upstream pool** on the **Upstreams** page (or through the `/upstreams` API) and attach it to a service at a path — BunkerWeb then writes `grpc://<pool>` into the matching `GRPC_HOST` for you. Note that gRPC and reverse-proxy locations share one path namespace on a service: the same path cannot be claimed twice, whichever plugin serves it. See the *Reusable Upstreams* section of the Reverse Proxy documentation.

!!! tip "Mutual TLS with the gRPC backend"
    gRPC has its own upstream identity, independent of the reverse proxy. For TLS upstreams, use `grpcs://` and configure `GRPC_SSL_SNI` and `GRPC_SSL_SNI_NAME` as needed. To verify the upstream certificate, set `GRPC_SSL_VERIFY=yes` and supply a PEM CA bundle using `GRPC_SSL_TRUSTED_CERTIFICATE` or `_DATA`, selecting the source with `_PRIORITY` (`file` or `data`). `GRPC_SSL_VERIFY_DEPTH` defaults to `1`. No CA bundle is selected automatically: without a cached CA, the generated configuration disables verification and includes a comment explaining how to configure it. A CRL is optional (`GRPC_SSL_CRL` or `_DATA`) and is applied only when verification and a cached CA are present. `GRPC_SSL_PROTOCOLS` and `GRPC_SSL_CIPHERS` leave NGINX defaults unchanged when empty.

    For mutual TLS, set `GRPC_SSL_CLIENT_CERT` and `GRPC_SSL_CLIENT_KEY`, or their `_DATA` variants; `GRPC_SSL_CLIENT_CERT_PRIORITY` selects file paths or data for the pair. Both halves must be valid and match — BunkerWeb checks that the upstream client certificate matches its key; temporary file-read failures keep cached TLS material and report a job failure, while cleared settings or invalid material remove the affected cache. This identity belongs to gRPC; reverse proxy and stream use `REVERSE_PROXY_SSL_CLIENT_*` independently. The shared `trusted-cert` job caches the gRPC CA, CRL, and client pair in the reverseproxy cache directory and triggers configuration regeneration when material changes. There is no separate gRPC certificate job. TLS settings apply to the whole service, including attached upstream pools; they are not per-location settings. See *Mutual TLS with the upstream* in the Reverse Proxy documentation.

### Configuration Settings

| Setting                                 | Default | Context   | Multiple | Description                                                                                                                                |
| ---------------------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_GRPC`                              | `no`    | multisite | no       | **Enable gRPC:** Set to `yes` to enable gRPC proxying.                                                                                    |
| `GRPC_HOST`                             |         | multisite | yes      | **gRPC Upstream:** Value used by `grpc_pass` (for example `grpc://service:50051` or `grpcs://...`).                                       |
| `GRPC_URL`                              | `/`     | multisite | yes      | **Location URL:** Path that will be proxied to the gRPC upstream. A value starting with `^` or ending with `$` is treated as a regex location. Optionally prefix with `~`, `~*`, `=` or `^~` followed by one space to set the nginx location modifier explicitly; no spaces, `;`, `{` or `}` are allowed elsewhere in the value. |
| `GRPC_CUSTOM_HOST`                      |         | multisite | no       | **Custom Host Header:** Overrides `Host` header sent upstream.                                                                            |
| `GRPC_HEADERS`                          |         | multisite | yes      | **Upstream Headers:** Semicolon-separated `grpc_set_header` values; matching generated headers are replaced case-insensitively.           |
| `GRPC_HIDE_HEADERS`                     |         | multisite | yes      | **Hidden Response Headers:** Space-separated list of `grpc_hide_header` values.                                                           |
| `GRPC_HEADERS_CLIENT`                   |         | multisite | yes      | **Client Response Headers:** Semicolon-separated list of `add_header` values sent to the client.                                          |
| `GRPC_PASS_HEADERS`                     |         | multisite | yes      | **Passed Response Headers:** Space-separated list of `grpc_pass_header` values, to forward headers NGINX hides by default.                |
| `GRPC_IGNORE_HEADERS`                   |         | multisite | yes      | **Ignored Response Headers:** Space-separated list of `grpc_ignore_headers` values, to stop NGINX processing them.                        |
| `GRPC_UNDERSCORES_IN_HEADERS`           | `no`    | multisite | no       | **Allow Underscores in Headers:** Enables/disables `underscores_in_headers`. Shared server-wide with the reverse proxy and misc plugins: any service enabling it for one location enables it for the whole service. |
| `GRPC_INTERCEPT_ERRORS`                 | `yes`   | multisite | no       | **Intercept Errors:** Enables/disables `grpc_intercept_errors`.                                                                           |
| `GRPC_BUFFER_SIZE`                      |         | multisite | yes      | **Buffer Size:** Value for `grpc_buffer_size` (buffer used to read the upstream response).                                                |
| `GRPC_CONNECT_TIMEOUT`                  | `60s`   | multisite | yes      | **Connect Timeout:** Timeout for establishing connection to upstream.                                                                     |
| `GRPC_READ_TIMEOUT`                     | `60s`   | multisite | yes      | **Read Timeout:** Timeout for reading from upstream.                                                                                      |
| `GRPC_SEND_TIMEOUT`                     | `60s`   | multisite | yes      | **Send Timeout:** Timeout for sending to upstream.                                                                                        |
| `GRPC_SOCKET_KEEPALIVE`                 | `off`   | multisite | yes      | **Socket Keepalive:** Enables/disables upstream socket keepalive.                                                                         |
| `GRPC_SSL_SNI`                          | `no`    | multisite | no       | **SSL SNI:** Enables/disables SNI for TLS upstreams.                                                                                      |
| `GRPC_SSL_SNI_NAME`                     |         | multisite | no       | **SSL SNI Name:** SNI name to send when `GRPC_SSL_SNI=yes`.                                                                               |
| `GRPC_SSL_VERIFY`                       | `no`    | multisite | no       | **SSL Verify:** Enables/disables verification of the gRPC upstream certificate.                                                           |
| `GRPC_SSL_TRUSTED_CERTIFICATE_PRIORITY` | `file`  | multisite | no       | **Trusted Certificate Priority:** Source of the CA bundle, `file` or `data`.                                                              |
| `GRPC_SSL_TRUSTED_CERTIFICATE`          |         | multisite | no       | **Trusted Certificate Path:** Path to a PEM CA bundle readable by the scheduler (priority `file`).                                        |
| `GRPC_SSL_TRUSTED_CERTIFICATE_DATA`     |         | multisite | no       | **Trusted Certificate Data:** CA bundle as base64 or plaintext PEM (priority `data`).                                                     |
| `GRPC_SSL_VERIFY_DEPTH`                 | `1`     | multisite | no       | **SSL Verify Depth:** Verification depth in the upstream certificate chain.                                                               |
| `GRPC_SSL_CLIENT_CERT_PRIORITY`         | `file`  | multisite | no       | **Client Certificate Priority:** Source of the client certificate and key, `file` or `data`.                                              |
| `GRPC_SSL_CLIENT_CERT`                  |         | multisite | no       | **Client Certificate Path:** PEM client certificate presented to the upstream for mutual TLS (priority `file`).                           |
| `GRPC_SSL_CLIENT_CERT_DATA`             |         | multisite | no       | **Client Certificate Data:** Client certificate as base64 or plaintext PEM (priority `data`).                                             |
| `GRPC_SSL_CLIENT_KEY`                   |         | multisite | no       | **Client Key Path:** PEM private key matching the client certificate (priority `file`). It must not be encrypted.                         |
| `GRPC_SSL_CLIENT_KEY_DATA`              |         | multisite | no       | **Client Key Data:** Client private key as base64 or plaintext PEM (priority `data`).                                                     |
| `GRPC_SSL_CRL`                          |         | multisite | no       | **CRL Path:** PEM revocation list applied when verifying the upstream; only applied when `GRPC_SSL_VERIFY=yes`. Takes precedence over the CRL data setting; a set but missing path is an error and the data setting is not used as a fallback. |
| `GRPC_SSL_CRL_DATA`                     |         | multisite | no       | **CRL Data:** Revocation list as base64 or plaintext PEM. Used only when the CRL path is empty.                                           |
| `GRPC_SSL_PROTOCOLS`                    |         | multisite | no       | **Upstream SSL Protocols:** TLS versions offered to the upstream. Empty keeps the NGINX default.                                          |
| `GRPC_SSL_CIPHERS`                      |         | multisite | no       | **Upstream SSL Ciphers:** Cipher suite string offered to the upstream. Empty keeps the NGINX default.                                     |
| `GRPC_NEXT_UPSTREAM`                    |         | multisite | yes      | **Next Upstream Conditions:** Value for `grpc_next_upstream`.                                                                             |
| `GRPC_NEXT_UPSTREAM_TIMEOUT`            |         | multisite | yes      | **Next Upstream Timeout:** Value for `grpc_next_upstream_timeout`.                                                                        |
| `GRPC_NEXT_UPSTREAM_TRIES`              |         | multisite | yes      | **Next Upstream Tries:** Value for `grpc_next_upstream_tries`.                                                                            |
| `GRPC_AUTH_REQUEST`                     |         | multisite | yes      | **Auth Request:** Value for `auth_request`, to authenticate through an external provider.                                                 |
| `GRPC_AUTH_REQUEST_SIGNIN_URL`          |         | multisite | yes      | **Auth Request Signin URL:** Redirect target when the auth request returns 401. Fragments (`#`) are supported.                            |
| `GRPC_AUTH_REQUEST_SET`                 |         | multisite | yes      | **Auth Request Set:** Semicolon-separated list of `auth_request_set` values.                                                              |
| `GRPC_INCLUDES`                         |         | multisite | yes      | **Additional Includes:** Space-separated include files added inside the gRPC `location` block.                                            |
| `GRPC_MAX_CLIENT_SIZE`                  |         | multisite | yes      | **Maximum Body Size:** Value for `client_max_body_size` in this location (`0` for infinite). Falls back to the service `MAX_CLIENT_SIZE`. |

`GRPC_HOST`, `GRPC_URL`, `GRPC_HEADERS`, `GRPC_HIDE_HEADERS`, `GRPC_HEADERS_CLIENT`, `GRPC_PASS_HEADERS`, `GRPC_IGNORE_HEADERS`, `GRPC_BUFFER_SIZE`, `GRPC_CONNECT_TIMEOUT`, `GRPC_READ_TIMEOUT`, `GRPC_SEND_TIMEOUT`, `GRPC_SOCKET_KEEPALIVE`, `GRPC_NEXT_UPSTREAM{,_TIMEOUT,_TRIES}`, `GRPC_AUTH_REQUEST{,_SIGNIN_URL,_SET}`, `GRPC_INCLUDES` and `GRPC_MAX_CLIENT_SIZE` support numeric suffixes for multiple upstreams/locations (`GRPC_HOST_2`, `GRPC_URL_2`, ...). `GRPC_HEADERS_CLIENT` uses NGINX `add_header` semantics (append `always` where required). Auth signin URLs retain fragment support (`#`). ModSecurity remains disabled in gRPC locations.

!!! warning "ModSecurity on gRPC Locations"
    ModSecurity is currently disabled automatically inside gRPC `location` blocks generated by this plugin because ModSecurity does not reliably support gRPC traffic patterns.

!!! warning "Long-Lived Streams and Core Timeouts"
    Long-lived or streaming RPCs may need longer `CLIENT_BODY_TIMEOUT` and `CLIENT_HEADER_TIMEOUT` values. Set them for the gRPC service in the General plugin settings; keep the global `CLIENT_HEADER_TIMEOUT` short to bound TLS handshakes and old worker lifetime after a reload.

!!! tip "Multiple gRPC Backends"
    Use suffixed settings for multiple routes:
    - `GRPC_HOST`, `GRPC_URL`
    - `GRPC_HOST_2`, `GRPC_URL_2`
    - `GRPC_HOST_3`, `GRPC_URL_3`

### Example Configurations

=== "Basic gRPC Proxy"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpc://grpcbin:9000"
    GRPC_URL: "/"
    GRPC_CONNECT_TIMEOUT: "10s"
    GRPC_READ_TIMEOUT: "300s"
    GRPC_SEND_TIMEOUT: "300s"
    ```

=== "TLS Upstream (grpcs + SNI)"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpcs://internal-grpc.example.net:443"
    GRPC_URL: "/"
    GRPC_SSL_SNI: "yes"
    GRPC_SSL_SNI_NAME: "internal-grpc.example.net"
    ```

=== "Multiple Paths / Backends"

    ```yaml
    USE_GRPC: "yes"

    GRPC_HOST: "grpc://user-service:50051"
    GRPC_URL: "/users.UserService/"

    GRPC_HOST_2: "grpc://billing-service:50052"
    GRPC_URL_2: "/billing.BillingService/"

    GRPC_HOST_3: "grpc://inventory-service:50053"
    GRPC_URL_3: "/inventory.InventoryService/"
    ```

=== "Headers and Retry Policy"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpc://grpcbin:9000"
    GRPC_URL: "/"
    GRPC_HEADERS: "x-request-source bunkerweb;x-env production"
    GRPC_NEXT_UPSTREAM: "error timeout http_502"
    GRPC_NEXT_UPSTREAM_TIMEOUT: "15s"
    GRPC_NEXT_UPSTREAM_TRIES: "3"
    ```

## Gzip

STREAM support :x:

The GZIP plugin enhances website performance by compressing HTTP responses using the GZIP algorithm. This feature reduces bandwidth usage and improves page load times by compressing web content before it is sent to the client's browser, resulting in faster delivery and an improved user experience.

### How It Works

1. When a client requests content from your website, BunkerWeb checks if the client supports GZIP compression.
2. If supported, BunkerWeb compresses the response using the GZIP algorithm at your configured compression level.
3. The compressed content is sent to the client with appropriate headers indicating GZIP compression.
4. The client's browser decompresses the content before rendering it.
5. Both bandwidth usage and page load times are reduced, enhancing overall site performance and user experience.

### How to Use

Follow these steps to configure and use the GZIP compression feature:

1. **Enable the feature:** The GZIP feature is disabled by default. Enable it by setting the `USE_GZIP` setting to `yes`.
2. **Configure MIME types:** Specify which content types should be compressed using the `GZIP_TYPES` setting.
3. **Set minimum size:** Define the minimum response size required for compression with the `GZIP_MIN_LENGTH` setting to avoid compressing small files.
4. **Choose a compression level:** Select your preferred balance between speed and compression ratio using the `GZIP_COMP_LEVEL` setting.
5. **Configure proxied requests:** Specify which proxied requests should be compressed using the `GZIP_PROXIED` setting.

### Configuration Settings

| Setting           | Default                                                                                                                                                                                                                                                                                                                                                                                                                          | Context   | Multiple | Description                                                                                                                      |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `USE_GZIP`        | `no`                                                                                                                                                                                                                                                                                                                                                                                                                             | multisite | no       | **Enable GZIP:** Set to `yes` to enable GZIP compression.                                                                        |
| `GZIP_TYPES`      | `application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml` | multisite | no       | **MIME Types:** List of content types that will be compressed with GZIP.                                                         |
| `GZIP_MIN_LENGTH` | `1000`                                                                                                                                                                                                                                                                                                                                                                                                                           | multisite | no       | **Minimum Size:** The minimum response size (in bytes) for GZIP compression to be applied.                                       |
| `GZIP_COMP_LEVEL` | `5`                                                                                                                                                                                                                                                                                                                                                                                                                              | multisite | no       | **Compression Level:** Level of compression from 1 (minimum compression) to 9 (maximum compression). Higher values use more CPU. |
| `GZIP_PROXIED`    | `no-cache no-store private expired auth`                                                                                                                                                                                                                                                                                                                                                                                         | multisite | no       | **Proxied Requests:** Specifies which proxied requests should be compressed based on response headers.                           |

!!! tip "Optimizing Compression Level"
    The default compression level (5) offers a good balance between compression ratio and CPU usage. For static content or when server CPU resources are plentiful, consider increasing to 7-9 for maximum compression. For dynamic content or when CPU resources are limited, you might want to use 1-3 for faster compression with reasonable size reduction.

!!! info "Browser Support"
    GZIP is supported by all modern browsers and has been the standard compression method for HTTP responses for many years, ensuring excellent compatibility across devices and browsers.

!!! warning "Compression vs. CPU Usage"
    While GZIP compression reduces bandwidth and improves load times, higher compression levels consume more CPU resources. For high-traffic sites, find the right balance between compression efficiency and server performance.

### Example Configurations

=== "Basic Configuration"

    A standard configuration that enables GZIP with default settings:

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json application/xml text/css text/html text/javascript text/plain text/xml"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "5"
    ```

=== "Maximum Compression"

    Configuration optimized for maximum compression savings:

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml"
    GZIP_MIN_LENGTH: "500"
    GZIP_COMP_LEVEL: "9"
    GZIP_PROXIED: "any"
    ```

=== "Balanced Performance"

    Configuration that balances compression ratio with CPU usage:

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json text/css text/html text/javascript text/plain"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "3"
    GZIP_PROXIED: "no-cache no-store private expired"
    ```

=== "Proxied Content Focus"

    Configuration that focuses on properly handling compression for proxied content:

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json text/css text/html text/javascript"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "4"
    GZIP_PROXIED: "any"
    ```

## Headers

STREAM support :x:

Headers play a crucial role in HTTP security. The Headers plugin provides robust management of both standard and custom HTTP headers—enhancing security and functionality. It dynamically applies security measures, such as [HSTS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Strict-Transport-Security), [CSP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy) (including a reporting mode), and custom header injection, while preventing information leakage.

**How it works**

1. When a client requests content from your website, BunkerWeb processes the response headers.
2. Security headers are applied in accordance with your configuration.
3. Custom headers can be added to provide additional information or functionality to clients.
4. Unwanted headers that might reveal server information are automatically removed.
5. Cookies are modified to include appropriate security flags based on your settings.
6. Headers from upstream servers can be selectively preserved when needed.

### How to Use

Follow these steps to configure and use the Headers feature:

1. **Configure security headers:** Set values for common headers.
2. **Add custom headers:** Define any custom headers using the `CUSTOM_HEADER` setting.
3. **Remove unwanted headers:** Use `REMOVE_HEADERS` to ensure headers that could expose server details are stripped out.
4. **Set cookie security:** Enable robust cookie security by configuring `COOKIE_FLAGS` and setting `COOKIE_AUTO_SECURE_FLAG` to `yes` so that the Secure flag is automatically added on HTTPS connections.
5. **Preserve upstream headers:** Specify which upstream headers to retain by using `KEEP_UPSTREAM_HEADERS`.
6. **Leverage conditional header application:** If you wish to test policies without disruption, enable [CSP Report-Only](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy-Report-Only) mode via `CONTENT_SECURITY_POLICY_REPORT_ONLY`.

### Configuration Guide

=== "Security Headers"

    **Overview**

    Security headers enforce secure communication, restrict resource loading, and prevent attacks like clickjacking and injection. Properly configured headers create a robust defensive layer for your website.

    !!! success "Benefits of Security Headers"
        - **HSTS:** Ensures all connections are encrypted, protecting against protocol downgrade attacks.
        - **CSP:** Prevents malicious scripts from executing, reducing the risk of XSS attacks.
        - **X-Frame-Options:** Blocks clickjacking attempts by controlling iframe embedding.
        - **Referrer Policy:** Limits sensitive information leakage through referrer headers.

    | Setting                               | Default                                                                                             | Context   | Multiple | Description                                                                                                                  |
    | ------------------------------------- | --------------------------------------------------------------------------------------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------- |
    | `STRICT_TRANSPORT_SECURITY`           | `max-age=63072000; includeSubDomains; preload`                                                      | multisite | no       | **HSTS:** Enforces secure HTTPS connections, reducing risks of man-in-the-middle attacks.                                    |
    | `CONTENT_SECURITY_POLICY`             | `object-src 'none'; form-action 'self'; frame-ancestors 'self';`                                    | multisite | no       | **CSP:** Restricts resource loading to trusted sources, mitigating cross-site scripting and data injection attacks.          |
    | `CONTENT_SECURITY_POLICY_REPORT_ONLY` | `no`                                                                                                | multisite | no       | **CSP Report Mode:** Reports violations without blocking content, helping in testing security policies while capturing logs. |
    | `X_FRAME_OPTIONS`                     | `SAMEORIGIN`                                                                                        | multisite | no       | **X-Frame-Options:** Prevents clickjacking by controlling whether your site can be framed.                                   |
    | `X_CONTENT_TYPE_OPTIONS`              | `nosniff`                                                                                           | multisite | no       | **X-Content-Type-Options:** Prevents browsers from MIME-sniffing, protecting against drive-by download attacks.              |
    | `X_DNS_PREFETCH_CONTROL`              | `off`                                                                                               | multisite | no       | **X-DNS-Prefetch-Control:** Regulates DNS prefetching to reduce unintentional network requests and enhance privacy.          |
    | `REFERRER_POLICY`                     | `strict-origin-when-cross-origin`                                                                   | multisite | no       | **Referrer Policy:** Controls the amount of referrer information sent, safeguarding user privacy.                            |
    | `PERMISSIONS_POLICY`                  | `accelerometer=(), ambient-light-sensor=(), attribution-reporting=(), autoplay=(), bluetooth=(), ...` | multisite | no       | **Permissions Policy:** Restricts browser feature access, reducing potential attack vectors.                                 |
    | `KEEP_UPSTREAM_HEADERS`               | `Content-Security-Policy Content-Security-Policy-Report-Only Permissions-Policy X-Frame-Options`                                        | multisite | no       | **Keep Headers:** Preserves selected upstream headers, aiding legacy integration while maintaining security.                 |

    !!! tip "Best Practices"
        - Regularly review and update your security headers to align with evolving security standards.
        - Use tools like [Mozilla Observatory](https://observatory.mozilla.org/) to validate your header configuration.
        - Test CSP in `Report-Only` mode before enforcing it to avoid breaking functionality.
        - In `Report-Only` mode, an upstream `Content-Security-Policy` or `Content-Security-Policy-Report-Only` header is preserved by default (`KEEP_UPSTREAM_HEADERS`); remove the header name from that setting for BunkerWeb's own policy to take precedence.
        - The default `PERMISSIONS_POLICY` also blocks client hints (`ch-*` directives); if a service relies on `Accept-CH` (for example client-hint responsive images or `Sec-CH-Prefers-Color-Scheme` dark-mode detection), override `PERMISSIONS_POLICY` to re-allow the needed `ch-*` features (for example `ch-dpr=(self)`).
        - The default `PERMISSIONS_POLICY` denies `unbounded-element`.

=== "Cookie Settings"

    **Overview**

    Proper cookie settings ensure secure user sessions by preventing hijacking, fixation, and cross-site scripting. Secure cookies maintain session integrity over HTTPS and enhance overall user data protection.

    !!! success "Benefits of Secure Cookies"
        - **HttpOnly Flag:** Prevents client-side scripts from accessing cookies, mitigating XSS risks.
        - **SameSite Flag:** Reduces CSRF attacks by restricting cross-origin cookie usage.
        - **Secure Flag:** Ensures cookies are transmitted only over encrypted HTTPS connections.

    | Setting                   | Default                   | Context   | Multiple | Description                                                                                                                                            |
    | ------------------------- | ------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
    | `COOKIE_FLAGS`            | `* HttpOnly SameSite=Lax` | multisite | yes      | **Cookie Flags:** Automatically adds security flags such as HttpOnly and SameSite, protecting cookies from client-side script access and CSRF attacks. |
    | `COOKIE_AUTO_SECURE_FLAG` | `yes`                     | multisite | no       | **Auto Secure Flag:** Ensures cookies are only sent over secure HTTPS connections by appending the Secure flag automatically. A cookie that only mentions "secure" in its name, value, `Path` or `Domain` still gets the flag; one that already carries a `Secure` attribute, in any letter case, does not get a second one. |

    !!! tip "Best Practices"
        - Use `SameSite=Strict` for sensitive cookies to prevent cross-origin access.
        - Use `SameSite=None` only when cookies must be sent in cross-site contexts (e.g. SSO callbacks or embedded content); browsers require the `Secure` flag alongside it, so keep `COOKIE_AUTO_SECURE_FLAG` enabled or add `Secure` explicitly.
        - If the upstream response already sets a different `SameSite` value, BunkerWeb appends the configured one rather than replacing it; browsers apply the last `SameSite` attribute, so the `COOKIE_FLAGS` value takes effect.
        - Regularly audit your cookie settings to ensure compliance with security and privacy regulations.
        - Avoid setting cookies without the Secure flag in production environments.

    !!! example "SameSite=None for cross-site cookies"
        ```yaml
        COOKIE_FLAGS: "* HttpOnly SameSite=None"
        COOKIE_AUTO_SECURE_FLAG: "yes"
        ```

=== "Custom Headers"

    **Overview**

    Custom headers allow you to add specific HTTP headers to meet application or performance requirements. They offer flexibility but must be carefully configured to avoid exposing sensitive server details.

    !!! success "Benefits of Custom Headers"
        - Enhance security by removing unnecessary headers that may leak server details.
        - Add application-specific headers to improve functionality or debugging.

    | Setting          | Default                                                                              | Context   | Multiple | Description                                                                                                                                                 |
    | ---------------- | ------------------------------------------------------------------------------------ | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `CUSTOM_HEADER`  |                                                                                      | multisite | yes      | **Custom Header:** Provides a means to add user-defined headers in the format HeaderName: HeaderValue for specialized security or performance enhancements. |
    | `REMOVE_HEADERS` | `Server Expect-CT X-Powered-By X-AspNet-Version X-AspNetMvc-Version Public-Key-Pins` | multisite | no       | **Remove Headers:** Specifies headers to remove, decreasing the chance of exposing internal server details and known vulnerabilities.                       |

    !!! warning "Security Considerations"
        - Avoid exposing sensitive information through custom headers.
        - Regularly review and update custom headers to align with your application's requirements.

    !!! tip "Best Practices"
        - Use `REMOVE_HEADERS` to strip out headers like `Server` and `X-Powered-By` to reduce fingerprinting risks.
        - Test custom headers in a staging environment before deploying them to production.

### Example Configurations

=== "Basic Security Headers"

    A standard configuration with essential security headers:

    ```yaml
    STRICT_TRANSPORT_SECURITY: "max-age=63072000; includeSubDomains; preload"
    CONTENT_SECURITY_POLICY: "default-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'self'"
    X_FRAME_OPTIONS: "SAMEORIGIN"
    X_CONTENT_TYPE_OPTIONS: "nosniff"
    REFERRER_POLICY: "strict-origin-when-cross-origin"
    REMOVE_HEADERS: "Server X-Powered-By X-AspNet-Version"
    ```

=== "Enhanced Cookie Security"

    Configuration with robust cookie security settings:

    ```yaml
    COOKIE_FLAGS: "* HttpOnly SameSite=Strict"
    COOKIE_FLAGS_2: "session_cookie Secure HttpOnly SameSite=Strict"
    COOKIE_FLAGS_3: "auth_cookie Secure HttpOnly SameSite=Strict"
    COOKIE_AUTO_SECURE_FLAG: "yes"
    ```

=== "Custom Headers for API"

    Configuration for an API service with custom headers:

    ```yaml
    CUSTOM_HEADER: "API-Version: 1.2.3"
    CUSTOM_HEADER_2: "Access-Control-Max-Age: 86400"
    CONTENT_SECURITY_POLICY: "default-src 'none'; frame-ancestors 'none'"
    REMOVE_HEADERS: "Server X-Powered-By X-AspNet-Version X-Runtime"
    ```

=== "Content Security Policy - Reporting Mode"

    Configuration to test CSP without breaking functionality:

    ```yaml
    CONTENT_SECURITY_POLICY: "default-src 'self'; script-src 'self' https://trusted-cdn.example.com; img-src 'self' data: https://*.example.com; style-src 'self' 'unsafe-inline' https://trusted-cdn.example.com; connect-src 'self' https://api.example.com; object-src 'none'; frame-ancestors 'self'; form-action 'self'; base-uri 'self'; report-uri https://example.com/csp-reports"
    CONTENT_SECURITY_POLICY_REPORT_ONLY: "yes"
    ```

## HTML injection

STREAM support :x:

The HTML Injection plugin enables you to seamlessly add custom HTML code to your website's pages before either the closing `</body>` or `</head>` tags. This feature is particularly useful for adding analytics scripts, tracking pixels, custom JavaScript, CSS styles, or other third-party integrations without modifying your website's source code.

**How it works:**

1. When a page is served from your website, BunkerWeb examines the HTML response.
2. If you've configured body injection, BunkerWeb inserts your custom HTML code just before the closing `</body>` tag.
3. If you've configured head injection, BunkerWeb inserts your custom HTML code just before the closing `</head>` tag.
4. The insertion happens automatically for all HTML pages served by your website.
5. This allows you to add scripts, styles, or other elements without modifying your application's code.
6. The antibot challenge page and BunkerWeb's error pages are left untouched: BunkerWeb generates them, and their Content Security Policy would block the injected code anyway.

### How to Use

Follow these steps to configure and use the HTML Injection feature:

1. **Prepare your custom HTML:** Decide what HTML code you want to inject into your pages.
2. **Choose injection locations:** Determine whether you need to inject code in the `<head>` section, the `<body>` section, or both.
3. **Configure the settings:** Add your custom HTML to the appropriate settings (`INJECT_HEAD` and/or `INJECT_BODY`).
4. **Let BunkerWeb handle the rest:** Once configured, the HTML will be automatically injected into all served HTML pages.

### Configuration Settings

| Setting       | Default | Context   | Multiple | Description                                                           |
| ------------- | ------- | --------- | -------- | --------------------------------------------------------------------- |
| `INJECT_HEAD` |         | multisite | no       | **Head HTML Code:** The HTML code to inject before the `</head>` tag. |
| `INJECT_BODY` |         | multisite | no       | **Body HTML Code:** The HTML code to inject before the `</body>` tag. |

`INJECT_HEAD` and `INJECT_BODY` values are inserted as literal HTML: quotes and backslashes need no extra NGINX escaping. If you previously added `\'` by hand as a workaround, remove the backslash. Keep any escaping required by your configuration format (such as YAML); NGINX `$variable` expansion is unchanged.

!!! tip "Best Practices"
    - For performance reasons, place JavaScript files at the end of the body to prevent render blocking.
    - Place CSS and critical JavaScript in the head section to avoid a flash of unstyled content.
    - Be careful with injected content that could potentially break your site's functionality.

!!! info "Common Use Cases"
    - Adding analytics scripts (like Google Analytics, Matomo)
    - Integrating chat widgets or customer support tools
    - Including tracking pixels for marketing campaigns
    - Adding custom CSS styles or JavaScript functionality
    - Including third-party libraries without modifying your application code

### Example Configurations

=== "Google Analytics"

    Adding Google Analytics tracking to your website:

    ```yaml
    INJECT_HEAD: ""
    INJECT_BODY: "<script async src=\"https://www.googletagmanager.com/gtag/js?id=G-XXXXXXXXXX\"></script><script>window.dataLayer = window.dataLayer || [];function gtag(){dataLayer.push(arguments);}gtag('js', new Date());gtag('config', 'G-XXXXXXXXXX');</script>"
    ```

=== "Custom Styles"

    Adding custom CSS styles to your website:

    ```yaml
    INJECT_HEAD: "<style>body { font-family: 'Arial', sans-serif; } .custom-element { color: blue; }</style>"
    INJECT_BODY: ""
    ```

=== "Multiple Integrations"

    Adding both custom styles and JavaScript:

    ```yaml
    INJECT_HEAD: "<style>body { font-family: 'Arial', sans-serif; } .notification-banner { background: #f8f9fa; padding: 10px; text-align: center; }</style>"
    INJECT_BODY: "<script src=\"https://cdn.example.com/js/widget.js\"></script><script>initializeWidget('your-api-key');</script>"
    ```

=== "Cookie Consent Banner"

    Adding a simple cookie consent banner:

    ```yaml
    INJECT_HEAD: "<style>.cookie-banner { position: fixed; bottom: 0; left: 0; right: 0; background: #f1f1f1; padding: 20px; text-align: center; z-index: 1000; } .cookie-banner button { background: #4CAF50; border: none; color: white; padding: 10px 20px; cursor: pointer; }</style>"
    INJECT_BODY: "<div id=\"cookie-banner\" class=\"cookie-banner\">This website uses cookies to ensure you get the best experience. <button onclick=\"acceptCookies()\">Accept</button></div><script>function acceptCookies() { document.getElementById('cookie-banner').style.display = 'none'; localStorage.setItem('cookies-accepted', 'true'); } if(localStorage.getItem('cookies-accepted') === 'true') { document.getElementById('cookie-banner').style.display = 'none'; }</script>"
    ```

## LDAP SSO <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


For a more detailed guide, see the [advanced usages](advanced.md#ldap-sso-pro) documentation.

STREAM support :x:

LDAP-based single sign-on plugin with session-backed authentication.

| Setting                           | Default                                                                                                                 | Context   | Multiple | Description                                                                                                                                                                                                |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_LDAP`                        | `no`                                                                                                                    | multisite | no       | Enable or disable LDAP SSO authentication.                                                                                                                                                                 |
| `LDAP_HOST`                       |                                                                                                                         | multisite | no       | LDAP server hostname or IP address.                                                                                                                                                                        |
| `LDAP_PORT`                       | `389`                                                                                                                   | multisite | no       | LDAP server port (389 for LDAP/STARTTLS, 636 for LDAPS).                                                                                                                                                   |
| `LDAP_LDAPS`                      | `no`                                                                                                                    | multisite | no       | Use LDAPS (TLS from connection start).                                                                                                                                                                     |
| `LDAP_STARTTLS`                   | `no`                                                                                                                    | multisite | no       | Use STARTTLS upgrade on LDAP connection.                                                                                                                                                                   |
| `LDAP_SSL_VERIFY`                 | `yes`                                                                                                                   | multisite | no       | Verify server TLS certificate.                                                                                                                                                                             |
| `LDAP_TIMEOUT`                    | `10000`                                                                                                                 | multisite | no       | LDAP socket timeout in milliseconds.                                                                                                                                                                       |
| `LDAP_KEEPALIVE_TIMEOUT`          | `60000`                                                                                                                 | multisite | no       | LDAP keepalive timeout in milliseconds.                                                                                                                                                                    |
| `LDAP_KEEPALIVE_POOL_SIZE`        | `10`                                                                                                                    | multisite | no       | LDAP keepalive connection pool size.                                                                                                                                                                       |
| `LDAP_KEEPALIVE_POOL_NAME`        |                                                                                                                         | multisite | no       | Optional custom LDAP keepalive pool name.                                                                                                                                                                  |
| `LDAP_BIND_DN`                    |                                                                                                                         | multisite | no       | Optional service account DN used to perform LDAP user searches.                                                                                                                                            |
| `LDAP_BIND_PASSWORD`              |                                                                                                                         | multisite | no       | Password for LDAP Bind DN service account.                                                                                                                                                                 |
| `LDAP_USER_SEARCH_BASE_DN`        |                                                                                                                         | multisite | no       | Base DN for user discovery search (enables enterprise search mode when set).                                                                                                                               |
| `LDAP_USER_SEARCH_FILTER`         | `(&(objectClass=person)(\|(uid={username})(mail={username})(sAMAccountName={username})(userPrincipalName={username})))` | multisite | no       | LDAP user search filter template. Use {username} placeholder.                                                                                                                                              |
| `LDAP_AUTHZ_FILTER`               |                                                                                                                         | multisite | no       | Optional extra LDAP authorization filter (AND-ed with user search filter).                                                                                                                                 |
| `LDAP_USER_SEARCH_SCOPE`          | `subtree`                                                                                                               | multisite | no       | LDAP search scope for user lookup.                                                                                                                                                                         |
| `LDAP_USER_SEARCH_DEREF_ALIASES`  | `always`                                                                                                                | multisite | no       | LDAP alias dereferencing mode during user lookup.                                                                                                                                                          |
| `LDAP_USER_SEARCH_SIZE_LIMIT`     | `10`                                                                                                                    | multisite | no       | Maximum number of LDAP entries returned by user search.                                                                                                                                                    |
| `LDAP_USER_SEARCH_TIME_LIMIT`     | `10`                                                                                                                    | multisite | no       | Maximum LDAP user search time in seconds.                                                                                                                                                                  |
| `LDAP_USER_SEARCH_ATTRIBUTES`     | `dn`                                                                                                                    | multisite | no       | Attributes requested during user search (space separated).                                                                                                                                                 |
| `LDAP_USER_SEARCH_DN_FIELD`       | `object_name`                                                                                                           | multisite | no       | Preferred field name in search response to extract user DN (e.g. object_name, dn).                                                                                                                         |
| `LDAP_USER_SEARCH_REQUIRE_UNIQUE` | `yes`                                                                                                                   | multisite | no       | Require exactly one search result before authenticating user.                                                                                                                                              |
| `LDAP_USER_DN_TEMPLATE`           | `uid={username},ou=people,dc=example,dc=com`                                                                            | multisite | no       | User DN template used for direct bind fallback. Must include {username} when set.                                                                                                                          |
| `LDAP_USERNAME_REGEX`             | `^[A-Za-z0-9@._-]+$`                                                                                                    | multisite | no       | PCRE regex used to validate submitted usernames.                                                                                                                                                           |
| `LDAP_LOGIN_PATH`                 | `/ldap/login`                                                                                                           | multisite | no       | Login page path exposed by the LDAP plugin.                                                                                                                                                                |
| `LDAP_LOGOUT_PATH`                | `/ldap/logout`                                                                                                          | multisite | no       | Logout path exposed by the LDAP plugin.                                                                                                                                                                    |
| `LDAP_SESSION_TTL`                | `3600`                                                                                                                  | multisite | no       | LDAP session validity duration in seconds.                                                                                                                                                                 |
| `LDAP_REALM`                      | `LDAP SSO`                                                                                                              | multisite | no       | Authentication realm displayed on LDAP login form.                                                                                                                                                         |
| `LDAP_USER_HEADER`                | `X-User`                                                                                                                | multisite | no       | Header to pass authenticated username to upstream (empty to disable).                                                                                                                                      |
| `LDAP_EMAIL_HEADER`               | `X-Email`                                                                                                               | multisite | no       | Header to pass the user email to upstream (empty to disable). Requires search mode and the email attribute returned by the directory.                                                                      |
| `LDAP_EMAIL_ATTRIBUTE`            | `mail`                                                                                                                  | multisite | no       | LDAP attribute used for the email header (e.g. mail).                                                                                                                                                      |
| `LDAP_GROUPS_HEADER`              | `X-Groups`                                                                                                              | multisite | no       | Header to pass the user groups to upstream (empty to disable). Requires search mode and the groups attribute returned by the directory.                                                                    |
| `LDAP_GROUPS_ATTRIBUTE`           | `memberOf`                                                                                                              | multisite | no       | LDAP attribute used for the groups header (e.g. memberOf).                                                                                                                                                 |
| `LDAP_GROUPS_VALUE`               | `cn`                                                                                                                    | multisite | no       | How to serialize group values: 'cn' forwards only the first RDN value (group name, recommended with a comma separator), 'dn' forwards full group DNs (use a non-comma separator since DNs contain commas). |
| `LDAP_GROUPS_SEPARATOR`           | `,`                                                                                                                     | multisite | no       | Separator used to join multiple group values in the groups header.                                                                                                                                         |
| `LDAP_NAME_HEADER`                | `X-Name`                                                                                                                | multisite | no       | Header to pass the user display name to upstream (empty to disable). Requires search mode and the display name attribute returned by the directory.                                                        |
| `LDAP_NAME_ATTRIBUTE`             | `displayName`                                                                                                           | multisite | no       | LDAP attribute used for the display name header (e.g. displayName, cn).                                                                                                                                    |
| `LDAP_REDIRECT_AFTER_LOGIN`       | `/`                                                                                                                     | multisite | no       | Fallback relative path after successful login when no redirect target is provided.                                                                                                                         |
| `LDAP_REDIRECT_AFTER_LOGOUT`      | `/`                                                                                                                     | multisite | no       | Relative path to redirect users to after logout.                                                                                                                                                           |

## Let's Encrypt

STREAM support :white_check_mark:

The Let's Encrypt plugin simplifies SSL/TLS certificate management by automating the creation, renewal, and configuration of free certificates from Let's Encrypt. This feature enables secure HTTPS connections for your websites without the complexity of manual certificate management, reducing both cost and administrative overhead.

**How it works:**

1. When enabled, BunkerWeb automatically detects the domains configured for your website.
2. BunkerWeb requests free SSL/TLS certificates from Let's Encrypt's certificate authority.
3. Domain ownership is verified through either HTTP challenges (proving you control the website) or DNS challenges (proving you control your domain's DNS).
4. Certificates are automatically installed and configured for your domains.
5. BunkerWeb handles certificate renewals in the background before expiration, ensuring continuous HTTPS availability.
6. The entire process is fully automated, requiring minimal intervention after the initial setup.

!!! info "Prerequisites"
    To use this feature, ensure that proper DNS **A records** are configured for each domain, pointing to the public IP(s) where BunkerWeb is accessible. Without correct DNS configuration, the domain verification process will fail.

### How to Use

Follow these steps to configure and use the Let's Encrypt feature:

1. **Enable the feature:** Set the `AUTO_LETS_ENCRYPT` setting to `yes` to enable automatic certificate issuance and renewal.
2. **Provide contact email (recommended):** Enter your email address using the `EMAIL_LETS_ENCRYPT` setting so Let's Encrypt can warn you before certificates expire. If you leave it blank, BunkerWeb registers without an address (Certbot's `--register-unsafely-without-email`), but you won't receive renewal reminders or recovery emails.
3. **Choose certificate authority:** Set `LETS_ENCRYPT_SERVER` to `letsencrypt` (default) or `zerossl`.
4. **Provide ZeroSSL credentials (if needed):** When using `zerossl`, set `EMAIL_LETS_ENCRYPT` or `LETS_ENCRYPT_ZEROSSL_API_KEY` so `zerossl-bot` can retrieve EAB credentials.
5. **Choose challenge type:** Select either `http` or `dns` verification with the `LETS_ENCRYPT_CHALLENGE` setting.
6. **Configure DNS provider:** If using DNS challenges, specify your DNS provider and credentials.
7. **Select certificate profile:** Choose your preferred certificate profile using the `LETS_ENCRYPT_PROFILE` setting (classic, tlsserver, or shortlived).
8. **Let BunkerWeb handle the rest:** Once configured, certificates are automatically issued, installed, and renewed as needed.

!!! tip "Certificate Profiles"
    Let's Encrypt provides different certificate profiles for different use cases:

    - **classic**: General-purpose certificates with 90-day validity and up to 100 names (default)
    - **tlsserver**: Optimized for TLS server authentication with 45-day validity, up to 25 names, and smaller payload
    - **shortlived**: Enhanced security with 160-hour validity and up to 25 names for automated environments
    - **custom**: If your ACME server supports a different profile, set it using `LETS_ENCRYPT_CUSTOM_PROFILE`.

!!! info "Profile Availability"
    Note that the `tlsserver` and `shortlived` profiles may not be available in all environments or with all ACME clients at this time. The `classic` profile has the widest compatibility and is recommended for most users. If a selected profile is not available, the system will automatically fall back to the `classic` profile.

### Configuration Settings

| Setting                                     | Default       | Context   | Multiple | Description                                                                                                                                                                                                                                                                    |
| ------------------------------------------- | ------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `AUTO_LETS_ENCRYPT`                         | `no`          | multisite | no       | **Enable Let's Encrypt:** Set to `yes` to enable automatic certificate issuance and renewal.                                                                                                                                                                                   |
| `LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES`      | `yes`         | multisite | no       | **Disable Public Suffixes:** Refuse certificate requests for domains matching the [Public Suffix List](https://publicsuffix.org/) (recommended). Disable only if you knowingly need a certificate for a bare public suffix.                                                   |
| `LETS_ENCRYPT_PASSTHROUGH`                  | `no`          | multisite | no       | **Pass Through Let's Encrypt:** Set to `yes` to pass through Let's Encrypt requests to the web server. This is useful when BunkerWeb is in front of another reverse proxy handling SSL.                                                                                        |
| `EMAIL_LETS_ENCRYPT`                        | `-`           | multisite | no       | **Contact Email:** Email address used for Let's Encrypt expiry reminders. Leave blank only if you accept that no alerts or recovery emails will be sent (Certbot registers with `--register-unsafely-without-email`).                                                          |
| `LETS_ENCRYPT_SERVER`                       | `letsencrypt` | multisite | no       | **Certificate Authority:** Select the ACME server to use for issuance. Options: `letsencrypt` or `zerossl`.                                                                                                                                                                    |
| `LETS_ENCRYPT_ZEROSSL_API_KEY`              |               | multisite | no       | **ZeroSSL API Key:** Optional API key used by `zerossl-bot` when `LETS_ENCRYPT_SERVER=zerossl`. If empty, `EMAIL_LETS_ENCRYPT` is used to retrieve EAB credentials.                                                                                                            |
| `LETS_ENCRYPT_ZEROSSL_API_RETRY`            | `3`           | multisite | no       | **ZeroSSL API Retries:** Number of retries for ZeroSSL API requests made by `zerossl-bot` (`0` disables retries).                                                                                                                                                              |
| `LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY`      | `2s`          | multisite | no       | **ZeroSSL Retry Delay:** Delay in seconds between ZeroSSL API retries in `zerossl-bot`. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds.                                                                                                             |
| `LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT`  | `5s`          | multisite | no       | **ZeroSSL Connect Timeout:** Connection timeout in seconds for ZeroSSL API calls in `zerossl-bot`. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds.                                                                                                  |
| `LETS_ENCRYPT_ZEROSSL_API_MAX_TIME`         | `20s`         | multisite | no       | **ZeroSSL Request Max Time:** Maximum total time in seconds for each ZeroSSL API call in `zerossl-bot`. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds.                                                                                             |
| `LETS_ENCRYPT_CHALLENGE`                    | `http`        | multisite | no       | **Challenge Type:** Method used to verify domain ownership. Options: `http` or `dns`.                                                                                                                                                                                          |
| `LETS_ENCRYPT_DNS_PROVIDER`                 |               | multisite | no       | **DNS Provider:** When using DNS challenges, the DNS provider to use (e.g., cloudflare, route53, digitalocean).                                                                                                                                                                |
| `LETS_ENCRYPT_DNS_PROPAGATION`              | `default`     | multisite | no       | **DNS Propagation:** The time to wait for DNS propagation in seconds. If no value is provided, the provider's default propagation time is used. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds.                                                     |
| `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM`          |               | multisite | yes      | **Credential Item:** Configuration items for DNS provider authentication (e.g., `cloudflare_api_token 123456`). Write the key, whitespace, then the value, and do not quote the key. Values can be raw text, base64 encoded, or a JSON object.                                                                                                      |
| `LETS_ENCRYPT_DNS_CREDENTIAL_DECODE_BASE64` | `yes`         | multisite | no       | **Decode Base64 DNS credentials:** Automatically decode base64-encoded DNS provider credentials when set to `yes`. Values matching base64 format are decoded before use (except for the `rfc2136` provider). Set to `no` if your credentials are intentionally base64 strings. |
| `USE_LETS_ENCRYPT_WILDCARD`                 | `no`          | multisite | no       | **Wildcard Certificates:** When set to `yes`, creates wildcard certificates for all domains. Only available with DNS challenges.                                                                                                                                               |
| `USE_LETS_ENCRYPT_STAGING`                  | `no`          | multisite | no       | **Use Staging:** When set to `yes`, uses Let's Encrypt's staging environment for testing. Staging has higher rate limits but produces certificates that are not trusted by browsers.                                                                                           |
| `LETS_ENCRYPT_CLEAR_OLD_CERTS`              | `no`          | global    | no       | **Clear Old Certificates:** When set to `yes`, removes old certificates that are no longer needed during renewal.                                                                                                                                                              |
| `LETS_ENCRYPT_CONCURRENT_REQUESTS`          | `no`          | global    | no       | **Concurrent Requests:** When set to `yes`, certbot-new issues certificate requests concurrently. Use with caution to avoid rate limits.                                                                                                                                       |
| `LETS_ENCRYPT_PROFILE`                      | `classic`     | multisite | no       | **Certificate Profile:** Select the certificate profile to use. Options: `classic` (general-purpose), `tlsserver` (optimized for TLS servers), or `shortlived` (160-hour certificates).                                                                                           |
| `LETS_ENCRYPT_CUSTOM_PROFILE`               |               | multisite | no       | **Custom Certificate Profile:** Enter a custom certificate profile if your ACME server supports non-standard profiles. This overrides `LETS_ENCRYPT_PROFILE` if set.                                                                                                           |
| `LETS_ENCRYPT_MAX_RETRIES`                  | `0`           | multisite | no       | **Maximum Retries:** Number of times to retry certificate generation on failure. Set to `0` to disable retries. Useful for handling temporary network issues or API rate limits.                                                                                               |
| `LETS_ENCRYPT_MAX_LOG_BACKUPS`              | `50`          | global    | no       | **Maximum Certbot Log Backups:** Number of rotated `letsencrypt.log` backups certbot keeps per job. Certbot's own default of 1000 piles up quickly; `50` is a sensible cap. Set to `0` to keep only the live log.                                                              |

!!! info "Information and behavior"
    - The `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM` setting is a multiple setting and can be used to set multiple items for the DNS provider. The items will be saved as a cache file, and Certbot will read the credentials from it.
    - If no `LETS_ENCRYPT_DNS_PROPAGATION` setting is provided, the provider's default propagation time is used.
    - Full Let's Encrypt automation using the `http` challenge works in stream mode as long as you open the `80/tcp` port from the outside. Use the `LISTEN_STREAM_PORT_SSL` setting to choose your listening SSL/TLS port.
    - If `LETS_ENCRYPT_PASSTHROUGH` is set to `yes`, BunkerWeb will not handle the ACME challenge requests itself but will pass them to the backend web server. This is useful in scenarios where BunkerWeb is acting as a reverse proxy in front of another server that is configured to handle Let's Encrypt challenges. Only an exact `GET` or `HEAD` of a single token under `/.well-known/acme-challenge/` without a query string is exempted: a request with a query string goes through the usual checks. That request is then whitelisted and reaches the backend without any other check: antibot, blacklist, request rate limiting, Basic Auth and the ban check are all skipped for that request (connection limits still apply, nginx enforces them), which is more than a locally served challenge skips. ModSecurity is skipped too, but only while `USE_WHITELIST` is `yes` (the default), because the rule that turns it off for whitelisted clients is rendered only then. Deeper paths, other methods and non token-shaped names get the normal checks. The backend also receives the requested `Host`, even when `REVERSE_PROXY_CUSTOM_HOST` is set to a fixed name, since the challenge is validated against that name (a value using nginx variables still applies).

!!! tip "HTTP vs. DNS Challenges"
    **HTTP Challenges** are easier to set up and work well for most websites:

    - Requires your website to be publicly accessible on port 80
    - Automatically configured by BunkerWeb
    - Cannot be used for wildcard certificates

    **DNS Challenges** offer more flexibility and are required for wildcard certificates:

    - Works even when your website is not publicly accessible
    - Requires DNS provider API credentials
    - Required for wildcard certificates (e.g., *.example.com)
    - Useful when port 80 is blocked or unavailable

!!! warning "Wildcard certificates"
    Wildcard certificates are only available with DNS challenges. If you want to use them, you must set the `USE_LETS_ENCRYPT_WILDCARD` setting to `yes` and properly configure your DNS provider credentials.

!!! warning "Rate Limits"
    Let's Encrypt imposes rate limits on certificate issuance. When testing configurations, use the staging environment by setting `USE_LETS_ENCRYPT_STAGING` to `yes` to avoid hitting production rate limits. Staging certificates are not trusted by browsers but are useful for validating your setup.


### Supported DNS Providers

The Let's Encrypt plugin performs DNS-01 challenges through [certbot-dns-multi](https://github.com/alexzorin/certbot-dns-multi), which embeds [lego](https://go-acme.github.io/lego/dns/)'s DNS providers — so **all of lego's 200+ DNS providers are supported**, not just the ones listed below. Set `LETS_ENCRYPT_DNS_PROVIDER` to a provider code and supply its credentials with the `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM` setting.

Credentials may be given either with BunkerWeb's historical key names (shown in the table below, kept for backward compatibility) or with the provider's native lego environment-variable names (e.g. `CF_DNS_API_TOKEN` for Cloudflare). Any credential value can also be read from a file by appending `_FILE` to its lego variable name. For the complete provider list and the exact credential variables each one accepts, see the [lego DNS providers documentation](https://go-acme.github.io/lego/dns/).

| Provider          | Description      | Mandatory Settings                                                                                           | Optional Settings                                                                                                                                                                                                                                                        | Documentation                                                                                         |
| ----------------- | ---------------- | ------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------- |
| `bunny`           | bunny.net        | `api_key`                                                                                                    |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/mwt/certbot-dns-bunny/blob/main/README.rst)                        |
| `cloudns`         | ClouDNS          | either `auth_id`, `sub_auth_id`, or `sub_auth_user`<br>and `auth_password`                                   |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/certbot/certbot/blob/master/certbot-dns-cloudns/README.rst)        |
| `cloudflare`      | Cloudflare       | either `api_token`<br>or `email` and `api_key`                                                               |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-cloudflare.readthedocs.io/en/stable/)                             |
| `desec`           | deSEC            | `token`                                                                                                      |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/desec-io/certbot-dns-desec/blob/main/README.md)                    |
| `digitalocean`    | DigitalOcean     | `token`                                                                                                      |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-digitalocean.readthedocs.io/en/stable/)                           |
| `domainoffensive` | Domain-Offensive | `api_token`                                                                                                  |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/domainoffensive/certbot-dns-domainoffensive/blob/master/README.md) |
| `domeneshop`      | Domeneshop       | `client_token`<br>`client_secret`                                                                            |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/domeneshop/certbot-dns-domeneshop/blob/master/README.rst)          |
| `dnsimple`        | DNSimple         | `token`                                                                                                      |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-dnsimple.readthedocs.io/en/stable/)                               |
| `dnsmadeeasy`     | DNS Made Easy    | `api_key`<br>`secret_key`                                                                                    |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-dnsmadeeasy.readthedocs.io/en/stable/)                            |
| `duckdns`         | DuckDNS          | `duckdns_token`                                                                                              |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/infinityofspace/certbot_dns_duckdns/blob/main/Readme.md)           |
| `dynu`            | Dynu             | `auth_token`                                                                                                 |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/bikram990/certbot-dns-dynu/blob/main/README.md)                    |
| `gandi`           | Gandi            | `token`                                                                                                      | `sharing_id`                                                                                                                                                                                                                                                             | [Documentation](https://github.com/bunkerity/certbot-plugin-gandi)                                    |
| `gehirn`          | Gehirn DNS       | `api_token`<br>`api_secret`                                                                                  |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-gehirn.readthedocs.io/en/stable/)                                 |
| `godaddy`         | GoDaddy          | `key`<br>`secret`                                                                                            | `ttl` (default: `600`)                                                                                                                                                                                                                                                   | [Documentation](https://github.com/miigotu/certbot-dns-godaddy/blob/main/README.md)                   |
| `google`          | Google Cloud     | `project_id`<br>`private_key_id`<br>`private_key`<br>`client_email`<br>`client_id`<br>`client_x509_cert_url` | `type` (default: `service_account`)<br>`auth_uri` (default: `https://accounts.google.com/o/oauth2/auth`)<br>`token_uri` (default: `https://accounts.google.com/o/oauth2/token`)<br>`auth_provider_x509_cert_url` (default: `https://www.googleapis.com/oauth2/v1/certs`) | [Documentation](https://certbot-dns-google.readthedocs.io/en/stable/)                                 |
| `hetzner`         | Hetzner          | `api_token`                                                                                                  |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/ctrlaltcoop/certbot-dns-hetzner/blob/main/README.md)               |
| `infomaniak`      | Infomaniak       | `token`                                                                                                      |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/infomaniak/certbot-dns-infomaniak/blob/main/README.rst)            |
| `ionos`           | IONOS            | `prefix`<br>`secret`                                                                                         | `endpoint` (default: `https://api.hosting.ionos.com`)                                                                                                                                                                                                                    | [Documentation](https://github.com/helgeerbe/certbot-dns-ionos/blob/master/README.md)                 |
| `linode`          | Linode           | `key`                                                                                                        |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-linode.readthedocs.io/en/stable/)                                 |
| `luadns`          | LuaDNS           | `email`<br>`token`                                                                                           |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-luadns.readthedocs.io/en/stable/)                                 |
| `njalla`          | Njalla           | `token`                                                                                                      |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/chaptergy/certbot-dns-njalla/blob/main/README.md)                  |
| `nsone`           | NS1              | `api_key`                                                                                                    |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-nsone.readthedocs.io/en/stable/)                                  |
| `ovh`             | OVH              | `application_key`<br>`application_secret`<br>`consumer_key`                                                  | `endpoint` (default: `ovh-eu`)                                                                                                                                                                                                                                           | [Documentation](https://certbot-dns-ovh.readthedocs.io/en/stable/)                                    |
| `pdns`            | PowerDNS         | `endpoint`<br>`api_key`<br>`server_id` (default: `localhost`)<br>`disable_notify` (default: `false`)         |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/kaechele/certbot-dns-pdns/blob/main/README.md)                     |
| `porkbun`         | Porkbun          | `api_key`<br>`secret_api_key`                                                                                |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/infinityofspace/certbot_dns_porkbun/blob/main/Readme.md)           |
| `rfc2136`         | RFC 2136         | `server`                                                                                                     | `port` (default: `53`)<br>`name`, `secret` and `algorithm` (together, for a TSIG key)<br>`tsig_file` (instead of these three)<br>`zones`                                                                                                                                 | [Documentation](https://certbot-dns-rfc2136.readthedocs.io/en/stable/)                                |
| `route53`         | Amazon Route 53  | `access_key_id`<br>`secret_access_key`                                                                       |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-route53.readthedocs.io/en/stable/)                                |
| `sakuracloud`     | Sakura Cloud     | `api_token`<br>`api_secret`                                                                                  |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-sakuracloud.readthedocs.io/en/stable/)                            |
| `scaleway`        | Scaleway         | `application_token`                                                                                          |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/vanonox/certbot-dns-scaleway/blob/main/README.rst)                 |
| `transip`         | TransIP          | `key_file`<br>`username`                                                                                     |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-transip.readthedocs.io/en/stable/)                                |

!!! info "Using other providers and lego credential names"
    The table lists the providers BunkerWeb has historically documented; their legacy credential keys remain accepted. Any other lego provider works too — use its code as `LETS_ENCRYPT_DNS_PROVIDER` and its lego environment-variable names as `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM` entries (see the [lego DNS providers documentation](https://go-acme.github.io/lego/dns/)). A few legacy names map to a different lego code — `google` → `gcloud`, `nsone` → `ns1`, `gandi` → `gandiv5`, `rfc2136` → `dnsupdate`, `domainoffensive` → `dode` — and both spellings are accepted.

!!! warning "RFC 2136 since 1.7"
    - `algorithm` is required with a TSIG key (`name` and `secret`) and must match the key on your DNS server: `HMAC-SHA512` or `HMAC-SHA256` (recommended), `HMAC-SHA384`, `HMAC-SHA224` or `HMAC-SHA1`. `HMAC-MD5`, the default on 1.6, is not supported: create a new key before you upgrade.
    - Without a key, updates are sent unsigned. A `tsig_file` carries its own algorithm.
    - `sign_query` has no effect. BunkerWeb looks the zone up with unsigned queries: if your server refuses them, set `zones` to the name of the zone.

!!! warning "Wildcard certificates with `rfc2136`, `domainoffensive` and `duckdns`"
    A certificate for both `example.com` and `*.example.com` needs two TXT records under one name, and these providers keep only one at a time, so the first attempt fails. A later attempt succeeds while the certificate authority still remembers the name it has validated. [Let's Encrypt](https://letsencrypt.org/docs/profiles/) remembers it for 30 days with the `classic` profile, and for 7 hours with `tlsserver` and `shortlived`.

    - First certificate: set `LETS_ENCRYPT_MAX_RETRIES` to `1` or more, so that BunkerWeb tries again by itself shortly after.
    - Renewal: it is not retried. The next daily run is the second attempt. Keep the `classic` profile (the default): with `tlsserver` or `shortlived`, the next daily run comes too late.

### Example Configurations

=== "Basic HTTP Challenge"

    Simple configuration using HTTP challenges for a single domain:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "http"
    ```

=== "Cloudflare DNS with Wildcard"

    Configuration for wildcard certificates using Cloudflare DNS:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "cloudflare"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "api_token YOUR_API_TOKEN"
    USE_LETS_ENCRYPT_WILDCARD: "yes"
    ```

=== "AWS Route53 Configuration"

    Configuration using Amazon Route53 for DNS challenges:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "route53"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "aws_access_key_id YOUR_ACCESS_KEY"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_2: "aws_secret_access_key YOUR_SECRET_KEY"
    ```

=== "Testing with Staging Environment and Retries"

    Configuration for testing setup with the staging environment and enhanced retry settings:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "http"
    USE_LETS_ENCRYPT_STAGING: "yes"
    LETS_ENCRYPT_MAX_RETRIES: "5"
    ```

=== "DigitalOcean with Custom Propagation Time"

    Configuration using DigitalOcean DNS with a longer propagation wait time:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "digitalocean"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "token YOUR_API_TOKEN"
    LETS_ENCRYPT_DNS_PROPAGATION: "120"
    ```

=== "Google Cloud DNS"

    Configuration using Google Cloud DNS with service account credentials:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "google"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "project_id your-project-id"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_2: "private_key_id your-private-key-id"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_3: "private_key your-private-key"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_4: "client_email your-service-account-email"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_5: "client_id your-client-id"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_6: "client_x509_cert_url your-cert-url"
    ```

### Public IPv4 certificates

Public IPv4 addresses in SERVER_NAME require LETS_ENCRYPT_SERVER=letsencrypt, LETS_ENCRYPT_CHALLENGE=http and LETS_ENCRYPT_PROFILE=shortlived; IPv6 and non-public addresses are rejected.

No DNS record is needed for an IP identifier. Port 80 must reach BunkerWeb directly for HTTP-01. Keep DISABLE_DEFAULT_SERVER_STRICT_SNI=no because IP clients normally omit SNI. TLS without SNI selects a certificate only when the local IPv4 destination is explicitly configured in SERVER_NAME and is present in its IP SANs. There is no fallback to the only cached IP certificate: behind NAT, the local address must match the configured public address. HTTP Host cannot select a certificate. The default-server custom certificate override retains priority. DNS certificate behavior and account storage permissions remain unchanged.

In single-site mode (`MULTISITE=no`) the other `SERVER_NAME` entries are aliases of the first one and all of them go into the same certificate. When names (hostnames or IP addresses) are added to a service that already has a certificate, BunkerWeb expands it and keeps the current certificate if the validation of a new name fails. Removing or swapping a name, or changing the DNS credentials, the profile, the staging flag or the ACME server, orders a new certificate. A forced renewal like this orders into a scratch directory and replaces the current certificate only once the new one is installed, so a failed order leaves the service on its current certificate. The renewal job also reports a failed save of the renewed certificates to the database (exit status `2`, or `3` when a certificate was renewed) instead of succeeding.

```env
SERVER_NAME=<PUBLIC_IPV4>
AUTO_LETS_ENCRYPT=yes
LETS_ENCRYPT_SERVER=letsencrypt
LETS_ENCRYPT_CHALLENGE=http
LETS_ENCRYPT_PROFILE=shortlived
DISABLE_DEFAULT_SERVER_STRICT_SNI=no
```

## Limit

STREAM support :warning:

The Limit plugin in BunkerWeb provides robust capabilities to enforce limiting policies on your website, ensuring fair usage and protecting your resources from abuse, denial-of-service attacks, and excessive resource consumption. These policies include:

- **Number of connections per IP address** (STREAM support :white_check_mark:)
- **Number of requests per IP address and URL within a specific time period** (STREAM support :x:)
- **Aggregate (global) request rate per service, across all clients and URLs combined** (STREAM support :x:)

### How it Works

1. **Rate Limiting:** Tracks the number of requests from each client IP address to specific URLs. If a client exceeds the configured rate limit, subsequent requests are temporarily denied.
2. **Global Rate Limiting:** Tracks the total number of requests to a service regardless of client IP or URL, protecting origin/backend capacity from aggregate traffic spikes. This is independent from and evaluated before per-IP/per-URL rate limiting.
3. **Connection Limiting:** Monitors and restricts the number of concurrent connections from each client IP address. Different connection limits can be applied based on the protocol used (HTTP/1, HTTP/2, HTTP/3, or stream).
4. In all cases, clients that exceed the defined limits receive an HTTP status code **"429 - Too Many Requests"**, which helps prevent server overload.

### Steps to Use

1. **Enable Request Rate Limiting:** Use `USE_LIMIT_REQ` to enable request rate limiting and define URL patterns along with their corresponding rate limits.
2. **Enable Global Rate Limiting:** Use `USE_LIMIT_REQ_GLOBAL` to cap the total aggregate request rate for a service, independent of client IP or URL, when protecting origin capacity matters more than per-client fairness.
3. **Enable Connection Limiting:** Use `USE_LIMIT_CONN` to enable connection limiting and set the maximum number of concurrent connections for different protocols.
4. **Apply Granular Control:** Create multiple rate limit rules for different URLs to provide varying levels of protection across your site.
5. **Monitor Effectiveness:** Use the [web UI](web-ui.md) to view statistics on limited requests and connections.

### Configuration Settings

=== "Request Rate Limiting"

    | Setting          | Default | Context   | Multiple | Description                                                                                                                                                        |
    | ---------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
    | `USE_LIMIT_REQ`  | `yes`   | multisite | no       | **Enable Request Limiting:** Set to `yes` to enable the request rate limiting feature.                                                                             |
    | `LIMIT_REQ_URL`  | `/`     | multisite | yes      | **URL Pattern:** URL pattern (PCRE regex) to which the rate limit will be applied; use `/` to apply for all requests.                                              |
    | `LIMIT_REQ_RATE` | `2r/s`  | multisite | yes      | **Rate Limit:** Maximum request rate in the format `Nr/t`, where N is the number of requests and t is the time unit: s (second), m (minute), h (hour), or d (day). |

    !!! tip "Rate Limiting Format"
        The rate limit format is specified as `Nr/t` where:

        - `N` is the number of requests allowed
        - `r` is a literal 'r' (for 'requests')
        - `/` is a literal slash
        - `t` is the time unit: `s` (second), `m` (minute), `h` (hour), or `d` (day)

        For example, `5r/m` means that 5 requests per minute are allowed from each IP address.

    !!! info "Counting accuracy across workers"
        Without Redis, the count is exact across workers up to 100 requests per window, for `LIMIT_REQ_RATE` and for `LIMIT_REQ_GLOBAL_RATE`: simultaneous requests cannot slip past the limit. Above 100 requests per window, simultaneous requests can exceed the limit slightly, because serializing the counter of a long request history on every request would cost throughput. With Redis, the count is always exact.

=== "Global Rate Limiting"

    | Setting                 | Default   | Context   | Multiple | Description                                                                                                                    |
    | ----------------------- | --------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------ |
    | `USE_LIMIT_REQ_GLOBAL`  | `no`      | multisite | no       | **Enable Global Rate Limiting:** Set to `yes` to cap the total aggregate request rate for the service (all clients, all URLs). |
    | `LIMIT_REQ_GLOBAL_RATE` | `1000r/s` | multisite | no       | **Global Rate Limit:** Maximum aggregate request rate in the format `Nr/t`, same syntax as `LIMIT_REQ_RATE`.                   |

    !!! note "`USE_LIMIT_REQ=no` turns the URL rules off"
        `USE_LIMIT_REQ=no` disables the per-URL rules of a service even when `USE_LIMIT_REQ_GLOBAL=yes`: the global default URL rules no longer apply to it. Only the aggregate cap of `USE_LIMIT_REQ_GLOBAL` still limits the service.

    !!! tip "When to use global rate limiting"
        Per-IP/per-URL rate limiting protects against a single abusive client. Global rate limiting protects the origin server itself: it caps total throughput to a service regardless of who's asking. Use it when your backend has a known capacity ceiling (e.g. a database connection pool, a slow third-party API) that you need to shield from any traffic spike, legitimate or not. It's checked before per-IP/per-URL rules, so it's the first line of defense under load.

=== "Connection Limiting"

    | Setting                 | Default | Context   | Multiple | Description                                                                                                    |
    | ----------------------- | ------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------- |
    | `USE_LIMIT_CONN`        | `yes`   | multisite | no       | **Enable Connection Limiting:** Set to `yes` to enable the connection limiting feature.                        |
    | `LIMIT_CONN_MAX_HTTP1`  | `10`    | multisite | no       | **HTTP/1.X Connections:** Maximum number of concurrent HTTP/1.X connections per IP address. Range: 1 to 65535. |
    | `LIMIT_CONN_MAX_HTTP2`  | `100`   | multisite | no       | **HTTP/2 Streams:** Maximum number of concurrent HTTP/2 streams per IP address. Range: 1 to 65535.             |
    | `LIMIT_CONN_MAX_HTTP3`  | `100`   | multisite | no       | **HTTP/3 Streams:** Maximum number of concurrent HTTP/3 streams per IP address. Range: 1 to 65535.             |
    | `LIMIT_CONN_MAX_STREAM` | `10`    | multisite | no       | **Stream Connections:** Maximum number of concurrent stream connections per IP address. Range: 1 to 65535.     |

When `SECURITY_MODE` is `detect`, connection limits are evaluated and logged (`limiting connections, dry run`) but not enforced.

!!! info "Connection vs. Request Limiting"
    - **Connection limiting** restricts the number of simultaneous connections that a single IP address can maintain.
    - **Request rate limiting** restricts the number of requests an IP address can make within a defined period of time.

    Using both methods provides comprehensive protection against various types of abuse.

!!! warning "Setting Appropriate Limits"
    Setting limits too restrictively may impact legitimate users, especially for HTTP/2 and HTTP/3 where browsers often use multiple streams. The default values are balanced for most use cases, but consider adjusting them based on your application's needs and user behavior.

### Example Configurations

=== "Basic Protection"

    A simple configuration using default settings to protect your entire site:

    ```yaml
    USE_LIMIT_REQ: "yes"
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "2r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "10"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "10"
    ```

=== "Protecting Specific Endpoints"

    Configuration with different rate limits for various endpoints:

    ```yaml
    USE_LIMIT_REQ: "yes"

    # Default rule for all requests
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "10r/s"

    # Stricter limit for login page
    LIMIT_REQ_URL_2: "^/login"
    LIMIT_REQ_RATE_2: "1r/s"

    # Stricter limit for API
    LIMIT_REQ_URL_3: "^/api/"
    LIMIT_REQ_RATE_3: "5r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "10"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "10"
    ```

=== "High-Traffic Site Configuration"

    Configuration tuned for high-traffic sites with more permissive limits:

    ```yaml
    USE_LIMIT_REQ: "yes"

    # General limit
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "30r/s"

    # Admin area protection
    LIMIT_REQ_URL_2: "^/admin/"
    LIMIT_REQ_RATE_2: "5r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "50"
    LIMIT_CONN_MAX_HTTP2: "200"
    LIMIT_CONN_MAX_HTTP3: "200"
    LIMIT_CONN_MAX_STREAM: "30"
    ```

=== "API Server Configuration"

    Configuration optimized for an API server with rate limits expressed in requests per minute:

    ```yaml
    USE_LIMIT_REQ: "yes"

    # Public API endpoints
    LIMIT_REQ_URL: "^/api/public/"
    LIMIT_REQ_RATE: "120r/m"

    # Private API endpoints
    LIMIT_REQ_URL_2: "^/api/private/"
    LIMIT_REQ_RATE_2: "300r/m"

    # Authentication endpoint
    LIMIT_REQ_URL_3: "^/api/auth"
    LIMIT_REQ_RATE_3: "10r/m"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "20"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "20"
    ```

## Load Balancer <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/cOVp0rAt5nw?si=iVhDio8o8S4F_uag' title='Load Balancer' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

For a more detailed guide, see the [advanced usages](advanced.md#load-balancer-pro) documentation.

STREAM support :x:

Provides load balancing feature to group of upstreams with optional healthchecks.

| Setting                                   | Default       | Context | Multiple | Description                                                        |
| ----------------------------------------- | ------------- | ------- | -------- | ------------------------------------------------------------------ |
| `LOADBALANCER_HEALTHCHECK_DICT_SIZE`      | `10m`         | global  | no       | Shared dict size (datastore for all healthchecks).                 |
| `LOADBALANCER_UPSTREAM_NAME`              |               | global  | yes      | Name of the upstream (used in REVERSE_PROXY_HOST).                 |
| `LOADBALANCER_UPSTREAM_SERVERS`           |               | global  | yes      | List of servers/IPs in the server group.                           |
| `LOADBALANCER_UPSTREAM_MODE`              | `round-robin` | global  | yes      | Load balancing mode (round-robin or sticky).                       |
| `LOADBALANCER_UPSTREAM_STICKY_METHOD`     | `ip`          | global  | yes      | Sticky session method (ip or cookie).                              |
| `LOADBALANCER_UPSTREAM_RESOLVE`           | `no`          | global  | yes      | Dynamically resolve upstream hostnames.                            |
| `LOADBALANCER_UPSTREAM_KEEPALIVE`         |               | global  | yes      | Number of keepalive connections to cache per worker.               |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIMEOUT` | `60s`         | global  | yes      | Keepalive timeout for upstream connections.                        |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIME`    | `1h`          | global  | yes      | Keepalive time for upstream connections.                           |
| `LOADBALANCER_HEALTHCHECK_URL`            | `/status`     | global  | yes      | The healthcheck URL.                                               |
| `LOADBALANCER_HEALTHCHECK_INTERVAL`       | `2000`        | global  | yes      | Healthcheck interval in milliseconds.                              |
| `LOADBALANCER_HEALTHCHECK_TIMEOUT`        | `1000`        | global  | yes      | Healthcheck timeout in milliseconds.                               |
| `LOADBALANCER_HEALTHCHECK_FALL`           | `3`           | global  | yes      | Number of failed healthchecks before marking the server as down.   |
| `LOADBALANCER_HEALTHCHECK_RISE`           | `1`           | global  | yes      | Number of successful healthchecks before marking the server as up. |
| `LOADBALANCER_HEALTHCHECK_VALID_STATUSES` | `200`         | global  | yes      | HTTP status considered valid in healthchecks.                      |
| `LOADBALANCER_HEALTHCHECK_CONCURRENCY`    | `10`          | global  | yes      | Maximum number of concurrent healthchecks.                         |
| `LOADBALANCER_HEALTHCHECK_TYPE`           | `http`        | global  | yes      | Type of healthcheck (http or https).                               |
| `LOADBALANCER_HEALTHCHECK_SSL_VERIFY`     | `yes`         | global  | yes      | Verify SSL certificate in healthchecks.                            |
| `LOADBALANCER_HEALTHCHECK_HOST`           |               | global  | yes      | Host header for healthchecks (useful for HTTPS).                   |

## Maintenance <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


For a more detailed guide, see the [advanced usages](advanced.md#maintenance-pro) documentation.

STREAM support :x:

Serve a maintenance page instead of forwarding requests to the application.

| Setting           | Default | Context   | Multiple | Description                                                                                                                                                                                               |
| ----------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MAINTENANCE` | `no`    | multisite | no       | Replace reverse proxy responses with a maintenance page. Ignored on services with USE_UI=yes to preserve Web UI access. Let's Encrypt challenges remain accessible. Customize the page with Custom Pages. |

## Metrics

STREAM support :warning:

The Metrics plugin provides comprehensive monitoring and data collection capabilities for your BunkerWeb instance. This feature enables you to track various performance indicators, security events, and system statistics, giving you valuable insights into the behavior and health of your protected websites and services.

**How it works:**

1. BunkerWeb collects key metrics during the processing of requests and responses.
2. These metrics include counters for blocked requests, performance measurements, and various security-related statistics.
3. The data is stored efficiently in memory, with configurable limits to prevent excessive resource usage.
4. For multi-instance setups, Redis can be used to centralize and aggregate metrics data.
5. The collected metrics can be accessed through the API or visualized in the [web UI](web-ui.md).
6. This information helps you identify security threats, troubleshoot issues, and optimize your configuration.

### Technical Implementation

The metrics plugin works by:

- Using shared dictionaries in NGINX, where `metrics_datastore` is used for HTTP and `metrics_datastore_stream` for TCP/UDP traffic
- Leveraging an LRU cache for efficient in-memory storage
- Periodically synchronizing data between workers using timers
- Storing detailed information about blocked requests, including the client IP address, country, timestamp, request details, and block reason
- Supporting plugin-specific metrics through a common metrics collection interface
- Providing API endpoints for querying collected metrics

Redis plugin counters and histories are isolated by instance hostname, subsystem and worker. Use a distinct, stable hostname for each instance sharing Redis. If no hostname can be resolved, these metrics stay local instead of overwriting another instance. Unchanged histories are not rewritten; appended batches are safe to replay after a lost reply.

Legacy counters remain readable without being copied into every instance. With `METRICS_REDIS_TTL` greater than zero, their existing expiry is preserved and permanent legacy counters receive that TTL once; upgraded workers do not keep renewing them. With `0`, legacy counters are kept permanently, as requested by the setting.

### How to Use

Follow these steps to configure and use the Metrics feature:

1. **Enable the feature:** Metrics collection is enabled by default. You can control this with the `USE_METRICS` setting.
2. **Configure memory allocation:** Set the amount of memory to allocate for metrics storage using the `METRICS_MEMORY_SIZE` setting.
3. **Set storage limits:** Define how many blocked requests to store per worker and in Redis with the respective settings.
4. **Access the data:** View the collected metrics through the [web UI](web-ui.md) or API endpoints.
5. **Analyze the information:** Use the gathered data to identify patterns, detect security issues, and optimize your configuration.

### Collected Metrics

The metrics plugin collects the following information:

1. **Blocked Requests**: For each blocked request, the following data is stored:
      - Request ID and timestamp
      - Client IP address and country (when available)
      - HTTP method and URL
      - HTTP status code
      - User agent
      - Block reason and security mode
      - Server name
      - Additional data related to the block reason

2. **Plugin Counters**: Various plugin-specific counters that track activities and events.

### API Access

Metrics data can be accessed via BunkerWeb's internal API endpoints:

- **Endpoint**: `/metrics/{filter}`
- **Method**: GET
- **Description**: Retrieves metrics data based on the specified filter
- **Response Format**: JSON object containing the requested metrics

For example, `/metrics/requests` returns information about blocked requests.

!!! info "API Access Configuration"
    To access metrics via the API, you must ensure that:

    1. The API feature is enabled with `USE_API: "yes"` (enabled by default)
    2. Your client IP is included in the `API_WHITELIST_IP` setting (default is `127.0.0.0/8`)
    3. You are accessing the API on the configured port (default is `5000` via the `API_HTTP_PORT` setting)
    4. You are using the correct `API_SERVER_NAME` value in the Host header (default is `bwapi`)
    5. If `API_TOKEN` is configured, include `Authorization: Bearer <token>` in the request headers.

    Typical requests:

    Without token (when `API_TOKEN` is not set):
    ```bash
    curl -H "Host: bwapi" \
         http://your-bunkerweb-instance:5000/metrics/requests
    ```

    With token (when `API_TOKEN` is set):
    ```bash
    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         http://your-bunkerweb-instance:5000/metrics/requests
    ```

    If you have customized the `API_SERVER_NAME` to something other than the default `bwapi`, use that value in the Host header instead.

    For secure production environments, restrict API access to trusted IPs and enable `API_TOKEN`.

### Configuration Settings

| Setting                              | Default  | Context   | Multiple | Description                                                                                                          |
| ------------------------------------ | -------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------- |
| `USE_METRICS`                        | `yes`    | multisite | no       | **Enable Metrics:** Set to `yes` to enable collection and retrieval of metrics.                                      |
| `METRICS_MEMORY_SIZE`                | `16m`    | global    | no       | **Memory Size:** Size of the internal storage for metrics (e.g., `8192`, `16m`, `32m`).                              |
| `METRICS_MAX_BLOCKED_REQUESTS`       | `1k`     | global    | no       | **Max Blocked Requests:** Maximum number of blocked requests to store per worker. Accepts `k`/`m` shorthand.         |
| `METRICS_MAX_BLOCKED_REQUESTS_REDIS` | `10k`    | global    | no       | **Max Redis Blocked Requests:** Maximum number of blocked requests to store in Redis. Accepts `k`/`m` shorthand.     |
| `METRICS_REDIS_TTL`                  | `30d`    | global    | no       | **Metrics Redis TTL:** Seconds before Redis metrics keys expire (`0` = permanent); refreshed each sync so active data never expires, letting abandoned data become evictable under `volatile-lru` so Redis recovers from maxmemory. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds. |
| `MAX_LRU_HISTORY`                    | `1k`     | global    | no       | **Max LRU History:** Per-worker LRU slot count and per-key event-history array cap (block trails, auth trails, etc.). Accepts `k`/`m` shorthand.                |
| `METRICS_SAVE_TO_REDIS`              | `yes`    | global    | no       | **Save Metrics to Redis:** Set to `yes` to save metrics (counters and tables) to Redis for cluster-wide aggregation. |
| `METRICS_COLLECT_TIMINGS` | `yes` | global | no | **Collect Plugin Timings:** Measure how long each plugin takes in each request phase, as a count/sum/max aggregate per (plugin, phase). It forces an NGINX time refresh around every plugin call — roughly a microsecond per request across a full chain; set to `no` to remove that cost. Whole-request duration is always collected. |
| `METRICS_MEMORY_MAX_RETRIES` | `5` | global | no | **Memory Max Retries:** Maximum number of retries for memory operations. |
| `METRICS_PERSIST_TO_DB` | `yes` | global | no | **Persist Reports:** Persist blocked-request reports to the database — durable and queryable — by periodically scraping the instances. When disabled, reports live only in the in-memory and Redis stores. |
| `METRICS_RETENTION_DAYS` | `90` | global | no | **Report Retention (days):** Maximum age of persisted blocked-request reports before the retention job deletes them. |
| `METRICS_RETENTION_MAX_ROWS` | `1000000` | global | no | **Report Retention (rows):** Maximum number of persisted blocked-request reports to keep; the retention job deletes the oldest rows beyond this count. |
| `METRICS_BASELINE_SAMPLE_RATE` | `1` | global | no | **Baseline Sample Rate:** Percentage of *non-blocked* requests recorded as a traffic baseline, so anomaly detection can learn what normal looks like (`0` disables it, `1` samples one request in a hundred). Sampling is deterministic on the request id, and the client IP is never stored. |
| `METRICS_MAX_BASELINE_REQUESTS` | `1k` | global | no | **Max Baseline Records:** Maximum number of sampled baseline records held per worker before the oldest are dropped. This buffer shares `METRICS_MEMORY_SIZE` with the reports, but is dropped rather than evicting them when space runs out. Lower the sample rate instead of raising this. |
| `METRICS_BASELINE_RETENTION_DAYS` | `14` | global | no | **Baseline Retention (days):** Maximum age of sampled baseline records before the retention job deletes them. Deliberately shorter than the report retention: a baseline grows far faster, and a model is trained on recent normal behaviour. |
| `METRICS_BASELINE_RETENTION_MAX_ROWS` | `2000000` | global | no | **Baseline Retention (rows):** Maximum number of sampled baseline records to keep. Separate from the report cap because the two tables grow at very different rates. |

!!! tip "Sizing Memory Allocation"
    The `METRICS_MEMORY_SIZE` setting should be adjusted based on your traffic volume and the number of instances. Raw byte values and `k`/`m` suffixes are supported. For high-traffic sites, consider increasing this value to ensure all metrics are captured without data loss.

!!! info "Redis Integration"
    When BunkerWeb is configured to use [Redis](#redis), the metrics plugin will automatically synchronize blocked request data to the Redis server. This provides a centralized view of security events across multiple BunkerWeb instances. Under Redis `maxmemory` pressure, new reports are buffered per-worker and synced once memory frees, so blocked-request reports are not lost while Redis is full.

!!! warning "Performance Considerations"
    Setting very high values for `METRICS_MAX_BLOCKED_REQUESTS` or `METRICS_MAX_BLOCKED_REQUESTS_REDIS` can increase memory usage. Monitor your system resources and adjust these values according to your actual needs and available resources.

!!! note "Worker-Specific Storage"
    Each NGINX worker maintains its own metrics in memory. When accessing metrics through the API, data from all workers is automatically aggregated to provide a complete view.

### Example Configurations

=== "Basic Configuration"

    Default configuration suitable for most deployments:

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "16m"
    METRICS_MAX_BLOCKED_REQUESTS: "1k"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "10k"
    MAX_LRU_HISTORY: "1k"
    METRICS_SAVE_TO_REDIS: "yes"
    ```

=== "Low-Resource Environment"

    Configuration optimized for environments with limited resources:

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "8m"
    METRICS_MAX_BLOCKED_REQUESTS: "500"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "10000"
    MAX_LRU_HISTORY: "500"
    METRICS_SAVE_TO_REDIS: "no"
    ```

=== "High-Traffic Environment"

    Configuration for high-traffic websites that need to track more security events:

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "64m"
    METRICS_MAX_BLOCKED_REQUESTS: "5000"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "500000"
    MAX_LRU_HISTORY: "5k"
    METRICS_SAVE_TO_REDIS: "yes"
    ```

=== "Metrics Disabled"

    Configuration with metrics collection disabled:

    ```yaml
    USE_METRICS: "no"
    ```

## Migration <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


For a more detailed guide, see the [advanced usages](advanced.md#migration-pro) documentation.

STREAM support :white_check_mark:

Migration of BunkerWeb configuration between instances made easy via the web UI

## Miscellaneous

STREAM support :warning:

The Miscellaneous plugin provides **essential baseline settings** that help maintain the security and functionality of your website. This core component offers comprehensive controls for:

- **Server behavior** - Configure how your server responds to various requests
- **HTTP settings** - Manage methods, request sizes, and protocol options
- **File management** - Control static file serving and optimize delivery
- **Protocol support** - Enable modern HTTP protocols for better performance
- **System configurations** - Extend functionality and improve security

Whether you need to restrict HTTP methods, manage request sizes, optimize file caching, or control how your server responds to various requests, this plugin gives you the tools to **fine-tune your web service's behavior** while optimizing both performance and security.

### Key Features

| Feature Category              | Description                                                                                        |
| ----------------------------- | -------------------------------------------------------------------------------------------------- |
| **HTTP Method Control**       | Define which HTTP methods are acceptable for your application                                      |
| **Default Server Protection** | Prevent unauthorized access through hostname mismatches and enforce SNI for secure connections     |
| **Request Size Management**   | Set limits for client request bodies and file uploads                                              |
| **Static File Serving**       | Configure and optimize delivery of static content from custom root folders                         |
| **File Caching**              | Improve performance through advanced file descriptor caching mechanisms with customizable settings |
| **Protocol Support**          | Configure modern HTTP protocol options (HTTP2/HTTP3) and Alt-Svc port settings                     |
| **Anonymous Reporting**       | Optional usage statistics reporting to help improve BunkerWeb                                      |
| **External Plugin Support**   | Extend functionality by integrating external plugins through URLs                                  |
| **HTTP Status Control**       | Configure how your server responds when denying requests (including connection termination)        |

### Configuration Guide

=== "Default Server Security"

    **Default Server Controls**

    In HTTP, the `Host` header specifies the target server, but it may be missing or unknown, often due to bots scanning for vulnerabilities.

    To block such requests:

    - Set `DISABLE_DEFAULT_SERVER` to `yes` to silently deny such requests using [NGINX's `444` status code](https://http.dev/444).
    - For stricter security, enable `DISABLE_DEFAULT_SERVER_STRICT_SNI` to reject SSL/TLS connections without valid SNI.

    !!! success "Security Benefits"
        - Blocks Host header manipulation and virtual host scanning
        - Mitigates HTTP request smuggling risks
        - Removes the default server as an attack vector

    | Setting                             | Default | Context | Multiple | Description                                                                                                      |
    | ----------------------------------- | ------- | ------- | -------- | ---------------------------------------------------------------------------------------------------------------- |
    | `DISABLE_DEFAULT_SERVER`            | `no`    | global  | no       | **Default Server:** Set to `yes` to disable the default server when no hostname matches the request.             |
    | `DISABLE_DEFAULT_SERVER_STRICT_SNI` | `no`    | global  | no       | **Strict SNI:** When set to `yes`, requires SNI for HTTPS connections and rejects connections without valid SNI. |

    !!! warning "SNI Enforcement"
        Enabling strict SNI validation provides stronger security but may cause issues if BunkerWeb is behind a reverse proxy that forwards HTTPS requests without preserving SNI information. Test thoroughly before enabling in production environments. `DISABLE_DEFAULT_SERVER_STRICT_SNI` only has a default server to enforce it on (`MULTISITE=yes`, or `DISABLE_DEFAULT_SERVER=yes` in single-site) — in plain single-site it is silently inert, since your own service's block is already NGINX's default.

=== "Service Mode"

    **Declaring a service's purpose**

    | Setting        | Default    | Context   | Multiple | Description                                                                                                                          |
    | -------------- | ---------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------- |
    | `SERVICE_MODE` | `standard` | multisite | no       | **Service Mode:** `standard` for an ordinary service, `redirect_only` for a listener that does nothing but redirect.                   |

    `SERVICE_MODE` is the declared purpose of a service, read by the central PRO quota classifier. A service explicitly declared `redirect_only` and carrying **nothing but** a redirect profile (no reverse proxy, no custom config, no attached resource other than a redirect or a certificate) is meant to be exempt from the PRO service quota, without a cap on how many of them exist — the exemption is never inferred from `REDIRECT_TO` or any other setting.

    !!! info "The exemption is not live yet"
        The classification rule and its tests are complete, but the exemption itself is gated behind an internal flag that a later release flips on. Until then, a valid `redirect_only` declaration is still billed exactly like an ordinary service, so declaring one today changes nothing about what is billed — it only prepares the service for when the exemption ships. (A `redirect_only` service carrying a forbidden capability is billed too, regardless of the flag — the exemption is opt-in for the operator, never opt-out of billing.)

=== "Configuring the Default Server"

    **The default server is a service you can edit**

    The block that answers requests matching no configured service — an unknown hostname, a raw IP address, a `Host` nobody serves — is exposed as a **reserved service named `default-server`**. It appears pinned at the top of the services list in the web UI and is returned by `GET /services` flagged `reserved: true`.

    !!! warning "Multisite only"
        This is a **multisite feature**: everything on this page applies when `MULTISITE` is `yes`. Per-service settings are only materialised and only resolvable at runtime in multisite mode, so with `MULTISITE=no` the reserved service is inert and invisible — the reserved row is not listed by `GET /services`, not shown in the web UI, never appears in `SERVER_NAME` — a service of *yours* that happens to carry that name is a different matter, see the upgrade note at the end of this paragraph — and the three phase runners below are not rendered. The default server behaves exactly as it did before 1.7, and the global `DEFAULT_SERVER_SSL_*` certificate override is stored but served only where a default server block exists: with `MULTISITE=no` that means `DISABLE_DEFAULT_SERVER=yes`, otherwise your single service's own block is NGINX's default and answers the unmatched requests with its own certificate (the job logs a warning saying so). On an existing single-site deployment the row is not created at all; on a brand-new install it may be created before `MULTISITE` has been written for the first time, in which case it simply sits in the database doing nothing. Set `MULTISITE=yes` and the reserved service is there at the next configuration save, with no restart. If a service of yours is already named `default-server`, it is **not** adopted: an error is logged naming it, and — unlike the reserved service — it can still be renamed and deleted so you can move it out of the way. With `MULTISITE=no` it also keeps being served exactly like any other service of yours: the name stays in `SERVER_NAME` and its `server{}` block is rendered, with a warning at each generation asking you to rename it before you switch `MULTISITE` on.

    It is a real service row, so its certificate, TLS settings, response headers, error pages and whitelist are stored and edited exactly like any other service's. It is also permanent: it cannot be created, renamed, converted to a draft or deleted, it is never counted against the PRO service quota, and an autoconf deployment that removes its last ingress does not remove it.

    Only the settings that make sense without a hostname are offered on its page: the certificate providers, TLS, `errors`, `headers`, `whitelist` and the miscellaneous settings. Reverse proxy, gRPC, redirects, sessions, antibot, mTLS, CORS and HTTP basic auth are not — there is no `Host` to route and no service identity to bind to, so those settings would be stored and never applied.

    Those settings really run: the default server executes the `set`, `access` and `header` phases of that curated subset, which it never did before. So that upgrading a deployment does not change what its catch-all block answers, the reserved service is **seeded** on creation with `AUTO_REDIRECT_HTTP_TO_HTTPS=no`, `REDIRECT_HTTP_TO_HTTPS=no` and `USE_WHITELIST=no` — visible on its page, and yours to change. Only on creation: an existing row is never rewritten. On a **fresh** install the row can be created before the settings table is populated, in which case it carries no seeded values and the catch-all follows your global settings; upgrades, where there is behaviour to preserve, always seed.

    One behaviour is new by design: `ALLOWED_METHODS` now applies here too, so a request to a hostname you do not serve using a method outside `GET|POST|HEAD|QUERY` is answered with `405` instead of the default page. Bans are enforced on the default server and the response headers are emitted there, both of which are the point of making it configurable.

    !!! info "Where the certificate lives"
        The certificate the default server presents is set with the four **global** `DEFAULT_SERVER_SSL_*` settings of the [Custom SSL certificate](#custom-ssl-certificate) plugin, not with a per-service one. The Default server page links straight to them.

    **Stream (TCP) catch-all**

    In `stream`, there is no SNI on plain TCP and none at all on UDP, so NGINX selects a block by `address:port` alone: a default server on a port a service listens on would win there and answer that service's traffic. The stream default server is therefore opt-in and owns its own ports.

    | Setting                        | Default | Context   | Multiple | Description                                                                                                                                                             |
    | ------------------------------ | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `DEFAULT_SERVER_STREAM_PORTS`  |         | multisite | yes      | **Default Server Stream Ports:** Ports on which the default server accepts stream (TCP) connections matching no configured service. Empty disables it, which is the default. |
    | `DEFAULT_SERVER_STREAM_PORTS_SSL` |      | multisite | yes      | **Default Server Stream Ports (TLS):** Which of those ports are served over TLS. Must be a subset of `DEFAULT_SERVER_STREAM_PORTS`; empty means plain TCP only.               |

    Set it on the reserved service, for example `default-server_DEFAULT_SERVER_STREAM_PORTS=9000` (and `_1`, `_2`, … for more ports). It is a multisite setting like any other, so setting it **globally** also reaches the default server and opens the listener there — if that is not what you want, scope it to `default-server`.

    Three kinds of port are **refused** when you save them on the reserved service — its page in the web UI, or `PATCH /services/default-server` — each naming what already holds it: a port any stream service listens on (without SNI the default server would answer that service's traffic), a port used by an HTTP or HTTPS listener anywhere in the deployment, and a port BunkerWeb binds for itself (the healthcheck server, the internal API, and on the all-in-one image its web UI and API service). The middle one is not a preference: `http{}` and `stream{}` open their own sockets, so the same port in both makes NGINX refuse to start — and `8080`, the default `HTTP_PORT`, is exactly that case.

    Written **globally** instead, the same value is accepted — the global settings page is not the reserved service's save path — and resolved at generation time: the offending port is dropped from the default server's block and the reason is logged. The same happens to a port a stream service claims *after* you saved it. Either way the real service always keeps its port.

    A port also listed in `DEFAULT_SERVER_STREAM_PORTS_SSL` is served with `ssl` and presents the `DEFAULT_SERVER_SSL_*` certificate. That list is the TLS switch of the ports above, not a second set of listeners: a port in it that `DEFAULT_SERVER_STREAM_PORTS` does not contain is refused when you save it, and dropped with a log line if it reached the database another way. Every connection is answered and closed; the stream default server never proxies.

=== "Deny HTTP Status"

    **HTTP Status Control**

    The first step in handling denied client access is defining the appropriate action. This can be configured using the `DENY_HTTP_STATUS` setting. When BunkerWeb denies a request, you can control its response using this setting. By default, it returns a `403 Forbidden` status, displaying a web page or custom content to the client.

    Alternatively, setting it to `444` closes the connection immediately without sending any response. This [non-standard status code](https://http.dev/444), specific to NGINX, is useful for silently dropping unwanted requests.

    | Setting            | Default | Context | Multiple | Description                                                                                                         |
    | ------------------ | ------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------- |
    | `DENY_HTTP_STATUS` | `403`   | global  | no       | **Deny HTTP Status:** HTTP status code to send when request is denied (403 or 444). Code 444 closes the connection. |

    !!! warning "444 Status Code considerations"
        Since clients receive no feedback, troubleshooting can be more challenging. Setting `444` is recommended only if you have thoroughly addressed false positives, are experienced with BunkerWeb, and require a higher level of security.

    !!! info "Stream mode"
        In **stream mode**, this setting is always enforced as `444`, meaning the connection will be closed, regardless of the configured value.

=== "HTTP Methods"

    **HTTP Method Control**

    Restricting HTTP methods to only those required by your application is a fundamental security measure that adheres to the principle of least privilege. By explicitly defining acceptable HTTP methods, you can minimize the risk of exploitation through unused or dangerous methods.

    This feature is configured using the `ALLOWED_METHODS` setting, where methods are listed and separated by a `|` (default: `GET|POST|HEAD|QUERY`). If a client attempts to use a method not listed, the server will respond with a **405 - Method Not Allowed** status.

    For most websites, the default `GET|POST|HEAD|QUERY` is sufficient. If your application uses RESTful APIs, you may need to include methods like `PUT` and `DELETE`. Custom uppercase methods may also contain underscores and dashes for compatibility with non-standard protocols (e.g. `CCM_POST`, `M-SEARCH`).

    !!! success "Security Benefits"
        - Prevents exploitation of unused or unnecessary HTTP methods
        - Reduces the attack surface by disabling potentially harmful methods
        - Blocks HTTP method enumeration techniques used by attackers

    | Setting           | Default           | Context   | Multiple | Description                                                                            |
    | ----------------- | ----------------- | --------- | -------- | -------------------------------------------------------------------------------------- |
    | `ALLOWED_METHODS` | `GET\|POST\|HEAD\|QUERY` | multisite | no       | **HTTP Methods:** List of HTTP methods that are allowed, separated by pipe characters. Custom uppercase methods may contain underscores and dashes. |

    !!! abstract "CORS and Pre-flight Requests"
        When `USE_CORS` is `yes`, CORS pre-flight requests (an `OPTIONS` request carrying the `Origin` and `Access-Control-Request-Method` headers) reach the [CORS](#cors) plugin even if `OPTIONS` is not in `ALLOWED_METHODS`. Any other `OPTIONS` request still needs `OPTIONS` in this list.

    !!! danger "Security Considerations"
        - **Avoid enabling `TRACE` or `CONNECT`:** These methods are rarely needed and can introduce significant security risks, such as enabling Cross-Site Tracing (XST) or tunneling attacks.
        - **Regularly review allowed methods:** Periodically audit the `ALLOWED_METHODS` setting to ensure it aligns with your application's current requirements.
        - **Test thoroughly before deployment:** Changes to HTTP method restrictions can impact application functionality. Validate your configuration in a staging environment before applying it to production.

=== "Request Size Limits"

    **Request Size Limits**

    The maximum request body size can be controlled using the `MAX_CLIENT_SIZE` setting (default: `10m`). Accepted values follow the syntax described [here](https://nginx.org/en/docs/syntax.html).

    !!! success "Security Benefits"
        - Protects against denial-of-service attacks caused by excessive payload sizes
        - Mitigates buffer overflow vulnerabilities
        - Prevents file upload attacks
        - Reduces the risk of server resource exhaustion

    | Setting           | Default | Context   | Multiple | Description                                                                                                                            |
    | ----------------- | ------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------- |
    | `MAX_CLIENT_SIZE` | `10m`   | multisite | no       | **Maximum Request Size:** The maximum allowed size for client request bodies (e.g., file uploads).                                     |
    | `MAX_HEADERS`     | `100`   | global    | no       | **Maximum Headers:** Maximum number of header lines per request. Requests exceeding this limit are rejected with `400 Bad Request`.    |

    !!! tip "Request Size Configuration Best Practices"
        If you need to allow a request body of unlimited size, you can set the `MAX_CLIENT_SIZE` value to `0`. However, this is **not recommended** due to potential security and performance risks.

        **Best Practices:**

        - Always configure `MAX_CLIENT_SIZE` to the smallest value that meets your application's legitimate requirements.
        - Regularly review and adjust this setting to align with your application's evolving needs.
        - Avoid setting `0` unless absolutely necessary, as it can expose your server to denial-of-service attacks and resource exhaustion.

        By carefully managing this setting, you can ensure optimal security and performance for your application.

=== "Protocol Support"

    **HTTP Protocol Settings**

    Modern HTTP protocols like HTTP/2 and HTTP/3 improve performance and security. BunkerWeb allows easy configuration of these protocols.

    !!! success "Security and Performance Benefits"
        - **Security Advantages:** Modern protocols like HTTP/2 and HTTP/3 enforce TLS/HTTPS by default, reduce susceptibility to certain attacks, and improve privacy through encrypted headers (HTTP/3).
        - **Performance Benefits:** Features like multiplexing, header compression, server push, and binary data transfer enhance speed and efficiency.

    | Setting              | Default | Context   | Multiple | Description                                                             |
    | -------------------- | ------- | --------- | -------- | ----------------------------------------------------------------------- |
    | `LISTEN_HTTP`        | `yes`   | multisite | no       | **HTTP Listen:** Respond to (insecure) HTTP requests when set to `yes`. Can also be disabled by leaving `HTTP_PORT` empty. |
    | `HTTP2`              | `yes`   | multisite | no       | **HTTP2:** Support HTTP2 protocol when HTTPS is enabled.                |
    | `HTTP3`              | `yes`   | multisite | no       | **HTTP3:** Support HTTP3 protocol when HTTPS is enabled.                |
    | `HTTP3_ALT_SVC_PORT` | `443`   | multisite | no       | **HTTP3 Alt-Svc Port:** Port to use in the Alt-Svc header for HTTP3.    |

    !!! example "About HTTP/3"
        HTTP/3, the latest version of the Hypertext Transfer Protocol, uses QUIC over UDP instead of TCP, addressing issues like head-of-line blocking for faster, more reliable connections.

        NGINX introduced experimental support for HTTP/3 and QUIC starting with version 1.25.0. However, this feature is still experimental, and caution is advised for production use. For more details, see [NGINX's official documentation](https://nginx.org/en/docs/quic.html).

        Thorough testing is recommended before enabling HTTP/3 in production environments.

        HTTP/3 is silently disabled when `USE_PROXY_PROTOCOL` is set to `yes`. NGINX cannot read the PROXY protocol header on a QUIC listener, so no `quic` listener and no `Alt-Svc` header are generated even though `HTTP3` still reports `yes`, and `LIMIT_CONN_MAX_HTTP3` has no effect. Terminate the PROXY protocol upstream, or accept HTTP/1.1 and HTTP/2 only.

=== "Static File Serving"

    **File Serving Configuration**

    BunkerWeb can serve static files directly or act as a reverse proxy to an application server. By default, files are served from `/var/www/html/{server_name}`.

    | Setting       | Default                       | Context   | Multiple | Description                                                                                            |
    | ------------- | ----------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------ |
    | `SERVE_FILES` | `yes`                         | multisite | no       | **Serve Files:** When set to `yes`, BunkerWeb will serve static files from the configured root folder. |
    | `ROOT_FOLDER` | `/var/www/html/{server_name}` | multisite | no       | **Root Folder:** The directory from which to serve static files. Empty means use the default location. |

    !!! tip "Best Practices for Static File Serving"
        - **Direct Serving:** Enable file serving (`SERVE_FILES=yes`) when BunkerWeb is responsible for serving static files directly.
        - **Reverse Proxy:** If BunkerWeb acts as a reverse proxy, **deactivate file serving** (`SERVE_FILES=no`) to reduce the attack surface and avoid exposing unnecessary directories.
        - **Permissions:** Ensure proper file permissions and path configurations to prevent unauthorized access.
        - **Security:** Avoid exposing sensitive directories or files through misconfigurations.

        By carefully managing static file serving, you can optimize performance while maintaining a secure environment.

=== "System Settings"

    **Plugin and System Management**

    These settings manage BunkerWeb's interaction with external systems and contribute to improving the product through optional anonymous usage statistics.

    **Anonymous Reporting**

    Anonymous reporting provides the BunkerWeb team with insights into how the software is being used. This helps identify areas for improvement and prioritize feature development. The reports are strictly statistical and do not include any sensitive or personally identifiable information. They cover:

    - Enabled features
    - General configuration patterns

    You can disable this feature if desired by setting `SEND_ANONYMOUS_REPORT` to `no`.

    **External Plugins**

    External plugins enable you to extend BunkerWeb's functionality by integrating third-party modules. This allows for additional customization and advanced use cases.

    !!! danger "External Plugin Security"
        **External plugins can introduce security risks if not properly vetted.** Follow these best practices to minimize potential threats:

        - Only use plugins from trusted sources.
        - Verify plugin integrity using checksums when available.
        - Regularly review and update plugins to ensure security and compatibility.

        For more details, refer to the [Plugins documentation](plugins.md).

    | Setting                 | Default | Context | Multiple | Description                                                                    |
    | ----------------------- | ------- | ------- | -------- | ------------------------------------------------------------------------------ |
    | `SEND_ANONYMOUS_REPORT` | `yes`   | global  | no       | **Anonymous Reports:** Send anonymous usage reports to BunkerWeb maintainers.  |
    | `EXTERNAL_PLUGIN_URLS`  |         | global  | no       | **External Plugins:** URLs for external plugins to download (space-separated). At most 50 MiB per URL; append `#sha256=<digest>` to pin content; plain `http://` is deprecated and will be refused in 1.7.0. Removing a URL uninstalls the plugins it provided, with their saved values, once every other URL downloads; plugins added by hand or uploaded in the web UI are never removed. |

=== "File Caching"

    **File Cache Optimization**

    The open file cache improves performance by storing file descriptors and metadata in memory, reducing the need for repeated file system operations.

    !!! success "Benefits of File Caching"
        - **Performance:** Reduces filesystem I/O, decreases latency, and lowers CPU usage for file operations.
        - **Security:** Mitigates timing attacks by caching error responses and reduces the impact of DoS attacks targeting the filesystem.

    | Setting                    | Default                 | Context   | Multiple | Description                                                                                          |
    | -------------------------- | ----------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------- |
    | `USE_OPEN_FILE_CACHE`      | `no`                    | multisite | no       | **Enable Cache:** Enable caching of file descriptors and metadata to improve performance.            |
    | `OPEN_FILE_CACHE`          | `max=1000 inactive=20s` | multisite | no       | **Cache Configuration:** Configure the open file cache (e.g., maximum entries and inactive timeout). |
    | `OPEN_FILE_CACHE_ERRORS`   | `yes`                   | multisite | no       | **Cache Errors:** Cache file descriptor lookup errors as well as successful lookups.                 |
    | `OPEN_FILE_CACHE_MIN_USES` | `2`                     | multisite | no       | **Minimum Uses:** Minimum number of accesses during the inactive period for a file to remain cached. |
    | `OPEN_FILE_CACHE_VALID`    | `30s`                   | multisite | no       | **Cache Validity:** Time after which cached elements are revalidated.                                |

    **Configuration Guide**

    To enable and configure file caching:
    1. Set `USE_OPEN_FILE_CACHE` to `yes` to activate the feature.
    2. Adjust `OPEN_FILE_CACHE` parameters to define the maximum number of cached entries and their inactive timeout.
    3. Use `OPEN_FILE_CACHE_ERRORS` to cache both successful and failed lookups, reducing repeated filesystem operations.
    4. Set `OPEN_FILE_CACHE_MIN_USES` to specify the minimum number of accesses required for a file to remain cached.
    5. Define the cache validity period with `OPEN_FILE_CACHE_VALID` to control how often cached elements are revalidated.

    !!! tip "Best Practices"
        - Enable file caching for websites with many static files to improve performance.
        - Regularly review and fine-tune cache settings to balance performance and resource usage.
        - In dynamic environments where files change frequently, consider reducing the cache validity period or disabling the feature to ensure content freshness.

### Example Configurations

=== "Default Server Security"

    Example configuration for disabling the default server and enforcing strict SNI:

    ```yaml
    DISABLE_DEFAULT_SERVER: "yes"
    DISABLE_DEFAULT_SERVER_STRICT_SNI: "yes"
    ```

=== "Deny HTTP Status"

    Example configuration for silently dropping unwanted requests:

    ```yaml
    DENY_HTTP_STATUS: "444"
    ```

=== "HTTP Methods"

    Example configuration for restricting HTTP methods to only those required by a RESTful API:

    ```yaml
    ALLOWED_METHODS: "GET|POST|PUT|DELETE"
    ```

=== "Request Size Limits"

    Example configuration for limiting the maximum request body size:

    ```yaml
    MAX_CLIENT_SIZE: "5m"
    ```

=== "Protocol Support"

    Example configuration for enabling HTTP/2 and HTTP/3 with a custom Alt-Svc port:

    ```yaml
    HTTP2: "yes"
    HTTP3: "yes"
    HTTP3_ALT_SVC_PORT: "443"
    ```

=== "Static File Serving"

    Example configuration for serving static files from a custom root folder:

    ```yaml
    SERVE_FILES: "yes"
    ROOT_FOLDER: "/var/www/custom-folder"
    ```

=== "File Caching"

    Example configuration for enabling and optimizing file caching:

    ```yaml
    USE_OPEN_FILE_CACHE: "yes"
    OPEN_FILE_CACHE: "max=2000 inactive=30s"
    OPEN_FILE_CACHE_ERRORS: "yes"
    OPEN_FILE_CACHE_MIN_USES: "3"
    OPEN_FILE_CACHE_VALID: "60s"
    ```

## ModSecurity

STREAM support :x:

The ModSecurity plugin integrates the powerful [ModSecurity](https://modsecurity.org) Web Application Firewall (WAF) into BunkerWeb. This integration delivers robust protection against a wide range of web attacks by leveraging the [OWASP Core Rule Set (CRS)](https://coreruleset.org) to detect and block threats such as SQL injection, cross-site scripting (XSS), local file inclusion, and more.

**How it works:**

1. When a request is received, ModSecurity evaluates it against the active rule set.
2. The OWASP Core Rule Set inspects headers, cookies, URL parameters, and body content.
3. Each detected violation contributes to an overall anomaly score.
4. If this score exceeds the configured threshold, the request is blocked.
5. Detailed logs are created to help diagnose which rules were triggered and why.

!!! success "Key benefits"

      1. **Industry Standard Protection:** Utilizes the widely used open-source ModSecurity firewall.
      2. **OWASP Core Rule Set:** Employs community-maintained rules covering the OWASP Top Ten and more.
      3. **Configurable Security Levels:** Adjust paranoia levels to balance security with potential false positives.
      4. **Detailed Logging:** Provides thorough audit logs for attack analysis.
      5. **Plugin Support:** Extend protection with optional CRS plugins tailored to your applications.

### How to Use

Follow these steps to configure and use ModSecurity:

1. **Enable the feature:** ModSecurity is enabled by default. This can be controlled using the `USE_MODSECURITY` setting.
2. **Select a CRS version:** Choose a version of the OWASP Core Rule Set (v3 or v4).
3. **Add plugins:** Optionally activate CRS plugins to enhance rule coverage.
4. **Monitor and tune:** Use logs and the [web UI](web-ui.md) to identify false positives and adjust settings.

### Configuration Settings

| Setting                               | Default                               | Context   | Multiple | Description                                                                                                                                                                               |
| ------------------------------------- | ------------------------------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MODSECURITY`                     | `yes`                                 | multisite | no       | **Enable ModSecurity:** Turn on ModSecurity Web Application Firewall protection.                                                                                                          |
| `USE_MODSECURITY_CRS`                 | `yes`                                 | multisite | no       | **Use Core Rule Set:** Enable the OWASP Core Rule Set for ModSecurity.                                                                                                                    |
| `MODSECURITY_CRS_VERSION`             | `4`                                   | multisite | no       | **CRS Version:** The version of the OWASP Core Rule Set to use. Options: `3` or `4`. Note: `nightly` is deprecated and defaults to v4.                                                    |
| `MODSECURITY_SEC_RULE_ENGINE`         | `On`                                  | multisite | no       | **Rule Engine:** Control whether rules are enforced. Options: `On`, `DetectionOnly`, or `Off`.                                                                                            |
| `MODSECURITY_SEC_AUDIT_ENGINE`        | `RelevantOnly`                        | multisite | no       | **Audit Engine:** Control how audit logging works. Options: `On`, `Off`, or `RelevantOnly`.                                                                                               |
| `MODSECURITY_SEC_AUDIT_LOG_PARTS`     | `BCFH`                                | multisite | no       | **Audit Log Parts:** Which parts of requests/responses to include in audit logs.                                                                                                          |
| `MODSECURITY_SEC_AUDIT_LOG`           | `/var/log/bunkerweb/modsec_audit.log` | multisite | no       | **Audit Log Path:** Path of the file ModSecurity writes audit entries to. Must be a regular file: the Serial audit writer locks it, which a pipe or stream can't support. Must end in `.log`, under `/var/log/bunkerweb/`.                 |
| `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` | `131072`                              | multisite | no       | **Request Body Limit (No Files):** Maximum size for request bodies without file uploads. Accepts plain bytes or human‑readable suffix (`k`, `m`, `g`), e.g. `131072`, `256k`, `1m`, `2g`. |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT`  |                                       | multisite | no       | **Request Body Limit:** Maximum request body size that ModSecurity will inspect (accepts `k`/`m`/`g` suffixes). Requests exceeding it are handled per `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION`. Empty derives it from `MAX_CLIENT_SIZE`; NGINX enforces `MAX_CLIENT_SIZE` before ModSecurity ever sees the request, so a value higher than it has no effect. |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION` | `Reject`                        | multisite | no       | **Request Body Limit Action:** `Reject` answers `403` for a request over the body limit (a request over `MAX_CLIENT_SIZE` gets `413` from NGINX first); `ProcessPartial` inspects only the portion within the limit and forwards the rest to the backend — useful for large uploads, but it reduces WAF coverage for non-file content types like JSON or form data. |
| `USE_MODSECURITY_CRS_PLUGINS`         | `yes`                                 | multisite | no       | **Enable CRS Plugins:** Enable additional plugin rule sets for the Core Rule Set.                                                                                                         |
| `MODSECURITY_CRS_PLUGINS`             |                                       | multisite | no       | **CRS Plugins List:** Space-separated list of plugins to download and install (`plugin-name[/tag]` or URL).                                                                               |
| `USE_MODSECURITY_GLOBAL_CRS`          | `no`                                  | global    | no       | **Global CRS:** When enabled, applies CRS rules globally at the HTTP level rather than per server.                                                                                        |

!!! warning "ModSecurity and the OWASP Core Rule Set"
    **We strongly recommend keeping both ModSecurity and the OWASP Core Rule Set (CRS) enabled** to provide robust protection against common web vulnerabilities. While occasional false positives may occur, they can be resolved with some effort by fine-tuning rules or using predefined exclusions.

    The CRS team actively maintains a list of exclusions for popular applications such as WordPress, Nextcloud, Drupal, and Cpanel, making it easier to integrate without impacting functionality. The security benefits far outweigh the minimal configuration effort required to address false positives.

!!! warning "Safety recommendation for large uploads"
    ModSecurity buffers the full request body in memory and cannot cap it for multi-GB uploads, which can OOM the worker. If — **and only if** — a reverse-proxy URL is used *exclusively* for file uploads (e.g. a dedicated `/upload` endpoint), set `REVERSE_PROXY_MODSECURITY_N: "no"` on that URL to emit `modsecurity off;` in its `location` block. Do not disable it on mixed-use URLs: you would lose WAF coverage on everything served by that location.

    To keep uploads protected after bypassing ModSecurity, pair this with a file-scanning plugin such as [ClamAV](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) or [VirusTotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal) — they inspect the uploaded file itself instead of the raw request body.

!!! warning "Range requests"
    While ModSecurity is on, the connector ignores the `Range` and `If-Range` request headers for the responses BunkerWeb produces itself, static files and cached responses, and removes `Accept-Ranges`. Those come back whole (200 instead of 206), so a client cannot choose which bytes of them get inspected. An uncached reverse-proxied request still reaches the backend with its `Range` header, so the backend can answer 206 and only that part is available for inspection.

    Keep ModSecurity on for the service. If one path really needs byte ranges (video, resumable downloads), turn ModSecurity off for that path only: set `REVERSE_PROXY_MODSECURITY_N=no` on a reverse-proxy URL dedicated to those files, or add a `server-http` custom configuration with a `location` for that path containing `modsecurity off;`. Everything outside that path stays inspected.

### Available CRS Versions

Select a CRS version to best match your security needs:

- **`3`**: Stable [v3.3.10](https://github.com/coreruleset/coreruleset/releases/tag/v3.3.10).
- **`4`**: Stable [v4.32.0](https://github.com/coreruleset/coreruleset/releases/tag/v4.32.0) (**default**).

!!! warning "Nightly Build Deprecated"
    The `nightly` option for `MODSECURITY_CRS_VERSION` has been deprecated as the OWASP Core Rule Set project has discontinued nightly releases. If your configuration still uses `nightly`, CRS v4 will be used instead. Please update your configuration to use `MODSECURITY_CRS_VERSION=4`.

!!! tip "Paranoia Levels"
    The OWASP Core Rule Set uses "paranoia levels" (PL) to control rule strictness:

    - **PL1 (default):** Basic protection with minimal false positives
    - **PL2:** Tighter security with more strict pattern matching
    - **PL3:** Enhanced security with stricter validation
    - **PL4:** Maximum security with very strict rules (may cause many false positives)

    You can set the paranoia level by adding a custom configuration file in `/etc/bunkerweb/configs/modsec-crs/`.

### Custom Configurations {#custom-configurations}

Tuning ModSecurity and the OWASP Core Rule Set (CRS) can be achieved through custom configurations. These configurations allow you to customize behavior at specific stages of the security rules processing:

- **`modsec-crs`**: Applied **before** the OWASP Core Rule Set is loaded.
- **`modsec`**: Applied **after** the OWASP Core Rule Set is loaded. This is also used if the CRS is not loaded at all.
- **`crs-plugins-before`**: Applied **before** the CRS plugins are loaded.
- **`crs-plugins-after`**: Applied **after** the CRS plugins are loaded.

This structure provides flexibility, allowing you to fine-tune ModSecurity and CRS settings to suit your application's specific needs while maintaining a clear configuration flow.

#### Adding CRS Exclusions with `modsec-crs`

You can use a custom configuration of type `modsec-crs` to add exclusions for specific use cases, such as enabling predefined exclusions for WordPress:

```conf
SecAction \
 "id:900130,\
  phase:1,\
  nolog,\
  pass,\
  t:none,\
  setvar:tx.crs_exclusions_wordpress=1"
```

In this example:

- The action is executed in **Phase 1** (early in the request lifecycle).
- It enables WordPress-specific CRS exclusions by setting the variable `tx.crs_exclusions_wordpress`.

#### Updating CRS Rules with `modsec`

To fine-tune the loaded CRS rules, you can use a custom configuration of type `modsec`. For example, you can remove specific rules or tags for certain request paths:

```conf
SecRule REQUEST_FILENAME "/wp-admin/admin-ajax.php" "id:1,ctl:ruleRemoveByTag=attack-xss,ctl:ruleRemoveByTag=attack-rce"
SecRule REQUEST_FILENAME "/wp-admin/options.php" "id:2,ctl:ruleRemoveByTag=attack-xss"
SecRule REQUEST_FILENAME "^/wp-json/yoast" "id:3,ctl:ruleRemoveById=930120"
```

In this example:

- **Rule 1**: Removes rules tagged as `attack-xss` and `attack-rce` for requests to `/wp-admin/admin-ajax.php`.
- **Rule 2**: Removes rules tagged as `attack-xss` for requests to `/wp-admin/options.php`.
- **Rule 3**: Removes a specific rule (ID `930120`) for requests matching `/wp-json/yoast`.

!!! info "Order of execution"
    The execution order for ModSecurity in BunkerWeb is as follows, ensuring a clear and logical progression of rule application:

    1. **OWASP CRS Configuration**: Base configuration for the OWASP Core Rule Set.
    2. **Custom Plugins Configuration (`crs-plugins-before`)**: Settings specific to plugins, applied before any CRS rules.
    3. **Custom Plugin Rules (Before CRS Rules) (`crs-plugins-before`)**: Custom rules for plugins executed prior to CRS rules.
    4. **Downloaded Plugins Configuration**: Configuration for externally downloaded plugins.
    5. **Downloaded Plugin Rules (Before CRS Rules)**: Rules for downloaded plugins executed before CRS rules.
    6. **Custom CRS Rules (`modsec-crs`)**: User-defined rules applied before loading the CRS rules.
    7. **OWASP CRS Rules**: The core set of security rules provided by OWASP.
    8. **Custom Plugin Rules (After CRS Rules) (`crs-plugins-after`)**: Custom plugin rules executed after CRS rules.
    9. **Downloaded Plugin Rules (After CRS Rules)**: Rules for downloaded plugins executed after CRS rules.
    10. **Custom Rules (`modsec`)**: User-defined rules applied after all CRS and plugin rules.

    **Key Notes**:

    - **Pre-CRS customizations** (`crs-plugins-before`, `modsec-crs`) allow you to define exceptions or preparatory rules before the core CRS rules are loaded.
    - **Post-CRS customizations** (`crs-plugins-after`, `modsec`) are ideal for overriding or extending rules after CRS and plugin rules have been applied.
    - This structure provides maximum flexibility, enabling precise control over rule execution and customization while maintaining a strong security baseline.

### OWASP CRS Plugins

The OWASP Core Rule Set also supports a range of **plugins** designed to extend its functionality and improve compatibility with specific applications or environments. These plugins can help fine-tune the CRS for use with popular platforms such as WordPress, Nextcloud, and Drupal, or even custom setups. For more information and a list of available plugins, refer to the [OWASP CRS plugin registry](https://github.com/coreruleset/plugin-registry).

!!! tip "Plugin download"
    The `MODSECURITY_CRS_PLUGINS` setting allows you to download and install plugins to extend the functionality of the OWASP Core Rule Set (CRS). This setting accepts a list of plugin names with optional tags or URLs, making it easy to integrate additional security features tailored to your specific needs.

    Here's a non-exhaustive list of accepted values for the `MODSECURITY_CRS_PLUGINS` setting:

    * `fake-bot` - Download the latest release of the plugin.
    * `wordpress-rule-exclusions/v1.0.0` - Download the version 1.0.0 of the plugin.
    * `https://github.com/coreruleset/dos-protection-plugin-modsecurity/archive/refs/heads/main.zip` - Download the plugin directly from the URL.

If a requested plugin cannot be resolved or downloaded, for example because its name is not in the registry, the job keeps the whole previously installed set and logs an error. This lasts until you correct or remove that entry.

!!! warning "False Positives"
    Higher security settings may block legitimate traffic. Start with the default settings and monitor logs before increasing security levels. Be prepared to add exclusion rules for your specific application needs.

### Example Configurations

=== "Basic Configuration"

    A standard configuration with ModSecurity and CRS v4 enabled:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    ```

=== "Detection-Only Mode"

    Configuration for monitoring potential threats without blocking:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "DetectionOnly"
    MODSECURITY_SEC_AUDIT_ENGINE: "On"
    MODSECURITY_SEC_AUDIT_LOG_PARTS: "BCEFHJK"
    ```

=== "Advanced Configuration with Plugins"

    Configuration with CRS v4 and plugins enabled for additional protection:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    USE_MODSECURITY_CRS_PLUGINS: "yes"
    MODSECURITY_CRS_PLUGINS: "wordpress-rule-exclusions fake-bot"
    MODSECURITY_REQ_BODY_NO_FILES_LIMIT: "262144"
    ```

=== "Legacy Configuration"

    Configuration using CRS v3 for compatibility with older setups:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "3"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    ```

=== "Global ModSecurity"

    Configuration applying ModSecurity globally across all HTTP connections:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    USE_MODSECURITY_GLOBAL_CRS: "yes"
    ```

!!! note "Human-readable size values"
    For size settings like `MODSECURITY_REQ_BODY_NO_FILES_LIMIT`, the suffixes `k`, `m`, and `g` (case-insensitive) are supported and represent kibibytes, mebibytes, and gibibytes (multiples of 1024). Examples: `256k` = 262144, `1m` = 1048576, `2g` = 2147483648.

### Changes applied without a reload

The running NGINX workers take a change of these without a reload: the settings of this page, `SECURITY_MODE`, the CRS version and plugins, and the `modsec`, `modsec-crs`, `crs-plugins-before` and `crs-plugins-after` custom configurations. Each worker builds the new rules beside the current ones, then swaps them. A request already running finishes with the rules it started with.

BunkerWeb reloads instead when:

- `USE_MODSECURITY`, `USE_MODSECURITY_GLOBAL_CRS`, `DENY_HTTP_STATUS` or `MAX_CLIENT_SIZE` changes;
- a rule file can't be loaded: the reload then refuses it and the running configuration stays;
- a worker would hold too many rule sets of its own, for example after a global setting that changes the rules of many services: 4 at most, fewer with many `WORKER_PROCESSES`. A rule set with the Core Rule Set takes about 30 MB in each worker until the next reload;
- a file that is not a `.conf` file changes in those custom configurations or in a CRS plugin and no rule is known to read it, for example when you remove a CRS plugin that ships a script or a data file;
- BunkerWeb can't tell which files your rules include (a wildcard in a folder name or outside the BunkerWeb folders, a file outside those folders, an `Include` or a data file inside `modsecurity_rules`), or they use `modsecurity_rules_remote`.

A worker that NGINX starts after such a change loads the new rules before it serves requests. If it can't, it answers 503 to every request ModSecurity would inspect until it can.

### Concurrent audit logs

| Setting | Default | Description |
| --- | --- | --- |
| `MODSECURITY_SEC_AUDIT_LOG_TYPE` | `Serial` | Writer: `Serial` (default) or `Concurrent`. |
| `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR` | | Empty by default; required absolute storage directory for `Concurrent`. |

Set `MODSECURITY_SEC_AUDIT_LOG_TYPE=Concurrent` and `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR=/var/log/bunkerweb/audit`. BunkerWeb creates a missing directory on every instance when it starts and before each reload, owned by the nginx user with mode `0750` (never world-accessible). A directory you provision yourself, for example a persistent mount, is kept as it is and must be writable and searchable by the nginx worker. Use a persistent mount for retained records. BunkerWeb rejects invalid candidates before applying them: a start or reload that cannot create or use the directory is refused, and the running configuration stays in place. In global CRS mode (`USE_MODSECURITY_GLOBAL_CRS=yes`), configure both settings globally; service overrides do not select a separate writer.

`MODSECURITY_SEC_AUDIT_LOG` stays the regular, lockable `.log` file: it contains complete records with `Serial`, and an index pointing to per-transaction files with `Concurrent`. The existing index path and its rotation rules are unchanged. The operator must manage disk capacity, access permissions and recursive retention of the dated subdirectories. Rotating the index does not remove transaction files. Check compatibility of log readers that expect Serial records before switching.

Concurrent changes how records are stored; it does not sample requests or reduce the audit data selected by `MODSECURITY_SEC_AUDIT_LOG_PARTS`. Size storage for your request rate, selected parts and retention period; measure record sizes with representative traffic instead of assuming a fixed cost per blocked request.

### Audit log format

| Setting | Default | Description |
| --- | --- | --- |
| `MODSECURITY_SEC_AUDIT_LOG_FORMAT` | `Native` | Audit log format: `Native` (default) or `JSON` (one JSON object per entry). In global CRS mode, set it globally. |

`Native` renders no `SecAuditLogFormat` directive, so a `SecAuditLogFormat JSON` in your own `modsec` custom configuration keeps working. `JSON` writes one JSON object per audit entry, which log shippers such as Splunk parse directly (see [Send logs to Splunk](advanced.md#send-logs-to-splunk)).

## Monitoring <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM support :x:

BunkerWeb monitoring pro system. This plugin is a prerequisite for some other plugins.

| Setting                        | Default | Context | Multiple | Description                                                                 |
| ------------------------------ | ------- | ------- | -------- | --------------------------------------------------------------------------- |
| `USE_MONITORING`               | `yes`   | global  | no       | Enable monitoring of BunkerWeb.                                             |
| `MONITORING_METRICS_DICT_SIZE` | `10M`   | global  | no       | Size of the dict to store monitoring metrics.                               |
| `MONITORING_IGNORE_URLS`       |         | global  | no       | List of URLs to ignore when monitoring separated with spaces (e.g. /health) |

## Mutual TLS

STREAM support :warning:

The Mutual TLS (mTLS) plugin protects sensitive applications by requiring visiting clients to present certificates issued by authorities you trust. With it enabled, BunkerWeb authenticates callers before their requests reach your services, keeping internal tools and partner integrations locked down.

BunkerWeb evaluates each handshake against the CA bundle and policy you configure. Clients that fail the verification rules are stopped, while compliant connections can optionally pass certificate details to upstream applications for deeper authorization decisions.

**How it works:**

1. The plugin watches HTTPS handshakes on the selected site.
2. During the TLS exchange, BunkerWeb inspects the client certificate and verifies its chain against your configured trust store.
3. The verification mode decides whether unauthenticated clients are rejected, let through, or accepted for diagnostics. See "What each mode protects" below.
4. (Optional) BunkerWeb exposes the verification outcome through `X-SSL-Client-*` headers so your application layer can apply finer-grained logic.

!!! success "Key benefits"

      1. **Strong perimeter control:** Allow only authenticated machines and users onto sensitive routes.
      2. **Flexible trust policies:** Combine strict and optional verification modes to match onboarding workflows.
      3. **Visibility for apps:** Forward certificate fingerprints and identities to downstream services for auditing.
      4. **Layered security:** Pair mTLS with other BunkerWeb plugins (rate limiting, IP filtering) for defense in depth.

### How to Use

Follow these steps to deploy mutual TLS with confidence:

1. **Enable the feature:** Set `USE_MTLS` to `yes` on the sites that require certificate authentication.
2. **Provide the CA bundle:** Point `MTLS_CA_CERTIFICATE` at a PEM file readable by the Worker, or supply the bundle inline as base64/PEM data with `MTLS_CA_CERTIFICATE_DATA`. The Worker validates, caches, and distributes the bundle to every instance, so no per-instance mounting is needed.
3. **Select the verification mode:** Pick `on` for mandatory certificates, `optional` to let clients without a certificate through (and require one only on the paths listed in `MTLS_URL`), or `optional_no_ca` for temporary diagnostics.
4. **Tune chain depth:** Adjust `MTLS_VERIFY_DEPTH` if your organization issues intermediate certificates beyond the default depth.
5. **Forward results (optional):** Keep `MTLS_FORWARD_CLIENT_HEADERS` at `yes` when upstream services should inspect the presented certificate.
6. **Maintain revocation data:** If you publish a CRL, set `MTLS_CRL` (or `MTLS_CRL_DATA`) so BunkerWeb can deny revoked certificates.
7. **Choose what plain HTTP does:** `MTLS_HTTP_POLICY` (`redirect` by default) decides what happens to plain HTTP requests that mTLS should have protected.
8. **Decide whether certificate failures count toward bans (optional):** `MTLS_COUNT_BAD_BEHAVIOR` (`no` by default) lets Bad Behavior count them.

The Worker validates the whole candidate CA bundle and every CRL before replacing either cached file. A bundle or CRL source that contains a private key is refused, because the published files are copied to every instance. A CRL is refused when it cannot be parsed, or when its issuer is part of the bundle and the signature does not verify against it; a CRL signed by a CA that is absent from the bundle is published with a warning, because NGINX builds the chain from the intermediates the client presents. An unreadable, malformed or mismatched replacement keeps the previous CA/CRL pair and logs an error. Rotate the CA and its CRL together, and correct invalid sources promptly, especially before a CRL expires. Clearing both `MTLS_CRL` and `MTLS_CRL_DATA` deliberately removes revocation checking. Removing the CA configuration, disabling mTLS, or deleting the service removes its cached material; while `USE_MTLS` stays `yes` with any mode other than `optional_no_ca`, `ssl_verify_client` then applies against a built-in placeholder CA, so every client gets a 400 with `on` and every client presenting a certificate gets a 400 with `optional`, until a CA is configured again. Effective removals request a reload.

The `client-cert` job runs every hour, so a CA bundle or CRL file you replace on disk is picked up within the hour. It logs an error for an expired CRL (every client of the CA that signed it is refused until a fresh CRL is published) and for an expired CA certificate. It logs a warning for a CRL that expires within 7 days, for a CA certificate that expires within 30 days, for a certificate of the bundle that is not a CA, and, once at least one CRL is configured, for each CA of the bundle that has no CRL. The warning for a missing CRL names each CA without a CRL: every CA that issues a certificate of the chain, the root included, must have its CRL in the set, or clients whose chain includes a certificate it issued are refused. The job still publishes the material in each case: NGINX refuses the affected clients either way, and keeping older material would be no better.

### What each mode protects

"Reaches your backend" means the request is forwarded to the service once the other BunkerWeb plugins have accepted it too.

- **`on`:** every HTTPS request needs a certificate that validates against the CA bundle. A request with no certificate or an invalid one gets a `400` from NGINX and never reaches your backend. Plain HTTP follows `MTLS_HTTP_POLICY`, on every path.
- **`optional` without `MTLS_URL`:** enforces nothing by itself. A client without a certificate reaches your backend, on HTTPS and on plain HTTP. A client that presents an invalid certificate is still refused (`400`) on HTTPS. Use it when your application reads the forwarded `X-SSL-Client-*` headers and decides for itself.
- **`optional` with `MTLS_URL`:** On a matching HTTPS path, if the client presents no certificate, BunkerWeb denies the request, returning `403` by default or closing the connection when `DENY_HTTP_STATUS=444`. On plain HTTP those paths follow `MTLS_HTTP_POLICY`. Other plain HTTP paths pass the mTLS check. On other HTTPS paths, mTLS accepts clients with a valid certificate or with no certificate. NGINX refuses invalid certificates (`400`).
- **`optional_no_ca`:** for diagnostics, not protection. NGINX asks for a certificate and tolerates the trust-chain errors (self-signed certificate, unknown issuer, untrusted chain), so a client that no CA vouches for still completes the handshake. Any other verification error still refuses the client with a `400` on HTTPS, for example an expired or revoked certificate. Without `MTLS_URL` it enforces nothing. With `MTLS_URL`, the matching paths still need a certificate that validates against a CA bundle, and with no CA bundle configured nothing can validate, so those paths deny every client.

In `SECURITY_MODE=detect`, the denials and redirects that BunkerWeb itself issues (per-path rule, plain HTTP policy, invalid `MTLS_URL` rule) are logged and not enforced, and the request goes on to the next plugin. The handshake-level check of `on` and `optional` is done by NGINX and is not affected by the security mode.

### Plain HTTP requests

A client certificate travels only inside TLS, so the handshake check cannot protect plain HTTP. For a service with `USE_MTLS` set to `yes`, `MTLS_HTTP_POLICY` decides what happens to a plain HTTP request that mTLS should have protected: every path when `MTLS_VERIFY_CLIENT` is `on`, the `MTLS_URL` paths otherwise. Under `optional` or `optional_no_ca` without `MTLS_URL`, mTLS protects nothing on HTTPS, so nothing on HTTP either.

- `redirect` (default): the client gets a `301` to the same URL over HTTPS. A request without a usable `Host` header is denied instead. It keeps the port of the `Host` header, or uses the service's own HTTPS port when the service declares one, as the SSL plugin's redirect does: where the HTTP and HTTPS ports differ without such a declaration and are not the standard 80/443 pair, the client is sent over HTTPS to the HTTP port number, so use `MTLS_HTTP_POLICY=deny` there, or redirect in front of BunkerWeb.
- `deny`: the request is refused with the deny status (`DENY_HTTP_STATUS`, `403` by default).
- `allow`: plain HTTP is served as before when `MTLS_VERIFY_CLIENT` is `on`. The `MTLS_URL` paths stay denied.

An HTTPS redirect already issued by the SSL plugin (`REDIRECT_HTTP_TO_HTTPS`, or `AUTO_REDIRECT_HTTP_TO_HTTPS` when it detects HTTPS) comes first, so the policy only sees the plain HTTP requests that redirect lets through. ACME HTTP-01 challenges stay reachable: a plain HTTP `GET` or `HEAD` on `/.well-known/acme-challenge/<token>` is not touched when a solver owns it, which means the local Let's Encrypt solver with the token present, or `LETS_ENCRYPT_PASSTHROUGH` or `ACME_PASSTHROUGH` set to `yes`. Any other path under `/.well-known/acme-challenge/` follows the policy. Set `LISTEN_HTTP` to `no` on the service to close the plain HTTP port entirely.

### Configuration Settings

| Setting                        | Default    | Context   | Multiple | Description                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| ------------------------------ | ---------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MTLS`                     | `no`       | multisite | no       | **Use mutual TLS:** Enable client certificate authentication for the current site.                                                                                                                                                                                                                                                                                                                                                                      |
| `MTLS_CA_CERTIFICATE_PRIORITY` | `file`     | multisite | no       | **Client CA bundle priority:** Source of the client CA bundle: `file` (path) or `data` (base64/PEM).                                                                                                                                                                                                                                                                                                                                                    |
| `MTLS_CA_CERTIFICATE`          |            | multisite | no       | **Client CA bundle path:** Path to the trusted client CA bundle (PEM), readable by the Worker. Required when `MTLS_VERIFY_CLIENT` is `on` or `optional`.                                                                                                                                                                                                                                                                                             |
| `MTLS_CA_CERTIFICATE_DATA`     |            | multisite | no       | **Client CA bundle data:** Trusted client CA bundle supplied directly as base64 or plaintext PEM (e.g. through the web UI).                                                                                                                                                                                                                                                                                                                             |
| `MTLS_VERIFY_CLIENT`           | `on`       | multisite | no       | **Verify client mode:** `on` requires a valid certificate on every HTTPS request. `optional` asks for a certificate, refuses an invalid one and enforces nothing more unless `MTLS_URL` is set. `optional_no_ca` asks for a certificate without validating it against a CA (diagnostics only). See "What each mode protects".                                                                                                                           |
| `MTLS_URL`                     |            | multisite | yes      | **mTLS URL:** Regex matched against the normalized request URI. On matching HTTPS paths, a client certificate must validate. Matching plain HTTP requests follow `MTLS_HTTP_POLICY`. Use `optional` for per-path protection. Case-sensitive, anchor it on a directory. Leave empty for no per-path rule: with `optional` or `optional_no_ca` nothing is enforced, and requiring a certificate on the whole site needs `MTLS_VERIFY_CLIENT` set to `on`. |
| `MTLS_HTTP_POLICY`             | `redirect` | multisite | no       | **HTTP policy:** What to do with a plain HTTP request that mTLS should have protected: `redirect` it to HTTPS, `deny` it, or `allow` it (server-wide mode only, the `MTLS_URL` paths stay denied).                                                                                                                                                                                                                                                      |
| `MTLS_COUNT_BAD_BEHAVIOR`      | `no`       | multisite | no       | **Count mTLS failures in Bad Behavior:** Let Bad Behavior count the `400` that NGINX answers for a missing or invalid client certificate, and the denials mTLS issues itself. When `no`, a client without a valid certificate is not banned for that alone.                                                                                                                                                                                             |
| `MTLS_VERIFY_DEPTH`            | `2`        | multisite | no       | **Verify depth:** Maximum certificate chain depth accepted for client certificates.                                                                                                                                                                                                                                                                                                                                                                     |
| `MTLS_FORWARD_CLIENT_HEADERS`  | `yes`      | multisite | no       | **Forward client headers:** Propagate verification results (`X-SSL-Client-*` headers with status, DN, issuer, serial, fingerprint, validity window). Client-supplied `X-SSL-*` headers are always stripped on ingress, so these values cannot be spoofed.                                                                                                                                                                                               |
| `MTLS_CRL_PRIORITY`            | `file`     | multisite | no       | **Client CRL priority:** Source of the CRL: `file` (path) or `data` (base64/PEM).                                                                                                                                                                                                                                                                                                                                                                       |
| `MTLS_CRL`                     |            | multisite | no       | **Client CRL path:** Optional path to a PEM-encoded certificate revocation list, readable by the Worker. Applied only when the CA bundle is successfully loaded. NGINX needs a CRL from every CA that issues a certificate of the chain, the root included. An expired CRL refuses the clients of its CA.                                                                                                                                            |
| `MTLS_CRL_DATA`                |            | multisite | no       | **Client CRL data:** Certificate revocation list supplied directly as base64 or plaintext PEM.                                                                                                                                                                                                                                                                                                                                                          |

!!! info "A new CRL or client CA change drops the cached TLS sessions"
    A CRL or client CA bundle change drops every cached TLS session of the instance once, because the session cache is named after a hash of the published CA bundles and CRLs. A revoked certificate cannot resume an earlier session, and every other client does one full handshake.

!!! tip "Write `MTLS_URL` rules with care"
    - The match is case-sensitive: `^/admin` does not match `/Admin`. Start the pattern with `(?i)` to ignore case.
    - The regex runs on the URI as NGINX normalizes it (decoded, dot segments resolved, repeated slashes merged), without the query string, so `/a/../admin` and `//admin` are already covered.
    - Anchor on a directory, not on a file name. Write `^/admin(/|$)` rather than `^/admin$`, which does not match `/admin/`. A rule anchored on a file name such as `^/admin/index\.html$` does not cover `/admin/` either: NGINX serves it from that file through an internal redirect.
    - Path parameters such as `/admin;x=1`, and any other normalization your backend applies on top of NGINX's (for example `..;/` or backslashes), are yours to cover in the regex. BunkerWeb matches the URI NGINX sees.
    - An invalid regex fails closed: every request that no earlier rule matched is denied (`403` by default, connection closed with `DENY_HTTP_STATUS=444`) until you fix it. BunkerWeb logs an error that names the service and the pattern at startup and after each reload.

!!! tip "Configure once, distributed everywhere"
    CA bundles and revocation lists do not need to be mounted into the BunkerWeb containers. Supply them to the Worker only, as a file path or inline data; the Worker validates them, caches them, and distributes them to every instance. Updates are picked up and redistributed automatically on the next job run.

!!! warning "Provide the CA bundle for strict modes"
    When `MTLS_VERIFY_CLIENT` is `on` or `optional`, the Worker must be able to validate and cache a client CA bundle. Until it has validated and distributed one, every instance falls back to a placeholder CA that no client can chain to. With `on` that means every client is rejected. With `optional` a client that presents no certificate is still allowed through, which is what that mode means; enforcement for those requests comes from `MTLS_URL` when it is set, and nothing enforces them when it is left empty. A client that does present a certificate is rejected, because nothing can be validated against the placeholder. Use `optional_no_ca` only for diagnostics because it weakens client authentication.

!!! warning "mTLS runs before the whitelist"
    mTLS is evaluated right after the SSL plugin and before the whitelist. A client that matches `WHITELIST_IP`, `WHITELIST_URI`, `WHITELIST_USER_AGENT` (or a default `WHITELIST_RDNS` or `WHITELIST_ASN` entry) still needs a certificate where mTLS requires one. Earlier releases let the whitelist skip the `MTLS_URL` check. To restore that precedence, set `PLUGINS_ORDER_ACCESS` to `ssl whitelist mtls`. If you set `PLUGINS_ORDER_ACCESS` yourself, globally or per service, your value is kept: when it names `whitelist` but not `mtls`, mTLS still runs after the whitelist there, and when it names neither, the plugins it leaves out follow the default order, where mTLS runs before the whitelist. Put `mtls` right after `ssl` in that value.

!!! info "Bad Behavior does not count certificate failures by default"
    With `MTLS_COUNT_BAD_BEHAVIOR` at `no`, the `400` that NGINX answers when the client certificate is missing or invalid, and the denials mTLS issues itself (per-path rule, plain HTTP policy, invalid `MTLS_URL` regex), are not counted by the Bad Behavior plugin, so a client without a valid certificate is not banned for that alone. Any other `400` on the same service still counts. Set it to `yes` to count them again. The answer to a missing or invalid certificate is now BunkerWeb's `400` error page when the Errors plugin handles `400` (the default, unless `ERRORS` sets a custom page for `400`); otherwise it stays NGINX's stock page.

!!! info "Stream services"
    Only `on` requires every stream client to present a certificate. Both optional modes still check certificates that clients present. `optional_no_ca` tolerates certain trust-chain errors. A client without a certificate is let through by `optional` and `optional_no_ca`, and `MTLS_URL` and `MTLS_HTTP_POLICY` are HTTP only. A service that listens on both a plain and a TLS stream port asks for certificates on the TLS port only: the plain port stays open, so set `LISTEN_STREAM` to `no` on a service that requires them.

!!! info "`X-SSL-Client-*` headers reach reverse proxy and gRPC upstreams only"
    BunkerWeb forwards the verification results to services configured with the reverse proxy or gRPC plugins. PHP/FastCGI and custom locations do not receive them: pass the `$ssl_client_*` NGINX variables yourself in your configuration.

!!! info "Trusted certificate vs. verification"
    `ssl_client_certificate` and `ssl_trusted_certificate` are both trust stores for client-certificate verification; the only difference is that the first is advertised to the client in the CertificateRequest and the second is not. BunkerWeb pointed both at the same file, so the second added nothing and has been removed. It is also the store used to verify OCSP responses when `ssl_stapling` is enabled — which BunkerWeb never enables, so aiming it at the *client* CA bundle stayed inert, but it was a trap and it is gone.

!!! info "Inbound `X-SSL-*` headers are always stripped"
    BunkerWeb removes every client-supplied `X-SSL-*` request header before the request reaches your application, on every site, whether or not mTLS is enabled, and on HTTP/1.1, HTTP/2 and HTTP/3 alike. Only the values BunkerWeb derives from the verified TLS handshake are forwarded, and only when `MTLS_FORWARD_CLIENT_HEADERS` is `yes`, so a client cannot spoof `X-SSL-Client-Verify: SUCCESS`. Your application must still gate on `X-SSL-Client-Verify` being `SUCCESS`: under `MTLS_VERIFY_CLIENT=optional` an anonymous request is forwarded too, with `X-SSL-Client-Verify: NONE` and an empty `X-SSL-Client-DN`, so treating the DN as proof of authentication would accept it.

    If BunkerWeb sits behind another proxy that terminates mTLS and injects these headers itself, capture the value before the strip and re-publish it. Add a custom `server-http` configuration:

    ```nginx
    set $trusted_ssl_verify $http_x_ssl_client_verify;
    ```

    then forward it with `REVERSE_PROXY_HEADERS: "X-SSL-Client-Verify $trusted_ssl_verify"`. `REVERSE_PROXY_HEADERS` alone does not work: `$http_x_ssl_client_verify` is already empty by the time `proxy_set_header` evaluates it, whereas `set` runs in the server-rewrite phase, before the strip.

!!! warning "Configure per-path mTLS"
    NGINX's `ssl_verify_client` directive is server-scope only: it cannot be set per `location`. To require a certificate on some paths only, set `MTLS_VERIFY_CLIENT` to `optional` so the handshake completes for every path, then list the protected paths in `MTLS_URL_n`. BunkerWeb enforces the certificate per-request in Lua on the matching URLs. Use `optional` for real enforcement: `optional_no_ca` skips the CA check at the handshake, and the per-path check still needs a certificate that validates against a CA bundle, so with no CA bundle configured the matching paths deny every client. If you leave `MTLS_VERIFY_CLIENT` at `on` while setting `MTLS_URL_n`, NGINX rejects certificate-less clients during the handshake before BunkerWeb can apply the per-path logic, so enforcement stays site-wide (BunkerWeb logs a warning at startup in this case).

!!! info "Browser certificate prompts with optional mode"
    The TLS handshake happens before NGINX knows which URL was requested, so under `optional` NGINX still sends a `CertificateRequest` on every connection. Enforcement becomes per-path, but the handshake-level invitation does not: browsers may still prompt for a certificate on unprotected paths (behaviour varies per browser). On other HTTPS paths, mTLS accepts clients with a valid certificate or with no certificate. NGINX refuses invalid certificates.

### Example Configurations

=== "Strict access control"

    Require valid client certificates issued by your private CA and forward verification information to the backend:

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/engineering-ca.pem"
    MTLS_VERIFY_CLIENT: "on"
    MTLS_VERIFY_DEPTH: "2"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

=== "Optional client authentication"

    Allow anonymous users but forward certificate details when a client presents one. This enforces nothing by itself: your application decides from the forwarded headers:

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/partner-ca.pem"
    MTLS_VERIFY_CLIENT: "optional"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

=== "Diagnostics without a CA"

    Allow connections to complete even if a certificate cannot be chained to a trusted CA bundle. Useful only for troubleshooting:

    ```yaml
    USE_MTLS: "yes"
    MTLS_VERIFY_CLIENT: "optional_no_ca"
    MTLS_FORWARD_CLIENT_HEADERS: "no"
    ```

=== "Per-path mTLS (e.g. only `/login`)"

    Require client certificates on selected paths while keeping the rest of the site open. Verification runs in `optional` mode so the handshake completes for unauthenticated paths; BunkerWeb then enforces the certificate per-request on URLs matching `MTLS_URL_n` (a regex per slot):

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/partner-ca.pem"
    MTLS_VERIFY_CLIENT: "optional"
    MTLS_URL_1: "^/login(/|$)"
    MTLS_URL_2: "^/admin(/|$)"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

    | Request             | Certificate       | Result                                                                   |
    | ------------------- | ----------------- | ------------------------------------------------------------------------ |
    | `GET /`             | none              | Allowed (path not under mTLS)                                            |
    | `GET /login`        | none              | Denied (`403` by default, connection closed with `DENY_HTTP_STATUS=444`) |
    | `GET /login`        | valid             | Allowed, `X-SSL-Client-*` forwarded                                      |
    | any path            | invalid / expired | Refused (`400`) by NGINX                                                 |
    | `GET /login` (HTTP) | none              | Redirected to HTTPS (`MTLS_HTTP_POLICY` is `redirect`)                   |

## OpenAPI Validator <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/3oZOO1XdSlc' title='OpenAPI Validator' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

For a more detailed guide, see the [advanced usages](advanced.md#openapi-validator-pro) documentation.

STREAM support :x:

Validates incoming HTTP requests against an OpenAPI / Swagger specification.

| Setting                      | Default                             | Context   | Multiple | Description                                                                                     |
| ---------------------------- | ----------------------------------- | --------- | -------- | ----------------------------------------------------------------------------------------------- |
| `USE_OPENAPI_VALIDATOR`      | `no`                                | multisite | no       | Enable OpenAPI route validation for this site.                                                  |
| `OPENAPI_SPEC`               |                                     | multisite | no       | Absolute path or HTTP(S) URL to the OpenAPI (swagger) document in JSON/YAML format.             |
| `OPENAPI_BASE_PATH`          |                                     | multisite | no       | Optional base path prefix to prepend to every path in the spec (overrides servers[*].url path). |
| `OPENAPI_ALLOW_UNSPECIFIED`  | `no`                                | multisite | no       | Allow requests to paths not listed in the specification (otherwise they are denied).            |
| `OPENAPI_ALLOW_INSECURE_URL` | `no`                                | multisite | no       | Allow fetching the OpenAPI spec over plain HTTP (not recommended).                              |
| `OPENAPI_IGNORE_URLS`        | `^/docs$ ^/redoc$ ^/openapi\.json$` | multisite | no       | List of URL regexes to bypass OpenAPI validation (space separated).                             |
| `OPENAPI_MAX_SPEC_SIZE`      | `2M`                                | global    | no       | Maximum allowed size of the OpenAPI document (accepts suffix k/M/G).                            |
| `OPENAPI_VALIDATE_PARAMS`    | `yes`                               | multisite | no       | Validate query, header, cookie, and path parameters against the OpenAPI specification.          |

## OpenID Connect <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/0e4lcXTIIfs' title='OpenID Connect' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

For a more detailed guide, see the [advanced usages](advanced.md#openid-connect-pro) documentation.

STREAM support :x:

OpenID Connect authentication plugin providing SSO capabilities with identity providers.

| Setting                                   | Default                | Context   | Multiple | Description                                                                                                                                                 |
| ----------------------------------------- | ---------------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_OPENIDC`                             | `no`                   | multisite | no       | Enable or disable OpenID Connect authentication.                                                                                                            |
| `OPENIDC_DISCOVERY`                       |                        | multisite | no       | OpenID Connect discovery URL (e.g. https://idp.example.com/.well-known/openid-configuration).                                                               |
| `OPENIDC_CLIENT_ID`                       |                        | multisite | no       | OAuth 2.0 client identifier registered with the IdP.                                                                                                        |
| `OPENIDC_CLIENT_SECRET`                   |                        | multisite | no       | OAuth 2.0 client secret registered with the IdP.                                                                                                            |
| `OPENIDC_TOKEN_ENDPOINT_AUTH_METHOD`      | `basic`                | multisite | no       | Token endpoint auth method: basic (recommended, HTTP Basic), post (POST body), secret_jwt (JWT with client secret), private_key_jwt (JWT with RSA key).     |
| `OPENIDC_CLIENT_RSA_PRIVATE_KEY`          |                        | multisite | no       | PEM-encoded RSA private key for private_key_jwt authentication.                                                                                             |
| `OPENIDC_CLIENT_RSA_PRIVATE_KEY_ID`       |                        | multisite | no       | Optional key ID (kid) for private_key_jwt authentication.                                                                                                   |
| `OPENIDC_CLIENT_JWT_ASSERTION_EXPIRES_IN` |                        | multisite | no       | JWT assertion lifetime in seconds (empty to use library default).                                                                                           |
| `OPENIDC_REDIRECT_URI`                    | `/callback`            | multisite | no       | URI path where the IdP redirects after authentication.                                                                                                      |
| `OPENIDC_SCOPE`                           | `openid email profile` | multisite | no       | Space-separated list of OAuth 2.0 scopes to request.                                                                                                        |
| `OPENIDC_AUTHORIZATION_PARAMS`            |                        | multisite | no       | Additional authorization params as comma-separated key=value pairs (e.g. audience=api,resource=xyz). URL-encode values if needed.                           |
| `OPENIDC_USE_NONCE`                       | `yes`                  | multisite | no       | Use nonce in authentication requests to prevent replay attacks.                                                                                             |
| `OPENIDC_USE_PKCE`                        | `no`                   | multisite | no       | Use PKCE (Proof Key for Code Exchange) for authorization code flow.                                                                                         |
| `OPENIDC_FORCE_REAUTHORIZE`               | `no`                   | multisite | no       | Force re-authorization on every request (not recommended for production).                                                                                   |
| `OPENIDC_REFRESH_SESSION_INTERVAL`        |                        | multisite | no       | Interval in seconds to silently re-authenticate (empty to disable).                                                                                         |
| `OPENIDC_IAT_SLACK`                       | `120`                  | multisite | no       | Allowed clock skew in seconds for token validation.                                                                                                         |
| `OPENIDC_ACCESS_TOKEN_EXPIRES_IN`         | `3600`                 | multisite | no       | Default access token lifetime (seconds) if not provided by IdP.                                                                                             |
| `OPENIDC_RENEW_ACCESS_TOKEN_ON_EXPIRY`    | `yes`                  | multisite | no       | Automatically renew access token using refresh token when expired.                                                                                          |
| `OPENIDC_ACCEPT_UNSUPPORTED_ALG`          | `no`                   | multisite | no       | Accept tokens signed with unsupported algorithms (not recommended).                                                                                         |
| `OPENIDC_LOGOUT_PATH`                     | `/logout`              | multisite | no       | URI path for logout requests.                                                                                                                               |
| `OPENIDC_REVOKE_TOKENS_ON_LOGOUT`         | `no`                   | multisite | no       | Revoke tokens at the IdP when logging out.                                                                                                                  |
| `OPENIDC_REDIRECT_AFTER_LOGOUT_URI`       |                        | multisite | no       | URI to redirect after logout (leave empty for IdP default).                                                                                                 |
| `OPENIDC_POST_LOGOUT_REDIRECT_URI`        |                        | multisite | no       | URI to redirect after IdP logout is complete.                                                                                                               |
| `OPENIDC_TIMEOUT_CONNECT`                 | `10000`                | multisite | no       | Connection timeout in milliseconds for IdP requests.                                                                                                        |
| `OPENIDC_TIMEOUT_SEND`                    | `10000`                | multisite | no       | Send timeout in milliseconds for IdP requests.                                                                                                              |
| `OPENIDC_TIMEOUT_READ`                    | `10000`                | multisite | no       | Read timeout in milliseconds for IdP requests.                                                                                                              |
| `OPENIDC_SSL_VERIFY`                      | `yes`                  | multisite | no       | Verify SSL certificates when communicating with the IdP.                                                                                                    |
| `OPENIDC_KEEPALIVE`                       | `yes`                  | multisite | no       | Enable HTTP keepalive for connections to the IdP.                                                                                                           |
| `OPENIDC_HTTP_PROXY`                      |                        | multisite | no       | HTTP proxy URL for IdP connections (e.g. http://proxy:8080).                                                                                                |
| `OPENIDC_HTTPS_PROXY`                     |                        | multisite | no       | HTTPS proxy URL for IdP connections (e.g. http://proxy:8080).                                                                                               |
| `OPENIDC_USER_HEADER`                     | `X-User`               | multisite | no       | Header to pass user info to upstream (empty to disable).                                                                                                    |
| `OPENIDC_USER_HEADER_CLAIM`               | `sub`                  | multisite | no       | ID token claim to use for the user header (e.g. sub, email, preferred_username).                                                                            |
| `OPENIDC_DISPLAY_CLAIM`                   | `preferred_username`   | multisite | no       | Claim to use for display in logs and metrics (e.g. preferred_username, name, email). Falls back to User Header Claim if not found.                          |
| `OPENIDC_EMAIL_HEADER`                    | `X-Email`              | multisite | no       | Header to pass the user email to upstream (empty to disable).                                                                                               |
| `OPENIDC_EMAIL_CLAIM`                     | `email`                | multisite | no       | ID token/userinfo claim used for the email header (e.g. email).                                                                                             |
| `OPENIDC_GROUPS_HEADER`                   | `X-Groups`             | multisite | no       | Header to pass the user groups to upstream (empty to disable).                                                                                              |
| `OPENIDC_GROUPS_CLAIM`                    | `groups`               | multisite | no       | ID token/userinfo claim used for the groups header (e.g. groups, roles).                                                                                    |
| `OPENIDC_GROUPS_SEPARATOR`                | `,`                    | multisite | no       | Separator used to join multiple group values in the groups header.                                                                                          |
| `OPENIDC_NAME_HEADER`                     | `X-Name`               | multisite | no       | Header to pass the user display name to upstream (empty to disable).                                                                                        |
| `OPENIDC_NAME_CLAIM`                      | `name`                 | multisite | no       | ID token/userinfo claim used for the display name header (e.g. name).                                                                                       |
| `OPENIDC_DISCOVERY_DICT_SIZE`             | `1m`                   | global    | no       | Size of the shared dictionary to cache discovery data.                                                                                                      |
| `OPENIDC_JWKS_DICT_SIZE`                  | `1m`                   | global    | no       | Size of the shared dictionary to cache JWKS data.                                                                                                           |
| `OPENIDC_USE_ACL`                         | `no`                   | multisite | no       | Enable claim-based access control (ACL) after OIDC authentication. When enabled, only users whose claims match the configured rules will be granted access. |
| `OPENIDC_ACL_MATCH_MODE`                  | `all`                  | multisite | no       | How multiple ACL rules are evaluated. 'all' means every rule must pass (AND logic). 'any' means at least one rule must pass (OR logic).                     |
| `OPENIDC_ACL_DENIED_URL`                  |                        | multisite | no       | URL to redirect to when access is denied by ACL. If empty, returns a 403 Forbidden response.                                                                |
| `OPENIDC_ACL_CLAIM`                       |                        | multisite | yes      | Name of the OIDC claim to check (e.g. groups, email, sub, preferred_username).                                                                              |
| `OPENIDC_ACL_CLAIM_VALUE`                 |                        | multisite | yes      | Expected value for the claim. For array claims (e.g. groups), checks if this value is a member. For string claims, checks strict equality.                  |

## PHP

STREAM support :x:

The PHP plugin provides seamless integration with PHP-FPM for BunkerWeb, enabling dynamic PHP processing for your websites. This feature supports both local PHP-FPM instances running on the same machine and remote PHP-FPM servers, giving you flexibility in how you configure your PHP environment.

**How it works:**

1. When a client requests a PHP file from your website, BunkerWeb routes the request to the configured PHP-FPM instance.
2. For local PHP-FPM, BunkerWeb communicates with the PHP interpreter through a Unix socket file.
3. For remote PHP-FPM, BunkerWeb forwards requests to the specified host and port using the FastCGI protocol.
4. PHP-FPM processes the script and returns the generated content to BunkerWeb, which then delivers it to the client.
5. URL rewriting is automatically configured to support common PHP frameworks and applications that use "pretty URLs".

### How to Use

Follow these steps to configure and use the PHP feature:

1. **Choose your PHP-FPM setup:** Decide whether you'll use a local or remote PHP-FPM instance.
2. **Configure the connection:** For local PHP, specify the socket path; for remote PHP, provide the hostname and port.
3. **Set the document root:** Configure the root folder that contains your PHP files using the appropriate path setting.
4. **Let BunkerWeb handle the rest:** Once configured, BunkerWeb automatically routes PHP requests to your PHP-FPM instance.

### Configuration Settings

| Setting           | Default | Context   | Multiple | Description                                                                                          |
| ----------------- | ------- | --------- | -------- | ---------------------------------------------------------------------------------------------------- |
| `REMOTE_PHP`      |         | multisite | no       | **Remote PHP Host:** Hostname of the remote PHP-FPM instance. Leave empty to use local PHP.          |
| `REMOTE_PHP_PATH` |         | multisite | no       | **Remote Path:** Root folder containing files in the remote PHP-FPM instance.                        |
| `REMOTE_PHP_PORT` | `9000`  | multisite | no       | **Remote Port:** Port of the remote PHP-FPM instance.                                                |
| `LOCAL_PHP`       |         | multisite | no       | **Local PHP Socket:** Path to the PHP-FPM socket file. Leave empty to use a remote PHP-FPM instance. |
| `LOCAL_PHP_PATH`  |         | multisite | no       | **Local Path:** Root folder containing files in the local PHP-FPM instance.                          |

!!! tip "Local vs. Remote PHP-FPM"
    Choose the setup that best fits your infrastructure:

    - **Local PHP-FPM** offers better performance due to socket-based communication and is ideal when PHP runs on the same machine as BunkerWeb.
    - **Remote PHP-FPM** provides more flexibility and scalability by allowing PHP processing to occur on separate servers.

!!! warning "Path Configuration"
    The `REMOTE_PHP_PATH` or `LOCAL_PHP_PATH` must match the actual filesystem path where your PHP files are stored; otherwise, a "File not found" error will occur.

!!! info "URL Rewriting"
    The PHP plugin automatically configures URL rewriting to support modern PHP applications. Requests for non-existent files will be directed to `index.php` with the original request URI available as a query parameter.

### Example Configurations

=== "Local PHP-FPM Configuration"

    Configuration for using a local PHP-FPM instance:

    ```yaml
    LOCAL_PHP: "/var/run/php/php8.1-fpm.sock"
    LOCAL_PHP_PATH: "/var/www/html"
    ```

=== "Remote PHP-FPM Configuration"

    Configuration for using a remote PHP-FPM instance:

    ```yaml
    REMOTE_PHP: "php-server.example.com"
    REMOTE_PHP_PORT: "9000"
    REMOTE_PHP_PATH: "/var/www/html"
    ```

=== "Custom Port Configuration"

    Configuration for using PHP-FPM on a non-standard port:

    ```yaml
    REMOTE_PHP: "php-server.example.com"
    REMOTE_PHP_PORT: "9001"
    REMOTE_PHP_PATH: "/var/www/html"
    ```

=== "WordPress Configuration"

    Configuration optimized for WordPress:

    ```yaml
    LOCAL_PHP: "/var/run/php/php8.1-fpm.sock"
    LOCAL_PHP_PATH: "/var/www/html/wordpress"
    ```

## Pro

STREAM support :x:

The Pro plugin bundles advanced features and enhancements for enterprise deployments of BunkerWeb. It unlocks additional capabilities, premium plugins, and extended functionality that complement the core BunkerWeb platform. It delivers enhanced security, performance, and management options for enterprise-grade deployments.

**How it works:**

1. With a valid Pro license key, BunkerWeb connects to the Pro API server to validate your subscription.
2. Once authenticated, the plugin automatically downloads and installs Pro-exclusive plugins and extensions.
3. Your Pro status is periodically verified to ensure continued access to premium features.
4. Premium plugins are seamlessly integrated with your existing BunkerWeb configuration.
5. All Pro features work harmoniously with the open-source core, enhancing rather than replacing functionality.

!!! success "Key benefits"

      1. **Premium Extensions:** Access to exclusive plugins and features not available in the community edition.
      2. **Enhanced Performance:** Optimized configurations and advanced caching mechanisms.
      3. **Enterprise Support:** Priority assistance and dedicated support channels.
      4. **Seamless Integration:** Pro features work alongside community features without configuration conflicts.
      5. **Automatic Updates:** Premium plugins are automatically downloaded and kept current.

### How to Use

Follow these steps to configure and use the Pro features:

1. **Obtain a license key:** start a 30-day free trial or purchase a Pro license from the [BunkerWeb Panel](https://panel.bunkerweb.io/store/bunkerweb-pro?utm_campaign=self&utm_source=doc) ([step-by-step guide](index.md#pro-version)).
2. **Configure your license key:** Use the `PRO_LICENSE_KEY` setting to configure your license.
3. **Let BunkerWeb handle the rest:** Once configured with a valid license, Pro plugins are automatically downloaded and activated.
4. **Monitor your Pro status:** Check the health indicators in the [web UI](web-ui.md) to confirm your Pro subscription status.

### Configuration Settings

| Setting           | Default | Context | Multiple | Description                                                             |
| ----------------- | ------- | ------- | -------- | ----------------------------------------------------------------------- |
| `PRO_LICENSE_KEY` |         | global  | no       | **Pro License Key:** Your BunkerWeb Pro license key for authentication. |

!!! tip "License Management"
    Your Pro license is tied to your specific deployment environment. If you need to transfer your license or have questions about your subscription, please contact support through the [BunkerWeb Panel](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc).

!!! info "Pro Features"
    The specific Pro features available may evolve over time as new capabilities are added. The Pro plugin automatically handles the installation and configuration of all available features.

!!! warning "Network Requirements"
    The Pro plugin requires outbound internet access to connect to the BunkerWeb API for license verification and to download premium plugins. Ensure your firewall allows connections to `api.bunkerweb.io` on port 443 (HTTPS).

### Frequently Asked Questions

**Q: What happens if my Pro license expires?**

**A:** If your Pro license expires, access to premium features and plugins will be disabled. However, your BunkerWeb installation will continue to operate with all community edition features intact. To regain access to Pro features, simply renew your license.

**Q: Will Pro features disrupt my existing configuration?**

**A:** No, Pro features are designed to integrate seamlessly with your current BunkerWeb setup. They enhance functionality without altering or interfering with your existing configuration, ensuring a smooth and reliable experience.

**Q: Can I try Pro features before committing to a purchase?**

**A:** Absolutely! BunkerWeb offers two Pro plans to suit your needs:

- **BunkerWeb PRO Standard:** Full access to Pro features without technical support.
- **BunkerWeb PRO Enterprise:** Full access to Pro features with dedicated technical support.

You can explore Pro features with a free 30-day trial. Start it from the [BunkerWeb Panel](https://panel.bunkerweb.io/store/bunkerweb-pro?utm_campaign=self&utm_source=doc) and learn more about flexible pricing options based on the number of services protected by BunkerWeb PRO: order a plan, then keep **Free 30 Days Trial** as the payment method at checkout ([step-by-step guide](index.md#pro-version)).

## Prometheus exporter <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM support :x:

Prometheus exporter for BunkerWeb internal metrics.

| Setting                        | Default                                               | Context | Multiple | Description                                                              |
| ------------------------------ | ----------------------------------------------------- | ------- | -------- | ------------------------------------------------------------------------ |
| `USE_PROMETHEUS_EXPORTER`      | `no`                                                  | global  | no       | Enable the Prometheus export.                                            |
| `PROMETHEUS_EXPORTER_IP`       | `0.0.0.0`                                             | global  | no       | Listening IP of the Prometheus exporter.                                 |
| `PROMETHEUS_EXPORTER_PORT`     | `9113`                                                | global  | no       | Listening port of the Prometheus exporter.                               |
| `PROMETHEUS_EXPORTER_URL`      | `/metrics`                                            | global  | no       | HTTP URL of the Prometheus exporter.                                     |
| `PROMETHEUS_EXPORTER_ALLOW_IP` | `127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16` | global  | no       | List of IP/networks allowed to contact the Prometheus exporter endpoint. |

### Grafana dashboard

The plugin installs a Grafana dashboard at `/etc/bunkerweb/pro/plugins/prometheus_exporter/assets/dashboards/bunkerweb.json`. Import it into Grafana and select a Prometheus data source that scrapes the exporter. Set `USE_MONITORING=yes` and `USE_PROMETHEUS_EXPORTER=yes`, and add the Prometheus server address to `PROMETHEUS_EXPORTER_ALLOW_IP`. The endpoint refuses the scrape if the allowlist does not include that address.

The dashboard covers request rates and status classes, attacks with ranked attacker IP and URI tables, latency percentiles from histogram buckets, upstream status and latency, TLS protocol distribution, cache outcomes, and NGINX shared dictionary utilization. Use the forecasting row to see projected shared dictionary exhaustion. The `job`, `instance`, and `server_name` template variables filter the panels.

### Zabbix template

The plugin installs a Zabbix 7.0 LTS template at `/etc/bunkerweb/pro/plugins/prometheus_exporter/assets/templates/zabbix/bunkerweb.yaml`. In Zabbix, open _Data collection → Templates → Import_, import the template, then create one host per BunkerWeb instance. Give each host an interface whose address points at its instance and link the _BunkerWeb by HTTP_ template to it. The scrape URL uses `{HOST.CONN}`, so the interface address selects the instance. Each host must represent one instance because the exporter serves per-instance in-memory counters and does not aggregate across a cluster.

One HTTP agent master item scrapes `/metrics` once per interval, and every other item derives from that response. You do not need to install anything else on the BunkerWeb side. Low-level discovery creates items for each service and NGINX shared dictionary. Zabbix raises the included triggers for an unreachable exporter, an uninitialized Monitoring plugin, metric collection errors, sustained server errors, elevated attack rates, a failing backend, deprecated TLS versions, and projected shared dictionary exhaustion.

Set `USE_MONITORING=yes` and `USE_PROMETHEUS_EXPORTER=yes`, and add the Zabbix server or proxy address to `PROMETHEUS_EXPORTER_ALLOW_IP`. The endpoint refuses the scrape if the allowlist does not include that address. Every threshold uses a macro, including `{$BUNKERWEB.5XX.WARN}`, `{$BUNKERWEB.ATTACKS.MAX}`, and `{$BUNKERWEB.SHM.TIMELEFT}`, so you can override thresholds per host without editing the template. If you changed `PROMETHEUS_EXPORTER_PORT` or `PROMETHEUS_EXPORTER_URL`, set `{$BUNKERWEB.EXPORTER.PORT}` and `{$BUNKERWEB.EXPORTER.PATH}` to match.

## Real IP

STREAM support :warning:

The Real IP plugin ensures that BunkerWeb correctly identifies the client’s IP address even when behind proxies. This is essential for applying security rules, rate limiting, and logging properly; without it, all requests would appear to come from your proxy's IP rather than the client's actual IP.

**How it works:**

1. When enabled, BunkerWeb examines incoming requests for specific headers (like [`X-Forwarded-For`](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/X-Forwarded-For)) that contain the client's original IP address.
2. BunkerWeb checks if the incoming IP is in your trusted proxy list (`REAL_IP_FROM`), ensuring that only legitimate proxies can pass client IPs.
3. The original client IP is extracted from the specified header (`REAL_IP_HEADER`) and used for all security evaluations and logging.
4. For recursive IP chains, BunkerWeb can trace through multiple proxy hops to determine the originating client IP.
5. Additionally, [PROXY protocol](https://netnut.io/what-is-proxy-protocol-and-how-does-it-work/) support can be enabled to receive client IPs directly from compatible proxies such as [HAProxy](https://www.haproxy.org/).
6. Trusted proxy IP lists can be automatically downloaded and updated from external sources via URLs.

### How to Use

Follow these steps to configure and use the Real IP feature:

1. **Enable the feature:** Set the `USE_REAL_IP` setting to `yes` to enable real IP detection.
2. **Define trusted proxies:** List the IP addresses or networks of your trusted proxies using the `REAL_IP_FROM` setting.
3. **Specify the header:** Configure which header contains the real IP using the `REAL_IP_HEADER` setting.
4. **Configure recursion:** Decide whether to trace IP chains recursively with the `REAL_IP_RECURSIVE` setting.
5. **Optional URL sources:** Set up automatic downloads of trusted proxy lists with `REAL_IP_FROM_URLS`.
6. **PROXY protocol:** For direct proxy communication, enable with `USE_PROXY_PROTOCOL` if your upstream supports it.

!!! danger "PROXY Protocol Warning"
    Enabling `USE_PROXY_PROTOCOL` without properly configuring your upstream proxy to send PROXY protocol headers will **break your application**. Only enable this setting if you are certain that your upstream proxy is properly configured to send PROXY protocol information. If your proxy is not sending PROXY protocol headers, all connections to BunkerWeb will fail with protocol errors.

### Configuration Settings

| Setting              | Default                                   | Context   | Multiple | Description                                                                                                           |
| -------------------- | ----------------------------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------- |
| `USE_REAL_IP`        | `no`                                      | multisite | no       | **Enable Real IP:** Set to `yes` to enable retrieving client's real IP from headers or PROXY protocol.                |
| `REAL_IP_FROM`       | `192.168.0.0/16 172.16.0.0/12 10.0.0.0/8` | multisite | no       | **Trusted Proxies:** List of trusted IP addresses or networks where proxied requests come from, separated by spaces.  |
| `REAL_IP_HEADER`     | `X-Forwarded-For`                         | multisite | no       | **Real IP Header:** HTTP header containing the real IP or special value `proxy_protocol` for PROXY protocol.          |
| `REAL_IP_RECURSIVE`  | `yes`                                     | multisite | no       | **Recursive Search:** When set to `yes`, performs a recursive search in header containing multiple IP addresses.      |
| `REAL_IP_FROM_URLS`  |                                           | multisite | no       | **IP List URLs:** URLs containing trusted proxy IPs/networks to download, separated by spaces. Supports file:// URLs. |
| `USE_PROXY_PROTOCOL` | `no`                                      | global    | no       | **PROXY Protocol:** Set to `yes` to enable PROXY protocol support for direct proxy-to-BunkerWeb communication.        |

!!! info "List formats"
    URL lists can hold one entry per line (lines starting with `#` or `;` are comments, and only the first word of a line is read), CSV, a JSON document, or JSON lines. In IP lists, commas also separate fields, and JSON lists keep every string that is an IP or network. Add a fragment to keep only part of a JSON list: `#key` keeps the values under `key`, `#key=value` keeps the objects whose `key` equals or contains `value`, and `&` combines terms. Example: `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. A URL with a fragment keeps only what the fragment selects, so it keeps nothing if the list is not JSON.


!!! tip "Cloud Provider Networks"
    If you're using a cloud provider like AWS, GCP, or Azure, consider adding their load balancer IP ranges to your `REAL_IP_FROM` setting to ensure proper client IP identification.

!!! danger "Security Considerations"
    Only include trusted proxy IPs in your configuration. Adding untrusted sources could allow IP spoofing attacks, where malicious actors could forge the client IP by manipulating headers.

!!! info "Multiple IP Addresses"
    When `REAL_IP_RECURSIVE` is enabled and a header contains multiple IPs (e.g., `X-Forwarded-For: client, proxy1, proxy2`), BunkerWeb will identify the rightmost IP not in your trusted proxy list as the client IP.

### Example Configurations

=== "Basic Configuration"

    A simple configuration for a site behind a reverse proxy:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.1.0/24 10.0.0.5"
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

=== "Cloud Load Balancer"

    Configuration for a site behind a cloud load balancer:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

=== "PROXY Protocol"

    Configuration using PROXY protocol with a compatible load balancer:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.1.0/24"
    REAL_IP_HEADER: "proxy_protocol"
    USE_PROXY_PROTOCOL: "yes"
    ```

=== "Multiple Proxy Sources with URLs"

    Advanced configuration with automatically updated proxy IP lists:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_HEADER: "X-Real-IP"
    REAL_IP_RECURSIVE: "yes"
    REAL_IP_FROM_URLS: "https://example.com/proxy-ips.txt file:///etc/bunkerweb/custom-proxies.txt"
    ```

=== "CDN Configuration"

    Configuration for a website behind a CDN:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_FROM_URLS: "https://cdn-provider.com/ip-ranges.txt"
    REAL_IP_HEADER: "CF-Connecting-IP"  # Example for Cloudflare
    REAL_IP_RECURSIVE: "no"  # Not needed with single IP headers
    ```

=== "Behind Cloudflare"

    Configuration for a website behind Cloudflare:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "" # We only trust Cloudflare IPs
    REAL_IP_FROM_URLS: "https://www.cloudflare.com/ips-v4/ https://www.cloudflare.com/ips-v6/" # Download Cloudflare IPs automatically
    REAL_IP_HEADER: "CF-Connecting-IP"  # Cloudflare header for client IP
    REAL_IP_RECURSIVE: "yes"
    ```

=== "Behind AWS CloudFront"

    Configuration for a website behind AWS CloudFront:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "" # We only trust CloudFront IPs
    REAL_IP_FROM_URLS: "https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT" # IPv4 and IPv6 CloudFront edges
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

## Redirect

STREAM support :x:

The Redirect plugin provides simple and efficient HTTP redirection capabilities for your BunkerWeb-protected websites. This feature enables you to easily redirect visitors from one URL to another, supporting both full-domain redirects, specific path redirects and path-preserving redirections.

**How it works:**

1. When a visitor accesses your website, BunkerWeb verifies whether a redirection is configured.
2. If enabled, BunkerWeb redirects the visitor to the specified destination URL.
3. You can configure whether to preserve the original request path (automatically appending it to the destination URL) or redirect to the exact destination URL.
4. The HTTP status code used for the redirection can be customized between permanent (301) and temporary (302) redirects.
5. This functionality is ideal for domain migrations, establishing canonical domains, or redirecting deprecated URLs.

### How to Use

Follow these steps to configure and use the Redirect feature:

1. **Set the source path:** Configure the path to redirect from using the `REDIRECT_FROM` setting (e.g. `/`, `/old-page`).
2. **Set the destination URL:** Configure the target URL where visitors should be redirected using the `REDIRECT_TO` setting.
3. **Choose redirection type:** Decide whether to preserve the original request path with the `REDIRECT_TO_REQUEST_URI` setting.
4. **Select status code:** Set the appropriate HTTP status code with the `REDIRECT_TO_STATUS_CODE` setting to indicate permanent or temporary redirection.
5. **Let BunkerWeb handle the rest:** Once configured, all requests to the site will be automatically redirected based on your settings.

### Reusable Redirects

Beyond the per-service settings below, a redirect can be stored once as a **named, reusable rule** and attached to as many services as you like, from the **Redirects** page in the web UI or through the `/redirects` API endpoints. Editing the rule updates every service it is attached to.

- A rule carries the same four values as the inline settings: source path, destination URL, status code and whether to append the request URI.
- Inline `REDIRECT_*` settings keep working exactly as before. Attached rules are rendered **after** them, taking the next free suffixes, so existing configurations are untouched and no migration is needed.
- A rule attached to nothing renders nothing.
- **One path, one owner.** A redirect renders a `location` into the same server as the reverse proxy and gRPC plugins, and NGINX rejects two `location` blocks with the same URI. A source path is therefore taken across all three at once — another redirect, an attached upstream pool, or an inline `REVERSE_PROXY_*`/`GRPC_*` setting — and the conflicting change is refused with a message naming what already holds it.
- Deleting a rule is refused while it is still attached to a service; detach it first.

### Configuration Settings

| Setting                   | Default | Context   | Multiple | Description                                                                                                       |
| ------------------------- | ------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------- |
| `REDIRECT_FROM`           | `/`     | multisite | yes      | **Path to redirect from:** The path that will be redirected. A value starting with `^` or ending with `$` is treated as a regex location. Optionally prefix with `~`, `~*`, `=` or `^~` followed by one space to set the nginx location modifier explicitly; no spaces, `;`, `{` or `}` are allowed elsewhere in the value. |
| `REDIRECT_TO`             |         | multisite | yes      | **Destination URL:** The target URL where visitors will be redirected. Leave empty to disable redirection.        |
| `REDIRECT_TO_REQUEST_URI` | `no`    | multisite | yes      | **Preserve Path:** When set to `yes`, appends the original request URI to the destination URL.                    |
| `REDIRECT_TO_STATUS_CODE` | `301`   | multisite | yes      | **HTTP Status Code:** The HTTP status code to use for redirection. Options: `301`, `302`, `303`, `307`, or `308`. |

!!! tip "Choosing the Right Status Code"
    - **`301` (Moved Permanently):** The resource has permanently moved. Browsers cache this redirect. May change POST to GET. Ideal for domain migrations and canonical URLs.
    - **`302` (Found):** Temporary redirect. May change POST to GET. Use when the redirect is temporary or you may reuse the original URL.
    - **`303` (See Other):** Always redirects using GET method regardless of the original request method. Useful after form submissions to prevent resubmission on refresh.
    - **`307` (Temporary Redirect):** Temporary redirect that preserves the HTTP method (POST stays POST). Ideal for API redirects or form handling.
    - **`308` (Permanent Redirect):** Permanent redirect that preserves the HTTP method. Use for permanent API endpoint migrations where method preservation is critical.

!!! info "Path Preservation"
    When `REDIRECT_TO_REQUEST_URI` is set to `yes`, BunkerWeb preserves the original request path. For example, if a user visits `https://old-domain.com/blog/post-1` and you've set up a redirect to `https://new-domain.com`, they'll be redirected to `https://new-domain.com/blog/post-1`.

### Example Configurations

=== "Multiple Paths Redirect"

    A configuration that redirects multiple paths to different destinations:

    ```yaml
    # Redirect /blog to a new blog domain
    REDIRECT_FROM: "/blog/"
    REDIRECT_TO: "https://blog.example.com/"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"

    # Redirect /shop to another domain
    REDIRECT_FROM_2: "/shop/"
    REDIRECT_TO_2: "https://shop.example.com/"
    REDIRECT_TO_REQUEST_URI_2: "no"
    REDIRECT_TO_STATUS_CODE_2: "301"

    # Redirect the rest of the site
    REDIRECT_FROM_3: "/"
    REDIRECT_TO_3: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI_3: "no"
    REDIRECT_TO_STATUS_CODE_3: "301"
    ```

=== "Simple Domain Redirect"

    A configuration that redirects all visitors to a new domain:

    ```yaml
    REDIRECT_TO: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "Path-Preserving Redirect"

    A configuration that redirects visitors to a new domain while preserving the requested path:

    ```yaml
    REDIRECT_TO: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "Temporary Redirect"

    A configuration for a temporary redirect to a maintenance site:

    ```yaml
    REDIRECT_TO: "https://maintenance.example.com"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "302"
    ```

=== "Subdomain Consolidation"

    A configuration to redirect a subdomain to a specific path on the main domain:

    ```yaml
    REDIRECT_TO: "https://example.com/support"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "API Endpoint Migration"

    A configuration for permanently redirecting an API endpoint while preserving the HTTP method:

    ```yaml
    REDIRECT_FROM: "/api/v1/"
    REDIRECT_TO: "https://api.example.com/v2/"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "308"
    ```

=== "Post-Form Submission Redirect"

    A configuration to redirect after a form submission using GET method:

    ```yaml
    REDIRECT_TO: "https://example.com/thank-you"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "303"
    ```

## Redis

STREAM support :white_check_mark:

The Redis plugin integrates [Redis](https://redis.io/) or [Valkey](https://valkey.io/) into BunkerWeb for caching and fast data retrieval. This feature is essential for deploying BunkerWeb in high-availability environments where session data, metrics, and other shared information must be accessible across multiple nodes.

With `REDIS_SSL=yes` and `REDIS_SSL_VERIFY=yes`, a TLS endpoint verified by IP must present that address in an IP Subject Alternative Name (SAN). A DNS SAN or numeric common name alone is insufficient. This also applies to standalone Redis and Sentinel endpoints. Before upgrading, reissue affected certificates with the correct IP SAN or use a matching DNS name; keep certificate verification enabled.

**How it works:**

1. When enabled, BunkerWeb establishes a connection to your configured Redis or Valkey server.
2. Critical data such as session information, metrics, and security-related data are stored in Redis/Valkey.
3. Multiple BunkerWeb instances can share this data, enabling seamless clustering and load balancing.
4. The plugin supports various Redis/Valkey deployment options, including standalone servers, password authentication, SSL/TLS encryption, and Redis Sentinel for high availability.
5. Automatic reconnection and configurable timeouts ensure robustness in production environments.

### How to Use

Follow these steps to configure and use the Redis plugin:

1. **Enable the feature:** Set the `USE_REDIS` setting to `yes` to enable Redis/Valkey integration.
2. **Configure connection details:** Specify your Redis/Valkey server's hostname/IP address and port.
3. **Set security options:** Configure authentication credentials if your Redis/Valkey server requires them.
4. **Configure advanced options:** Set the database selection, SSL options, and timeouts as needed.
5. **For high availability,** configure Sentinel settings if you're using Redis Sentinel.

### Configuration Settings

| Setting                   | Default    | Context | Multiple | Description                                                                                      |
| ------------------------- | ---------- | ------- | -------- | ------------------------------------------------------------------------------------------------ |
| `USE_REDIS`               | `no`       | global  | no       | **Enable Redis:** Set to `yes` to enable Redis/Valkey integration for cluster mode.              |
| `REDIS_HOST`              |            | global  | no       | **Redis/Valkey Server:** IP address or hostname of the Redis/Valkey server. Not required when `REDIS_SENTINEL_HOSTS` is set (the master is resolved through the Sentinels). |
| `REDIS_PORT`              | `6379`     | global  | no       | **Redis/Valkey Port:** Port number of the Redis/Valkey server.                                   |
| `REDIS_DATABASE`          | `0`        | global  | no       | **Redis/Valkey Database:** Database number to use on the Redis/Valkey server (0-15).             |
| `REDIS_SSL`               | `no`       | global  | no       | **Redis/Valkey SSL:** Set to `yes` to enable SSL/TLS encryption for the Redis/Valkey connection. |
| `REDIS_SSL_VERIFY`        | `yes`      | global  | no       | **Redis/Valkey SSL Verify:** Set to `yes` to verify the Redis/Valkey server's SSL certificate.   |
| `REDIS_SSL_CA`            |            | global  | no       | **Redis/Valkey SSL CA bundle:** Path to a PEM CA bundle used to verify the server certificate (private CA). Trusted by the Python clients and, via the generated trust bundle, by the request path — see the note below. |
| `REDIS_TIMEOUT`           | `1s`       | global  | no       | **Redis/Valkey Timeout:** Connect/read/write timeout in milliseconds for Redis/Valkey operations. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is milliseconds. |
| `REDIS_USERNAME`          |            | global  | no       | **Redis/Valkey Username:** Username for Redis/Valkey authentication (Redis 6.0+).                |
| `REDIS_PASSWORD`          |            | global  | no       | **Redis/Valkey Password:** Password for Redis/Valkey authentication.                             |
| `REDIS_CLUSTER_NODES` | | global | no | Seed nodes as space-separated `host[:port]` entries (the port defaults to `6379`; `[ipv6]:port` for IPv6). Empty keeps standalone or Sentinel mode. |
| `REDIS_SENTINEL_HOSTS`    |            | global  | no       | **Sentinel Hosts:** Space-separated list of Redis Sentinel hosts (hostname:port).                |
| `REDIS_SENTINEL_USERNAME` |            | global  | no       | **Sentinel Username:** Username for Redis Sentinel authentication.                               |
| `REDIS_SENTINEL_PASSWORD` |            | global  | no       | **Sentinel Password:** Password for Redis Sentinel authentication.                               |
| `REDIS_SENTINEL_MASTER`   | `mymaster` | global  | no       | **Sentinel Master:** Name of the master in Redis Sentinel configuration.                         |
| `REDIS_KEEPALIVE_IDLE`    | `30s`      | global  | no       | **Keepalive Idle:** Maximum idle time (in milliseconds) before closing a pooled Redis/Valkey connection. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is milliseconds. |
| `REDIS_KEEPALIVE_POOL`    | `64`       | global  | no       | **Keepalive Pool:** Maximum number of Redis/Valkey connections kept in the pool, per NGINX worker. |

!!! info "Private CA: how `REDIS_SSL_CA` is trusted"
    With `REDIS_SSL_VERIFY: "yes"` (the default), verification uses the system/certifi trust store, which never contains a private CA — a perfectly valid certificate still fails `CERTIFICATE_VERIFY_FAILED`, and the only escape used to be turning verification off for every consumer at once. `REDIS_SSL_CA` names a PEM CA bundle to trust instead. It reaches both halves of the product, by two different routes:

    - **Python clients — the path is passed to the client.** The Celery broker URL (worker and API), the jobs (`push-configs`, `sync-bans`), the API rate limiter, `bwcli` and the web UI. The broker URL and the API rate limiter carry the CA only while verification is on: with `REDIS_SSL_VERIFY: "no"` nothing is verified, so no CA is sent.
    - **The NGINX Lua request path (`clusterstore.lua`, used when `USE_REDIS: "yes"`) — the CA is appended to the trust bundle.** An OpenResty cosocket has no per-connection trust store; it verifies against the single global `lua_ssl_trusted_certificate` file. So the config generator appends your CA onto the shipped root bundle and points that directive at the result, which travels to every instance with the configuration. Appended, never replaced: antibot, BunkerNet and CrowdSec verify their own HTTPS against the same store and keep trusting everything they trusted before.

    **Where the file must exist.** It is read where the configuration is generated (the worker) and by each Python client in its own filesystem, so mount it at the same path in the scheduler, worker, API and UI. BunkerWeb instances need nothing mounted — they receive the combined bundle. A `REDIS_SSL_CA` that is missing, unreadable or not a valid PEM bundle **fails configuration generation** on purpose: `lua_ssl_trusted_certificate` pointing at a bad file makes NGINX refuse to start, so nothing is pushed and the fleet keeps serving the configuration it already has.

    An explicit `CELERY_BROKER_URL` still wins over the derived one: put `ssl_cert_reqs=required&ssl_ca_certs=/path/to/ca.pem` in it yourself if you set it by hand.

!!! tip "High Availability with Redis Sentinel"
    For production environments requiring high availability, configure Redis Sentinel settings. This provides automatic failover capabilities if the primary Redis server becomes unavailable.

!!! warning "Security Considerations"
    When using Redis in production:

    - Always set strong passwords for both Redis and Sentinel authentication
    - Consider enabling SSL/TLS encryption for Redis connections
    - Ensure your Redis server is not exposed to the public internet
    - Restrict access to the Redis port using firewalls or network segmentation

!!! info "Cluster Requirements"
    When deploying BunkerWeb in a cluster:

    - All BunkerWeb instances should connect to the same Redis or Valkey server or Sentinel cluster
    - Configure the same database number across all instances
    - Ensure network connectivity between all BunkerWeb instances and Redis/Valkey servers

### Redis Cluster

Set `USE_REDIS=yes` and `REDIS_CLUSTER_NODES="redis1:7000 redis2:7001 redis3:7002"`. Every seed needs an explicit port from 1 to 65535. Empty is the default and preserves standalone or Sentinel behavior. Cluster mode requires numeric `REDIS_DATABASE=0`; combining it with Sentinel, an invalid seed or a nonzero database logs an error and uses the existing local fallback. Authentication and verified TLS use the existing Redis settings.

Bans and Bad Behavior counters share a slot per client IP; blocked-request reports and their facets share one slot. All primaries are scanned when enumerating bans and distributed metrics. The cluster must announce reachable IPv4 addresses or hostnames; IPv6 announcement/redirects are not supported.

Switching modes changes Redis keys: sessions and reports are not migrated. Durable bans remain in the database and the scheduler projects active bans into the new Redis store. The Celery broker is independent; configure a standalone or Sentinel broker separately (or an explicit `CELERY_BROKER_URL`).

### Example Configurations

=== "Basic Configuration"

    A simple configuration for connecting to a Redis or Valkey server on the local machine:

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "localhost"
    REDIS_PORT: "6379"
    ```

=== "Secure Configuration"

    Configuration with password authentication and SSL enabled:

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "redis.example.com"
    REDIS_PORT: "6379"
    REDIS_PASSWORD: "your-strong-password"
    REDIS_SSL: "yes"
    REDIS_SSL_VERIFY: "yes"
    # Only for a certificate signed by a private CA; omit it for a publicly trusted one
    REDIS_SSL_CA: "/etc/bunkerweb/redis-ca.pem"
    ```

=== "Redis Sentinel Configuration"

    Configuration for high availability using Redis Sentinel:

    ```yaml
    USE_REDIS: "yes"
    # REDIS_HOST is not needed: the master is resolved through the Sentinels
    REDIS_SENTINEL_HOSTS: "sentinel1:26379 sentinel2:26379 sentinel3:26379"
    REDIS_SENTINEL_MASTER: "mymaster"
    REDIS_SENTINEL_PASSWORD: "sentinel-password"
    REDIS_PASSWORD: "redis-password"
    ```

=== "Advanced Tuning"

    Configuration with advanced connection parameters for performance optimization:

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "redis.example.com"
    REDIS_PORT: "6379"
    REDIS_PASSWORD: "your-strong-password"
    REDIS_DATABASE: "3"
    REDIS_TIMEOUT: "3000"
    REDIS_KEEPALIVE_IDLE: "60000"
    REDIS_KEEPALIVE_POOL: "5"
    ```

!!! info "Redis on Kubernetes (scheduler-driven config)"
    On Kubernetes the **scheduler** reads the settings and pushes the generated configuration to the
    BunkerWeb instances — the instances do not read these Redis settings from their own pod
    environment. With the official Helm chart, configure Redis under `settings.redis`, including
    Sentinel via `settings.redis.redisSentinelHosts` and `settings.redis.redisSentinelMaster`
    (chart ≥ v1.0.21). For any setting without a dedicated chart key, use `scheduler.extraEnvs`.
    Setting these only on `bunkerweb.extraEnvs` has **no effect**.

### Redis Best Practices

When using Redis or Valkey with BunkerWeb, consider these best practices to ensure optimal performance, security, and reliability:

#### Memory Management
- **Monitor memory usage:** Configure Redis with appropriate `maxmemory` settings to prevent out-of-memory errors
- **Set an eviction policy:** Use `maxmemory-policy` (e.g., `volatile-lru` for general use or `allkeys-lru` for cache-heavy workloads) appropriate for your use case
- **All-in-one defaults:** The AIO Docker image ships Redis with `maxmemory=256mb` and `maxmemory-policy=volatile-lru`; override via the `REDIS_MAXMEMORY` and `REDIS_MAXMEMORY_POLICY` environment variables. With `volatile-lru`, transient counters (rate-limit, bad-behavior) are evicted before keys with TTLs that matter for sessions and timed bans, and keys without an expiry (permanent bans) are immune. The same policy is recommended for external Redis or Valkey servers used by BunkerWeb.
- **Keep the security reports out of the eviction pool:** with the default `METRICS_REDIS_TTL` the blocked request reports carry an expiry, and that expiry is what makes them eligible for eviction under `volatile-lru` at all. The list is a single key holding the whole retained window, so one eviction takes all of it rather than the oldest reports. Set `METRICS_REDIS_TTL=0` on every instance sharing the server, otherwise an instance still on the default re-arms the expiry within seconds. It changes nothing under `allkeys-lru`, where no key is immune, and it does not lower memory pressure, it moves it onto the keys that still expire, which include timed bans, sessions and cached verdicts. Size `maxmemory` for the reports you retain instead of relying on eviction: `METRICS_MAX_BLOCKED_REQUESTS_REDIS` sets that ceiling.
- **Avoid large keys:** Ensure individual Redis keys are kept to a reasonable size to prevent performance degradation

#### Data Persistence
- **Enable RDB snapshots:** Configure periodic snapshots for data persistence without significant performance impact
- **Consider AOF:** For critical data, enable AOF (Append-Only File) persistence with an appropriate fsync policy
- **Backup strategy:** Implement regular Redis backups as part of your disaster recovery plan

#### Performance Optimization
- **Connection pooling:** BunkerWeb already implements this, but ensure other applications follow this practice. `REDIS_KEEPALIVE_POOL` is per NGINX worker, so steady-state connections are roughly `WORKER_PROCESSES x REDIS_KEEPALIVE_POOL x instances`: size the Redis/Valkey `maxclients` limit above that, because a refused connection means that request is not checked against the bans held only in Redis
- **Pipelining:** When possible, use pipelining for bulk operations to reduce network overhead
- **Avoid expensive operations:** Be cautious with commands like KEYS in production environments
- **Benchmark your workload:** Use redis-benchmark to test your specific workload patterns

### Further Resources

- [Redis Documentation](https://redis.io/documentation)
- [Redis Security Guide](https://redis.io/topics/security)
- [Redis High Availability](https://redis.io/topics/sentinel)
- [Redis Persistence](https://redis.io/topics/persistence)

## Reporting <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM support :x:

Regular reporting of important data from BunkerWeb (global, attacks, bans, requests, reasons, AS...). Monitoring pro plugin needed to work.

| Setting                        | Default            | Context | Multiple | Description                                                                                                                                                                            |
| ------------------------------ | ------------------ | ------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_REPORTING_SMTP`           | `no`               | global  | no       | Enable sending the report via email.                                                                                                                                                   |
| `USE_REPORTING_WEBHOOK`        | `no`               | global  | no       | Enable sending the report via webhook.                                                                                                                                                 |
| `REPORTING_SCHEDULE`           | `weekly`           | global  | no       | The frequency at which reports are sent.                                                                                                                                               |
| `REPORTING_TOP_N`              | `3`                | global  | no       | Number of entries shown in 'Top' tables (IPs, AS, reasons, countries, URIs and offenders). Range: 1-50. Values are clamped at runtime; the upstream metric caps at rank 50 per server. |
| `REPORTING_WEBHOOK_URLS`       |                    | global  | no       | List of webhook URLs to receive the report in Markdown (separated by spaces).                                                                                                          |
| `REPORTING_SMTP_EMAILS`        |                    | global  | no       | List of email addresses to receive the report in HTML format (separated by spaces).                                                                                                    |
| `REPORTING_SMTP_HOST`          |                    | global  | no       | The host server used for SMTP sending.                                                                                                                                                 |
| `REPORTING_SMTP_PORT`          | `465`              | global  | no       | The port used for SMTP. Please note that there are different standards depending on the type of connection (SSL = 465, TLS = 587).                                                     |
| `REPORTING_SMTP_FROM_EMAIL`    |                    | global  | no       | The email address used as the sender. Note that 2FA must be disabled for this email address.                                                                                           |
| `REPORTING_SMTP_FROM_USER`     |                    | global  | no       | The user authentication value for sending via the from email address.                                                                                                                  |
| `REPORTING_SMTP_FROM_PASSWORD` |                    | global  | no       | The password authentication value for sending via the from email address.                                                                                                              |
| `REPORTING_SMTP_SSL`           | `SSL`              | global  | no       | Determine whether or not to use a secure connection for SMTP.                                                                                                                          |
| `REPORTING_SMTP_SUBJECT`       | `BunkerWeb Report` | global  | no       | The subject line of the email.                                                                                                                                                         |

## Reverse proxy

STREAM support :warning:

The Reverse Proxy plugin provides seamless proxying capabilities for BunkerWeb, allowing you to route requests to backend servers and services. This feature enables BunkerWeb to act as a secure frontend for your applications while providing additional benefits such as SSL termination and security filtering.

**How it works:**

1. When a client sends a request to BunkerWeb, the Reverse Proxy plugin forwards the request to your configured backend server.
2. BunkerWeb adds security headers, applies WAF rules, and performs other security checks before passing requests to your application.
3. The backend server processes the request and returns a response to BunkerWeb.
4. BunkerWeb applies additional security measures to the response before sending it back to the client.
5. The plugin supports both HTTP and TCP/UDP stream proxying, enabling a wide range of applications, including WebSockets and other non-HTTP protocols.

### How to Use

Follow these steps to configure and use the Reverse Proxy feature:

1. **Enable the feature:** Set the `USE_REVERSE_PROXY` setting to `yes` to enable reverse proxy functionality.
2. **Configure your backend servers:** Specify the upstream servers using the `REVERSE_PROXY_HOST` setting.
3. **Adjust proxy settings:** Fine-tune behavior with optional settings for timeouts, buffer sizes, and other parameters.
4. **Configure protocol-specific options:** For WebSockets or special HTTP requirements, adjust the corresponding settings.
5. **Set up caching (optional):** Enable and configure proxy caching to improve performance for frequently accessed content.

### Reusable Upstreams

The settings below point a location at a single backend. When several backends serve the same application, or several services share the same backends, you can instead declare a **named, reusable pool** — an upstream — from the **Upstreams** page in the web UI or through the `/upstreams` API endpoints, and attach it to as many services as you like. Editing the pool updates every service it is attached to.

- A pool carries a name, a **protocol**, a load-balancing method (`round_robin`, `least_conn` or `ip_hash`), an optional `keepalive` connection count, and one or more servers.
- Each server carries its address (`host` or `host:port`, no scheme), a `weight`, and the passive health-check parameters `max_fails` and `fail_timeout`; it can also be marked as a `backup` (only used when the others fail) or `down` (temporarily taken out).
- The **protocol** decides which consumer uses the pool and how it is attached:
    - `http` — the reverse proxy (`proxy_pass`). Attached to a **service and a path**, so one service can proxy `/` to one pool and `/api` to another.
    - `grpc` — the gRPC plugin (`grpc_pass`), attached the same way. HTTP and gRPC pools share one path namespace, since both render a `location` into the same server.
    - `stream` — a TCP/UDP service. There is no path: the pool takes over the whole service and replaces the single implicit backend the stream configuration builds from `REVERSE_PROXY_HOST`. A service can carry only one, and `keepalive` does not apply.
- The `backend_ssl` switch selects TLS towards the servers: `https://` instead of `http://`, `grpcs://` instead of `grpc://`.
- The protocol has to match the service: an HTTP or gRPC pool goes on a service whose `SERVER_TYPE` is `http`, a stream pool on one whose `SERVER_TYPE` is `stream`. The web UI only offers the services that fit; the API refuses the rest with an explanation.
- Inline `REVERSE_PROXY_HOST` and `GRPC_HOST` settings keep working exactly as before. Attached pools are rendered **after** them, taking the next free suffixes, so existing configurations are untouched and no migration is needed. A service with an attached pool has `USE_REVERSE_PROXY` (or `USE_GRPC`) enabled automatically.
- **One path, one owner.** Reverse proxy, gRPC and **redirects** all render a `location` into the same server, and NGINX rejects two `location` blocks with the same URI. A path is therefore taken across all three at once — whether it is claimed by an attached pool, an attached redirect, or an inline setting — and the conflicting change is refused with a message naming what already holds it.
- A pool attached to nothing renders nothing, and deleting a pool is refused while it is still attached to a service; detach it first. Changing the protocol of an attached pool is refused for the same reason.
- Pool names accept letters, digits, hyphens and underscores only. Dots are refused on purpose: NGINX resolves a name against the declared upstreams before the DNS resolver, so a pool named like a real host would capture traffic meant for it.

### Mutual TLS with the upstream

The `REVERSE_PROXY_SSL_VERIFY` settings below check *the backend's* certificate. To also present a certificate **to** the backend — mutual TLS — set the client pair:

- `REVERSE_PROXY_SSL_CLIENT_CERT` / `REVERSE_PROXY_SSL_CLIENT_KEY` for file paths readable by the scheduler, or `REVERSE_PROXY_SSL_CLIENT_CERT_DATA` / `REVERSE_PROXY_SSL_CLIENT_KEY_DATA` for base64 or plaintext PEM, selected by `REVERSE_PROXY_SSL_CLIENT_CERT_PRIORITY` (`file` or `data`).
- The pair is validated with OpenSSL, cached and distributed to every instance by the same job that handles the trusted CA, and written there with owner/group-only permissions. BunkerWeb validates every certificate in a CA bundle and checks that the upstream client certificate matches its key; temporary file-read failures keep cached TLS material and report a job failure, while cleared settings or invalid material remove the affected cache.
- **Both halves are required.** A certificate without its key (or the reverse) is refused rather than half-applied, because NGINX needs both directives or neither.
- The reverse-proxy client identity is per service and is used by its HTTP and stream reverse proxies. gRPC has its own identity, configured with `GRPC_SSL_CLIENT_CERT` / `GRPC_SSL_CLIENT_KEY` or their `_DATA` counterparts, selected by `GRPC_SSL_CLIENT_CERT_PRIORITY`.
- In the stream context, a cached client certificate/key pair, `REVERSE_PROXY_SSL_VERIFY=yes`, a nonempty protocol or cipher setting enables TLS to the backend (`proxy_ssl on`). A service without any of these keeps its existing plaintext behavior. Setting only a CA path or SNI does not enable stream TLS.
- Clearing the settings removes the files on the next run, which turns mutual TLS back off.

This is independent of the `mtls` plugin, which authenticates *clients connecting to BunkerWeb* — the opposite direction.

!!! warning "Unresolvable backends fail the reload"
    NGINX resolves the addresses of upstream servers when it loads its configuration. If a server of an attached pool cannot be resolved, the whole configuration is refused and BunkerWeb keeps the last valid one. Use an address that resolves at reload time, or mark the server as `down` while it is unavailable.

!!! info "Changing a backend address without a reload"
    Changing only the address or port in `REVERSE_PROXY_HOST` can [take effect without an NGINX reload](concepts.md#applying-a-change). TCP/UDP services still reload. It does not apply to a value that holds an NGINX variable or a backslash. Cached DNS answers remain valid until they expire. A request that NGINX redirects internally during the change may reach the new backend. Changes to the scheme, the path, an upstream pool or TLS settings still reload when they change the generated configuration.

### Configuration Guide

=== "Basic Configuration"

    **Core Settings**

    The essential configuration settings enable and control the basic functionality of the reverse proxy feature.

    !!! success "Benefits of Reverse Proxy"
        - **Security Enhancement:** All traffic passes through BunkerWeb's security layers before reaching your applications
        - **SSL Termination:** Manage SSL/TLS certificates centrally while backend services can use unencrypted connections
        - **Protocol Handling:** Support for HTTP, HTTPS, WebSockets, and other protocols
        - **Error Interception:** Customize error pages for a consistent user experience

    | Setting                           | Default | Context   | Multiple | Description                                                                                                                                                                                 |
    | --------------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_REVERSE_PROXY`               | `no`    | multisite | no       | **Enable Reverse Proxy:** Set to `yes` to enable reverse proxy functionality.                                                                                                               |
    | `REVERSE_PROXY_HOST`              |         | multisite | yes      | **Backend Host:** Full URL of the proxied resource (proxy_pass).                                                                                                                            |
    | `REVERSE_PROXY_URL`               | `/`     | multisite | yes      | **Location URL:** Path that will be proxied to the backend server. A value starting with `^` or ending with `$` is treated as a regex location. Optionally prefix with `~`, `~*`, `=` or `^~` followed by one space to set the nginx location modifier explicitly; no spaces, `;`, `{` or `}` are allowed elsewhere in the value.                                             |
    | `REVERSE_PROXY_BUFFERING`         | `yes`   | multisite | yes      | **Response Buffering:** Enable or disable buffering of responses from proxied resource.                                                                                                     |
    | `REVERSE_PROXY_REQUEST_BUFFERING` | `yes`   | multisite | yes      | **Request Buffering:** Enable or disable buffering of requests to the proxied resource.                                                                                                     |
    | `REVERSE_PROXY_KEEPALIVE`         | `no`    | multisite | yes      | **Keep-Alive:** Send the configured HTTP version (`1.1` by default) and an empty `Connection` header to the proxied resource. This does not create a connection pool by itself: to reuse connections, point `REVERSE_PROXY_HOST` at a named `upstream` with `keepalive`, declared in an `http` custom configuration.              |
    | `REVERSE_PROXY_HTTP_VERSION`      | `1.1`   | multisite | yes      | **HTTP Version:** Protocol version used to talk to the upstream (`1.0`, `1.1`, or `2`). Set to `2` for HTTP/2 multiplexing on the upstream leg. WebSocket locations stay on 1.1 regardless. |
    | `REVERSE_PROXY_CUSTOM_HOST`       |         | multisite | no       | **Custom Host:** Override Host header sent to upstream server.                                                                                                                              |
    | `REVERSE_PROXY_INTERCEPT_ERRORS`  | `yes`   | multisite | no       | **Intercept Errors:** Whether to intercept and rewrite error responses from the backend. See [Keep upstream API error bodies](#errors).                                                                                                    |

    !!! tip "Best Practices"
        - Always specify the full URL in `REVERSE_PROXY_HOST` including the protocol (http:// or https://)
        - Use `REVERSE_PROXY_INTERCEPT_ERRORS` to provide consistent error pages across all your services
        - When configuring multiple backends, use the numbered suffix format (e.g., `REVERSE_PROXY_HOST_2`, `REVERSE_PROXY_URL_2`)

    !!! warning "Request buffering behavior"
        Disabling `REVERSE_PROXY_REQUEST_BUFFERING` only takes effect when ModSecurity is disabled, because request buffering is otherwise enforced.

    !!! info "Reusing backend connections"
        `REVERSE_PROXY_KEEPALIVE=yes` only makes BunkerWeb send the configured HTTP version (`1.1` by default) and an empty `Connection` header to the backend. It does not create a connection pool: with an ordinary `REVERSE_PROXY_HOST` URL, NGINX opens a new connection to the backend for each request.

        To reuse backend connections, declare a named `upstream` with `keepalive` in an [`http` custom configuration](advanced.md#custom-configurations), then point `REVERSE_PROXY_HOST` at the group name **without a port**: the port goes on the `server` line of the `upstream`.

        ```nginx
        upstream app_pool {
            server backend.internal:8443;
            keepalive 32;
        }
        ```

        ```conf
        REVERSE_PROXY_HOST=https://app_pool
        REVERSE_PROXY_KEEPALIVE=yes
        # HTTPS only: send the origin name as SNI and verify against it
        REVERSE_PROXY_SSL_SNI=yes
        REVERSE_PROXY_SSL_SNI_NAME=backend.example.com
        # only if the backend checks the Host header
        REVERSE_PROXY_CUSTOM_HOST=backend.example.com
        ```

        - The `upstream` name must be unique, and the hostname on the `server` line must resolve when NGINX loads the configuration.
        - For HTTPS, NGINX uses the group name as the SNI and verification name while `REVERSE_PROXY_SSL_SNI_NAME` is empty, and that setting is ignored while `REVERSE_PROXY_SSL_SNI` is `no`. Set both, as above, so the backend sees its real name.
        - The `Host` header stays the client's `$host`; set `REVERSE_PROXY_CUSTOM_HOST` if the backend expects another name.

        You can also use the reusable upstreams above: set the pool’s `keepalive` count, attach it to the service, and enable `REVERSE_PROXY_KEEPALIVE` for that location. Custom `Connection` headers and WebSocket settings take precedence.

=== "Connection Settings"

    **Connection and Timeout Configuration**

    These settings control connection behavior, buffering, and timeout values for the proxied connections.

    !!! success "Benefits"
        - **Optimized Performance:** Adjust buffer sizes and connection settings based on your application needs
        - **Resource Management:** Control memory usage through appropriate buffer configurations
        - **Reliability:** Configure appropriate timeouts to handle slow connections or backend issues

    | Setting                         | Default | Context   | Multiple | Description                                                                                             |
    | ------------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_CONNECT_TIMEOUT` | `60s`   | multisite | yes      | **Connect Timeout:** Maximum time to establish a connection to the backend server.                      |
    | `REVERSE_PROXY_STREAM_HALF_CLOSE` | `no` | multisite | yes | **Stream Half Close:** when set to `yes`, keep the connection to the backend open after the client closes its write side. Required by TCP protocols where the client half-closes and then waits for the response; nginx closes both directions by default. Stream (TCP/UDP) services only. |
    | `REVERSE_PROXY_READ_TIMEOUT`    | `60s`   | multisite | yes      | **Read Timeout:** Maximum time between transmissions of two successive packets from the backend server. |
    | `REVERSE_PROXY_SEND_TIMEOUT`    | `60s`   | multisite | yes      | **Send Timeout:** Maximum time between transmissions of two successive packets to the backend server.   |
    | `PROXY_BUFFERS`                 |         | multisite | no       | **Buffers:** Number and size of buffers for reading the response from the backend server.               |
    | `PROXY_BUFFER_SIZE`             |         | multisite | no       | **Buffer Size:** Size of the buffer for reading the first part of the response from the backend server. |
    | `PROXY_BUSY_BUFFERS_SIZE`       |         | multisite | no       | **Busy Buffers Size:** Size of buffers that can be busy sending response to the client.                 |

    !!! warning "Timeout Considerations"
        - Setting timeouts too low may cause legitimate but slow connections to be terminated
        - Setting timeouts too high may leave connections open unnecessarily, potentially exhausting resources
        - For WebSocket applications, increase the read and send timeouts significantly (300s or more recommended)

=== "SSL/TLS Configuration"

    **SSL/TLS Settings for Backend Connections**

    These settings control how BunkerWeb establishes secure connections to backend servers.

    !!! success "Benefits"
        - **End-to-End Encryption:** Maintain encrypted connections from client to backend
        - **Certificate Validation:** Control how backend server certificates are validated
        - **SNI Support:** Specify Server Name Indication for backends that host multiple sites

    | Setting                      | Default | Context   | Multiple | Description                                                                          |
    | ---------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------ |
    | `REVERSE_PROXY_SSL_SNI`                 | `no`    | multisite | no       | **SSL SNI:** Enable or disable sending SNI (Server Name Indication) to upstream.                                       |
    | `REVERSE_PROXY_SSL_SNI_NAME`            |         | multisite | no       | **SSL SNI Name:** Sets the SNI hostname to send to upstream when SSL SNI is enabled.                                   |
    | `REVERSE_PROXY_SSL_VERIFY`                       | `no`   | multisite | no       | **SSL Verify:** Enable or disable verification of the upstream server's SSL certificate.            |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_PRIORITY` | `file` | multisite | no       | **Trusted Certificate Priority:** Source of the trusted CA: `file` (path) or `data` (base64/PEM).   |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE`          |        | multisite | no       | **SSL Trusted Certificate Path:** Path to a PEM CA bundle (readable by the scheduler) used to verify the upstream. |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_DATA`     |        | multisite | no       | **SSL Trusted Certificate Data:** Trusted CA supplied directly as base64 or PEM (e.g. via the web UI). |
    | `REVERSE_PROXY_SSL_VERIFY_DEPTH`                 | `1`    | multisite | no       | **SSL Verify Depth:** Verification depth in the upstream server certificate chain.                  |
    | `REVERSE_PROXY_SSL_CLIENT_CERT_PRIORITY` | `file` | multisite | no | **Client Certificate Priority:** Source of the client certificate and key presented to the upstream: `file` (path) or `data` (base64/PEM). |
    | `REVERSE_PROXY_SSL_CLIENT_CERT` | | multisite | no | **Client Certificate Path:** Path to the PEM client certificate BunkerWeb presents to the upstream, readable by the scheduler. Requires the matching key. |
    | `REVERSE_PROXY_SSL_CLIENT_CERT_DATA` | | multisite | no | **Client Certificate Data:** Client certificate supplied directly as base64 or PEM (e.g. via the web UI). |
    | `REVERSE_PROXY_SSL_CLIENT_KEY` | | multisite | no | **Client Key Path:** Path to the PEM private key matching the client certificate, readable by the scheduler. |
    | `REVERSE_PROXY_SSL_CLIENT_KEY_DATA` | | multisite | no | **Client Key Data:** Client private key supplied directly as base64 or PEM. Prefer a file path when possible: a key set here is stored as a setting value. |
    | `REVERSE_PROXY_SSL_CRL` | | multisite | no | **CRL Path:** Path to a PEM certificate revocation list readable by the worker. Takes precedence over `REVERSE_PROXY_SSL_CRL_DATA`; a set but missing path is an error and data is not used as a fallback; applied only when upstream certificate verification is enabled. |
    | `REVERSE_PROXY_SSL_CRL_DATA` | | multisite | no | **CRL Data:** Certificate revocation list supplied as base64 or plaintext PEM. Used only when `REVERSE_PROXY_SSL_CRL` is empty. |
    | `REVERSE_PROXY_SSL_PROTOCOLS` | | multisite | no | **Upstream TLS Protocols:** Space-separated TLS versions offered to the upstream, for example `TLSv1.2 TLSv1.3`. Empty keeps the NGINX default. |
    | `REVERSE_PROXY_SSL_CIPHERS` | | multisite | no | **Upstream TLS Ciphers:** OpenSSL cipher string offered to the upstream, for example `HIGH:!MD5`. Empty keeps the NGINX default. |

    !!! info "Certificate Verification"
        When `REVERSE_PROXY_SSL_VERIFY` is set to `yes`, NGINX validates both the upstream certificate chain and its name:

        - **Trusted CA:** supply it either as a file path (`REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE`, readable by the scheduler) or as base64/PEM data (`REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_DATA`), selected by `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_PRIORITY`. The scheduler validates it, caches it, and distributes it to every instance, so you configure it once with no per-instance mounting.
        - **Required:** a trusted certificate is mandatory; NGINX has no implicit system store for upstream verification. To verify a public upstream, point the path at the system CA bundle (e.g. `/etc/ssl/certs/ca-certificates.crt`).
        - **Name:** checked against the host from `REVERSE_PROXY_HOST` by default. If the backend certificate's CN/SAN differs, set `REVERSE_PROXY_SSL_SNI` to `yes` and `REVERSE_PROXY_SSL_SNI_NAME` to the expected name.
        - **Fail-safe:** if no valid trusted certificate is available, verification is disabled for that server rather than breaking every upstream connection.
        - **Revocation:** Set `REVERSE_PROXY_SSL_CRL` to a PEM revocation-list path, or supply base64/plaintext PEM through `REVERSE_PROXY_SSL_CRL_DATA`. The path wins when both are set; there is no CRL priority setting. The worker validates and distributes the CRL. NGINX applies it only when `REVERSE_PROXY_SSL_VERIFY=yes` and a valid cached trusted CA is available.

        These settings apply per service: all upstream entries (`REVERSE_PROXY_HOST`, `REVERSE_PROXY_HOST_1`, ...) share the same verification configuration.

        TLS protocols, ciphers and revocation settings also apply per service, across all its reverse-proxy locations and attached upstream pools. They cannot select different TLS policies for individual pools.

    !!! info "SNI Explained"
        Server Name Indication (SNI) is a TLS extension that allows a client to specify the hostname it is attempting to connect to during the handshake process. This enables servers to present multiple certificates on the same IP address and port, allowing multiple secure (HTTPS) websites to be served from a single IP address without requiring all those sites to use the same certificate.

=== "Protocol Support"

    **Protocol-Specific Configuration**

    Configure special protocol handling, particularly for WebSockets and other non-HTTP protocols.

    !!! success "Benefits"
        - **Protocol Flexibility:** Support for WebSockets enables real-time applications
        - **Modern Web Applications:** Enable interactive features requiring bidirectional communication

    | Setting            | Default | Context   | Multiple | Description                                                       |
    | ------------------ | ------- | --------- | -------- | ----------------------------------------------------------------- |
    | `REVERSE_PROXY_WS` | `no`    | multisite | yes      | **WebSocket Support:** Enable WebSocket protocol on the resource. |

    !!! tip "WebSocket Configuration"
        - When enabling WebSockets with `REVERSE_PROXY_WS: "yes"`, consider increasing timeout values
        - WebSocket connections stay open longer than typical HTTP connections
        - For WebSocket applications, a recommended configuration is:
          ```yaml
          REVERSE_PROXY_WS: "yes"
          REVERSE_PROXY_READ_TIMEOUT: "300s"
          REVERSE_PROXY_SEND_TIMEOUT: "300s"
          ```
        - A reload closes the sessions still open after `WORKER_SHUTDOWN_TIMEOUT` (default `30s`). A reload happens whenever a change [cannot be applied without one](concepts.md#applying-a-change), whether you saved it or a scheduled job made it. If long sessions must survive them, raise the setting (for example to `4h`): each old worker then keeps its memory until its last connection ends or the delay expires, and frequent reloads stack several of them.
        - NGINX logs the timeout of an upgraded connection at `info` level only: add `ERROR_LOG_1=/var/log/bunkerweb/error-info.log` with `LOG_LEVEL_1=info` to see it. A close caused by `WORKER_SHUTDOWN_TIMEOUT` is logged at `debug` level only, so match the time of the cut with the reload lines.

=== "Header Management"

    **HTTP Header Configuration**

    Control which headers are sent to backend servers and to clients, allowing you to add, modify, or preserve HTTP headers.

    !!! success "Benefits"
        - **Information Control:** Precisely manage what information is shared between clients and backends
        - **Security Enhancement:** Add security-related headers or remove headers that might leak sensitive information
        - **Integration Support:** Provide necessary headers for authentication and proper backend operation

    | Setting                                | Default   | Context   | Multiple | Description                                                                           |
    | -------------------------------------- | --------- | --------- | -------- | ------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_HEADERS`                |           | multisite | yes      | **Custom Headers:** HTTP headers to send to backend separated with semicolons; matching generated headers (Host, forwarded client information, forwarded mTLS headers, Upgrade/Connection, ...) are replaced case-insensitively instead of duplicated. An explicit empty value suppresses that header. |
    | `REVERSE_PROXY_HIDE_HEADERS`           | `Upgrade` | multisite | yes      | **Hide Headers:** HTTP headers to hide from clients when received from the backend.   |
    | `REVERSE_PROXY_HEADERS_CLIENT`         |           | multisite | yes      | **Client Headers:** HTTP headers to send to client separated with semicolons.         |
    | `REVERSE_PROXY_UNDERSCORES_IN_HEADERS` | `no`      | multisite | no       | **Underscores in Headers:** Enable or disable the `underscores_in_headers` directive. Shared server-wide with the gRPC and misc plugins: any service enabling it for one location enables it for the whole service. |

    !!! warning "Security Considerations"
        When using the reverse proxy feature, be cautious about what headers you forward to your backend applications. Certain headers might expose sensitive information about your infrastructure or bypass security controls.

    !!! example "Header Format Examples"
        Custom headers to backend servers:
        ```
        REVERSE_PROXY_HEADERS: "X-Real-IP $remote_addr;X-Forwarded-For $proxy_add_x_forwarded_for;X-Forwarded-Proto $scheme"
        ```

        Custom headers to clients:
        ```
        REVERSE_PROXY_HEADERS_CLIENT: "X-Powered-By BunkerWeb;X-Frame-Options SAMEORIGIN"
        ```

=== "Authentication"

    **External Authentication Configuration**

    Integrate with external authentication systems to centralize authorization logic across your applications.

    !!! success "Benefits"
        - **Centralized Authentication:** Implement a single authentication point for multiple applications
        - **Consistent Security:** Apply uniform authentication policies across different services
        - **Enhanced Control:** Forward authentication details to backend applications via headers or variables

    | Setting                                 | Default | Context   | Multiple | Description                                                                 |
    | --------------------------------------- | ------- | --------- | -------- | --------------------------------------------------------------------------- |
    | `REVERSE_PROXY_AUTH_REQUEST`            |         | multisite | yes      | **Auth Request:** Enable authentication using an external provider.         |
    | `REVERSE_PROXY_AUTH_REQUEST_SIGNIN_URL` |         | multisite | yes      | **Sign-in URL:** Redirect clients to sign-in URL when authentication fails. |
    | `REVERSE_PROXY_AUTH_REQUEST_SET`        |         | multisite | yes      | **Auth Request Set:** Variables to set from the authentication provider.    |

    !!! tip "Authentication Integration"
        - The auth request feature enables implementation of centralized authentication microservices
        - Your authentication service should return a 200 status code for successful authentication or 401/403 for failures
        - Use the auth_request_set directive to extract and forward information from the authentication service

=== "Advanced Configuration"

    **Additional Configuration Options**

    These settings provide further customization of the reverse proxy behavior for specialized scenarios.

    !!! success "Benefits"
        - **Customization:** Include additional configuration snippets for complex requirements
        - **Performance Optimization:** Fine-tune request handling for specific use cases
        - **Flexibility:** Adapt to unique application requirements with specialized configurations

    | Setting                           | Default | Context   | Multiple | Description                                                                                                                                                         |
    | --------------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_INCLUDES`          |         | multisite | yes      | **Additional Configurations:** Include additional configs in location block.                                                                                        |
    | `REVERSE_PROXY_PASS_REQUEST_BODY` | `yes`   | multisite | yes      | **Pass Request Body:** Enable or disable passing the request body.                                                                                                  |
    | `REVERSE_PROXY_MODSECURITY`       | `yes`   | multisite | yes      | **ModSecurity (per location):** Set to `no` to emit `modsecurity off;` in this location; bypasses the WAF on large-upload endpoints to avoid OOM (see note below). |
    | `REVERSE_PROXY_MAX_CLIENT_SIZE`   |         | multisite | yes      | **Maximum Body Size (per location):** Maximum body size for this location (`0` for infinite). When empty, the service `MAX_CLIENT_SIZE` applies.                   |
    | `REVERSE_PROXY_SEND_PROXY_PROTOCOL` | `auto` | multisite | no | **Send PROXY Protocol:** Send the PROXY protocol header to the stream upstream. `auto` follows the global `USE_PROXY_PROTOCOL`, which is what BunkerWeb did before this setting existed; `yes` and `no` decide independently of the inbound listener. Stream (TCP/UDP) services only. |

    !!! warning "Security Considerations"
        Be careful when including custom configuration snippets as they may override BunkerWeb's security settings or introduce vulnerabilities if not properly configured.

    !!! warning "Safety recommendation for large uploads"
        ModSecurity buffers the full request body in memory and cannot cap it for multi-GB uploads, which can OOM the worker. If, **and only if**, a reverse-proxy URL is used *exclusively* for file uploads (e.g. a dedicated `/upload` endpoint), set `REVERSE_PROXY_MODSECURITY_N: "no"` on that URL. Do not disable it on mixed-use URLs: you would lose WAF coverage on everything served by that location.

        To keep uploads protected after bypassing ModSecurity, pair this with a file-scanning plugin such as [ClamAV](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) or [VirusTotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal); they inspect the uploaded file itself instead of the raw request body.

    !!! tip "Per-URL body size"
        `REVERSE_PROXY_MAX_CLIENT_SIZE_N` caps the body for one URL only, so a dedicated upload endpoint can accept large files while the rest of the service keeps the tighter `MAX_CLIENT_SIZE`. It also sets the ModSecurity request body limit for that location, overriding the service value and an explicit `MODSECURITY_SEC_REQUEST_BODY_LIMIT` alike, so the upload is not rejected by the WAF while every other URL keeps its own limit. Two limits stay where they are: JSON, XML and form-encoded bodies are still capped by `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` (`131072` by default, `400` above it), and `0` disables the ModSecurity limit for that location, which lets it buffer a body of any size. ModSecurity reads the whole body before the request is proxied, so set the value to what the endpoint really needs.

=== "Caching Configuration"

    **Response Caching Settings**

    Improve performance by caching responses from backend servers, reducing load and improving response times.

    !!! success "Benefits"
        - **Performance:** Reduce load on backend servers by serving cached content
        - **Reduced Latency:** Faster response times for frequently requested content
        - **Bandwidth Savings:** Minimize internal network traffic by caching responses
        - **Customization:** Configure exactly what, when, and how content is cached

    | Setting                      | Default                            | Context   | Multiple | Description                                                                    |
    | ---------------------------- | ---------------------------------- | --------- | -------- | ------------------------------------------------------------------------------ |
    | `USE_PROXY_CACHE`            | `no`                               | multisite | no       | **Enable Caching:** Set to `yes` to enable caching of backend responses.       |
    | `PROXY_CACHE_PATH_LEVELS`    | `1:2`                              | global    | no       | **Cache Path Levels:** How to structure the cache directory hierarchy.         |
    | `PROXY_CACHE_PATH_ZONE_SIZE` | `10m`                              | global    | no       | **Cache Zone Size:** Size of the shared memory zone used for cache metadata.   |
    | `PROXY_CACHE_PATH_PARAMS`    | `max_size=100m`                    | global    | no       | **Cache Path Parameters:** Additional parameters for the cache path.           |
    | `PROXY_CACHE_METHODS`        | `GET HEAD`                         | multisite | no       | **Cache Methods:** HTTP methods that can be cached.                            |
    | `PROXY_CACHE_MIN_USES`       | `2`                                | multisite | no       | **Cache Min Uses:** Minimum number of requests before a response is cached.    |
    | `PROXY_CACHE_KEY`            | `$scheme$host$request_uri`         | multisite | no       | **Cache Key:** The key used to uniquely identify a cached response.            |
    | `PROXY_CACHE_VALID`          | `200=24h 301=1h 302=24h`           | multisite | no       | **Cache Valid:** How long to cache specific response codes.                    |
    | `PROXY_NO_CACHE`             | `$http_pragma $http_authorization` | multisite | no       | **No Cache:** Conditions for not caching responses even if normally cacheable. |
    | `PROXY_CACHE_BYPASS`         | `0`                                | multisite | no       | **Cache Bypass:** Conditions under which to bypass the cache.                  |

    !!! tip "Caching Best Practices"
        - Cache only content that doesn't change frequently or isn't personalized
        - Use appropriate cache durations based on content type (static assets can be cached longer)
        - Configure `PROXY_NO_CACHE` to avoid caching sensitive or personalized content
        - Monitor cache hit rates and adjust settings accordingly

    !!! warning "Caching requires response buffering"
        Proxy caching only works on locations where response buffering is on. When `USE_PROXY_CACHE=yes`, set `REVERSE_PROXY_BUFFERING=yes` for each location you want to cache, including numbered settings such as `REVERSE_PROXY_BUFFERING_1`. While response buffering is off, new responses are not cached, unless the upstream enables it through `X-Accel-Buffering`. Previously cached responses may still be served. `REVERSE_PROXY_REQUEST_BUFFERING` controls request bodies and does not enable response caching. BunkerWeb logs a warning when it generates a configuration with proxy caching enabled on a location whose response buffering is off.

!!! danger "Docker Compose Users - NGINX Variables"
    When using Docker Compose with NGINX variables in your configurations, you must escape the dollar sign (`$`) by using double dollar signs (`$$`). This applies to all settings that contain NGINX variables like `$remote_addr`, `$proxy_add_x_forwarded_for`, etc.

    Without this escaping, Docker Compose will try to substitute these variables with environment variables, which typically don't exist, resulting in empty values in your NGINX configuration.

### Example Configurations

=== "Basic HTTP Proxy"

    A simple configuration for proxying HTTP requests to a backend application server:

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"
    REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
    REVERSE_PROXY_SEND_TIMEOUT: "60s"
    REVERSE_PROXY_READ_TIMEOUT: "60s"
    ```

=== "WebSocket Application"

    Configuration optimized for a WebSocket application with longer timeouts:

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://websocket-app:8080"
    REVERSE_PROXY_URL: "/"
    REVERSE_PROXY_WS: "yes"
    REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
    REVERSE_PROXY_SEND_TIMEOUT: "300s"
    REVERSE_PROXY_READ_TIMEOUT: "300s"
    ```

=== "Multiple Locations"

    Configuration for routing different paths to different backend services:

    ```yaml
    USE_REVERSE_PROXY: "yes"

    # API Backend
    REVERSE_PROXY_HOST: "http://api-server:8080"
    REVERSE_PROXY_URL: "/api/"

    # Admin Backend
    REVERSE_PROXY_HOST_2: "http://admin-server:8080"
    REVERSE_PROXY_URL_2: "/admin/"

    # Frontend App
    REVERSE_PROXY_HOST_3: "http://frontend:3000"
    REVERSE_PROXY_URL_3: "/"
    ```

=== "Caching Configuration"

    Configuration with proxy caching enabled for better performance:

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"
    USE_PROXY_CACHE: "yes"
    PROXY_CACHE_VALID: "200=24h 301=1h 302=24h"
    PROXY_CACHE_METHODS: "GET HEAD"
    PROXY_NO_CACHE: "$http_authorization"
    ```

=== "Advanced Header Management"

    Configuration with custom header manipulation:

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"

    # Custom headers to backend
    REVERSE_PROXY_HEADERS: "X-Real-IP $remote_addr;X-Forwarded-For $proxy_add_x_forwarded_for;X-Forwarded-Proto $scheme"

    # Custom headers to client
    REVERSE_PROXY_HEADERS_CLIENT: "X-Powered-By BunkerWeb;X-Frame-Options SAMEORIGIN"
    ```

=== "Authentication Integration"

    Configuration with external authentication:

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"

    # Authentication configuration
    REVERSE_PROXY_AUTH_REQUEST: "/auth"
    REVERSE_PROXY_AUTH_REQUEST_SIGNIN_URL: "https://login.example.com"
    REVERSE_PROXY_AUTH_REQUEST_SET: "$auth_user $upstream_http_x_user;$auth_role $upstream_http_x_role"

    # Auth service backend
    REVERSE_PROXY_HOST_2: "http://auth-service:8080"
    REVERSE_PROXY_URL_2: "/auth"
    ```

## Reverse scan

STREAM support :white_check_mark:

The Reverse Scan plugin robustly protects against proxy bypass attempts by scanning clients' ports to detect whether they are running proxy servers or other network services. This feature helps identify and block potential threats from clients that may be attempting to hide their true identity or origin, thereby enhancing your website's security posture.

**How it works:**

1. When a client connects to your server, BunkerWeb attempts to scan specific ports on the client's IP address.
2. The plugin checks if any common proxy ports (such as 80, 443, 8080, etc.) are open on the client side.
3. If open ports are detected, indicating that the client may be running a proxy server, the connection is denied.
4. This adds an extra layer of security against automated tools, bots, and malicious users attempting to mask their identity.

!!! success "Key benefits"

      1. **Enhanced Security:** Identifies clients potentially running proxy servers that could be used for malicious purposes.
      2. **Proxy Detection:** Helps detect and block clients attempting to hide their true identity.
      3. **Configurable Settings:** Customize which ports to scan based on your specific security requirements.
      4. **Performance Optimized:** Intelligent scanning with configurable timeouts to minimize impact on legitimate users.
      5. **Seamless Integration:** Works transparently with your existing security layers.

### How to Use

Follow these steps to configure and use the Reverse Scan feature:

1. **Enable the feature:** Set the `USE_REVERSE_SCAN` setting to `yes` to enable client port scanning.
2. **Configure ports to scan:** Customize the `REVERSE_SCAN_PORTS` setting to specify which client ports should be checked.
3. **Set scan timeout:** Adjust the `REVERSE_SCAN_TIMEOUT` to balance thorough scanning with performance.
4. **Monitor scan activity:** Check logs and the [web UI](web-ui.md) to review scan results and potential security incidents.

### Configuration Settings

| Setting                | Default                    | Context   | Multiple | Description                                                                   |
| ---------------------- | -------------------------- | --------- | -------- | ----------------------------------------------------------------------------- |
| `USE_REVERSE_SCAN`     | `no`                       | multisite | no       | **Enable Reverse Scan:** Set to `yes` to enable scanning of clients ports.    |
| `REVERSE_SCAN_PORTS`   | `22 80 443 3128 8000 8080` | multisite | no       | **Ports to Scan:** Space-separated list of ports to check on the client side. |
| `REVERSE_SCAN_TIMEOUT` | `500ms`                    | multisite | no       | **Scan Timeout:** Maximum time in milliseconds allowed for scanning a port. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is milliseconds. |

!!! warning "Performance Considerations"
    Scanning multiple ports can add latency to client connections. Use an appropriate timeout value and limit the number of ports scanned to maintain good performance.

!!! info "Common Proxy Ports"
    The default configuration includes common ports used by proxy servers (80, 443, 8080, 3128) and SSH (22). You may want to customize this list based on your threat model.

### Example Configurations

=== "Basic Configuration"

    A simple configuration for enabling client port scanning:

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "500"
    REVERSE_SCAN_PORTS: "80 443 8080"
    ```

=== "Comprehensive Scanning"

    A more thorough configuration that checks additional ports:

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "1000"
    REVERSE_SCAN_PORTS: "22 80 443 3128 8080 8000 8888 1080 3333 8081"
    ```

=== "Performance-Optimized Configuration"

    Configuration tuned for better performance by checking fewer ports with lower timeout:

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "250"
    REVERSE_SCAN_PORTS: "80 443 8080"
    ```

=== "High-Security Configuration"

    Configuration focused on maximum security with extended scanning:

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "1500"
    REVERSE_SCAN_PORTS: "22 25 80 443 1080 3128 3333 4444 5555 6588 6666 7777 8000 8080 8081 8800 8888 9999"
    ```

## Robots.txt

STREAM support :white_check_mark:

The Robots.txt plugin manages the [robots.txt](https://www.robotstxt.org/) file for your website. This file tells web crawlers and robots which parts of your site they can or cannot access.

**How it works:**

When enabled, BunkerWeb dynamically generates the `/robots.txt` file at the root of your website. The rules within this file are aggregated from multiple sources in the following order:

1.  **DarkVisitors API:** If `ROBOTSTXT_DARKVISITORS_TOKEN` is provided, rules are fetched from the [DarkVisitors](https://darkvisitors.com/) API, allowing dynamic blocking of malicious bots and AI crawlers based on configured agent types and disallowed user agents.
2.  **Community Lists:** Rules from pre-defined, community-maintained `robots.txt` lists (specified by `ROBOTSTXT_COMMUNITY_LISTS`) are included.
3.  **Custom URLs:** Rules are fetched from user-provided URLs (specified by `ROBOTSTXT_URLS`).
4.  **Manual Rules:** Rules defined directly via `ROBOTSTXT_RULE` environment variables are added.

All rules from these sources are combined. After aggregation, `ROBOTSTXT_IGNORE_RULE` are applied to filter out any unwanted rules using PCRE regex patterns. Finally, if no rules remain after this entire process, a default `User-agent: *` and `Disallow: /` rule is automatically applied to ensure a basic level of protection. Optional sitemap URLs (specified by `ROBOTSTXT_SITEMAP`) are also included in the final `robots.txt` output.

### Dynamic Bot Circumvention with DarkVisitors API

[DarkVisitors](https://darkvisitors.com/) is a service that provides a dynamic `robots.txt` file to help block known malicious bots and AI crawlers. By integrating with DarkVisitors, BunkerWeb can automatically fetch and serve an up-to-date `robots.txt` that helps protect your site from unwanted automated traffic.

To enable this, you need to sign up at [darkvisitors.com](https://darkvisitors.com/docs/robots-txt) and obtain a bearer token.

### How to Use

1.  **Enable the feature:** Set the `USE_ROBOTSTXT` setting to `yes`.
2.  **Configure rules:** Choose one or more methods to define your `robots.txt` rules:
    -   **DarkVisitors API:** Provide `ROBOTSTXT_DARKVISITORS_TOKEN` and optionally `ROBOTSTXT_DARKVISITORS_AGENT_TYPES` and `ROBOTSTXT_DARKVISITORS_DISALLOW`.
    -   **Community Lists:** Specify `ROBOTSTXT_COMMUNITY_LISTS` (space-separated IDs).
    -   **Custom URLs:** Provide `ROBOTSTXT_URLS` (space-separated URLs).
    -   **Manual Rules:** Use `ROBOTSTXT_RULE` for individual rules (multiple rules can be specified with `ROBOTSTXT_RULE_N`).
3.  **Filter rules (optional):** Use `ROBOTSTXT_IGNORE_RULE_N` to exclude specific rules by regex pattern.
4.  **Add sitemaps (optional):** Use `ROBOTSTXT_SITEMAP_N` for sitemap URLs.
5.  **Obtain the generated robots.txt file:** Once BunkerWeb is running with the above settings, you can access the dynamically generated `robots.txt` file by making an HTTP GET request to `http(s)://your-domain.com/robots.txt`.

### Configuration Settings

| Setting                              | Default | Context   | Multiple | Description                                                                                                                           |
| ------------------------------------ | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_ROBOTSTXT`                      | `no`    | multisite | No       | Enables or disables the `robots.txt` feature.                                                                                         |
| `ROBOTSTXT_DARKVISITORS_TOKEN`       |         | multisite | No       | Bearer token for the DarkVisitors API.                                                                                                |
| `ROBOTSTXT_DARKVISITORS_AGENT_TYPES` |         | multisite | No       | Comma-separated list of agent types (e.g., `AI Data Scraper`) to include from DarkVisitors.                                           |
| `ROBOTSTXT_DARKVISITORS_DISALLOW`    | `/`     | multisite | No       | A string specifying which URLs are disallowed. This value will be sent as the disallow field when contacting the DarkVisitors API.    |
| `ROBOTSTXT_COMMUNITY_LISTS`          |         | multisite | No       | Space-separated list of community-maintained rule set IDs to include.                                                                 |
| `ROBOTSTXT_URLS`                     |         | multisite | No       | Space-separated list of URLs to fetch additional `robots.txt` rules from. Supports `file://` and basic auth (`http://user:pass@url`). |
| `ROBOTSTXT_RULE`                     |         | multisite | Yes      | A single rule for `robots.txt`.                                                                                                       |
| `ROBOTSTXT_HEADER`                   |         | multisite | Yes      | Header for `robots.txt` file (before rules). Can be Base64 encoded.                                                                   |
| `ROBOTSTXT_FOOTER`                   |         | multisite | Yes      | Footer for `robots.txt` file (after rules). Can be Base64 encoded.                                                                    |
| `ROBOTSTXT_IGNORE_RULE`              |         | multisite | Yes      | A single PCRE regex pattern to ignore rules.                                                                                          |
| `ROBOTSTXT_SITEMAP`                  |         | multisite | Yes      | A single sitemap URL.                                                                                                                 |

### Example Configurations

**Basic Manual Rules**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_RULE: "User-agent: *"
ROBOTSTXT_RULE_1: "Disallow: /private"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

**Using Dynamic Sources (DarkVisitors & Community List)**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_DARKVISITORS_TOKEN: "your-darkvisitors-token-here"
ROBOTSTXT_DARKVISITORS_AGENT_TYPES: "AI Data Scraper"
ROBOTSTXT_COMMUNITY_LISTS: "robots-disallowed"
ROBOTSTXT_IGNORE_RULE: "User-agent: Googlebot-Image"
```

**Combined Configuration**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_DARKVISITORS_TOKEN: "your-darkvisitors-token-here"
ROBOTSTXT_COMMUNITY_LISTS: "ai-robots-txt"
ROBOTSTXT_URLS: "https://example.com/my-custom-rules.txt"
ROBOTSTXT_RULE: "User-agent: MyOwnBot"
ROBOTSTXT_RULE_1: "Disallow: /admin"
ROBOTSTXT_IGNORE_RULE: "User-agent: Googlebot-Image"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

**With Header and Footer**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_HEADER: "# This is a custom header"
ROBOTSTXT_RULE: "User-agent: *"
ROBOTSTXT_RULE_1: "Disallow: /private"
ROBOTSTXT_FOOTER: "# This is a custom footer"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

---

For more information, see the [robots.txt documentation](https://www.robotstxt.org/robotstxt.html).

## SAML <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


For a more detailed guide, see the [advanced usages](advanced.md#saml-pro) documentation.

STREAM support :x:

SAML 2.0 authentication, identity forwarding and attribute-based access control.

| Setting                         | Default          | Context   | Multiple | Description                                                                                                                                                |
| -------------------------------- | ---------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `USE_SAML`                      | `no`             | multisite | no       | Enable SAML authentication                                                                                                                                 |
| `SAML_SP_ENTITY_ID`             |                  | multisite | no       | Service provider entity ID                                                                                                                                 |
| `SAML_SP_BASE_URL`              |                  | multisite | no       | Public HTTPS origin of this service                                                                                                                        |
| `SAML_IDP_ENTITY_ID`            |                  | multisite | no       | Identity provider entity ID                                                                                                                                |
| `SAML_IDP_SSO_URL`              |                  | multisite | no       | Identity provider HTTPS SSO URL                                                                                                                            |
| `SAML_IDP_SLO_URL`              |                  | multisite | no       | Identity provider HTTPS logout URL (empty uses SSO URL)                                                                                                    |
| `SAML_SP_CERT`                  |                  | multisite | no       | Service provider certificate (PEM)                                                                                                                         |
| `SAML_SP_PRIVATE_KEY`           |                  | multisite | no       | Service provider private key (PEM, unencrypted)                                                                                                            |
| `SAML_IDP_CERT`                 |                  | multisite | no       | Trusted identity provider signing certificate (PEM)                                                                                                        |
| `SAML_ACS_PATH`                 | `/saml/acs`      | multisite | no       | Assertion consumer path                                                                                                                                    |
| `SAML_LOGOUT_PATH`              | `/saml/logout`   | multisite | no       | Local logout path                                                                                                                                          |
| `SAML_SLS_PATH`                 | `/saml/sls`      | multisite | no       | Single logout callback path                                                                                                                                |
| `SAML_METADATA_PATH`            | `/saml/metadata` | multisite | no       | SP metadata path                                                                                                                                           |
| `SAML_LOGOUT_REDIRECT`          | `/`              | multisite | no       | Local path after logout                                                                                                                                    |
| `SAML_CLOCK_SKEW`               | `60`             | multisite | no       | Allowed clock skew (seconds)                                                                                                                               |
| `SAML_SESSION_IDLE_TIMEOUT`     | `900`            | multisite | no       | Session idle timeout (seconds)                                                                                                                             |
| `SAML_SESSION_ABSOLUTE_TIMEOUT` | `3600`           | multisite | no       | Absolute session timeout (seconds)                                                                                                                         |
| `SAML_USER_HEADER`              | `X-User`         | multisite | no       | User identity header (empty disables)                                                                                                                      |
| `SAML_USER_ATTRIBUTE`           | `NameID`         | multisite | no       | SAML attribute for user (NameID uses the subject identifier)                                                                                               |
| `SAML_EMAIL_HEADER`             |                  | multisite | no       | Email identity header (empty disables)                                                                                                                     |
| `SAML_EMAIL_ATTRIBUTE`          | `email`          | multisite | no       | SAML attribute for email (NameID uses the subject identifier)                                                                                              |
| `SAML_GROUPS_HEADER`            |                  | multisite | no       | Groups identity header (empty disables)                                                                                                                    |
| `SAML_GROUPS_ATTRIBUTE`         | `groups`         | multisite | no       | SAML attribute for groups (NameID uses the subject identifier)                                                                                             |
| `SAML_NAME_HEADER`              |                  | multisite | no       | Name identity header (empty disables)                                                                                                                      |
| `SAML_NAME_ATTRIBUTE`           | `name`           | multisite | no       | SAML attribute for name (NameID uses the subject identifier)                                                                                               |
| `SAML_GROUPS_SEPARATOR`         | `,`              | multisite | no       | Separator for multivalued identity attributes                                                                                                              |
| `SAML_ACL_RULE_COUNT`           |                  | multisite | no       | Number of rules in an explicit ACL list (0 clears the list). Leave empty to discover numbered rules. Managed automatically by the SAML configuration page. |
| `SAML_USE_ACL`                  | `no`             | multisite | no       | Enable attribute-based access control                                                                                                                      |
| `SAML_ACL_MATCH_MODE`           | `all`            | multisite | no       | How access-control rules are combined                                                                                                                      |
| `SAML_ACL_DENIED_URL`           |                  | multisite | no       | Redirect after ACL denial (empty returns the deny status)                                                                                                  |
| `SAML_ACL_ATTRIBUTE`            |                  | multisite | yes      | Attribute name to check (NameID uses the subject identifier)                                                                                               |
| `SAML_ACL_VALUE`                |                  | multisite | yes      | Required attribute value                                                                                                                                   |
| `SAML_REPLAY_DICT_SIZE`         | `10m`            | global    | no       | Shared-memory capacity for single-instance replay protection                                                                                               |

## Security workflows

STREAM support :x:

The Workflows plugin adds the policy layer between single settings and the Lua protections: reusable, ordered rules you attach to services, each pairing a condition tree with one action.

A rule answers a question the individual settings cannot express on their own:

> **If** the request comes from France **and** targets `/login`, **and** it exceeds 10 requests per minute, **then** show an hCaptcha challenge.

Workflows **orchestrate** the existing protections rather than replacing them. A `challenge` action hands the request to Antibot; a rate threshold uses the same counter Limit uses. Every setting you already have keeps working.

### How a rule is evaluated

For each service, its attached workflows are evaluated in attachment order, and the rules inside each workflow in the order you arranged them. **The first rule that effectively matches wins** and runs its single action; nothing after it is evaluated.

A condition is a tree of `ALL` / `ANY` / `NOT` nodes over:

| Condition | Matches on |
|---|---|
| IP / CIDR | the effective client IP, after Real-IP resolution |
| Country | the ISO country resolved from the GeoIP database |
| ASN | the autonomous system number of the client IP |
| URI | the normalised path — exact, prefix or regular expression |
| HTTP method | the request method |
| Resource group | an IP, country or ASN group you maintain elsewhere, referenced by id |
| CrowdSec verdict | what CrowdSec decided about the request — its source (`appsec` or `lapi`) and the remediation it asked for (`ban` or `captcha`) |

Conditions are **three-valued**. A predicate is true, false, or *unknown* when the fact it needs is unavailable — a missing GeoIP database, for example. A rule only matches when its tree resolves to true, so a broken database makes a rule stop matching rather than start matching by accident.

A **CrowdSec verdict** condition is undecided on a service CrowdSec did not judge, and false on a request CrowdSec judged and had nothing against — two different facts, and neither of them matches. For a workflow to answer *instead of* CrowdSec rather than after it, set `CROWDSEC_DEFER_TO_WORKFLOWS` to `yes` on the service: CrowdSec then hands its verdict over instead of applying it, and it is applied unchanged whenever no rule matched.

### Rate thresholds are a gate, not an action

A rule may carry a threshold. It is not "then rate-limit": it decides **whether the rule matches at all**. Below the threshold the rule loses and evaluation continues with the next rule.

That is what lets you express "above 10 requests per minute answer 429, otherwise show a challenge" as two ordered rules with the same conditions — the first with the threshold and a block, the second without.

The counter is scoped to service + rule + client IP, so it never interferes with the `LIMIT_REQ_*` counters.

### Actions

* **challenge** — show a specific Antibot provider (`captcha`, `hcaptcha`, `turnstile`, …). It works even on a service where `USE_ANTIBOT` is `no`, and it overrides Antibot's own ignore lists: the exclusions you want belong in the rule's conditions. The service must already hold that provider's credentials.
* **block** — answer with the instance's deny status, or `429` for a rule whose purpose is capping a rate.
* **redirect** — send the client to a fixed URL with a 301/302/303/307/308.

### Detect mode

`SECURITY_MODE=detect` runs the identical trees, in the identical order, with the identical rate counters — but enforces nothing. The action that *would* have been taken is recorded in the reports, so a policy can be measured on real traffic before it is turned on.

### Failure behaviour

An instance that has not received the compiled policy yet — first boot, or a push that never arrived — logs one error and serves traffic under its ordinary protections. Conversely, a policy the control plane cannot compile is never distributed at all: the push is abandoned and every instance keeps the policy it already had. Deleting a resource group a rule references is refused while that rule exists.

### Regex budget

| Setting                 | Default | Context | Multiple | Description                                                                                                                                                     |
| ------------------------ | ------- | ------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `WORKFLOWS_REGEX_BUDGET` | `512`   | global  | no       | **Regex Budget:** Maximum number of distinct regular expressions compiled across all workflow rules. NGINX shares one regex cache between every plugin, so rules beyond this budget are disabled instead of silently degrading the whole instance. |

Compilation walks every workflow in sorted id order and spends the budget as it goes, so an instance that runs out mid-artefact disables the remaining rules rather than the whole instance — and does it in a deterministic order, so two instances loading the same artefact degrade the same rules, not different ones.

### Managing workflows

Everything is done from the **Workflows** page of the web UI, or through the `/workflows` API endpoints. Rules are stored centrally and compiled into a single artefact distributed to every instance with the usual configuration push.

## Security.txt

STREAM support :white_check_mark:

The Security.txt plugin implements the [Security.txt](https://securitytxt.org/) standard ([RFC 9116](https://www.rfc-editor.org/rfc/rfc9116)) for your website. This feature helps security researchers access your security policies and provides a standardized way for them to report security vulnerabilities they discover in your systems.

**How it works:**

1. When enabled, BunkerWeb creates a `/.well-known/security.txt` file at the root of your website.
2. This file contains information about your security policies, contacts, and other relevant details.
3. Security researchers and automated tools can easily find this file at the standard location.
4. The content is configured using simple settings that allow you to specify contact information, encryption keys, policies, and acknowledgments.
5. BunkerWeb automatically formats the file in accordance with RFC 9116.

### How to Use

Follow these steps to configure and use the Security.txt feature:

1. **Enable the feature:** Set the `USE_SECURITYTXT` setting to `yes` to enable the security.txt file.
2. **Configure contact information:** Specify at least one contact method using the `SECURITYTXT_CONTACT` setting.
3. **Set additional information:** Configure optional fields like expiration date, encryption, acknowledgments, and policy URLs.
4. **Let BunkerWeb handle the rest:** Once configured, BunkerWeb will automatically create and serve the security.txt file at the standard location.

### Configuration Settings

| Setting                        | Default                     | Context   | Multiple | Description                                                                                              |
| ------------------------------ | --------------------------- | --------- | -------- | -------------------------------------------------------------------------------------------------------- |
| `USE_SECURITYTXT`              | `no`                        | multisite | no       | **Enable Security.txt:** Set to `yes` to enable the security.txt file.                                   |
| `SECURITYTXT_URI`              | `/.well-known/security.txt` | multisite | no       | **Security.txt URI:** Indicates the URI where the security.txt file will be accessible.                  |
| `SECURITYTXT_CONTACT`          |                             | multisite | yes      | **Contact Information:** How security researchers can contact you (e.g., `mailto:security@example.com`). |
| `SECURITYTXT_EXPIRES`          |                             | multisite | no       | **Expiration Date:** When this security.txt file should be considered expired (ISO 8601 format).         |
| `SECURITYTXT_ENCRYPTION`       |                             | multisite | yes      | **Encryption:** URL pointing to encryption keys to be used for secure communication.                     |
| `SECURITYTXT_ACKNOWLEDGEMENTS` |                             | multisite | yes      | **Acknowledgements:** URL where security researchers are recognized for their reports.                   |
| `SECURITYTXT_POLICY`           |                             | multisite | yes      | **Security Policy:** URL pointing to the security policy describing how to report vulnerabilities.       |
| `SECURITYTXT_HIRING`           |                             | multisite | yes      | **Security Jobs:** URL pointing to security-related job openings.                                        |
| `SECURITYTXT_CANONICAL`        |                             | multisite | yes      | **Canonical URL:** The canonical URI(s) for this security.txt file.                                      |
| `SECURITYTXT_PREFERRED_LANG`   | `en`                        | multisite | no       | **Preferred Language:** The language(s) used in communications. Specified as an ISO 639-1 language code. |
| `SECURITYTXT_CSAF`             |                             | multisite | yes      | **CSAF:** Link to the provider-metadata.json of your Common Security Advisory Framework provider.        |

!!! warning "Expiration Date Required"
    According to RFC 9116, the `Expires` field is required. If you don't provide a value for `SECURITYTXT_EXPIRES`, BunkerWeb automatically sets the expiration date to one year from the current date.

!!! info "Contact Information Is Essential"
    The `Contact` field is the most important part of the security.txt file. You should provide at least one way for security researchers to contact you. This can be an email address, a web form, a phone number, or any other method that works for your organization.

!!! warning "URLs Must Use HTTPS"
    According to RFC 9116, all URLs in the security.txt file (except for `mailto:` and `tel:` links) MUST use HTTPS. Non-HTTPS URLs will automatically be converted to HTTPS by BunkerWeb to ensure compliance with the standard.

### Example Configurations

=== "Basic Configuration"

    A minimal configuration with just contact information:

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    ```

=== "Comprehensive Configuration"

    A more complete configuration with all fields:

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_CONTACT_2: "https://example.com/security-contact-form"
    SECURITYTXT_EXPIRES: "2023-12-31T23:59:59+00:00"
    SECURITYTXT_ENCRYPTION: "https://example.com/pgp-key.txt"
    SECURITYTXT_ACKNOWLEDGEMENTS: "https://example.com/hall-of-fame"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    SECURITYTXT_HIRING: "https://example.com/jobs/security"
    SECURITYTXT_CANONICAL: "https://example.com/.well-known/security.txt"
    SECURITYTXT_PREFERRED_LANG: "en"
    SECURITYTXT_CSAF: "https://example.com/provider-metadata.json"
    ```

=== "Multiple Contacts Configuration"

    Configuration with multiple contact methods:

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_CONTACT_2: "tel:+1-201-555-0123"
    SECURITYTXT_CONTACT_3: "https://example.com/security-form"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    SECURITYTXT_EXPIRES: "2024-06-30T23:59:59+00:00"
    ```

## Self-signed certificate

STREAM support :white_check_mark:

The Self-signed Certificate plugin automatically generates and manages SSL/TLS certificates directly within BunkerWeb, enabling secure HTTPS connections without requiring an external certificate authority. This feature is particularly useful in development environments, internal networks, or whenever you need to quickly deploy HTTPS without configuring external certificates.

**How it works:**

1. When enabled, BunkerWeb automatically generates a self-signed SSL/TLS certificate for your configured domains.
2. The certificate includes all server names defined in your configuration, ensuring proper SSL validation for each domain.
3. Certificates are stored securely and used to encrypt all HTTPS traffic to your websites.
4. The certificate is automatically renewed before expiration, ensuring continuous HTTPS availability.

!!! warning "Browser Security Warnings"
    Browsers will display security warnings when users visit sites using self-signed certificates, as these certificates aren't validated by a trusted certificate authority. For production environments, consider using [Let's Encrypt](#lets-encrypt) instead.

### How to Use

Follow these steps to configure and use the Self-signed Certificate feature:

1. **Enable the feature:** Set the `GENERATE_SELF_SIGNED_SSL` setting to `yes` to enable self-signed certificate generation.
2. **Choose cryptographic algorithm:** Select your preferred algorithm using the `SELF_SIGNED_SSL_ALGORITHM` setting.
3. **Configure validity period:** Optionally set how long the certificate should be valid using the `SELF_SIGNED_SSL_EXPIRY` setting.
4. **Set certificate subject:** Configure the certificate subject using the `SELF_SIGNED_SSL_SUBJ` setting.
5. **Let BunkerWeb handle the rest:** Once configured, certificates are automatically generated and applied to your domains.

!!! tip "Stream Mode Configuration"
    For stream mode, configure the `LISTEN_STREAM_PORT_SSL` setting to specify the SSL/TLS listening port. This step is essential for proper operation in stream mode.

### Configuration Settings

| Setting                     | Default                | Context   | Multiple | Description                                                                                                                       |
| --------------------------- | ---------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------- |
| `GENERATE_SELF_SIGNED_SSL`  | `no`                   | multisite | no       | **Enable Self-signed:** Set to `yes` to enable automatic self-signed certificate generation.                                      |
| `SELF_SIGNED_SSL_ALGORITHM` | `ec-prime256v1`        | multisite | no       | **Certificate Algorithm:** Algorithm used for certificate generation: `ec-prime256v1`, `ec-secp384r1`, `rsa-2048`, or `rsa-4096`. |
| `SELF_SIGNED_SSL_EXPIRY`    | `1y`                   | multisite | no       | **Certificate Validity:** Number of days the self-signed certificate should be valid (default: 1 year). Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is days. |
| `SELF_SIGNED_SSL_SUBJ`      | `/CN=www.example.com/` | multisite | no       | **Certificate Subject:** Subject field for the certificate that identifies the domain.                                            |

!!! tip "Development Environments"
    Self-signed certificates are ideal for development and testing environments where you need HTTPS but do not require certificates trusted by public browsers.

!!! info "Certificate Information"
    The generated self-signed certificates use the specified algorithm (defaulting to Elliptic Curve cryptography with the prime256v1 curve) and include the configured subject, ensuring proper functionality for your domains.

### Example Configurations

=== "Basic Configuration"

    A simple configuration using self-signed certificates with default settings:

    ```yaml
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "ec-prime256v1"
    SELF_SIGNED_SSL_EXPIRY: "365"
    SELF_SIGNED_SSL_SUBJ: "/CN=mysite.local/"
    ```

=== "Short-lived Certificates"

    Configuration with certificates that expire more frequently (useful for regularly testing certificate renewal processes):

    ```yaml
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "ec-prime256v1"
    SELF_SIGNED_SSL_EXPIRY: "90"
    SELF_SIGNED_SSL_SUBJ: "/CN=dev.example.com/"
    ```

=== "Testing with RSA Certificates"

    Configuration for a testing environment where a domain uses self-signed RSA certificates:

    ```yaml
    SERVER_NAME: "test.example.com"
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "rsa-4096"
    SELF_SIGNED_SSL_EXPIRY: "365"
    SELF_SIGNED_SSL_SUBJ: "/CN=test.example.com/"
    ```

## Sessions

STREAM support :white_check_mark:

The Sessions plugin provides robust HTTP session management for BunkerWeb, enabling secure and reliable user session tracking across requests. This core feature is essential for maintaining user state, authentication persistence, and supporting other features that require identity continuity, such as [anti‑bot](#antibot) protection and user authentication systems.

**How it works:**

1. When a user first interacts with your website, BunkerWeb creates a unique session identifier.
2. This identifier is securely stored in a cookie on the user's browser.
3. On subsequent requests, BunkerWeb retrieves the session identifier from the cookie and uses it to access the user's session data.
4. Session data can be stored locally or in [Redis](#redis) for distributed environments with multiple BunkerWeb instances.
5. Sessions are automatically managed with configurable timeouts, ensuring security while maintaining usability.
6. The cryptographic security of sessions is ensured through a secret key that is used to sign session cookies.

### How to Use

Follow these steps to configure and use the Sessions feature:

1. **Configure session security:** Set a strong, unique `SESSIONS_SECRET` to ensure session cookies cannot be forged. (The default value is "random" which triggers BunkerWeb to generate a random secret key.)
2. **Choose a session name:** Optionally customize the `SESSIONS_NAME` to define what your session cookie will be called in the browser. (The default value is "random" which triggers BunkerWeb to generate a random name.)
3. **Set session timeouts:** Configure how long sessions remain valid with the timeout settings (`SESSIONS_IDLING_TIMEOUT`, `SESSIONS_ROLLING_TIMEOUT`, `SESSIONS_ABSOLUTE_TIMEOUT`).
4. **Share the cookie across subdomains (optional, per-server):** By default the session cookie is host-only. If a given server hosts several subdomains of the same registrable domain (for example `a.example.com` and `b.example.com`) and you want anti‑bot/challenge state to carry over, set `SESSIONS_DOMAIN` to the parent domain (`example.com`) **on that server only**. `SESSIONS_DOMAIN` is a multisite setting, so unrelated tenants on the same BunkerWeb instance never receive a cross-tenant `Domain` attribute.
5. **Configure Redis integration:** For distributed environments, set `USE_REDIS` to "yes" and configure your [Redis connection](#redis) to share session data across multiple BunkerWeb nodes.
6. **Let BunkerWeb handle the rest:** Once configured, session management happens automatically for your website.

### Configuration Settings

| Setting                     | Default  | Context   | Multiple | Description                                                                                                                                                                                                                                                                 |
| --------------------------- | -------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SESSIONS_SECRET`           | `random` | global    | no       | **Session Secret:** Cryptographic key used to sign session cookies. Should be a strong, random string unique to your site.                                                                                                                                                  |
| `SESSIONS_NAME`             | `random` | global    | no       | **Cookie Name:** The name of the cookie that will store the session identifier.                                                                                                                                                                                             |
| `SESSIONS_DOMAIN`           |          | multisite | no       | **Cookie Domain:** Optional `Domain` attribute set on the session cookie (for example `example.com`). Leave empty to keep the cookie host‑only. Set it per-server to share session state (anti‑bot, challenges, …) across sibling subdomains of the same registrable domain. |
| `SESSIONS_IDLING_TIMEOUT`   | `30m`    | global    | no       | **Idling Timeout:** Maximum time (in seconds) of inactivity before the session is invalidated. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds.                                                                                                   |
| `SESSIONS_ROLLING_TIMEOUT`  | `1h`     | global    | no       | **Rolling Timeout:** Maximum time (in seconds) before a session must be renewed. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds.                                                                                                                 |
| `SESSIONS_ABSOLUTE_TIMEOUT` | `1d`     | global    | no       | **Absolute Timeout:** Maximum time (in seconds) before a session is destroyed regardless of activity. Accepts a time suffix (ms, s, m, h, d, w, M, y); a bare number is seconds.                                                                                            |
| `SESSIONS_CHECK_IP`         | `yes`    | global    | no       | **Check IP:** When set to `yes`, destroys the session if the client IP address changes.                                                                                                                                                                                     |
| `SESSIONS_CHECK_USER_AGENT` | `yes`    | global    | no       | **Check User-Agent:** When set to `yes`, destroys the session if the client User-Agent changes.                                                                                                                                                                             |

!!! warning "Security Considerations"
    The `SESSIONS_SECRET` setting is critical for security. In production environments:

    1. Use a strong, random value (at least 32 characters)
    2. Keep this value confidential
    3. Use the same value across all BunkerWeb instances in a cluster
    4. Consider using environment variables or secrets management to avoid storing this in plain text

    `SESSIONS_SECRET` set by hand should be at least 16 characters, or left at `random`. A shorter value is accepted and a warning is logged at start.

!!! tip "Clustered Environments"
    If you're running multiple BunkerWeb instances behind a load balancer:

    1. Set `USE_REDIS` to `yes` and configure your Redis connection
    2. Ensure all instances use the exact same `SESSIONS_SECRET` and `SESSIONS_NAME`
    3. This ensures users maintain their session regardless of which BunkerWeb instance handles their requests

!!! info "Session Revocation"
    Without Redis, session data lives in the cookie itself, so destroying a session only cleared it from the browser and the signed cookie stayed valid until it timed out. BunkerWeb keeps a denylist of destroyed session identifiers in shared memory, so a destroyed cookie is rejected the next time it is presented.

    - It applies only when session data is stored in the cookie. With `USE_REDIS` set to `yes`, session data is server-side and destroying a session already removes it.
    - The denylist is local to each BunkerWeb instance. Use Redis to revoke sessions across a cluster.
    - Size it with `SESSIONS_REVOCATION_MEMORY_SIZE`. If the store fills up or becomes unavailable, the session is treated as valid and a warning is logged.

### Example Configurations

=== "Basic Configuration"

    A simple configuration for a single BunkerWeb instance:

    ```yaml
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "myappsession"
    SESSIONS_IDLING_TIMEOUT: "1800"
    SESSIONS_ROLLING_TIMEOUT: "3600"
    SESSIONS_ABSOLUTE_TIMEOUT: "86400"
    ```

=== "Enhanced Security"

    Configuration with increased security settings:

    ```yaml
    SESSIONS_SECRET: "your-very-strong-random-secret-key-here"
    SESSIONS_NAME: "securesession"
    SESSIONS_IDLING_TIMEOUT: "900"  # 15 minutes
    SESSIONS_ROLLING_TIMEOUT: "1800"  # 30 minutes
    SESSIONS_ABSOLUTE_TIMEOUT: "43200"  # 12 hours
    SESSIONS_CHECK_IP: "yes"
    SESSIONS_CHECK_USER_AGENT: "yes"
    ```

=== "Clustered Environment with Redis"

    Configuration for multiple BunkerWeb instances sharing session data:

    ```yaml
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "clustersession"
    SESSIONS_IDLING_TIMEOUT: "1800"
    SESSIONS_ROLLING_TIMEOUT: "3600"
    SESSIONS_ABSOLUTE_TIMEOUT: "86400"
    USE_REDIS: "yes"
    # Ensure Redis connection is configured correctly
    ```

=== "Long-lived Sessions"

    Configuration for applications requiring extended session persistence:

    ```yaml
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "persistentsession"
    SESSIONS_IDLING_TIMEOUT: "86400"  # 1 day
    SESSIONS_ROLLING_TIMEOUT: "172800"  # 2 days
    SESSIONS_ABSOLUTE_TIMEOUT: "604800"  # 7 days
    ```

=== "Cross-subdomain Sessions (single tenant)"

    Share the session cookie across every subdomain of `example.com` so anti‑bot/challenge state is solved once for the whole site:

    ```yaml
    SERVER_NAME: "app.example.com api.example.com shop.example.com"
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "crossdomainsession"
    # SESSIONS_DOMAIN is a multisite setting: prefix with the server name so it only applies to matching hosts
    app.example.com_SESSIONS_DOMAIN: "example.com"
    api.example.com_SESSIONS_DOMAIN: "example.com"
    shop.example.com_SESSIONS_DOMAIN: "example.com"
    USE_ANTIBOT: "turnstile"
    ```

=== "Cross-subdomain Sessions (mixed tenants)"

    When the same BunkerWeb instance hosts multiple unrelated registrable domains, scope `SESSIONS_DOMAIN` only to the servers that should share it. Unset servers keep the default host-only cookie so tenants stay isolated:

    ```yaml
    SERVER_NAME: "app.example.com api.example.com billing.acme.org www.unrelated.io"
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "tenantsession"
    # Share the cookie across example.com subdomains only
    app.example.com_SESSIONS_DOMAIN: "example.com"
    api.example.com_SESSIONS_DOMAIN: "example.com"
    # billing.acme.org and www.unrelated.io are intentionally left as host-only
    USE_ANTIBOT: "turnstile"
    ```

    !!! note
        `SESSIONS_DOMAIN` must always be a parent of the server it is applied to — for example `example.com` is valid for both `example.com` and any `*.example.com` host, and a leading dot (`.example.com`) is tolerated for legacy compatibility. Setting it to an unrelated registrable domain will cause browsers to reject the cookie.

## SSL

STREAM support :white_check_mark:

The SSL plugin provides robust SSL/TLS encryption capabilities for your BunkerWeb-protected websites. This core component enables secure HTTPS connections by configuring and optimizing cryptographic protocols, ciphers, and related security settings to protect data in transit between clients and your web services.

**How it works:**

1. When a client initiates an HTTPS connection to your website, BunkerWeb handles the SSL/TLS handshake using your configured settings.
2. The plugin enforces modern encryption protocols and strong cipher suites while disabling known vulnerable options.
3. Optimized SSL session parameters improve connection performance without sacrificing security.
4. Certificate presentation is configured according to best practices to ensure compatibility and security.

!!! success "Security Benefits"
    - **Data Protection:** Encrypts data in transit, preventing eavesdropping and man-in-the-middle attacks
    - **Authentication:** Verifies the identity of your server to clients
    - **Integrity:** Ensures data hasn't been tampered with during transmission
    - **Modern Standards:** Configured for compliance with industry best practices and security standards

### How to Use

Follow these steps to configure and use the SSL feature:

1. **Configure protocols:** Choose which SSL/TLS protocol versions to support using the `SSL_PROTOCOLS` setting.
2. **Select cipher suites:** Specify the encryption strength using the `SSL_CIPHERS_LEVEL` setting or provide custom ciphers with `SSL_CIPHERS_CUSTOM`.
3. **Configure HTTP to HTTPS redirection:** Set up automatic redirection using the `AUTO_REDIRECT_HTTP_TO_HTTPS` or `REDIRECT_HTTP_TO_HTTPS` settings.

### Configuration Settings

| Setting                       | Default           | Context   | Multiple | Description                                                                                                         |
| ----------------------------- | ----------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------- |
| `REDIRECT_HTTP_TO_HTTPS`      | `no`              | multisite | no       | **Redirect HTTP to HTTPS:** When set to `yes`, all HTTP requests are redirected to HTTPS.                           |
| `AUTO_REDIRECT_HTTP_TO_HTTPS` | `yes`             | multisite | no       | **Auto Redirect HTTP to HTTPS:** When set to `yes`, automatically redirects HTTP to HTTPS if HTTPS is detected.     |
| `SSL_PROTOCOLS`               | `TLSv1.2 TLSv1.3` | multisite | no       | **SSL Protocols:** Space-separated list of SSL/TLS protocols to support.                                            |
| `SSL_CIPHERS_LEVEL`           | `modern`          | multisite | no       | **SSL Ciphers Level:** Preset security level for cipher suites (`modern`, `intermediate`, or `old`).                |
| `SSL_CIPHERS_CUSTOM`          |                   | multisite | no       | **Custom SSL Ciphers:** Colon-separated list of cipher suites to use for SSL/TLS connections (overrides level).     |
| `SSL_ECDH_CURVE`              | `auto`            | multisite | no       | **SSL ECDH Curves:** Colon-separated list of ECDH curves (TLS groups) or `auto` for smart selection (prefers PQC on OpenSSL 3.5+). |
| `SSL_SESSION_CACHE_SIZE`      | `10m`             | multisite | no       | **SSL Session Cache Size:** Size of the SSL session cache (e.g., `10m`, `512k`). Set to `off` or `none` to disable. |

!!! tip "SSL Labs Testing"
    After configuring your SSL settings, use the [Qualys SSL Labs Server Test](https://www.ssllabs.com/ssltest/) to verify your configuration and check for potential security issues. A proper BunkerWeb SSL configuration should achieve an A+ rating.

!!! warning "Protocol Selection"
    Support for older protocols like SSLv3, TLSv1.0, and TLSv1.1 is intentionally disabled by default due to known vulnerabilities. Only enable these protocols if you absolutely need to support legacy clients and understand the security implications of doing so.

### Post-quantum key exchange

With the default `SSL_ECDH_CURVE=auto`, BunkerWeb offers the hybrid group `X25519MLKEM768` (X25519 plus ML-KEM-768) before the classical groups, as long as the OpenSSL that renders the configuration accepts it. A hybrid exchange keeps the protection of X25519 and adds a post-quantum part, so recorded traffic stays protected against a future quantum computer. It is negotiated only over TLS 1.3 and only with clients that offer it; every other client falls back to a classical group.

How `auto` chooses:

- When the configuration is rendered, BunkerWeb asks the local OpenSSL, with the same call NGINX uses to apply `ssl_ecdh_curve`, which of `X25519MLKEM768`, `X25519`, `prime256v1`, `secp384r1`, `secp521r1` and `X448` it accepts, and writes the accepted groups in that order. A FIPS OpenSSL that rejects X25519 and X448 ends up with the NIST groups only.
- If no group is accepted, `prime256v1:secp384r1` is written and a warning is logged.
- Any value other than `auto` is written unchanged.

The probe runs on the host that renders the configuration (the scheduler), not on the host that serves the traffic, and the rendered value is sent to every instance. In the Docker images both run OpenSSL 3.5. With the Linux packages, a scheduler on a newer distribution can render a group that an instance on an older distribution does not know, and NGINX then refuses the configuration. Keep the scheduler and its instances on the same OpenSSL generation, or set `SSL_ECDH_CURVE` yourself.

| Target | OpenSSL | `X25519MLKEM768` offered by `auto` |
| --- | --- | --- |
| BunkerWeb, scheduler and all-in-one images (Debian 13 base) | 3.5.x | Yes |
| Debian 13 | 3.5.x | Yes |
| Debian 12 | 3.0.x | No |
| Ubuntu 26.04 | 3.5.x | Yes |
| Ubuntu 24.04 | 3.0.x | No |
| Ubuntu 22.04 | 3.0.x | No |
| Fedora 44 | 3.5.x | Yes |
| RHEL 10 | 3.5.x | Yes |
| RHEL 9 | 3.5.x | Check |
| RHEL 8 | 1.1.1 | No |

RHEL 9 ships OpenSSL 3.5 since 9.7, but Red Hat keeps the hybrid groups opt-in in the system crypto policy (`update-crypto-policies --set DEFAULT:PQ`). Check the negotiated group as shown below. Linux packages use the OpenSSL of the host.

!!! warning "Pinning a value removes the hybrid group"
    A value such as `SSL_ECDH_CURVE=X25519:prime256v1:secp384r1`, common in hardening guides, is written as is, so `X25519MLKEM768` is no longer offered. To pin your own list and keep the hybrid group, start it with `X25519MLKEM768`, only on hosts whose OpenSSL accepts it.

To check what a server negotiates, run this from a machine with OpenSSL 3.5 or later. The line `Negotiated TLS1.3 group: X25519MLKEM768` confirms the hybrid exchange:

```bash
openssl s_client -connect example.com:443 -tls1_3 -groups X25519MLKEM768 </dev/null 2>&1 | grep 'Negotiated TLS1.3 group'
```

### Example Configurations

=== "Modern Security (Default)"

    The default configuration that provides strong security while maintaining compatibility with modern browsers:

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "Maximum Security"

    Configuration focused on maximum security, potentially with reduced compatibility for older clients:

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "yes"
    ```

=== "Legacy Compatibility"

    Configuration with broader compatibility for older clients (use only if necessary):

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "old"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "Custom Ciphers"

    Configuration using custom cipher specification:

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_CUSTOM: "ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    ```

## Templates

STREAM support :white_check_mark:

The Templates plugin lets you install reusable service templates — a bundle of settings, custom configs and default values you can apply to a service in one step. Templates ship with BunkerWeb, come from the community catalogue, or can be exported and imported through the web UI and the API; this plugin's only setting downloads templates straight from a URL at startup.

The `low` template sets `CROSS_ORIGIN_EMBEDDER_POLICY` to `unsafe-none` to allow cross-origin resources without explicit opt-in.

### Configuration Settings

| Setting                  | Default | Context | Multiple | Description                                                                                                                                                                                                                                                                     |
| ------------------------ | ------- | ------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `EXTERNAL_TEMPLATE_URLS` |         | global  | No       | Space-separated list of service template URLs to download and install. Each URL is one template: a `bunkerweb-template/1` JSON package, or a `.zip`/`.tar.gz` holding `<id>/template.json` and its configs. Only `https://` and `file:///` are accepted, at most 1 MiB per URL. Append `#sha256=<digest>` to a URL to pin its content. A template whose URL is removed is deleted, unless a service still uses it. |

## UI

STREAM support :x:

Integrate easily the BunkerWeb UI.

| Setting |Default| Context |Multiple|                Description                 |
|---------|-------|---------|--------|--------------------------------------------|
|`USE_UI` |`no`   |multisite|no      |Use UI                                      |
|`UI_HOST`|       |global   |no      |Address of the web UI used for initial setup|

## UI Single Sign-On <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


For a more detailed guide, see the [advanced usages](advanced.md#ui-single-sign-on-pro) documentation.

STREAM support :x:

Enable SSO authentication for the BunkerWeb web interface by reading headers set by upstream authentication proxies (Authentik, Authelia, Keycloak, Traefik Forward Auth, etc.)

| Setting                           | Default             | Context | Multiple | Description                                                                                                                                 |
| --------------------------------- | ------------------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_UI_SSO`                      | `no`                | global  | no       | Enable or disable UI Single Sign-On authentication for the web interface                                                                    |
| `UI_SSO_PROVIDER`                 | `custom`            | global  | no       | Select your SSO provider to auto-configure headers and group parsing. Use 'Custom' for manual header configuration.                         |
| `UI_SSO_HEADER_USERNAME`          | `X-User`            | global  | no       | HTTP header containing the authenticated username                                                                                           |
| `UI_SSO_HEADER_EMAIL`             | `X-Email`           | global  | no       | HTTP header containing the user's email address                                                                                             |
| `UI_SSO_HEADER_GROUPS`            | `X-Groups`          | global  | no       | HTTP header containing the user's groups (comma or space separated)                                                                         |
| `UI_SSO_HEADER_NAME`              | `X-Name`            | global  | no       | HTTP header containing the user's display name                                                                                              |
| `UI_SSO_TRUSTED_IPS`              | `127.0.0.1,::1`     | global  | no       | Comma-separated list of trusted IP addresses or CIDR ranges that are allowed to send SSO headers                                            |
| `UI_SSO_AUTO_CREATE_USERS`        | `yes`               | global  | no       | Automatically create new users when they authenticate via SSO for the first time                                                            |
| `UI_SSO_DEFAULT_ROLE`             | `reader`            | global  | no       | Default role assigned to new SSO users when no group mapping matches                                                                        |
| `UI_SSO_GROUP_ADMIN`              |                     | global  | no       | Group name that grants admin role (highest priority)                                                                                        |
| `UI_SSO_GROUP_WRITER`             |                     | global  | no       | Group name that grants writer role                                                                                                          |
| `UI_SSO_GROUP_READER`             |                     | global  | no       | Group name that grants reader role                                                                                                          |
| `UI_SSO_FALLBACK_TO_LOGIN`        | `yes`               | global  | no       | Allow users to fall back to normal login when SSO headers are not present                                                                   |
| `UI_SSO_UPDATE_USER_ON_LOGIN`     | `yes`               | global  | no       | Update user information (email) from SSO headers on each login                                                                              |
| `UI_SSO_SYNC_ROLES`               | `no`                | global  | no       | Synchronize user roles from SSO group mappings on each login when the groups header is present and at least one group mapping is configured |
| `UI_SSO_SYNC_ROLES_PROTECT_ADMIN` | `yes`               | global  | no       | Prevent SSO role sync from downgrading users who currently have the admin role                                                              |
| `UI_SSO_ACCOUNT_LINKING`          | `username_or_email` | global  | no       | How to match incoming SSO users to local accounts                                                                                           |
| `UI_SSO_LOGOUT_REDIRECT_URL`      |                     | global  | no       | URL to redirect users to after logout (e.g., SSO provider logout endpoint)                                                                  |

## User Manager <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/EIohiUf9Fg4' title='User Manager' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

For a more detailed guide, see the [advanced usages](advanced.md#user-manager-pro) documentation.

STREAM support :x:

Add the possibility to manage users on the web interface

| Setting             | Default | Context | Multiple | Description                                     |
| ------------------- | ------- | ------- | -------- | ----------------------------------------------- |
| `USERS_REQUIRE_2FA` | `no`    | global  | no       | Require two-factor authentication for all users |

## Whitelist

STREAM support :warning:

The Whitelist plugin lets you define a list of trusted IP addresses that bypass other security filters.
For blocking unwanted clients instead, refer to the [Blacklist plugin](#blacklist).

The Whitelist plugin provides a comprehensive approach to explicitly allow access to your website based on various client attributes. This feature provides a security mechanism: visitors matching specific criteria are granted immediate access, while all others must pass regular security checks.

**How it works:**

1. You define criteria for visitors who should be "whitelisted" (*IP addresses, networks, rDNS, ASN, User-Agent, or URI patterns*).
2. When a visitor attempts to access your site, BunkerWeb checks whether they match any of these whitelist criteria.
3. If a visitor matches any whitelist rule (and doesn't match any ignore rule), they are granted access to your site and **bypass all other security checks**. [mTLS](#mutual-tls) still requires the client certificate. A whitelisted visitor is not counted by the [connection limits](#limit) on HTTP; TCP/UDP services and visitors matched only by reverse DNS still are on their first request (on every request for a composite rule with an `rdns:` term). Body size limits (`MAX_CLIENT_SIZE`) apply to everyone.
4. If a visitor doesn't match any whitelist criteria, they proceed through all normal security checks as usual.
5. Whitelists can be automatically updated from external sources on a regular schedule.

### How to Use

Follow these steps to configure and use the Whitelist feature:

1. **Enable the feature:** The Whitelist feature is disabled by default. Set the `USE_WHITELIST` setting to `yes` to enable it.
2. **Configure allow rules:** Define which IPs, networks, rDNS patterns, ASNs, User-Agents, or URIs should be whitelisted.
3. **Set up ignore rules:** Specify any exceptions that should bypass the whitelist checks.
4. **Add external sources:** Configure URLs for automatically downloading and updating whitelist data.
5. **Monitor access:** Check the [web UI](web-ui.md) to see which visitors are being allowed or denied.

!!! info "stream mode"
    When using stream mode, only IP, rDNS, and ASN checks are performed.

!!! info "rDNS and the first request"
    An rDNS match is only applied from the access phase, so when the whitelist cache is cold (after a reload, after a change applied without one, or once an entry expires), the first request of an rDNS-whitelisted client can still be blocked by ModSecurity.

### Configuration Settings

**General**

| Setting         | Default | Context   | Multiple | Description                                                         |
| --------------- | ------- | --------- | -------- | ------------------------------------------------------------------- |
| `USE_WHITELIST` | `no`    | multisite | no       | **Enable Whitelist:** Set to `yes` to enable the whitelist feature. |
| `WHITELIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | no | **URL refresh interval:** Minimum cache age before downloading again. Accepts bare seconds or time suffixes (`ms`, `s`, `m`, `h`, `d`, `w`, `M`, `y`). |

=== "IP Address"
    **What this does:** Whitelists visitors based on their IP address or network. These visitors will bypass all security checks.

    | Setting                    | Default | Context   | Multiple | Description                                                                                                |
    | -------------------------- | ------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------- |
    | `WHITELIST_IP`             |         | multisite | no       | **IP Whitelist:** List of IP addresses or networks (CIDR notation) to allow, separated by spaces.          |
    | `WHITELIST_IGNORE_IP`      |         | multisite | no       | **IP Ignore List:** List of IP addresses or networks that should bypass IP whitelist checks.               |
    | `WHITELIST_IP_URLS`        |         | multisite | no       | **IP Whitelist URLs:** List of URLs containing IP addresses or networks to whitelist, separated by spaces. |
    | `WHITELIST_IGNORE_IP_URLS` |         | multisite | no       | **IP Ignore List URLs:** List of URLs containing IP addresses or networks to ignore.                       |
    !!! info "List formats"
        URL lists can hold one entry per line (lines starting with `#` or `;` are comments, and only the first word of a line is read), CSV, a JSON document, or JSON lines. In IP lists, commas also separate fields, and JSON lists keep every string that is an IP or network. Add a fragment to keep only part of a JSON list: `#key` keeps the values under `key`, `#key=value` keeps the objects whose `key` equals or contains `value`, and `&` combines terms. Example: `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. A URL with a fragment keeps only what the fragment selects, so it keeps nothing if the list is not JSON.


=== "Reverse DNS"
    **What this does:** Whitelists visitors based on their domain name (in reverse). This is useful for allowing access to visitors from specific organizations or networks by their domain.

    | Setting                      | Default | Context   | Multiple | Description                                                                                              |
    | ---------------------------- | ------- | --------- | -------- | -------------------------------------------------------------------------------------------------------- |
    | `WHITELIST_RDNS`             |         | multisite | no       | **rDNS Whitelist:** List of reverse DNS suffixes to allow, separated by spaces.                          |
    | `WHITELIST_RDNS_GLOBAL`      | `yes`   | multisite | no       | **rDNS Global Only:** Only perform rDNS whitelist checks on global IP addresses when set to `yes`.       |
    | `WHITELIST_IGNORE_RDNS`      |         | multisite | no       | **rDNS Ignore List:** List of reverse DNS suffixes that should bypass rDNS whitelist checks.             |
    | `WHITELIST_RDNS_URLS`        |         | multisite | no       | **rDNS Whitelist URLs:** List of URLs containing reverse DNS suffixes to whitelist, separated by spaces. |
    | `WHITELIST_IGNORE_RDNS_URLS` |         | multisite | no       | **rDNS Ignore List URLs:** List of URLs containing reverse DNS suffixes to ignore.                       |

=== "ASN"
    **What this does:** Whitelists visitors from specific network providers using Autonomous System Numbers. ASNs identify which provider or organization an IP belongs to.

    | Setting                     | Default | Context   | Multiple | Description                                                                             |
    | --------------------------- | ------- | --------- | -------- | --------------------------------------------------------------------------------------- |
    | `WHITELIST_ASN`             |         | multisite | no       | **ASN Whitelist:** List of Autonomous System Numbers to allow, separated by spaces.     |
    | `WHITELIST_IGNORE_ASN`      |         | multisite | no       | **ASN Ignore List:** List of ASNs that should bypass ASN whitelist checks.              |
    | `WHITELIST_ASN_URLS`        |         | multisite | no       | **ASN Whitelist URLs:** List of URLs containing ASNs to whitelist, separated by spaces. |
    | `WHITELIST_IGNORE_ASN_URLS` |         | multisite | no       | **ASN Ignore List URLs:** List of URLs containing ASNs to ignore.                       |

=== "User Agent"
    **What this does:** Whitelists visitors based on what browser or tool they claim to be using. This is effective for allowing access to specific known tools or services.

    | Setting                            | Default | Context   | Multiple | Description                                                                                             |
    | ---------------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------- |
    | `WHITELIST_USER_AGENT`             |         | multisite | no       | **User-Agent Whitelist:** List of User-Agent patterns (PCRE regex) to allow, separated by spaces.       |
    | `WHITELIST_IGNORE_USER_AGENT`      |         | multisite | no       | **User-Agent Ignore List:** List of User-Agent patterns that should bypass User-Agent whitelist checks. |
    | `WHITELIST_USER_AGENT_URLS`        |         | multisite | no       | **User-Agent Whitelist URLs:** List of URLs containing User-Agent patterns to whitelist.                |
    | `WHITELIST_IGNORE_USER_AGENT_URLS` |         | multisite | no       | **User-Agent Ignore List URLs:** List of URLs containing User-Agent patterns to ignore.                 |

=== "URI"
    **What this does:** Whitelists requests to specific URLs on your site. This is helpful for allowing access to specific endpoints regardless of other factors.

    | Setting                     | Default | Context   | Multiple | Description                                                                                     |
    | --------------------------- | ------- | --------- | -------- | ----------------------------------------------------------------------------------------------- |
    | `WHITELIST_URI`             |         | multisite | no       | **URI Whitelist:** List of URI patterns (PCRE regex) to allow, separated by spaces.             |
    | `WHITELIST_IGNORE_URI`      |         | multisite | no       | **URI Ignore List:** List of URI patterns that should bypass URI whitelist checks.              |
    | `WHITELIST_URI_URLS`        |         | multisite | no       | **URI Whitelist URLs:** List of URLs containing URI patterns to whitelist, separated by spaces. |
    | `WHITELIST_IGNORE_URI_URLS` |         | multisite | no       | **URI Ignore List URLs:** List of URLs containing URI patterns to ignore.                       |

=== "Composite rules (AND)"
    **What this does:** require several criteria *at once*. Each flat list above is an OR — any single one matching is enough to whitelist a visitor, bypassing every later security check. A rule is an AND: it whitelists only a visitor that matches every one of its terms, which is how you keep a broad bypass narrow.

    | Setting | Default | Context | Multiple | Description |
    | ------- | ------- | ------- | -------- | ----------- |
    | `WHITELIST_RULE` |  | multisite | yes | **Whitelist rule:** Terms joined with ` AND `; every one must match. |

    A rule is a list of terms separated by the literal ` AND ` — uppercase, one space on each
    side. Every term must match for the rule to match:

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` is accepted as an alias of `ua`. A `<value>` may be a resource-group token such
    as `@office`, resolved against that term's kind. Rules are declared with the usual
    numeric-suffix form: `WHITELIST_RULE_1`, `WHITELIST_RULE_2`, and so on.

    ```yaml
    USE_WHITELIST: "yes"
    # the monitoring probe, but only from the monitoring network
    WHITELIST_RULE_1: "ip:10.20.0.0/16 AND ua:^HealthCheck/"
    # the office network, except the guest VLAN's ASN
    WHITELIST_RULE_2: "ip:@office AND NOT asn:64500"
    ```

    !!! warning "OR between rules, AND inside one"
        This is the distinction readers get wrong. **Rules are OR'd** — with each other and with
        the flat lists above: a visitor matching `WHITELIST_IP`, or any single rule, is whitelisted.
        **Terms inside one rule are AND'd**: the rule above whitelists nobody unless every one of its
        terms matches. Two criteria written as two rules is an OR; the same two written as two
        terms of one rule is an AND.

    !!! info "Limits"
        * A term whose subject the request cannot supply is **unknown**, and a rule holding an
          unknown term never matches — `NOT` does not rescue it. `ua:` and `uri:` are always
          unknown in stream mode, and a `ua:` term is unknown on a request that sends no
          `User-Agent` header. A failed lookup (no GeoIP database, a resolver error) is unknown
          too; a private client IP is **not** — it definitely has no ASN and its country is
          `local`, so `NOT asn:…` legitimately matches it.
        * A rule containing a `ua:` or `uri:` term therefore cannot match in a stream service.
          It is not refused — the same service configuration may serve HTTP too — but a warning
          naming the rule is logged when the configuration loads, so it is never *silently* dead.
        * A rule made only of `NOT` terms is valid but matches almost every request. Same
          warning channel.
        * There is no escaping syntax. Because ` AND ` is the separator, a `ua:` or `uri:` regex
          may not contain " and " in any casing; such a rule is refused when it is saved.
        * An `rdns:` term is forward-confirmed, exactly like the flat `WHITELIST_RDNS` pass: the
          matching PTR hostname is resolved back and the term is only true when it resolves to
          the client IP.

    !!! warning "A rule hit skips the later checks — it does not turn ModSecurity off"
        A whitelist rule hit skips every **later** BunkerWeb check, the same way a flat-list hit
        does. It does **not** disable ModSecurity.

        ModSecurity is told about the whitelist through the `is_whitelisted` variable, which its
        phase-1 `ctl:ruleEngine=Off` rule reads. That variable is written in the `set` phase,
        which runs before ModSecurity and only ever consults the per-visitor whitelist **cache** —
        it evaluates nothing itself, because that phase cannot yield and an `rdns:` term has to
        resolve. A flat-list hit populates that cache, so from the second request on it reaches
        ModSecurity. A rule verdict is never cached (only each term's truth is, under its own
        namespace), so a request whitelisted **only** by a rule runs ModSecurity and the OWASP
        CRS in full, every time.

        In practice that is usually what you want: a narrow rule keeps the WAF on for the
        traffic it lets through. Where you need the flat-list behaviour, use a flat list.

=== "Header"
    **What this does:** Whitelists requests carrying a given request header, matched by name and, optionally, by a PCRE regex on its value. Useful for a trusted probe or gateway that can send a shared secret.

    | Setting                  | Default | Context   | Multiple | Description                                                                                                                      |
    | ------------------------ | ------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------- |
    | `WHITELIST_HEADER_NAME`  |         | multisite | yes      | **Header name:** Name of a request header that makes the request be whitelisted. Numbered pairs: `_NAME_1` goes with `_VALUE_1`. |
    | `WHITELIST_HEADER_VALUE` |         | multisite | yes      | **Header value:** PCRE regex the header value must match. Leave empty to match on the header being present, whatever it carries. |

    !!! warning "A header rule is a shared secret"
        Any client can send a header, so a header rule is a bearer token, not a network control. Serve it over HTTPS only, anchor the regex with `^` and `$` (the match is not anchored by default, so `abc` also matches `xabcx`), and rotate the value. When BunkerWeb sits behind a proxy, that proxy must overwrite any client-supplied copy of the header. These rules are HTTP only: a stream service carries no request headers, so nothing matches there. It also does not lift an existing ban: a banned IP is rejected before the whitelist runs.

!!! info "URL Format Support"
    All `*_URLS` settings support HTTP/HTTPS URLs as well as local file paths using the `file:///` prefix. Basic authentication is supported using the `http://user:pass@url` format.

!!! tip "Regular Updates"
    The job runs hourly. `WHITELIST_URLS_REFRESH_INTERVAL` sets the minimum age of a cached URL before downloading again (default: `1h`). Use `24h` for providers allowing at most one download per day, or `0` to download on every job run. Fresh caches and failed downloads keep their last valid entries. Within this plugin, URL caches are shared across services: the shortest interval can trigger a download, so use the same interval on every service sharing a provider-limited URL.

!!! warning "Security Bypass"
    Whitelisted visitors will completely **bypass all other security checks** in BunkerWeb, including WAF rules, rate limiting, bad bot detection, and any other security mechanisms. Only use the whitelist for trusted sources you're absolutely confident in.


### Example Configurations

=== "Basic Organization Access"

    A simple configuration that whitelists company office IPs:

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_IP: "192.168.1.0/24 10.0.0.0/8 203.0.113.42"
    ```

=== "Advanced Configuration"

    A more comprehensive configuration with multiple whitelist criteria:

    ```yaml
    USE_WHITELIST: "yes"

    # Company and trusted partner assets
    WHITELIST_IP: "192.168.1.0/24 203.0.113.0/24"
    WHITELIST_RDNS: ".company.com .partner-company.org"
    WHITELIST_ASN: "12345 67890"  # Company and partner ASNs
    WHITELIST_USER_AGENT: "(?:\b)CompanyBot(?:\b) (?:\b)PartnerCrawler(?:\b)"

    # External trusted sources
    WHITELIST_IP_URLS: "https://example.com/trusted-networks.txt"
    WHITELIST_USER_AGENT_URLS: "https://example.com/trusted-crawlers.txt"
    ```

=== "Using Local Files"

    Configuration using local files for whitelists:

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_IP_URLS: "file:///path/to/ip-whitelist.txt"
    WHITELIST_RDNS_URLS: "file:///path/to/rdns-whitelist.txt"
    WHITELIST_ASN_URLS: "file:///path/to/asn-whitelist.txt"
    WHITELIST_USER_AGENT_URLS: "file:///path/to/user-agent-whitelist.txt"
    WHITELIST_URI_URLS: "file:///path/to/uri-whitelist.txt"
    ```

=== "API Access Pattern"

    A configuration focused on allowing access to only specific API endpoints:

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_URI: "^/api/v1/public/ ^/api/v1/status"
    WHITELIST_IP: "192.168.1.0/24"  # Internal network for all endpoints
    ```

=== "Well-Known Crawlers"

    A configuration that whitelists common search engine and social media crawlers:

    ```yaml
    USE_WHITELIST: "yes"

    # Verification with reverse DNS for added security
    WHITELIST_RDNS: ".googlebot.com .search.msn.com .crawl.yahoo.net .yandex.com .baidu.com .facebook.com"
    WHITELIST_RDNS_GLOBAL: "yes"  # Only check global IPs
    ```

    This configuration allows legitimate crawlers to index your site without being subject to rate limiting or other security measures that might block them. The rDNS checks help verify that crawlers are actually coming from their claimed companies.

### Working with local list files

The `*_URLS` settings provided by the whitelist, greylist, and blacklist plugins all use the same downloader. When you reference a `file:///` URL:

- The path is resolved inside the **scheduler** container (for Docker deployments this is typically `bunkerweb-scheduler`). Mount the files there and ensure they are readable by the scheduler user.
- Each file is plain text encoded in UTF-8 with one entry per line. Empty lines are ignored and comment lines must begin with `#` or `;`. `//` comments are not supported.
- Expected value per list type:
  - **IP lists** accept IPv4/IPv6 addresses or CIDR networks (for example `192.0.2.10` or `2001:db8::/48`).
  - **rDNS lists** expect a suffix without spaces (for example `.search.msn.com`). Values are normalised to lowercase automatically.
  - **ASN lists** may contain just the number (`32934`) or the number prefixed with `AS` (`AS15169`).
  - **User-Agent lists** are treated as PCRE patterns and the whole line is preserved (including spaces). Keep comments on their own line so they are not interpreted as part of the pattern.
  - **URI lists** must start with `/` and may use PCRE tokens such as `^` or `$`.

Example files that match the expected format:

```text
# /etc/bunkerweb/lists/ip-whitelist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-whitelist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## Wildcard <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


For a more detailed guide, see the [advanced usages](advanced.md#wildcard-pro) documentation.

STREAM support :x:

Adds wildcard server_name support (*.domain) for services, and serves the matching certificate to all sub-domains.

| Setting        | Default | Context   | Multiple | Description                                                                                       |
| -------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------- |
| `USE_WILDCARD` | `no`    | multisite | no       | Enable wildcard server_name for this service (adds *.domain for the first domain in SERVER_NAME). |
