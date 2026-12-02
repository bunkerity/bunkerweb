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

- Global phases: `PLUGINS_ORDER_INIT`, `PLUGINS_ORDER_INIT_WORKER`, `PLUGINS_ORDER_INIT_WORKERS`, `PLUGINS_ORDER_SSL_CLIENT_HELLO`, `PLUGINS_ORDER_TIMER`.
- Per-site phases: `PLUGINS_ORDER_SET`, `PLUGINS_ORDER_ACCESS`, `PLUGINS_ORDER_SSL_CERTIFICATE`, `PLUGINS_ORDER_HEADER`, `PLUGINS_ORDER_LOG`, `PLUGINS_ORDER_PREREAD`, `PLUGINS_ORDER_LOG_STREAM`, `PLUGINS_ORDER_LOG_DEFAULT`.
- Semantics: listed plugins run first for that phase; all remaining plugins still run afterward in their normal sequence. Separate IDs with spaces only.

| Setting                          | Default                                                                                                                                                  | Context   | Multiple | Description                                                                      |
| -------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | -------- | -------------------------------------------------------------------------------- |
| `PLUGINS_ORDER_INIT`             | `sessions whitelist blacklist greylist bunkernet limit authbasic securitytxt robotstxt crowdsec dnsbl headers customcert letsencrypt selfsigned`         | global    | No       | Plugins that run first during the `init` phase, in the order listed.             |
| `PLUGINS_ORDER_INIT_WORKER`      | `redis bunkernet dnsbl`                                                                                                                                  | global    | No       | Plugins that run first during the `init_worker` phase, in the order listed.      |
| `PLUGINS_ORDER_SET`              | `sessions whitelist letsencrypt customcert selfsigned ui`                                                                                                | multisite | No       | Plugins that run first during the `set` phase, in the order listed.              |
| `PLUGINS_ORDER_ACCESS`           | `ssl mtls whitelist letsencrypt blacklist greylist country dnsbl bunkernet crowdsec reversescan limit authbasic misc cors securitytxt robotstxt antibot` | multisite | No       | Plugins that run first during the `access` phase, in the order listed.           |
| `PLUGINS_ORDER_SSL_CLIENT_HELLO` |                                                                                                                                                          | global    | No       | Plugins that run first during the `ssl_client_hello` phase, in the order listed. |
| `PLUGINS_ORDER_SSL_CERTIFICATE`  | `customcert letsencrypt selfsigned`                                                                                                                      | multisite | No       | Plugins that run first during the `ssl_certificate` phase, in the order listed.  |
| `PLUGINS_ORDER_HEADER`           | `headers cors antibot misc`                                                                                                                              | multisite | No       | Plugins that run first during the `header` phase, in the order listed.           |
| `PLUGINS_ORDER_LOG`              | `badbehavior bunkernet errors metrics`                                                                                                                   | multisite | No       | Plugins that run first during the `log` phase, in the order listed.              |
| `PLUGINS_ORDER_PREREAD`          | `whitelist blacklist greylist country dnsbl reversescan`                                                                                                 | multisite | No       | Plugins that run first during the `preread` phase, in the order listed.          |
| `PLUGINS_ORDER_LOG_STREAM`       | `badbehavior bunkernet`                                                                                                                                  | multisite | No       | Plugins that run first during the `log_stream` phase, in the order listed.       |
| `PLUGINS_ORDER_LOG_DEFAULT`      | `badbehavior bunkernet misc metrics`                                                                                                                     | multisite | No       | Plugins that run first during the `log_default` phase, in the order listed.      |
| `PLUGINS_ORDER_TIMER`            | `metrics badbehavior sessions`                                                                                                                           | global    | No       | Plugins that run first during the `timer` phase, in the order listed.            |
| `PLUGINS_ORDER_INIT_WORKERS`     |                                                                                                                                                          | global    | No       | Plugins that run first during the `init_workers` phase, in the order listed.     |

### Security Modes {#security-modes}

The `SECURITY_MODE` setting determines how BunkerWeb handles detected threats. This flexible feature allows you to choose between monitoring or actively blocking suspicious activity, depending on your specific needs:

- **`detect`**: Logs potential threats without blocking access. This mode is useful for identifying and analyzing false positives in a safe, non-disruptive manner.
- **`block`** (default): Actively blocks detected threats while logging incidents to prevent unauthorized access and protect your application.

Switching to `detect` mode can help you identify and resolve potential false positives without disrupting legitimate clients. Once these issues are addressed, you can confidently switch back to `block` mode for full protection.

### Dropping Bans at the TLS Handshake {#bans-tls-drop}

A banned client normally completes the TLS handshake and then receives the ban page (403). `BANS_TLS_DROP_REASONS` lists the ban reasons for which BunkerWeb closes the connection at the very start of the handshake instead, before any certificate or key exchange work. The client sees a TLS error, not a page. This saves CPU when banned addresses keep reconnecting.

The value is a list of reasons separated by spaces, among `crowdsec`, `bad_behavior`, `manual`, `ui` and `api`. The default is empty, which keeps the 403 page for every ban. We suggest `crowdsec`.

- Only the reason of the ban that applies counts. For an IP that has a `manual` ban and a CrowdSec ban, listing only `crowdsec` drops nothing, and the client gets the 403 page.
- The drop is skipped, and the 403 page stays, when `USE_REAL_IP` is `yes` with a header-based source, or when `USE_PROXY_PROTOCOL` is `yes` without `USE_REAL_IP` set to `yes` and `REAL_IP_HEADER` set to `proxy_protocol`, because the client address is not known at that point. With all three set, the drop uses the PROXY protocol address when the connecting peer is in `REAL_IP_FROM`, and the peer address otherwise. It is also skipped for IPs allowed by a local whitelist.
- With Redis enabled, a handshake is dropped only after a request from the banned IP has gone through the regular ban check, so the first request still gets the 403 page.
- With `SECURITY_MODE` set to `detect`, the handshake continues and a warning is logged.
- HTTP/3 (QUIC) connections are never dropped. They get the 403 page.
- Each drop is counted per reason in the metrics.
- The state of this feature and of CrowdSec bans lives in the `bans_meta` shared memory zone. It is always declared with a size of 10 MiB, but its memory is only used once `BANS_TLS_DROP_REASONS` or `CROWDSEC_BAN_REFRESH` is set.

### Configuration Settings

=== "Core Settings"

    | Setting               | Default           | Context   | Multiple | Description                                                                                         |
    | --------------------- | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------------------- |
    | `SERVER_NAME`         | `www.example.com` | multisite | No       | **Primary Domain:** The main domain name (or IP address) for this site. Required in multisite mode. |
    | `BUNKERWEB_INSTANCES` | `127.0.0.1`       | global    | No       | **BunkerWeb Instances:** List of BunkerWeb instances separated with spaces.                         |
    | `MULTISITE`           | `no`              | global    | No       | **Multiple Sites:** Set to `yes` to enable hosting multiple websites with different configurations. |
    | `SECURITY_MODE`       | `block`           | multisite | No       | **Security Level:** Controls the level of security enforcement. Options: `detect` or `block`.       |
    | `BANS_TLS_DROP_REASONS` | | multisite | No | **Bans Dropped at TLS:** Ban reasons (`crowdsec`, `bad_behavior`, `manual`, `ui`, `api`, separated by spaces) whose banned IPs are dropped at the TLS handshake instead of getting the 403 page. Skipped behind header-based real IP, and behind PROXY protocol unless `REAL_IP_HEADER` is `proxy_protocol`. Never applied to HTTP/3. |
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

    | Setting                  | Default      | Context   | Multiple | Description                                                                                                |
    | ------------------------ | ------------ | --------- | -------- | ---------------------------------------------------------------------------------------------------------- |
    | `HTTP_PORT`              | `8080`       | global    | Yes      | **HTTP Port:** Port number for HTTP traffic. Leave empty to disable HTTP listening.                        |
    | `HTTPS_PORT`             | `8443`       | global    | Yes      | **HTTPS Port:** Port number for HTTPS traffic. Leave empty to disable HTTPS listening.                     |
    | `USE_IPV6`               | `no`         | global    | No       | **IPv6 Support:** Enable IPv6 connectivity.                                                                |
    | `DNS_RESOLVERS`          | `127.0.0.11` | global    | No       | **DNS Resolvers:** DNS addresses of resolvers to use.                                                      |
    | `DNS_FAILURE_CACHE_TIME` | `60`         | global    | No       | **DNS Failure Cache Time:** Seconds a failed DNS lookup is remembered before it is sent again (1 to 3600). |
    | `CLIENT_BODY_TIMEOUT`    | `10s`        | multisite | No       | **Client Body Timeout:** Timeout for reading the client request body.                                      |
    | `CLIENT_HEADER_TIMEOUT`  | `10s`        | multisite | No       | **Client Header Timeout:** Timeout for reading the client request header.                                  |
    | `KEEPALIVE_TIMEOUT`      | `15s`        | global    | No       | **Keepalive Timeout:** Timeout for keep-alive client connections.                                          |
    | `SEND_TIMEOUT`           | `10s`        | global    | No       | **Send Timeout:** Timeout for transmitting a response to the client.                                       |

    Set `CLIENT_HEADER_TIMEOUT` and `CLIENT_BODY_TIMEOUT` per service for long-lived gRPC streams (for example, `netbird.example.com_CLIENT_HEADER_TIMEOUT=1d`). Keep the global `CLIENT_HEADER_TIMEOUT` short: it also bounds TLS handshakes on the default server and how long incomplete handshakes can keep old workers alive after a reload. Existing `client_header_timeout` or `client_body_timeout` directives in `server-http` custom configurations keep working when the service inherits the global value. Remove the matching custom directive when setting a different per-service timeout to avoid duplicate directives.

    A failed DNS lookup (timeout, SERVFAIL, REFUSED) is remembered for `DNS_FAILURE_CACHE_TIME` seconds, so a resolver outage no longer sends reverse DNS and DNSBL queries on every request. A remembered failure is never treated as a missing record.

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
    | `WORKER_SHUTDOWN_TIMEOUT` | `30s`   | global  | No       | **Worker Shutdown Timeout:** Timeout for graceful shutdown of worker processes. Old workers are forcefully terminated after this delay during a reload. |

=== "Memory Settings"

    | Setting                           | Default | Context | Multiple | Description                                                                                                                                               |
    | --------------------------------- | ------- | ------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `WORKERLOCK_MEMORY_SIZE`          | `48k`   | global  | No       | **Workerlock Memory Size:** Size of lua_shared_dict for initialization workers (for example `8192`, `48k`, `16m`).                                        |
    | `INTERNALSTORE_MEMORY_SIZE`       | `64m`   | global  | No       | Memory reserved for the internal store.                                                                                                                   |
    | `DATASTORE_MEMORY_SIZE`           | `64m`   | global  | No       | **Datastore Memory Size:** Size of the internal datastore (for example `8192`, `64k`, `64m`).                                                             |
    | `DATASTORE_LRU_SIZE`              | `10k`   | global  | No       | **Datastore LRU Size:** Slot count for the shared per-worker datastore LRU. Accepts a plain integer or `k`/`m` shorthand (for example `1k`, `10k`, `1m`). |
    | `CACHESTORE_MEMORY_SIZE`          | `64m`   | global  | No       | **Cachestore Memory Size:** Size of the internal cachestore (for example `8192`, `64k`, `64m`).                                                           |
    | `CACHESTORE_IPC_MEMORY_SIZE`      | `16m`   | global  | No       | **Cachestore IPC Memory Size:** Size of the internal cachestore (ipc) (for example `8192`, `16k`, `16m`).                                                 |
    | `CACHESTORE_MISS_MEMORY_SIZE`     | `16m`   | global  | No       | **Cachestore Miss Memory Size:** Size of the internal cachestore (miss) (for example `8192`, `16k`, `16m`).                                               |
    | `CACHESTORE_LOCKS_MEMORY_SIZE`    | `16m`   | global  | No       | **Cachestore Locks Memory Size:** Size of the internal cachestore (locks) (for example `8192`, `16k`, `16m`).                                             |
    | `SESSIONS_REVOCATION_MEMORY_SIZE` | `16m`   | global  | No       | **Sessions Revocation Memory Size:** Size of the store holding revoked cookie session identifiers (for example `8192`, `16k`, `16m`).                     |

=== "Logging Settings"

    | Setting            | Default                                                                                                                              | Context | Multiple | Description                                                                                                                                      |
    | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------ | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
    | `LOG_FORMAT`       | `$host $remote_addr - $request_id $remote_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"` | global  | Yes      | **Log Format:** The format to use for access logs.                                                                                               |
    | `ACCESS_LOG`       | `/var/log/bunkerweb/access.log`                                                                                                      | global  | Yes      | **Access Log Path:** File path, `syslog:server=host[:port][,param=value]`, or shared buffer `memory:name:size`; set to `off` to disable logging. |
    | `ERROR_LOG`        | `/var/log/bunkerweb/error.log`                                                                                                       | global  | Yes      | **Error Log Path:** File path, `stderr`, `syslog:server=host[:port][,param=value]`, or `memory:size`.                                            |
    | `LOG_LEVEL`        | `notice`                                                                                                                             | global  | Yes      | **Log Level:** Verbosity level for error logs. Options: `debug`, `info`, `notice`, `warn`, `error`, `crit`, `alert`, `emerg`.                    |
    | `TIMERS_LOG_LEVEL` | `debug`                                                                                                                              | global  | No       | **Timers Log Level:** Log level for timers. Options: `debug`, `info`, `notice`, `warn`, `err`, `crit`, `alert`, `emerg`.                         |

    !!! tip "Logging Best Practices"
        - For production environments, use the `notice`, `warn`, or `error` log levels to minimize log volume.
        - For debugging issues, temporarily set the log level to `debug` to get more detailed information.

=== "Integration Settings"

    | Setting                  | Default | Context   | Multiple | Description                                                                                                     |
    | ------------------------ | ------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------- |
    | `AUTOCONF_MODE`          | `no`    | global    | No       | **Autoconf Mode:** Enable Autoconf Docker integration.                                                          |
    | `SWARM_MODE`             | `no`    | global    | No       | **Swarm Mode:** Enable Docker Swarm integration.                                                                |
    | `KUBERNETES_MODE`        | `no`    | global    | No       | **Kubernetes Mode:** Enable Kubernetes integration.                                                             |
    | `USE_TEMPLATE`           |         | multisite | No       | **Use Template:** Config template to use that overrides the default values of specific settings; a value set on the service overrides the template.            |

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
