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
