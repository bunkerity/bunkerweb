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
