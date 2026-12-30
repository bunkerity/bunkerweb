# Integrations

## BunkerWeb Cloud

<figure markdown>
  ![Overview](assets/img/bunkerweb-cloud.png){ align=center, width="600" }
  <figcaption>BunkerWeb Cloud</figcaption>
</figure>

BunkerWeb Cloud is a managed Web Application Firewall (WAF) and reverse proxy solution that allows you to secure your web applications without installing BunkerWeb in your infrastructure. By subscribing to BunkerWeb Cloud, you benefit from a complete BunkerWeb stack hosted in the cloud with dedicated resources (8GB RAM, 2 CPU **per** instance, replicated across 2 instances for high availability, Standard offering).

### Key Benefits

Order your [BunkerWeb Cloud instance](https://panel.bunkerweb.io/store/bunkerweb-cloud?utm_campaign=self&utm_source=doc) and get access to:

- **Instant Deployment**: No installation required in your infrastructure
- **High Availability**: Replicated instances with automatic load balancing
- **Integrated Monitoring**: Access to Grafana for logs and metrics visualization
- **Scalability**: Dedicated resources adapted to heavy workloads
- **Enhanced Security**: Real-time WAF protection against web threats

If you are interested in the BunkerWeb Cloud offering, don't hesitate to [contact us](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc) so we can discuss your needs.

### Architecture Overview

#### Simple Architecture - Single Service

```mermaid
graph LR
    A[Client] -->|HTTPS| B[example.com]
    B -->|DNS Resolution| C[Load Balancer54984654.bunkerweb.cloud]
    C -->|Traffic| D[BunkerWeb CloudWAF + Reverse Proxy]
    D -->|HTTPS/HTTP| E[Server example.comClient Infrastructure]

    style C fill:#e1f5fe,color:#222
    style D fill:#f3e5f5,color:#222
    style E fill:#e8f5e8,color:#222
```

#### Complex Architecture - Multi-services

```mermaid
graph LR
    A[Clients] -->|HTTPS| B[example.comother-example.coman-other-example.com]
    B -->|DNS Resolution| C[Load Balancer54984654.bunkerweb.cloud]
    C -->|Traffic| D[BunkerWeb CloudWAF + Reverse ProxySSL SNI Enabled]
    D -->|HTTPS with SNI| E[Client GatewayReverse Proxy/LB]
    E -->|Internal routing| F[Service 1]
    E -->|Internal routing| G[Service 2]
    E -->|Internal routing| H[Service N]

    style C fill:#e1f5fe,color:#222
    style D fill:#f3e5f5,color:#222
    style E fill:#fff3e0,color:#222
    style F fill:#e8f5e8,color:#222
    style G fill:#e8f5e8,color:#222
    style H fill:#e8f5e8,color:#222
```

### Initial Configuration

#### 1. Management Interface Access

After subscribing to BunkerWeb Cloud, you will receive:

- **BunkerWeb UI access URL**: Interface for configuring your services
- **Load Balancer endpoint**: Unique URL in the format `http://[ID].bunkerweb.cloud`
- **Grafana Access**: Monitoring interface and metrics visualization
- **Allocated Resources**: 2 instances with 8GB RAM and 2 CPU each

#### 2. First Connection

1. Connect to the BunkerWeb Cloud interface
2. Configure your services to protect
3. Access Grafana to visualize your BunkerWeb logs and metrics

### DNS Configuration

#### Traffic Redirection to BunkerWeb Cloud

For your domain traffic to be processed by BunkerWeb Cloud, you must configure your DNS records:

**Required Configuration:**

```dns
example.com.        IN  CNAME  54984654.bunkerweb.cloud.
www.example.com.    IN  CNAME  54984654.bunkerweb.cloud.
```

**Important:** Replace `54984654` with your load balancer identifier provided during subscription.

#### Configuration Validation

Verify DNS resolution:

```bash
dig example.com
nslookup example.com
```

The result should point to your BunkerWeb Cloud endpoint.

### Service Configuration

#### Single Service

For a simple service hosted on your infrastructure:

**Configuration in BunkerWeb UI:**

1. **Server Name**: `example.com`
2. **Use Reverse Proxy**: `yes`
3. **Reverse Proxy Host**: `185.87.1.100:443` (your server IP)

You can find all configuration options in the [Reverse Proxy Documentation](https://docs.bunkerweb.io/1.6/settings/#reverse-proxy)

#### Multi-services with SNI

##### Why Enable SNI?

Server Name Indication (SNI) is **essential** when:

- Multiple domains point to the same backend infrastructure
- Your infrastructure hosts multiple services with distinct SSL certificates
- You use a reverse proxy/gateway on the client side

##### SNI Configuration

**In BunkerWeb UI, for each service:**

```yaml
# Service 1
SERVICE_NAME: example-com
SERVER_NAME: example.com
REVERSE_PROXY_HOST: https://gateway.internal.domain.com
REVERSE_PROXY_PORT: 443
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: example.com

# Service 2
SERVICE_NAME: other-example-com
SERVER_NAME: other-example.com
REVERSE_PROXY_HOST: https://gateway.internal.domain.com
REVERSE_PROXY_PORT: 443
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: other-example.com
```

You can find all configuration options in the [Reverse Proxy Documentation](https://docs.bunkerweb.io/1.6/settings/#reverse-proxy)

##### SNI Technical Details

SNI allows BunkerWeb Cloud to:

1. **Identify the target service** during TLS connection
2. **Transmit the correct domain name** to the backend
3. **Allow the client gateway** to select the right certificate
4. **Route correctly** to the appropriate service

**Without SNI enabled:**

```mermaid
graph LR
    A[Client] --> B[BunkerWeb]
    B --> C["Gateway (default certificate)"]
    C --> D[SSL Error]

    style B fill:#f3e5f5,color:#222
    style C fill:#fff3e0,color:#222
    style D fill:#ff4d4d,color:#fff,stroke:#b30000,stroke-width:2px
```

**With SNI enabled:**

```mermaid
graph LR
    A[Client] --> B[BunkerWeb]
    B --> C["Gateway (example.com specific certificate)"]
    C --> D[Correct Service]

    style B fill:#f3e5f5,color:#222
    style C fill:#e8f5e8,color:#222
    style D fill:#e8f5e8,color:#222
```

### SSL/TLS and SNI Management

#### SSL Certificates

##### BunkerWeb Cloud Side

BunkerWeb Cloud automatically manages:

- Let's Encrypt certificates for your domains
- Automatic renewal
- Optimized TLS configuration

##### Client Infrastructure Side

**Important Recommendations:**

1. **Use HTTPS** for communication between BunkerWeb and your services
2. **Manage your own certificates** on your infrastructure
3. **Properly configure SNI** on your gateway/reverse proxy

#### Detailed SNI Configuration

##### Use Case: Infrastructure with Gateway

If your architecture looks like:

```mermaid
graph LR
    A[BunkerWeb Cloud] --> B[Client Gateway]
    B --> C[Service 1]
    B --> D[Service 2]
    B --> E[Service 3]

    style A fill:#f3e5f5,color:#222
    style B fill:#fff3e0,color:#222
    style C fill:#e8f5e8,color:#222
    style D fill:#e8f5e8,color:#222
    style E fill:#e8f5e8,color:#222
```

**Required configuration on BunkerWeb side:**

```yaml
# Configuration for example.com
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: example.com
REVERSE_PROXY_SSL_VERIFY: no  # If self-signed certificate on client side
REVERSE_PROXY_HEADERS: Host $host

# Configuration for api.example.com
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: api.example.com
REVERSE_PROXY_SSL_VERIFY: no
REVERSE_PROXY_HEADERS: Host $host
```

### Client Gateway Configuration

#### Overview

When your architecture uses a gateway/reverse proxy on the client side to route traffic to multiple services, specific configuration is needed to support SNI and ensure secure communication with BunkerWeb Cloud.

#### Configurations by Technology

##### Nginx

<details>
<summary>Nginx Configuration</summary>

```nginx
# Configuration to support SNI with multiple services
server {
    listen 443 ssl http2;
    server_name example.com;

    ssl_certificate /path/to/example.com.crt;
    ssl_certificate_key /path/to/example.com.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256;
    ssl_prefer_server_ciphers off;

    # Security headers
    add_header X-Frame-Options DENY;
    add_header X-Content-Type-Options nosniff;
    add_header X-XSS-Protection "1; mode=block";

    location / {
        proxy_pass http://service1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Forwarded-Server $host;

        # Timeouts
        proxy_connect_timeout 60s;
        proxy_send_timeout 60s;
        proxy_read_timeout 60s;
    }
}

server {
    listen 443 ssl http2;
    server_name api.example.com;

    ssl_certificate /path/to/api.example.com.crt;
    ssl_certificate_key /path/to/api.example.com.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256;
    ssl_prefer_server_ciphers off;

    location / {
        proxy_pass http://api-service:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # API-specific configuration
        proxy_buffering off;
        proxy_request_buffering off;
    }
}
```

</details>

##### Traefik

<details>
<summary>Traefik Configuration</summary>

**With Docker Compose:**

```yaml
services:
  traefik:
    image: traefik:v3.0
    command:
      - --api.dashboard=true
      - --providers.docker=true
      - --providers.file.filename=/etc/traefik/dynamic.yml
      - --entrypoints.websecure.address=:443
      - --certificatesresolvers.myresolver.acme.tlschallenge=true
      - --certificatesresolvers.myresolver.acme.email=admin@example.com
      - --certificatesresolvers.myresolver.acme.storage=/letsencrypt/acme.json
    ports:
      - "443:443"
      - "8080:8080"
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
      - ./letsencrypt:/letsencrypt
      - ./dynamic.yml:/etc/traefik/dynamic.yml:ro
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.dashboard.rule=Host(`traefik.example.com`)"
      - "traefik.http.routers.dashboard.tls.certresolver=myresolver"

  service1:
    image: your-app:latest
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.service1.rule=Host(`example.com`)"
      - "traefik.http.routers.service1.entrypoints=websecure"
      - "traefik.http.routers.service1.tls.certresolver=myresolver"
      - "traefik.http.services.service1.loadbalancer.server.port=8080"
      - "traefik.http.routers.service1.middlewares=security-headers@file,compress@file"

  api-service:
    image: your-api:latest
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.api.rule=Host(`api.example.com`)"
      - "traefik.http.routers.api.entrypoints=websecure"
      - "traefik.http.routers.api.tls.certresolver=myresolver"
      - "traefik.http.services.api.loadbalancer.server.port=3000"
      - "traefik.http.routers.api.middlewares=security-headers@file,rate-limit@file,compress@file"
```

**Dynamic configuration (dynamic.yml):**

```yaml
http:
  middlewares:
    security-headers:
      headers:
        frameDeny: true
        contentTypeNosniff: true
        browserXssFilter: true
        forceSTSHeader: true
        stsIncludeSubdomains: true
        stsPreload: true
        stsSeconds: 31536000
        customRequestHeaders:
          X-Forwarded-Proto: "https"

    rate-limit:
      rateLimit:
        burst: 100
        average: 50

    compress:
      compress: {}

  routers:
    service1:
      rule: "Host(`example.com`)"
      service: "service1"
      tls:
        certResolver: "myresolver"
      middlewares:
        - "security-headers"
        - "compress"

    api:
      rule: "Host(`api.example.com`)"
      service: "api-service"
      tls:
        certResolver: "myresolver"
      middlewares:
        - "security-headers"
        - "rate-limit"
        - "compress"

  services:
    service1:
      loadBalancer:
        servers:
          - url: "http://service1:8080"
        healthCheck:
          path: "/health"
          interval: "30s"

    api-service:
      loadBalancer:
        servers:
          - url: "http://api-service:3000"
        healthCheck:
          path: "/api/health"
          interval: "30s"
```

If you define the middleware in `dynamic.yml`, updating the file is generally enough because Traefik reloads file-provider changes automatically. If you define the middleware through Docker labels, you must recreate the affected container for Docker to expose the updated labels to Traefik.

</details>

##### Apache

<details>
<summary>Apache Configuration</summary>

```apache
# Apache configuration with SNI
<VirtualHost *:443>
    ServerName example.com
    DocumentRoot /var/www/html

    # SSL configuration
    SSLEngine on
    SSLProtocol all -SSLv3 -TLSv1 -TLSv1.1
    SSLCipherSuite ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256
    SSLHonorCipherOrder off
    SSLCertificateFile /path/to/example.com.crt
    SSLCertificateKeyFile /path/to/example.com.key

    # Security headers
    Header always set X-Frame-Options DENY
    Header always set X-Content-Type-Options nosniff
    Header always set X-XSS-Protection "1; mode=block"
    Header always set Strict-Transport-Security "max-age=31536000; includeSubDomains"

    # Reverse proxy configuration
    ProxyPass / http://service1:8080/
    ProxyPassReverse / http://service1:8080/
    ProxyPreserveHost On

    # Custom headers
    ProxyPassReverse / http://service1:8080/
    ProxyPassReverseInterpolateEnv On

    <Proxy *>
        Require all granted
    </Proxy>

    # Logs
    ErrorLog ${APACHE_LOG_DIR}/example.com_error.log
    CustomLog ${APACHE_LOG_DIR}/example.com_access.log combined
</VirtualHost>

<VirtualHost *:443>
    ServerName api.example.com

    SSLEngine on
    SSLProtocol all -SSLv3 -TLSv1 -TLSv1.1
    SSLCipherSuite ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256
    SSLCertificateFile /path/to/api.example.com.crt
    SSLCertificateKeyFile /path/to/api.example.com.key

    ProxyPass / http://api-service:3000/
    ProxyPassReverse / http://api-service:3000/
    ProxyPreserveHost On

    # API-specific configuration
    ProxyTimeout 300
    ProxyBadHeader Ignore

    ErrorLog ${APACHE_LOG_DIR}/api.example.com_error.log
    CustomLog ${APACHE_LOG_DIR}/api.example.com_access.log combined
</VirtualHost>

# Required modules configuration
LoadModule ssl_module modules/mod_ssl.so
LoadModule proxy_module modules/mod_proxy.so
LoadModule proxy_http_module modules/mod_proxy_http.so
LoadModule headers_module modules/mod_headers.so
```

</details>

##### HAProxy

<details>
<summary>HAProxy Configuration</summary>

```haproxy
global
    maxconn 4096
    log stdout local0
    chroot /var/lib/haproxy
    stats socket /run/haproxy/admin.sock mode 660 level admin
    stats timeout 30s
    user haproxy
    group haproxy
    daemon

    # SSL configuration
    ssl-default-bind-ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256
    ssl-default-bind-options ssl-min-ver TLSv1.2 no-tls-tickets

defaults
    mode http
    timeout connect 5000ms
    timeout client 50000ms
    timeout server 50000ms
    option httplog
    option dontlognull
    option redispatch
    retries 3
    maxconn 2000

frontend https_frontend
    bind *:443 ssl crt /etc/ssl/certs/example.com.pem crt /etc/ssl/certs/api.example.com.pem

    # Security headers
    http-response set-header X-Frame-Options DENY
    http-response set-header X-Content-Type-Options nosniff
    http-response set-header X-XSS-Protection "1; mode=block"
    http-response set-header Strict-Transport-Security "max-age=31536000; includeSubDomains"

    # SNI-based routing
    acl is_example hdr(host) -i example.com
    acl is_api hdr(host) -i api.example.com

    use_backend service1_backend if is_example
    use_backend api_backend if is_api

    default_backend service1_backend

backend service1_backend
    balance roundrobin
    option httpchk GET /health
    http-check expect status 200

    server service1-1 service1:8080 check
    server service1-2 service1-backup:8080 check backup

backend api_backend
    balance roundrobin
    option httpchk GET /api/health
    http-check expect status 200

    server api-1 api-service:3000 check
    server api-2 api-service-backup:3000 check backup

# Statistics interface (optional)
listen stats
    bind *:8404
    stats enable
    stats uri /stats
    stats refresh 30s
    stats admin if TRUE
```

</details>

#### SSL Configuration Validation

Test SSL configuration:

```bash
# SSL connectivity test
openssl s_client -connect your-domain.com:443 -servername your-domain.com

# Headers verification
curl -I https://your-domain.com

# SNI test
curl -H "Host: example.com" https://54984654.bunkerweb.cloud
```

#### Gateway Best Practices

1. **Health Checks**: Configure health checks for your services
2. **Load Balancing**: Use multiple instances for high availability
3. **Monitoring**: Monitor your gateway metrics
4. **Security Headers**: Add appropriate security headers
5. **Timeouts**: Configure appropriate timeouts to avoid blocking

### BunkerWeb Cloud IP Whitelist

#### Why Configure a Whitelist?

To further secure your infrastructure, it is recommended to configure a whitelist of BunkerWeb Cloud IP addresses on the client infrastructure side. This ensures that only traffic from BunkerWeb Cloud can reach your backend services.

We recommend whitelisting at firewall level (iptables ..etc).

#### BunkerWeb Cloud IP Addresses to Whitelist

**List of IP addresses to allow:**

Updated list is available here: https://repo.bunkerweb.io/cloud/ips

```
# BunkerWeb Cloud IP addresses
4.233.128.18
20.19.161.132
```

#### Whitelist Configuration by Technology

##### Nginx

<details>
<summary>Nginx Configuration</summary>

```nginx
# In your server configuration
server {
    listen 443 ssl;
    server_name example.com;

    # BunkerWeb Cloud IP whitelist
    allow 192.168.1.0/24;
    allow 10.0.0.0/16;
    allow 172.16.0.0/12;
    deny all;

    ssl_certificate /path/to/example.com.crt;
    ssl_certificate_key /path/to/example.com.key;

    location / {
        proxy_pass http://service1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}

# Configuration with geo module for more flexibility
geo $bunkerweb_ip {
    default 0;
    192.168.1.0/24 1;
    10.0.0.0/16 1;
    172.16.0.0/12 1;
}

server {
    listen 443 ssl;
    server_name example.com;

    if ($bunkerweb_ip = 0) {
        return 403;
    }

    # ... rest of configuration
}
```

</details>

##### Traefik

<details>
<summary>Traefik Configuration</summary>

```yaml
# Configuration in dynamic.yml
http:
  middlewares:
    bunkerweb-whitelist:
      ipWhiteList:
        sourceRange:
          - "192.168.1.0/24"
          - "10.0.0.0/16"
          - "172.16.0.0/12"
        ipStrategy:
          depth: 1

  routers:
    example-router:
      rule: "Host(`example.com`)"
      service: "example-service"
      middlewares:
        - "bunkerweb-whitelist"
        - "security-headers"
      tls:
        certResolver: "myresolver"

    api-router:
      rule: "Host(`api.example.com`)"
      service: "api-service"
      middlewares:
        - "bunkerweb-whitelist"
        - "security-headers"
      tls:
        certResolver: "myresolver"
```

**With Docker Compose labels:**

```yaml
services:
  service1:
    image: your-app:latest
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.service1.rule=Host(`example.com`)"
      - "traefik.http.routers.service1.middlewares=bunkerweb-whitelist"
      - "traefik.http.middlewares.bunkerweb-whitelist.ipwhitelist.sourcerange=192.168.1.0/24,10.0.0.0/16,172.16.0.0/12"
```

</details>

##### Apache

<details>
<summary>Apache Configuration</summary>

```apache
<VirtualHost *:443>
    ServerName example.com

    # BunkerWeb Cloud IP whitelist
    <RequireAll>
        Require ip 192.168.1.0/24
        Require ip 10.0.0.0/16
        Require ip 172.16.0.0/12
    </RequireAll>

    SSLEngine on
    SSLCertificateFile /path/to/example.com.crt
    SSLCertificateKeyFile /path/to/example.com.key

    ProxyPass / http://service1:8080/
    ProxyPassReverse / http://service1:8080/
    ProxyPreserveHost On

    # Configuration for denied access logs
    LogFormat "%h %l %u %t \"%r\" %>s %O \"%{Referer}i\" \"%{User-Agent}i\"" combined
    CustomLog logs/access.log combined
    ErrorLog logs/error.log
</VirtualHost>

# Alternative configuration with mod_authz_core
<VirtualHost *:443>
    ServerName api.example.com

    <Directory />
        <RequireAny>
            Require ip 192.168.1.0/24
            Require ip 10.0.0.0/16
            Require ip 172.16.0.0/12
        </RequireAny>
    </Directory>

    # ... rest of configuration
</VirtualHost>
```

</details>

##### HAProxy

<details>
<summary>HAProxy Configuration</summary>

```haproxy
# Configuration in haproxy.cfg
frontend bunkerweb_frontend
    bind *:443 ssl crt /path/to/certificates/

    # ACL for BunkerWeb Cloud whitelist
    acl bunkerweb_ips src 192.168.1.0/24 10.0.0.0/16 172.16.0.0/12

    # Block everything except BunkerWeb Cloud
    http-request deny unless bunkerweb_ips

    # Security headers
    http-response set-header X-Frame-Options DENY
    http-response set-header X-Content-Type-Options nosniff

    # Routing
    acl is_example hdr(host) -i example.com
    acl is_api hdr(host) -i api.example.com

    use_backend app_servers if is_example
    use_backend api_servers if is_api

    default_backend app_servers

backend app_servers
    balance roundrobin
    server app1 service1:8080 check
    server app2 service2:8080 check

backend api_servers
    balance roundrobin
    server api1 api-service:3000 check
    server api2 api-service-backup:3000 check
```

</details>

##### System Firewall (iptables)

<details>
<summary>iptables Configuration</summary>

```bash
#!/bin/bash
# iptables configuration script for BunkerWeb Cloud whitelist

# Clear existing rules
iptables -F
iptables -X

# Default policies
iptables -P INPUT DROP
iptables -P FORWARD DROP
iptables -P OUTPUT ACCEPT

# Allow loopback
iptables -A INPUT -i lo -j ACCEPT

# Allow established connections
iptables -A INPUT -m state --state ESTABLISHED,RELATED -j ACCEPT

# Whitelist BunkerWeb Cloud IPs for HTTPS
iptables -A INPUT -p tcp --dport 443 -s 192.168.1.0/24 -j ACCEPT
iptables -A INPUT -p tcp --dport 443 -s 10.0.0.0/16 -j ACCEPT
iptables -A INPUT -p tcp --dport 443 -s 172.16.0.0/12 -j ACCEPT

# Allow HTTP for Let's Encrypt (optional)
iptables -A INPUT -p tcp --dport 80 -j ACCEPT

# Allow SSH (adapt to your needs)
iptables -A INPUT -p tcp --dport 22 -j ACCEPT

# Logs for debugging
iptables -A INPUT -j LOG --log-prefix "DROPPED: "

# Save rules
iptables-save > /etc/iptables/rules.v4

echo "iptables configuration applied successfully"
```

</details>

#### Whitelist Best Practices

1. **Monitor Rejections**: Monitor blocked access attempts
2. **Regular Updates**: Keep the IP list up to date
3. **Regular Testing**: Validate that the whitelist works correctly
4. **Documentation**: Document IP changes
5. **Alerting**: Configure alerts for BunkerWeb IP changes
6. **Backup**: Keep a backup configuration in case of issues

### REAL_IP Configuration and Client Address Recovery

#### Why Configure REAL_IP?

When using BunkerWeb Cloud as a reverse proxy, the IP addresses that your backend applications see are those of BunkerWeb Cloud, not those of the real clients. To retrieve the real client IP addresses, specific configuration is required.

#### BunkerWeb Cloud Side Configuration

In the BunkerWeb UI, configure Real IP:

```yaml
USE_REAL_IP: yes # Default is no
REAL_IP_FROM: 192.168.0.0/16 172.16.0.0/12 10.0.0.0/8 # Default
REAL_IP_HEADER: X-Forwarded-For # Default
REAL_IP_RECURSIVE: yes # Default
# Example if also using Cloudflare Proxy in front of BunkerWeb
REAL_IP_FROM_URLS: https://www.cloudflare.com/ips-v4/ https://www.cloudflare.com/ips-v6/
```

You can find all configuration options in the [Documentation Real Ip](https://docs.bunkerweb.io/1.6/settings/#real-ip)

#### Client Infrastructure Side Configuration

##### Nginx

<details>
<summary>Nginx Configuration for REAL_IP</summary>

```nginx
# Configure trusted IP addresses (BunkerWeb Cloud)
set_real_ip_from 4.233.128.18/32
set_real_ip_from 20.19.161.132/32

# Header to use for retrieving real IP
real_ip_header X-Real-IP;

# Alternative with X-Forwarded-For
# real_ip_header X-Forwarded-For;

server {
    listen 443 ssl http2;
    server_name example.com;

    # SSL configuration
    ssl_certificate /path/to/example.com.crt;
    ssl_certificate_key /path/to/example.com.key;

    location / {
        proxy_pass http://service1:8080;

        # Forward real IP headers to backend
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # Log with real client IP
        access_log /var/log/nginx/access.log combined;
    }
}

# Custom log format with real IP
log_format real_ip '$remote_addr - $remote_user [$time_local] '
                   '"$request" $status $body_bytes_sent '
                   '"$http_referer" "$http_user_agent" '
                   'real_ip="$realip_remote_addr"';
```

</details>

##### Apache

<details>
<summary>Apache Configuration for REAL_IP</summary>

```apache
# Load mod_remoteip module
LoadModule remoteip_module modules/mod_remoteip.so

<VirtualHost *:443>
    ServerName example.com

    # SSL configuration
    SSLEngine on
    SSLCertificateFile /path/to/example.com.crt
    SSLCertificateKeyFile /path/to/example.com.key

    # Configure trusted IP addresses
    RemoteIPHeader X-Real-IP
    RemoteIPTrustedProxy 4.233.128.18/32
    RemoteIPTrustedProxy 20.19.161.132/32

    # Alternative with X-Forwarded-For
    # RemoteIPHeader X-Forwarded-For

    # Reverse proxy configuration
    ProxyPass / http://service1:8080/
    ProxyPassReverse / http://service1:8080/
    ProxyPreserveHost On

    # Forward IP headers
    ProxyPassReverse / http://service1:8080/
    ProxyPassReverseInterpolateEnv On

    # Logs with real IP
    LogFormat "%a %l %u %t \"%r\" %>s %O \"%{Referer}i\" \"%{User-Agent}i\"" combined_real_ip
    CustomLog logs/access.log combined_real_ip
    ErrorLog logs/error.log
</VirtualHost>
```

</details>

##### HAProxy

<details>
<summary>HAProxy Configuration for REAL_IP</summary>

```haproxy
global
    maxconn 4096
    log stdout local0

defaults
    mode http
    option httplog
    option dontlognull
    option forwardfor

    # Log format with real IP
    log-format "%ci:%cp [%t] %ft %b/%s %Tq/%Tw/%Tc/%Tr/%Ta %ST %B %CC %CS %tsc %ac/%fc/%bc/%sc/%rc %sq/%bq %hr %hs %{+Q}r"

frontend https_frontend
    bind *:443 ssl crt /etc/ssl/certs/

    # BunkerWeb Cloud IP whitelist
    acl bunkerweb_ips src 4.233.128.18/32 20.19.161.132/32
    http-request deny unless bunkerweb_ips

    # Capture real IP from headers
    capture request header X-Real-IP len 15
    capture request header X-Forwarded-For len 50

    # Routing
    acl is_example hdr(host) -i example.com
    use_backend app_servers if is_example

    default_backend app_servers

backend app_servers
    balance roundrobin

    # Add/preserve real IP headers
    http-request set-header X-Original-Forwarded-For %[req.hdr(X-Forwarded-For)]
    http-request set-header X-Client-IP %[req.hdr(X-Real-IP)]

    server app1 service1:8080 check
    server app2 service2:8080 check backup
```

</details>

##### Traefik

<details>
<summary>Traefik Configuration for REAL_IP</summary>

```yaml
# Configuration in dynamic.yml
http:
  middlewares:
    real-ip:
      ipWhiteList:
        sourceRange:
          - "4.233.128.18/32"
          - "20.19.161.132/32"
        ipStrategy:
          depth: 2  # Number of trusted proxies
          excludedIPs:
            - "127.0.0.1/32"

  routers:
    example-router:
      rule: "Host(`example.com`)"
      service: "example-service"
      middlewares:
        - "real-ip"
      tls:
        certResolver: "myresolver"

  services:
    example-service:
      loadBalancer:
        servers:
          - url: "http://service1:8080"
        passHostHeader: true
```

**Configuration in traefik.yml (static):**

```yaml
entryPoints:
  websecure:
    address: ":443"
    forwardedHeaders:
      trustedIPs:
        - "4.233.128.18/32"
        - "20.19.161.132/32"
      insecure: false

accessLog:
  format: json
  fields:
    defaultMode: keep
    names:
      ClientUsername: drop
    headers:
      defaultMode: keep
      names:
        X-Real-IP: keep
        X-Forwarded-For: keep
```

</details>

#### Testing and Validation

##### Configuration Verification

```bash
# Test 1: Check received headers
curl -H "X-Real-IP: 203.0.113.1" \
     -H "X-Forwarded-For: 203.0.113.1, 192.168.1.100" \
     https://example.com/test-ip

# Test 2: Analyze logs
tail -f /var/log/nginx/access.log | grep "203.0.113.1"

# Test 3: Test from different sources
curl -v https://example.com/whatismyip
```

#### REAL_IP Best Practices

1. **Security**: Only trust IP headers from known sources (BunkerWeb Cloud)
2. **Validation**: Always validate IP addresses received in headers
3. **Logging**: Log both proxy IP and real IP for debugging
4. **Fallback**: Always have a default value if headers are missing
5. **Testing**: Regularly test that IP detection works correctly
6. **Monitoring**: Monitor IP patterns to detect anomalies

#### REAL_IP Troubleshooting

##### Common Issues

1. **IP always shows BunkerWeb's**: Check trusted proxy configuration
2. **Missing headers**: Check BunkerWeb Cloud side configuration
3. **Invalid IPs**: Implement strict IP validation
4. **Incorrect logs**: Check log format and real_ip module configuration

##### Diagnostic Commands

__Test IP detection__

```bash
curl -H "X-Real-IP: 1.2.3.4" https://your-domain.com/debug-headers
```

### Monitoring and Observability

#### Grafana Access

Your managed Grafana instance gives you access to:

##### Available Metrics

1. **Traffic Overview**

  - Requests per second
  - HTTP status codes
  - Request geolocation
2. **Security**

  - Blocked attack attempts
  - Detected threat types
  - Triggered WAF rules
3. **Performance Metrics**

  - Request latency
  - Backend response time
  - Resource utilization

##### Available Logs

1. **Access Logs**: All HTTP/HTTPS requests
2. **Security Logs**: Security events and blocks
3. **Error Logs**: Application and system errors

##### Alert Configuration

Configure Grafana alerts for:

- Abnormal traffic spikes
- Increase in 5xx errors
- DDoS attack detection
- Backend health failures

### Best Practices

#### Security

1. **Use HTTPS** for all backend communication
2. **Implement an IP whitelist** if possible
3. **Configure appropriate timeouts**
4. **Enable compression** to optimize performance

#### Performance

1. **Optimize cache configuration**
2. **Use HTTP/2** on client side
3. **Configure health checks** for your backends
4. **Monitor metrics** regularly

### Troubleshooting

#### Common Issues

##### 1. SSL/TLS Error

**Symptom:** SSL certificate errors

**Solutions:**

```bash
# Check SNI configuration
openssl s_client -connect backend.com:443 -servername example.com

# Check backend certificates
openssl x509 -in certificate.crt -text -noout
```

##### 2. Backend Timeout

**Symptom:** 504 Gateway Timeout errors

**Solutions:**

- Increase `REVERSE_PROXY_CONNECT_TIMEOUT` & `REVERSE_PROXY_SEND_TIMEOUT`
- Check backend health
- Optimize application performance

##### 3. Routing Issues

**Symptom:** Wrong service being served

**Solutions:**

- Check `SERVER_NAME` configuration
- Validate SNI configuration
- Check `Host` headers

#### Diagnostic Commands

```bash
# Connectivity test
curl -v https://your-domain.com

# Test with custom headers
curl -H "Host: example.com" -v https://54984654.bunkerweb.cloud

# DNS verification
dig +trace example.com

# SSL test
openssl s_client -connect example.com:443 -servername example.com
```

#### Technical Support

For any technical assistance:

1. **Check logs** in Grafana
2. **Verify configuration** in BunkerWeb UI
3. **Contact support** with configuration details and error logs

## All-In-One (AIO) Image {#all-in-one-aio-image}

<figure markdown>
  ![AIO Architecture Graph Placeholder](assets/img/aio-graph-placeholder.png){ align=center, width="600" }
  <figcaption>BunkerWeb All-In-One Architecture (AIO)</figcaption>
</figure>

### Deployment {#deployment}

To deploy the all-in-one container, all you have to do is run the following command:

```shell
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

By default, the container exposes:

- 8080/tcp for HTTP
- 8443/tcp for HTTPS
- 8443/udp for QUIC
- 7000/tcp for the web UI access without BunkerWeb in front (not recommended for production)
- 8888/tcp for the API when `SERVICE_API=yes` (internal use; prefer exposing it through BunkerWeb as a reverse proxy rather than publishing directly)

The All-In-One image comes with several built-in services, which can be controlled using environment variables:

- `SERVICE_UI=yes` (default) - Enables the web UI service
- `SERVICE_SCHEDULER=yes` (default) - Enables the Scheduler service
- `SERVICE_API=no` (default) - Disables the API service (FastAPI control plane)
- `AUTOCONF_MODE=no` (default) - Enables the autoconf service
- `USE_REDIS=yes` (default) - Enables the built-in [Redis](#redis-integration) instance
- `USE_CROWDSEC=no` (default) - [CrowdSec](#crowdsec-integration) integration is disabled by default
- `HIDE_SERVICE_LOGS=` (optional) - Comma-separated list of services to silence in container logs. Accepted values: `api`, `autoconf`, `bunkerweb`, `crowdsec`, `redis`, `scheduler`, `ui`, `nginx.access`, `nginx.error`, `modsec`.
- **Logging**: The all-in-one image streams every service's stdout and stderr to the container output. Use `docker logs bunkerweb-aio` (or your preferred container logging driver) to view and rotate logs — the image does not write on-disk log files for its Python services.

A named volume (or bind mount) is required to persist the SQLite database, cache, and backups stored under `/data` inside the container:

```yaml
services:
  bunkerweb-aio:
    image: bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    container_name: bunkerweb-aio
    ports:
      - "80:8080/tcp"
      - "443:8443/tcp"
      - "443:8443/udp"
    volumes:
      - bw-storage:/data
...
volumes:
  bw-storage:
```

!!! warning "Using a local folder for persistent data"
    The All-In-One container runs services as an **unprivileged user with UID 101 and GID 101**. This improves security: even if a component is compromised, it does not gain root (UID/GID 0) on the host.

    If you bind mount a **local folder**, ensure the directory permissions allow that unprivileged user to write data:

    ```shell
    mkdir bw-data && \
    chown root:101 bw-data && \
    chmod 770 bw-data
    ```

    Or, if the folder already exists:

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    When using [Docker in rootless mode](https://docs.docker.com/engine/security/rootless) or [Podman](https://podman.io/), container UIDs/GIDs are remapped. Check your subuid/subgid ranges first:

    ```shell
    grep ^$(whoami): /etc/subuid && \
    grep ^$(whoami): /etc/subgid
    ```

    For example, if the range starts at **100000**, the effective UID/GID becomes **100100** (100000 + 100):

    ```shell
    mkdir bw-data && \
    sudo chgrp 100100 bw-data && \
    chmod 770 bw-data
    ```

    Or, if the folder already exists:

    ```shell
    sudo chgrp -R 100100 bw-data && \
    sudo chmod -R 770 bw-data
    ```

### API Integration

The All-In-One image embeds the BunkerWeb API. It is disabled by default and can be enabled by setting `SERVICE_API=yes`.

!!! warning "Security"
    The API is a privileged control plane. Do not expose it directly to the Internet. Keep it on an internal network, restrict source IPs with `API_WHITELIST_IPS`, require authentication (`API_TOKEN` or API users + Biscuit), and preferably access it through BunkerWeb as a reverse proxy on an unguessable path.

Quick enable (standalone) — publishes the API port; for testing only:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e SERVICE_API=yes \
  -e API_WHITELIST_IPS="127.0.0.0/8" \
  -e API_USERNAME=changeme \
  -e API_PASSWORD=StrongP@ssw0rd \
  -p 80:8080/tcp -p 443:8443/tcp -p 443:8443/udp \
  -p 8888:8888/tcp \
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

Recommended (behind BunkerWeb) — do not publish `8888`; reverse‑proxy it instead:

```yaml
services:
  bunkerweb-aio:
    image: bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    container_name: bunkerweb-aio
    ports:
      - "80:8080/tcp"
      - "443:8443/tcp"
      - "443:8443/udp"
    environment:
      SERVER_NAME: "api.example.com"
      MULTISITE: "yes"
      DISABLE_DEFAULT_SERVER: "yes"
      api.example.com_USE_TEMPLATE: "bw-api"
      api.example.com_USE_REVERSE_PROXY: "yes"
      api.example.com_REVERSE_PROXY_URL: "/api-<unguessable>"
      api.example.com_REVERSE_PROXY_HOST: "http://127.0.0.1:8888" # Internal API endpoint

      # API settings
      SERVICE_API: "yes"
      # Set a strong token and whitelist only trusted IPs/networks (more details below)
      API_USERNAME: "changeme"
      API_PASSWORD: "StrongP@ssw0rd"
      API_ROOT_PATH: "/api-<unguessable>" # Match REVERSE_PROXY_URL

      # We deactivate the UI - change to "yes" to enable it
      SERVICE_UI: "no"
    volumes:
      - bw-storage:/data
    networks:
      - bw-universe

volumes:
  bw-storage:

networks:
  bw-universe:
    name: bw-universe
```

Details about authentication, permissions (ACL), rate limiting, TLS, and configuration options are available in the [API documentation](api.md).

### Accessing the Setup wizard

Until an administrator exists, anyone who reaches `/setup` can create that account: see [how to protect the setup wizard](quickstart-guide.md#protect-the-setup-wizard).

By default, the setup wizard is automagically launched when you run the AIO container for the first time. To access it, follow these steps:

1. **Start the AIO container** as [above](#deployment), ensuring `SERVICE_UI=yes` (default).
2. **Access the UI** via your main BunkerWeb endpoint, e.g. `https://your-domain`.

> Follow the next steps in the [Quickstart guide](quickstart-guide.md#complete-the-setup-wizard) to set up the Web UI.

### Redis Integration {#redis-integration}

The BunkerWeb **All-In-One** image includes Redis out-of-the-box for the [persistence of bans and reports](advanced.md#persistence-of-bans-and-reports). Keep in mind:

- The embedded Redis service only starts when `USE_REDIS=yes` **and** `REDIS_HOST` is left at its default (`127.0.0.1`/`localhost`).
- It listens on the container loopback interface, so it is available to processes inside the container but not from other containers or the host.
- Override `REDIS_HOST` only when you have an external Redis/Valkey endpoint to connect to—doing so prevents the embedded instance from launching.
- To disable Redis entirely, set `USE_REDIS=no`.
- **Config precedence (important):** the embedded Redis is launched from `/var/lib/bunkerweb/redis-runtime.conf`, built at boot by copying `/etc/redis.conf` and appending env-driven defaults **only for directives the conf file is silent about**. A mounted custom `/etc/redis.conf` therefore always wins; the env vars below only fill the gaps.
- **Memory tuning:** out-of-the-box defaults follow the [Redis Best Practices](features.md#redis-best-practices) — `maxmemory 256mb` and `maxmemory-policy volatile-lru`. Override via `REDIS_MAXMEMORY` and `REDIS_MAXMEMORY_POLICY` when the conf does not pin them.
- **Persistence overrides:** `REDIS_APPENDONLY=yes|no` toggles AOF (default `yes`); RDB snapshots are configured with `REDIS_SAVE` plus optional `REDIS_SAVE_0`, `REDIS_SAVE_1`, … each providing one `save <seconds> <changes>` pair (e.g. `REDIS_SAVE_0="900 1"`, `REDIS_SAVE_1="300 10"`). Setting any of these env vars replaces the built-in `900 1 / 300 10 / 60 10000` default set; an empty value emits `save ""`, disabling RDB. Ignored when the conf already declares `save` itself.
- **Authentication:** when `REDIS_PASSWORD` is set and the conf does not already define `requirepass`, the embedded Redis is launched with `requirepass` so the BunkerWeb client and server stay in sync. The embedded server only supports the default user — set `REDIS_USERNAME` only when pointing at an external Redis with ACLs.
- Redis logs appear with the `[REDIS]` prefix in Docker logs and in `/var/log/bunkerweb/redis.log`.

### Log Retention {#aio-log-retention}

Unlike the other Docker images, the All-In-One keeps `access.log`, `error.log` and `modsec_audit.log` as real files under `/var/log/bunkerweb/`. The log stream reads them to prefix each line and to apply `HIDE_SERVICE_LOGS`, and both the bundled CrowdSec parser and the Web UI log viewer read them from disk.

- The image bundles `logrotate` and runs it hourly under supervisor. A rotation failure is reported with the `[LOGROTATE]` prefix in the container logs.
- The policy is the one the Linux packages install, at `/etc/logrotate.d/bunkerweb`: every file matching `/var/log/bunkerweb/*.log` is rotated daily, or earlier if it passes 100 MB, fourteen numbered generations are kept, and rotation uses `copytruncate`.
- `copytruncate` empties the file in place instead of renaming it, so it keeps its inode. The log stream, the CrowdSec parser and the log viewer therefore follow it across a rotation without restarting, and ModSecurity keeps writing to the right file even though it never reopens its audit log.
- To change the threshold or the number of generations, mount your own file over `/etc/logrotate.d/bunkerweb`. To disable rotation entirely and manage retention yourself, mount an empty file over that same path; mounting a volume at `/var/log/bunkerweb` only changes where the bytes live, it does not stop the container's own `logrotate` from still rotating them there.

See [Log File Retention](advanced.md#log-file-retention) for how the other integrations handle this.

### CrowdSec Integration {#crowdsec-integration}

The BunkerWeb **All-In-One** Docker image comes with CrowdSec fully integrated—no extra containers or manual setup required. Follow the steps below to enable, configure, and extend CrowdSec in your deployment.

By default, CrowdSec is **disabled**. To turn it on, simply add the `USE_CROWDSEC` environment variable:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

* The **embedded CrowdSec agent starts only** when the container has the unprefixed environment variable `USE_CROWDSEC=yes` and a local `CROWDSEC_API`. Enabling CrowdSec for a single service (`www.example.com_USE_CROWDSEC=yes`) does not start it.
* When `USE_CROWDSEC=yes`, the entrypoint will:

    1. **Register** and **start** the local CrowdSec agent (via `cscli`).
    2. **Install or upgrade** default collections & parsers.
    3. **Configure** the `crowdsec-bunkerweb-bouncer/v1.6` bouncer.

!!! warning "Registration enrolls your instance with the CrowdSec Central API"

    Step 1 registers the agent with CrowdSec's Central API (CAPI), which is a two-way exchange. Your instance **receives** the community blocklist, and it **sends** a signal for every alert raised by an unmodified hub scenario: the scenario name, hash and version, the decision timestamp, a machine identifier, and the offending IP address with geolocation data where available. Custom scenarios, modified scenarios, and manual decisions are not sent. See [Disable the Central API](#disable-the-central-api) if you want a local-only setup.

---

#### Default Collections & Parsers

On first startup (or after upgrading), these assets are automatically installed and kept up to date:

| Type           | Name                                    | Purpose                                                                                                                                                                                                                            |
| -------------- | --------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Collection** | `bunkerity/bunkerweb`                   | Defend Nginx servers against a broad array of HTTP-based attacks, from brute-force to injection attempts.                                                                                                                          |
| **Collection** | `crowdsecurity/appsec-virtual-patching` | Delivers a dynamically updated WAF-style rule set targeting known CVEs, automatically patched daily to shield web applications from newly discovered vulnerabilities.                                                              |
| **Collection** | `crowdsecurity/appsec-generic-rules`    | Complements `crowdsecurity/appsec-virtual-patching` with heuristics for generic application-layer attack patterns—such as enumeration, path traversal, and automated probes—filling gaps where CVE-specific rules don’t yet exist. |
| **Parser**     | `crowdsecurity/geoip-enrich`            | Enriches events with GeoIP context                                                                                                                                                                                                 |

<details>
<summary><strong>How it works internally</strong></summary>

The entrypoint script invokes:

```bash
cscli hub update
cscli install collection bunkerity/bunkerweb
cscli install collection crowdsecurity/appsec-virtual-patching
cscli install collection crowdsecurity/appsec-generic-rules
cscli install parser     crowdsecurity/geoip-enrich
```

</details>

!!! info "Collection missing in Docker?"
    If `cscli collections list` inside the container still does not show `bunkerity/bunkerweb`, run `docker exec -it bunkerweb-aio cscli hub update` and then restart the container (`docker restart bunkerweb-aio`) to refresh the local hub cache.

---

#### Adding Extra Collections

Need more coverage? Define `CROWDSEC_EXTRA_COLLECTIONS` with a space-separated list of Hubb collections:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_EXTRA_COLLECTIONS="crowdsecurity/apache2 crowdsecurity/mysql" \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

!!! info "How it works internally"

    The script loops through each name and installs or upgrades as needed—no manual steps required.

---

#### Disable Specific Parsers

If you want to keep the default setup but explicitly disable one or more parsers, provide a space-separated list via `CROWDSEC_DISABLE_PARSERS`:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_DISABLE_PARSERS="crowdsecurity/geoip-enrich foo/bar-parser" \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

Notes:
- The list is applied after required items are installed/updated; only the parsers you list are removed.
- Use hub slugs as shown by `cscli parsers list` (e.g., `crowdsecurity/geoip-enrich`).

---

#### Disable the Central API

To opt out of the Central API and Console registration, with no signal sent and no community blocklist pulled, set `DISABLE_ONLINE_API` to `true`. This does not stop hub updates: the collection and parser catalog is still fetched from the CrowdSec hub regardless of this setting.

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -e DISABLE_ONLINE_API=true \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

This is the same variable name used by the official CrowdSec images, so an existing configuration carries over.

Notes:
- Your instance stops **sending** attack signals and stops **receiving** the community blocklist. Local detection and remediation are unaffected: the scenarios you have installed keep running and keep banning.
- The setting is read on every start, so you can turn it back on later. If the instance was already registered, the stored credentials are removed when you disable it, and a fresh registration is performed if you re-enable it.
- Only applies when CrowdSec runs inside the container. If `CROWDSEC_API` points at a remote instance, the Central API setting of that instance is what counts.

---

#### Periodic Hub Updates

By default, `cscli hub update` and collection upgrades only run when the all-in-one container starts. To keep AppSec virtual patches, scenarios, and parsers updated between restarts, opt in with `CROWDSEC_HUB_AUTO_UPDATE=yes`:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_HUB_AUTO_UPDATE=yes \
  -e CROWDSEC_HUB_UPDATE_INTERVAL=21600 \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.6.21
```

Notes:
- `CROWDSEC_HUB_AUTO_UPDATE` defaults to `no` (accepts `yes` or `true` to enable).
- `CROWDSEC_HUB_UPDATE_INTERVAL` sets the interval in seconds (default: `86400`, i.e., 24 hours; minimum: `3600`, i.e., 1 hour — lower values are clamped to `3600` to avoid hammering the CrowdSec Hub). The last successful run timestamp is persisted under `/var/lib/crowdsec` so container restarts and reloads do not starve scheduled updates.
- Runs `cscli hub update` and `cscli hub upgrade` as `nginx`, reapplies `CROWDSEC_DISABLE_PARSERS` (note that CrowdSec marks collections whose dependencies were removed as tainted and skips upgrading tainted collections unless forced), validates the on-disk configuration (`crowdsec -t -no-api`) before stopping CrowdSec, restarts only the supervised `crowdsec` process when installed items or data files changed (NGINX is not restarted), and probes LAPI (and local AppSec when enabled) readiness afterward.
- **Restart window:** While `crowdsec` restarts (typically a few seconds, longer on slower hardware), the Local API (`127.0.0.1:8000`) and AppSec (`127.0.0.1:7422`) are briefly unavailable and log acquisition pauses. In `stream` mode cached IP decisions remain enforced; in `live` mode uncached IP lookups fall back to restored decisions and generally fail open, except when the enforcement checkpoint cannot be refreshed (in which case they return a ban). For AppSec-enabled services, requests during this window follow `CROWDSEC_APPSEC_FAILURE_ACTION` (`passthrough` skips AppSec inspection; `deny` rejects requests with the fallback remediation).
- Only applies when CrowdSec runs inside the container (`USE_CROWDSEC=yes` with a local `CROWDSEC_API`). Updater logs are prefixed with `[CROWDSEC-HUB]` and follow the `crowdsec` key in `HIDE_SERVICE_LOGS`.

---

#### AppSec Toggle

CrowdSec [AppSec](https://docs.crowdsec.net/docs/appsec/intro/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) features—powered by the `appsec-virtual-patching` and `appsec-generic-rules` collections—are **enabled by default**.

To **disable** all AppSec (WAF/virtual-patching) functionality, set:

```bash
-e CROWDSEC_APPSEC_URL=""
```

This effectively turns off the AppSec endpoint so no rules are applied.

---

#### External CrowdSec API

If you operate a remote CrowdSec instance, point the container to your API:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_API="https://crowdsec.example.com:8000" \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

* **Local registration** is skipped when `CROWDSEC_API` is not `127.0.0.1` or `localhost`.
* **AppSec** is disabled by default when using an external API. To enable it, set `CROWDSEC_APPSEC_URL` to your desired endpoint.
* Bouncer registration still occurs against the remote API.
* To reuse an existing bouncer key, supply `CROWDSEC_API_KEY` with your pre-generated token.

---

!!! tip "More options"
    For full coverage of all CrowdSec options (custom scenarios, logs, troubleshooting, and more), see the [BunkerWeb CrowdSec plugin docs](features.md#crowdsec) or visit the [official CrowdSec website](https://www.crowdsec.net/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs).

## Docker

<figure markdown>
  ![Overview](assets/img/integration-docker.svg){ align=center, width="600" }
  <figcaption>Docker integration</figcaption>
</figure>

Using BunkerWeb as a [Docker](https://www.docker.com/) container offers a convenient and straightforward approach for testing and utilizing the solution, particularly if you are already familiar with Docker technology.

To facilitate your Docker deployment, we provide readily available prebuilt images on [Docker Hub](https://hub.docker.com/r/bunkerity/bunkerweb), supporting multiple architectures. These prebuilt images are optimized and prepared for use on the following architectures:

- x64 (64-bit)
- x86
- armv8 (ARM 64-bit)
- armv7 (ARM 32-bit)

By accessing these prebuilt images from Docker Hub, you can quickly pull and run BunkerWeb within your Docker environment, eliminating the need for extensive configuration or setup processes. This streamlined approach allows you to focus on leveraging the capabilities of BunkerWeb without unnecessary complexities.

Whether you're conducting tests, developing applications, or deploying BunkerWeb in production, the Docker containerization option provides flexibility and ease of use. Embracing this method empowers you to take full advantage of BunkerWeb's features while leveraging the benefits of Docker technology.

```shell
docker pull bunkerity/bunkerweb:1.6.21-rc1
```

Docker images are also available on [GitHub packages](https://github.com/orgs/bunkerity/packages?repo_name=bunkerweb) and can be downloaded using the `ghcr.io` repository address:

```shell
docker pull ghcr.io/bunkerity/bunkerweb:1.6.21-rc1
```

Key concepts for Docker integration include:

- **Environment variables**: Configure BunkerWeb easily using environment variables. These variables allow you to customize various aspects of BunkerWeb's behaviour, such as network settings, security options, and other parameters.
- **Scheduler container**: Manage configuration and execute jobs using a dedicated container called the [scheduler](concepts.md#scheduler).
- **Networks**: Docker networks play a vital role in the integration of BunkerWeb. These networks serve two main purposes: exposing ports to clients and connecting to upstream web services. By exposing ports, BunkerWeb can accept incoming requests from clients, allowing them to access the protected web services. Additionally, by connecting to upstream web services, BunkerWeb can efficiently route and manage traffic, providing enhanced security and performance.

!!! info "Database backend"
    Please note that our instructions assume you are using SQLite as the default database backend, as configured by the `DATABASE_URI` setting. However, other database backends are also supported. See the docker-compose files in the [misc/integrations folder](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) of the repository for more information.

### Docker image tags {#docker-image-tags}

Every image is published under the same tags on Docker Hub (`bunkerity/`), GHCR (`ghcr.io/bunkerity/`) and the GitLab registry (`registry.gitlab.com/bunkerity/bunkerweb/`). `X.Y` stands for a minor version such as `1.6`, `X.Y.Z` for a full version such as `1.6.18`.

| Tag                               | Points at                                                    | Use it for                                                    |
| --------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------- |
| `X.Y.Z`, `X.Y.Z-rcN`              | One exact release or release candidate, never moves          | Production: pin these                                         |
| `latest`                          | The newest stable release of any minor                       | Quick tests: it jumps to the next minor when one ships        |
| `X.Y`                             | The newest stable release of that minor                      | Following a minor and getting its patch releases              |
| `X.Y-edge`                        | The newest release candidate or stable release of that minor | Trying the next release early, then following it once stable |
| `X.Y-rc`, `X.Y-beta`, `X.Y-alpha` | The newest release candidate, beta or alpha of that minor    | Testing pre-releases of a given minor                         |
| `rc`, `beta`                      | The last published release candidate or beta, whatever its version; re-publishing an older release moves the tag back | Legacy names: prefer the per-minor tags above                 |
| `testing`                         | The latest build from the staging pipeline (the `staging` and `fix-cve` branches or a manual run) | Testing unreleased changes, never production                  |
| `dev`                             | The latest build from the dev pipeline (the `dev` branch or a manual run) | Contributors, never production                                |

Only the first row is immutable. Every other tag moves when a new build is published, so use a full version tag in production and update it on purpose.

### Environment variables

Settings are passed to the Scheduler using Docker environment variables:

```yaml
...
services:
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    environment:
      - MY_SETTING=value
      - ANOTHER_SETTING=another value
    volumes:
      - bw-storage:/data # This is used to persist the cache and other data like backups
...
```

!!! info "Full list"
    For the complete list of environment variables, see the [settings section](features.md) of the documentation.

!!! tip "Skipping labelled containers"
    When a container should be ignored by autoconf, set `DOCKER_IGNORE_LABELS` on the controller. Provide a space- or comma-separated list of label keys (for example `bunkerweb.SERVER_NAME`) or just the suffix (`SERVER_NAME`). Any container or custom-config source carrying a matching label is skipped during discovery, and the label is ignored when translating settings.

!!! info "KEEP_CONFIG_ON_RESTART"
    Unlike the settings above, `KEEP_CONFIG_ON_RESTART` is read directly by the `bunkerweb` container's own entrypoint from its process environment, not from the scheduler or the database, so it must be set on the `bunkerweb` container itself. Set to `yes` to keep the previously generated configuration across a container restart instead of rendering the loading configuration. With `yes`, the instance keeps enforcing its preserved configuration while it asks the scheduler for the latest one. If the preserved configuration fails to start, the instance falls back to the loading configuration until the scheduler pushes the latest one. A configuration install that was cut short (container kill, out of memory) is never kept: the next start renders the loading configuration instead. Default `no`.

### Using Docker secrets

Instead of passing sensitive settings via environment variables, you can store them as Docker secrets. For each setting you want to secure, create a Docker secret with the name matching the setting key (in uppercase). BunkerWeb's entrypoint scripts automatically load secrets from `/run/secrets` and export them as environment variables.

Example:
```bash
# Create a Docker secret for ADMIN_PASSWORD
echo "S3cr3tP@ssw0rd" | docker secret create ADMIN_PASSWORD -
```

Mount the secrets when deploying:
```yaml
services:
  bw-ui:
    secrets:
      - ADMIN_PASSWORD
...
secrets:
  ADMIN_PASSWORD:
    external: true
```

This ensures sensitive settings are kept out of the environment and logs.

### Scheduler

The [scheduler](concepts.md#scheduler) runs in its own container, which is also available on Docker Hub:

```shell
docker pull bunkerity/bunkerweb-scheduler:1.6.21-rc1
```

!!! info "BunkerWeb settings"

    Since version `1.6.0`, the Scheduler container is where you define the settings for BunkerWeb. The Scheduler then pushes the configuration to the BunkerWeb container.

    ⚠ **Important**: All API-related settings (like `API_HTTP_PORT`, `API_LISTEN_IP`, `API_SERVER_NAME`, `API_WHITELIST_IP`, and `API_TOKEN` if you use it) **must also be defined in the BunkerWeb container**. The settings must be mirrored in both containers; otherwise, the BunkerWeb container will not accept API requests from the Scheduler.

    ```yaml
    x-bw-api-env: &bw-api-env
      # We use an anchor to avoid repeating the same settings for both containers
      API_HTTP_PORT: "5000" # Default value
      API_LISTEN_IP: "0.0.0.0" # Default value
      API_SERVER_NAME: "bwapi" # Default value
      API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24" # Set this according to your network settings
      # Optional token; if set, Scheduler sends Authorization: Bearer <token>
      API_TOKEN: ""

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        environment:
          # This will set the API settings for the BunkerWeb container
          <<: *bw-api-env
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          # This will set the API settings for the Scheduler container
          <<: *bw-api-env
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like backups
        restart: "unless-stopped"
        networks:
          - bw-universe
    ...
    ```

A volume is needed to store the SQLite database and backups used by the scheduler:

```yaml
...
services:
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    volumes:
      - bw-storage:/data
...
volumes:
  bw-storage:
```

!!! warning "Using a local folder for persistent data"
    The scheduler runs as an **unprivileged user with UID 101 and GID 101** inside the container. This enhances security: in case a vulnerability is exploited, the attacker won't have full root (UID/GID 0) privileges.

    However, if you use a **local folder for persistent data**, you must **set the correct permissions** so the unprivileged user can write data to it. For example:

    ```shell
    mkdir bw-data && \
    chown root:101 bw-data && \
    chmod 770 bw-data
    ```

    Alternatively, if the folder already exists:

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    If you are using [Docker in rootless mode](https://docs.docker.com/engine/security/rootless) or [Podman](https://podman.io/), UIDs and GIDs in the container will be mapped to different ones on the host. You will first need to check your initial subuid and subgid:

    ```shell
    grep ^$(whoami): /etc/subuid && \
    grep ^$(whoami): /etc/subgid
    ```

    For example, if you have a value of **100000**, the mapped UID/GID will be **100100** (100000 + 100):

    ```shell
    mkdir bw-data && \
    sudo chgrp 100100 bw-data && \
    chmod 770 bw-data
    ```

    Or if the folder already exists:

    ```shell
    sudo chgrp -R 100100 bw-data && \
    sudo chmod -R 770 bw-data
    ```

### Scheduler container settings

The scheduler is the control-plane worker that reads settings, renders configs, and pushes them to BunkerWeb instances. Settings are centralized here with defaults and accepted values.

#### Configuration sources and precedence

1. Environment variables (including Docker/Compose `environment:`)
2. Secrets in `/run/secrets/<VAR>` (auto-loaded by the entrypoint)
3. Built-in defaults

#### Configuration reference (power users)

##### Runtime & safety

| Setting                         | Description                                                                                                                                                                                                                                                                                                                  | Accepted values                                | Default                                |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------- | -------------------------------------- |
| `HEALTHCHECK_INTERVAL`          | Seconds between scheduler health checks                                                                                                                                                                                                                                                                                      | Integer seconds                                | `30`                                   |
| `RELOAD_MIN_TIMEOUT`            | Minimum seconds between successive reloads                                                                                                                                                                                                                                                                                   | Integer seconds                                | `5`                                    |
| `SEND_FILES_MIN_TIMEOUT`        | Minimum read timeout for configuration and cache folder pushes; an explicit value is never reduced, and only the value derived from the service count is capped at 120 seconds, so the effective timeout is whichever is higher. The connect timeout stays a fixed 5 seconds and the body send has its own separate timeout. | Integer seconds                                | `30`                                   |
| `DISABLE_CONFIGURATION_TESTING` | Skip config tests before applying                                                                                                                                                                                                                                                                                            | `yes` or `no`                                  | `no`                                   |
| `IGNORE_FAIL_SENDING_CONFIG`    | Proceed even if some instances fail to receive a config                                                                                                                                                                                                                                                                      | `yes` or `no`                                  | `no`                                   |
| `IGNORE_REGEX_CHECK`            | Skip regex validation for settings (shared with autoconf)                                                                                                                                                                                                                                                                    | `yes` or `no`                                  | `no`                                   |
| `SCHEDULER_MAX_WORKERS`         | Max worker threads in the scheduler's job executor. Each running thread can hold one DB connection, so this caps scheduler-side DB-pool pressure. A startup warning is emitted if the resolved value exceeds `DATABASE_POOL_SIZE` + `DATABASE_POOL_MAX_OVERFLOW`.                                                            | Positive integer                               | `min(8, max(2, cpu_count*2))`          |
| `TZ`                            | Time zone for scheduler logs, cron-like jobs, backups, and timestamps                                                                                                                                                                                                                                                        | TZ database name (e.g., `UTC`, `Europe/Paris`) | unset (container default, usually UTC) |

##### Database

| Setting                 | Description                                                                         | Accepted values         | Default                                   |
| ----------------------- | ----------------------------------------------------------------------------------- | ----------------------- | ----------------------------------------- |
| `DATABASE_URI`          | Primary database DSN (shared with autoconf and instances)                           | SQLAlchemy DSN          | `sqlite:////var/lib/bunkerweb/db.sqlite3` |
| `DATABASE_URI_READONLY` | Optional read-only DSN; scheduler drops to read-only mode if this is all that works | SQLAlchemy DSN or empty | unset                                     |

##### Logging

| Setting                         | Description                                                                                                                                                                | Accepted values                                 | Default                                                                         |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------- | ------------------------------------------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Base/override log level                                                                                                                                                    | `debug`, `info`, `warning`, `error`, `critical` | `info`                                                                          |
| `LOG_TYPES`                     | Destinations                                                                                                                                                               | Space-separated `stderr`/`file`/`syslog`        | `stderr`                                                                        |
| `SCHEDULER_LOG_TO_FILE`         | Legacy convenience: when set, `LOG_FILE_PATH` defaults to `/var/log/bunkerweb/scheduler.log` if `LOG_TYPES` includes `file` and you didn't set `LOG_FILE_PATH` explicitly. | `yes`/`no`                                      | `no`                                                                            |
| `LOG_FILE_PATH`                 | Custom log file path (used when `LOG_TYPES` includes `file`)                                                                                                               | File path                                       | `/var/log/bunkerweb/scheduler.log` when `LOG_TYPES` contains `file`, else unset |
| `LOG_SYSLOG_ADDRESS`            | Syslog target (`udp://host:514`, `tcp://host:514`, or socket path)                                                                                                         | Host:port, proto-prefixed host, or socket path  | unset                                                                           |
| `LOG_SYSLOG_TAG`                | Syslog ident/tag                                                                                                                                                           | String                                          | `bw-scheduler`                                                                  |

### UI container settings

The UI container also honors `TZ` to localize logs and scheduled maintenance tasks (such as cleanup jobs initiated by the UI).

| Setting | Description                                 | Accepted values                                | Default                                |
| ------- | ------------------------------------------- | ---------------------------------------------- | -------------------------------------- |
| `TZ`    | Time zone for UI logs and scheduled actions | TZ database name (e.g., `UTC`, `Europe/Paris`) | unset (container default, usually UTC) |

#### Logging

| Setting                         | Description                                                                         | Accepted values                                 | Default                                                           |
| ------------------------------- | ----------------------------------------------------------------------------------- | ----------------------------------------------- | ----------------------------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Base log level / override                                                           | `debug`, `info`, `warning`, `error`, `critical` | `info`                                                            |
| `LOG_TYPES`                     | Destinations                                                                        | Space-separated `stderr`/`file`/`syslog`        | `stderr`                                                          |
| `LOG_FILE_PATH`                 | Path for file logging (used when `LOG_TYPES` includes file or `CAPTURE_OUTPUT=yes`) | File path                                       | `/var/log/bunkerweb/ui.log` when file/capture enabled, else unset |
| `LOG_SYSLOG_ADDRESS`            | Syslog target (`udp://host:514`, `tcp://host:514`, socket)                          | Host:port, proto-prefixed host, or path         | unset                                                             |
| `LOG_SYSLOG_TAG`                | Syslog ident/tag                                                                    | String                                          | `bw-ui`                                                           |
| `CAPTURE_OUTPUT`                | Send Gunicorn stdout/stderr to the configured log outputs                           | `yes` or `no`                                   | `no`                                                              |

### Networks

By default, the BunkerWeb container listens (inside the container) on **8080/tcp** for **HTTP**, **8443/tcp** for **HTTPS**, and **8443/udp** for **QUIC**.

!!! warning "Privileged ports in rootless mode or when using Podman"
    If you are using [Docker in rootless mode](https://docs.docker.com/engine/security/rootless) and want to redirect privileged ports (< 1024) like 80 and 443 to BunkerWeb, please refer to the prerequisites [here](https://docs.docker.com/engine/security/rootless/#exposing-privileged-ports).

    If you are using [Podman](https://podman.io/), you can lower the minimum number for unprivileged ports:
    ```shell
    sudo sysctl net.ipv4.ip_unprivileged_port_start=1
    ```

The typical BunkerWeb stack when using Docker integration contains the following containers:

- BunkerWeb
- Scheduler
- Your services

For defense-in-depth purposes, we strongly recommend creating at least three different Docker networks:

- `bw-services`: for BunkerWeb and your web services
- `bw-universe`: for BunkerWeb and the scheduler
- `bw-db`: for the database (if you are using one)

To secure communication between the scheduler and the BunkerWeb API, **authorize API calls**. Use the `API_WHITELIST_IP` setting to specify allowed IP addresses and subnets. For stronger protection, set `API_TOKEN` in both containers; the scheduler will automatically include `Authorization: Bearer <token>`.

**It is strongly recommended to use a static subnet for the `bw-universe` network** to enhance security. By implementing these measures, you can ensure that only authorized sources can access the BunkerWeb API, reducing the risk of unauthorized access or malicious activities:

```yaml
x-bw-api-env: &bw-api-env
  # We use an anchor to avoid repeating the same settings for both containers
  API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
  API_TOKEN: "" # Optional API token
  # Optional API token for authenticated API access
  API_TOKEN: ""

services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.6.21-rc1
    ports:
      - "80:8080/tcp"
      - "443:8443/tcp"
      - "443:8443/udp" # QUIC
    environment:
      <<: *bw-api-env
    restart: "unless-stopped"
    networks:
      - bw-services
      - bw-universe
...
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    environment:
      <<: *bw-api-env
      BUNKERWEB_INSTANCES: "bunkerweb" # This setting is mandatory to specify the BunkerWeb instance
    volumes:
      - bw-storage:/data # This is used to persist the cache and other data like backups
    restart: "unless-stopped"
    networks:
      - bw-universe
...
volumes:
  bw-storage:

networks:
  bw-universe:
    name: bw-universe
    ipam:
      driver: default
      config:
        - subnet: 10.20.30.0/24 # Static subnet so only authorized sources can access the BunkerWeb API
  bw-services:
    name: bw-services
```

### Full compose file

```yaml
x-bw-api-env: &bw-api-env
  # We use an anchor to avoid repeating the same settings for both containers
  API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.6.21-rc1
    ports:
      - "80:8080/tcp"
      - "443:8443/tcp"
      - "443:8443/udp" # QUIC
    environment:
      <<: *bw-api-env
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-services

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    depends_on:
      - bunkerweb
    environment:
      <<: *bw-api-env
      BUNKERWEB_INSTANCES: "bunkerweb" # This setting is mandatory to specify the BunkerWeb instance
      SERVER_NAME: "www.example.com"
    volumes:
      - bw-storage:/data # This is used to persist the cache and other data like backups
    restart: "unless-stopped"
    networks:
      - bw-universe

volumes:
  bw-storage:

networks:
  bw-universe:
    name: bw-universe
    ipam:
      driver: default
      config:
        - subnet: 10.20.30.0/24 # Static subnet so only authorized sources can access the BunkerWeb API
  bw-services:
    name: bw-services
```

### Build from source

Alternatively, if you prefer a more hands-on approach, you have the option to build the Docker image directly from the [source](https://github.com/bunkerity/bunkerweb). Building the image from source gives you greater control and customization over the deployment process. However, please note that this method may take some time to complete, depending on your hardware configuration (you can take a coffee ☕ if needed).

```shell
git clone https://github.com/bunkerity/bunkerweb.git && \
cd bunkerweb && \
docker build -t bw -f src/bw/Dockerfile . && \
docker build -t bw-scheduler -f src/scheduler/Dockerfile . && \
docker build -t bw-autoconf -f src/autoconf/Dockerfile . && \
docker build -t bw-ui -f src/ui/Dockerfile .
```

## Linux

<figure markdown>
  ![Overview](assets/img/integration-linux.svg){ align=center, width="600" }
  <figcaption>Linux integration</figcaption>
</figure>

Supported Linux distributions for BunkerWeb (amd64/x86_64 and arm64/aarch64 architectures) include:

- Debian 12 "Bookworm"
- Debian 13 "Trixie"
- Ubuntu 22.04 "Jammy"
- Ubuntu 24.04 "Noble"
- Ubuntu 26.04 "Resolute Raccoon"
- Fedora 44 and 45
- Red Hat Enterprise Linux (RHEL), CentOS, Rocky Linux and AlmaLinux 8, 9 and 10

### Easy installation script

For a simplified installation experience, BunkerWeb provides an easy install script that automatically handles the entire setup process, including NGINX installation, repository configuration, and service setup.

#### Quick start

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

#### Behind a proxy

Export `HTTP_PROXY` and `HTTPS_PROXY` (or `http_proxy` and `https_proxy`) before running the installer to route downloads, repository setup, signing-key fetches, and package-manager requests through your forward proxy. Optional `NO_PROXY` (or `no_proxy`) lists hosts that bypass it. Lowercase values take precedence when both forms are set. Preserve these variables when elevating privileges, for example:

```bash
export HTTP_PROXY=http://proxy.example.com:3128
export HTTPS_PROXY=http://proxy.example.com:3128
sudo --preserve-env=HTTP_PROXY,HTTPS_PROXY,NO_PROXY,http_proxy,https_proxy,no_proxy ./install-bunkerweb.sh
```

Your sudo policy must permit preserving these variables. These settings apply to the installer; configure runtime proxy settings separately in `/etc/bunkerweb/variables.env`.

Docker image pulls also require a proxy configured for the Docker daemon, for example through the systemd drop-in `/etc/systemd/system/docker.service.d/http-proxy.conf`.

#### How It Works

The easy install script is a powerful tool designed to streamline the setup of BunkerWeb on a fresh Linux system. It automates the following key steps:

1.  **System Analysis**: Detects your operating system and verifies it against the list of supported distributions.
2.  **Installation Customization**: In interactive mode, it prompts you to choose an installation type (Full Stack, Manager, Worker, etc.) and decide whether to enable the web-based setup wizard when the selected mode supports it.
3.  **Optional Integrations**: Offers to automatically install and configure the [CrowdSec Security Engine](#crowdsec-integration-with-the-script) and Redis/Valkey when they are compatible with the selected installation type.
4.  **Dependency Management**: Installs the correct version of NGINX required by BunkerWeb from official sources and locks the version to prevent unintended upgrades.
5.  **BunkerWeb Installation**: Adds the BunkerWeb package repository, installs the necessary packages, and locks the version.
6.  **Service Configuration**: Sets up and enables the `systemd` services corresponding to your chosen installation type.
7.  **Post-install Guidance**: Provides clear next steps to help you get started with your new BunkerWeb instance.

#### Interactive Installation

When run without any options, the script enters an interactive mode that guides you through the setup process. The interactive flow uses an inline TUI — arrow-key menus with a `❯` cursor and masked password fields — provided by [gum](https://github.com/charmbracelet/gum) (Charmbracelet, MIT, ~5 MB static binary).

!!! info "gum is fetched ephemerally on first interactive run"
    The installer fetches gum the first time it needs an interactive prompt and runs it from a tempdir for the duration of the script — **nothing is installed system-wide**:

    - Downloads the official `gum_${VERSION}_${ARCH}.tar.gz` from the [GitHub release](https://github.com/charmbracelet/gum/releases) over HTTPS (TLS 1.2+, refuses HTTP redirects, connect-timeout 10 s / total-timeout 30 s).
    - Verifies the tarball against a **SHA256 pinned in this script** (the local trust anchor — both the script's own checksum and the gum binary must match).
    - If `cosign` is installed: also verifies the upstream `checksums.txt` with its sigstore bundle (`checksums.txt.sigstore.json`) against the identity of Charm's GitHub-Actions release workflow (`https://github.com/charmbracelet/meta/.github/workflows/goreleaser.yml@refs/heads/main`, issued for the `charmbracelet/gum` repository) as defense-in-depth, and cross-checks that the pinned hash is the value Charm published for this exact tarball.
    - Extracts the binary into an exec-capable tempdir (`/var/tmp/bw-gum.XXXXXX` by default; `/tmp`, `$XDG_RUNTIME_DIR`, or `$HOME/.cache` when `/var/tmp` is mounted `noexec`).
    - Adds the tempdir to `PATH` for the rest of the run and removes it on script exit (via an `EXIT` trap, even on `set -e` failures or signals).

    **What stays on disk after the installer exits:** nothing. No `/etc/apt/sources.list.d/charm.list`, no GPG key in `apt`/`rpm`, no `gum` binary in `/usr/bin`/`/usr/local/bin`, no package-db entry. The installer never registers a third-party apt or dnf source.

    If gum cannot be used (air-gapped host, network failure, SHA256 mismatch, a failed cosign check such as a cosign 2.2.x too old to read the sigstore bundle, or a terminal that does not answer control-sequence queries), the installer uses any `whiptail` already present on the system (commonly preinstalled on Debian/Ubuntu cloud images via the `newt` package). If neither gum nor whiptail is available, it falls back to **plain text prompts**.

Pass `--no-tui` (or set `BW_INSTALL_TUI=no`) to skip every TUI tier, or `--tui` to abort if no TUI tier can render. **Air-gapped installs**: pass `--no-tui` together with `--yes` and the relevant `--*` flags (secrets can come from the `BW_DB_PASSWORD`, `BW_UI_ADMIN_PASSWORD`, `BW_REDIS_PASSWORD`, `BW_API_TOKEN` and `BW_DATABASE_URI` environment variables, see "Secrets via environment" below); no network call is made for the TUI layer.

If the installer is piped (`curl … | bash`) or stdin is otherwise not a TTY, it exits with a clear error rather than falling through every default — use `--yes` together with the appropriate `--*` flags for non-interactive installs in that case.

You will be asked to make the following choices:

1.  **Installation Type**: Select the components you want to install.
    *   **Full Stack (default)**: An all-in-one installation including BunkerWeb, the Scheduler, and the Web UI.
    *   **Manager**: Installs the Scheduler and Web UI, intended to manage one or more remote BunkerWeb workers. (Linux) Can optionally include the API service.
    *   **Worker**: Installs only the BunkerWeb instance, which can be managed by a remote Manager.
    *   **Scheduler Only**: Installs only the Scheduler component.
    *   **Web UI Only**: Installs only the Web UI component.
    *   **API Only**: Installs only the API service for programmatic access.
2.  **Worker Instances**: For Manager and Scheduler Only installations, enter the IP addresses or hostnames of your BunkerWeb workers. This list is optional during install; if you leave it empty, the installer warns and you can add workers later.
3.  **Manager API Access**: For a Manager, accept the detected local IPv4 address to whitelist for internal API access, or enter a single local IPv4 address (a subnet is not accepted). For a Worker, enter the IP address(es) of the manager/scheduler that controls it.
4.  **DNS Resolvers**: For Full Stack, Manager, and Worker installations, pick the DNS providers from a checklist: **DNS4EU** and **Cloudflare** are preselected, **Quad9**, **Google** and **Custom** (your own resolver IPs) are optional. The result is written to `DNS_RESOLVERS`.
5.  **Internal API HTTPS**: For Full Stack, Manager, and Worker installations, choose whether to enable HTTPS for internal API communication between the scheduler/manager and BunkerWeb/worker instances (default: HTTP only).
6.  (Linux) **Web UI Exposure**: For Full Stack installations, choose between placing the Web UI behind BunkerWeb on ports 80/443 (default) or exposing it directly on its own IP address and port (default `7000`). A direct exposure disables the setup wizard, offers to create an admin user during the install (the default answer is yes), asks for the listen address and port, and offers self-signed HTTPS (enabled by default).
7.  **Setup Wizard**: Choose whether to enable the web-based configuration wizard when the selected mode includes the Web UI and supports the wizard. Manager mode always disables the wizard, and so does a direct Web UI exposure.
8.  **Manager Web UI**: For Manager installations, choose whether to start the Web UI service after the installation.
9.  **Web UI Admin User**: For UI-bearing installations, choose whether to pre-create the first admin user. The installer defaults to creating one when the wizard is disabled.
10. (Linux) **Manager Web UI HTTPS**: For Manager installations that start the Web UI, choose whether to enable HTTPS on the local Web UI listener with a self-signed certificate.
11. **CrowdSec Integration**: The installer offers CrowdSec on Full Stack installations. On Linux, you can also enable it on a Manager with CLI flags.
12. (Linux) **API Service**: For Full Stack and Manager installations, choose whether to enable the optional external API service. It is disabled by default on Linux installations.
13. (Linux) **API Listen Address and Port**: When the API service runs (Full Stack with the API enabled, or API Only), choose the IPv4 address and TCP port it binds to (default `127.0.0.1:8888`).
14. **CrowdSec AppSec**: If you choose to install CrowdSec, you can also enable the Application Security (AppSec) component, which adds WAF capabilities.
15. **Redis/Valkey Integration**: Enable Redis/Valkey to share session data, metrics, and security data across nodes for seamless clustering and load balancing. You can install locally (choosing Redis or Valkey, the bind address for a Manager, a password and a memory cap) or point to an existing server. Available for Full Stack and Manager installations only.
16. **Database**: For Full Stack and Manager installations, choose a local MariaDB or PostgreSQL install, an existing external database, or `none` (SQLite) on Linux. With Docker the choice is MariaDB, MySQL, PostgreSQL or an existing external database.

#### Local Web UI logs with Docker Compose

For **Full Docker** installations (standard or `--autoconf`), the installer can collect logs locally for the Web UI. Fresh interactive installs default to **Yes**; for unattended installs, choose explicitly with `--syslog` or `--no-syslog`:

```bash
sudo ./install-bunkerweb.sh --docker --full --yes --syslog
sudo ./install-bunkerweb.sh --docker --full --yes --no-syslog
```

When enabled, the generated stack adds a `bw-syslog` collector on the internal `bw-universe` network, without publishing its syslog port to the host. Logs are stored in the persistent `bw-logs` volume and mounted into `bw-ui`; `syslog-ng.conf` is generated beside `docker-compose.yml`. BunkerWeb components continue logging to standard error as well, so `docker compose logs` remains available. The generated configuration uses fixed filenames and bounded rotation (approximately 100 MB per file with 7 rotations).

The choice is stored as `BW_INSTALL_SYSLOG=yes|no` in `.env` and preserved across upgrades and reruns unless explicitly overridden. Disabling removes only the installer-managed collector after the updated stack is ready; the `bw-logs` history and configuration file are retained. Operator-edited Compose and syslog-ng files are preserved rather than silently replaced.

#### CrowdSec with Docker Compose

On **Full Docker** stacks (standard or `--autoconf`), use `--crowdsec` for the engine alone or `--crowdsec-appsec` to include AppSec. Both require Docker Compose 2.23.1 or later. A fresh interactive install defaults to **Yes** for both questions. With `--yes`, both are off unless requested.

By default, CrowdSec registers with its Central API, receives the community blocklist and sends a signal for each alert from an unmodified Hub scenario. To stop sharing signals, set `api.server.online_client.sharing` to `false` in `/etc/crowdsec/config.yaml.local` on the persistent `crowdsec-config` volume and restart CrowdSec.

If you write your own Compose file, use a dotted hostname such as the network alias `crowdsec.bunkerweb.internal` in `CROWDSEC_API` and `CROWDSEC_APPSEC_URL` because Docker forwards an undotted name to the host’s DNS servers while the container is stopped, making each request wait for the reply.

CrowdSec automatically enables `bw-syslog` and reads the access and error logs from `bw-logs` in read-only mode. BunkerWeb applies CrowdSec decisions over the internal network. No CrowdSec ports are published.

Re-running the installer keeps the choices and bouncer key in `.env` (0600). Older stacks stay off until you opt in. `--no-crowdsec` removes the managed container once the updated stack is ready and keeps the volumes and key. To stop log collection too, add `--no-syslog`.

#### Redis and networking with Docker Compose

Full stacks bundle Redis by default. Use `--redis-flavor valkey` for Valkey, `--redis-maxmemory` to change the 256 MB limit and `--redis-maxmemory-policy` to change `volatile-lru`. Redis and Valkey keep separate volumes. Switching preserves the previous volume without migrating data.

Use `--redis-host HOST` with the connection options below for an external server. Prefer `BW_REDIS_PASSWORD` over a command-line password. Supply credentials and TLS options again when changing hosts. Use `--no-redis` to disable Redis or `--redis` to return to a bundled service. The installer saves these choices in `.env` (0600).

New managers publish TCP 6379 by default only if the primary IPv4 address is private. Otherwise, unattended installs skip Redis by default and reject requests for bundled Redis without `--redis-bind IP`. To use bundled Redis, pass `--redis-bind IP` or enter an address reachable by workers at the prompt. The installer generates a mandatory password. **Allow only trusted workers on a private network. Redis traffic is unencrypted.** Existing managers keep their private service until you pass a Redis option. With `--scheduler-only`, Redis stays private and remote workers cannot reach it by service name.

On full and worker stacks, `--dns-resolvers "IP1 IP2"` sets upstream IPv4 addresses for the BunkerWeb container. Docker keeps `127.0.0.11` for service discovery. Use `--dns-resolvers default` to reset.

Use `--api-https` on a full stack or on both manager and workers. Workers publish TCP 5443 instead of 5000. For a custom `--api-port`, include that port in the manager's `--instances` list, for example `worker.example.org:6500`. Restrict access to the manager. The internal API can use HTTP during certificate setup. Use `--no-api-https` to return to HTTP.

#### Web UI and API with Docker Compose

On a full stack, including `--autoconf`, `--api` adds `bw-api` on `127.0.0.1:8888` with the shared database. Use `--api-listen-ip` and `--api-listen-port` (alias `--fastapi-port`) to change the host endpoint. `--no-api` removes the managed container after readiness and retains its volume and credentials. If startup times out, check the port and retry. A Docker manager cannot add this service.

Full stacks proxy the Web UI over internal HTTP by default. `--no-wizard` clears `UI_HOST` and disables the default setup proxy. Without an existing UI service, use `--enable-wizard` or `--ui-direct` to regain access. Direct mode publishes HTTP on `127.0.0.1:7000` and moves the container listener to 7001 so old proxies to `bw-ui:7000` stop working. Review custom routes. Use `--ui-reverse-proxy` to switch back. Change the host endpoint with `--ui-listen-ip` and `--ui-listen-port` (alias `--ui-port`).

Manager and UI-only stacks accept the UI listener options. API-only stacks accept the API listener options. All three still publish on all interfaces by default. Restrict HTTP access to trusted clients. Docker rejects `--ui-https-selfsigned` because the temporary startup server uses HTTP. Use a TLS proxy for remote access.

Docker saves these choices in `.env` (0600) and defaults to creating an admin. `--no-ui-admin` omits credentials and leaves existing accounts intact. To resume provisioning, supply `--ui-admin-user` and preferably `BW_UI_ADMIN_PASSWORD`. **If the database has no admin, anyone who reaches the UI can claim the first account.** Restrict access before starting. Disabling the setup proxy does not remove the application's `/setup` route.

#### Database with Docker Compose

For **Full Docker** installations (`--docker --full`, with or without `--autoconf`, and `--docker --manager`), choose the database with `--database`. The interactive installer asks the same question and preselects `mariadb`.

| Value                | Database                                                                                              |
| -------------------- | ----------------------------------------------------------------------------------------------------- |
| `mariadb` (default)  | MariaDB in a bundled `bw-db` container.                                                               |
| `mysql`              | MySQL in a bundled `bw-db` container.                                                                 |
| `postgresql`         | PostgreSQL in a bundled `bw-db` container.                                                            |
| `external`           | No database container. BunkerWeb connects to a server you already run, see the example below.         |

```bash
# Bundled PostgreSQL container
sudo ./install-bunkerweb.sh --docker --yes --database postgresql

# Existing external server
sudo ./install-bunkerweb.sh --docker --yes --database external \
    --db-engine mariadb --db-host db.example.com --db-password 'YourStrongDbPassword'
```

With a bundled engine, `--db-password` sets the password of the `bunkerweb` user (8+ characters from letters, digits and `. _ ~ -`); a random one is generated when you omit it. The `--db-*` connection options and `--database-uri` only apply to `--database external`. `--database-uri` on its own also selects `external`. The installer never probes the external server from the host, so `--db-skip-probe` has no effect.

`--database none` (SQLite) is refused with `--docker`: the scheduler, the Web UI and autoconf run in separate containers and need one database server they all reach.

Re-running the script on an existing stack keeps its database engine, and a stack created before this choice existed is read as MariaDB. Asking for another engine stops the script before it changes anything, because the data is not migrated. A re-run that gives another `--database-uri`, or a complete `--db-engine`, `--db-host` and `--db-password`, replaces the stored `DATABASE_URI` and recreates the services that use it, without pulling an image. A partial set of connection options is refused.

A fresh install of a bundled database is refused when a volume named `<project>_bw-data` already exists, where `<project>` is the Compose project name taken from the lowercased name of the compose directory: an earlier stack of that name left it behind, and the new database would mount its data. Install from a directory with another name, or, once the old data is no longer needed, remove the volume yourself with `docker volume rm <project>_bw-data`. The check also applies when the directory holds a `.env` that this script did not write. The script gives every Compose call the project name of the stack (the `COMPOSE_PROJECT_NAME` of its `.env`, else the directory name), so a `COMPOSE_PROJECT_NAME` exported in your shell is ignored and reported, unless it names the project the existing stack runs under: the script then stops without changing anything, and you record that name in the `COMPOSE_PROJECT_NAME=` line of the `.env`. Every variable the `.env` defines also wins over the same variable exported in your shell, except the six Docker client settings (`DOCKER_HOST`, `DOCKER_CONTEXT`, `DOCKER_CONFIG`, `DOCKER_TLS`, `DOCKER_TLS_VERIFY`, `DOCKER_CERT_PATH`), which the script and Compose both read from your shell: unset the others before you run `docker compose` by hand in that directory.

The scheduler waits for the bundled database: `bw-db` has a healthcheck and `bw-scheduler` starts only once it is healthy (`depends_on` with `condition: service_healthy`), so the first boot no longer logs `Can't connect to database ... retrying` warnings. A stack generated by an earlier version gets both on its next run, and `bw-db` is recreated on its data volume, unless you edited `docker-compose.yml` (an edited file is kept as it is). Before it rewrites them, every run copies `.env` and `docker-compose.yml` to `.env.bak.<timestamp>` and `docker-compose.yml.bak.<timestamp>` (mode `0600`). `.env.bak.<timestamp>` still holds the previous `DATABASE_URI` and passwords, so remove it with `shred -u` once the new configuration works.

#### Command-Line Options

For non-interactive or automated setups, the script can be controlled with command-line flags:

**General Options:**

| Option                  | Description                                                                                                                                                                              |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `-v, --version VERSION` | Specifies the BunkerWeb version to install (e.g., `1.6.20`).                                                                                                                         |
| `-w, --enable-wizard`   | Enables the setup wizard.                                                                                                                                                                |
| `-n, --no-wizard`       | Disables the setup wizard.                                                                                                                                                               |
| `-y, --yes`             | Runs in non-interactive mode using default answers for all prompts.                                                                                                                      |
| `--tui`                 | Require a TUI (downloaded gum or existing whiptail) and abort if no TUI tier can render.                                                                                                 |
| `--no-tui`              | Disable all TUI tiers and use the legacy plain-text prompts. Equivalent to `BW_INSTALL_TUI=no`.                                                                                          |
| `-f, --force`           | Forces the installation to proceed even on an unsupported OS version.                                                                                                                    |
| `--force-type-change`   | Allow `--<type>` to differ from the detected install type on upgrade (intentional HA migrations only).                                                                                   |
| `-q, --quiet`           | Silent installation (suppress output; implies `--yes`).                                                                                                                                  |
| `--api`, `--enable-api` | (`--docker --full` → `bw-api`) Enables the API (FastAPI) systemd service (disabled by default).                                                                                                                         |
| `--no-api`              | Explicitly disables the API service.                                                                                                                                                     |
| `--server-ip IP\|FQDN`  | Host printed in the post-install URLs: an IPv4 address or a host name (1-253 characters of `A-Z a-z 0-9 . -`). Anything else is ignored with a warning and the address is auto-detected. |
| `--epel`                | Install `epel-release` on RHEL-family distributions if it is missing.                                                                                                                    |
| `--no-epel`             | Do not install `epel-release` on RHEL-family distributions.                                                                                                                              |
| `--restart-install`     | Discard any saved state from an interrupted run and start fresh.                                                                                                                         |
| `-h, --help`            | Displays the help message with all available options.                                                                                                                                    |
| `--dry-run`             | Show what would be installed without doing it.                                                                                                                                           |

When a saved state from an interrupted fresh installation exists, the script resumes from it and keeps the saved settings. Options you pass again with a different value are listed first: an interactive run shows them before the Resume / Start over / Cancel menu (Resume keeps the saved values, Start over uses the new ones), and an unattended run (`--yes`, `--quiet`) stops with exit code 1 before anything is installed and keeps the saved state. Rerun without those options to resume with the saved values, or add `--restart-install` to start over with the new ones. Passwords, keys and tokens are hidden in this list: only the option name is shown (the installer still prints the credentials it generated in its final summary). To resume with the saved settings when a `BW_*` password variable (`BW_DB_PASSWORD`, `BW_UI_ADMIN_PASSWORD`, `BW_REDIS_PASSWORD`) conflicts, unset it before rerunning.

**Installation Types:**

| Option             | Description                                                              |
| ------------------ | ------------------------------------------------------------------------ |
| `--full`           | Full stack installation (BunkerWeb, Scheduler, UI). This is the default. |
| `--manager`        | Installs the Scheduler and UI to manage remote workers.                  |
| `--worker`         | Installs only the BunkerWeb instance.                                    |
| `--scheduler-only` | Installs only the Scheduler component.                                   |
| `--ui-only`        | Installs only the Web UI component.                                      |
| `--api-only`       | Installs only the API service (port 8888).                               |

**Security Integrations:**

| Option                  | Description                                                         |
| ----------------------- | ------------------------------------------------------------------- |
| `--crowdsec`            | Install and configure CrowdSec security engine.                     |
| `--no-crowdsec`         | Skip CrowdSec installation.                                         |
| `--crowdsec-appsec`     | Install CrowdSec with AppSec component (includes WAF capabilities). |
| `--redis`               | Install and configure Redis locally.                                |
| `--no-redis`            | Skip Redis integration.                                             |
| `--redis-flavor FLAVOR` | Local install flavor: `redis` (default) or `valkey`.                |

**Advanced Options:**

| Option                            | Description                                                                                                                 |
| --------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| `--instances "IP1 IP2"`           | Space-separated list of BunkerWeb instances (optional for manager/scheduler modes; you can add workers later).              |
| `--manager-ip IPs`                | (Linux) Manager/Scheduler IPs to whitelist (required for worker in non-interactive mode). A manager uses only the first IPv4 given. |
| `--dns-resolvers "IP1 IP2"`       | (Linux) Custom DNS resolver IPs (for full, manager, or worker installations).                                                       |
| `--api-https`                     | Enable HTTPS for internal API communication (default: HTTP only).                                                           |
| `--backup-dir PATH`               | Directory to store automatic backup before upgrade.                                                                         |
| `--no-auto-backup`                | Skip automatic backup (you MUST have done it manually).                                                                     |
| `--redis-host HOST`               | Redis host for an existing Redis/Valkey server.                                                                             |
| `--redis-port PORT`               | Redis port for an existing Redis/Valkey server.                                                                             |
| `--redis-database DB`             | Redis database number.                                                                                                      |
| `--redis-username USER`           | Redis username (Redis 6+).                                                                                                  |
| `--redis-password PASS`           | Redis password.                                                                                                             |
| `--redis-bind IP`                 | (Linux) Redis/Valkey bind address for a local Manager install (default prompt: `0.0.0.0`).                                          |
| `--redis-no-password`             | (Linux) Skip the auto-generated `requirepass` when binding Redis/Valkey beyond loopback.                                            |
| `--redis-maxmemory MB`            | Memory cap in MB; `0` or `unlimited` keeps the distribution default.                                                        |
| `--redis-maxmemory-policy POLICY` | Eviction policy for local Redis/Valkey (default: `volatile-lru`).                                                           |
| `--redis-ssl`                     | Enable SSL/TLS for Redis connection.                                                                                        |
| `--redis-no-ssl`                  | Disable SSL/TLS for Redis connection.                                                                                       |
| `--redis-ssl-verify`              | Verify Redis SSL certificate.                                                                                               |
| `--redis-no-ssl-verify`           | Do not verify Redis SSL certificate.                                                                                        |

**Database Options (`--full` / `--manager` only):**

This table describes host installs. With `--docker`, see [Database with Docker Compose](#database-with-docker-compose).

| Option               | Description                                                                                                                                                                          |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `--database ENGINE`  | Strategy: `mariadb` or `postgresql` (auto-install locally), `external` (use an existing remote DB), `none` (SQLite).                                                                 |
| `--db-engine ENGINE` | External-DB engine: `mariadb`, `mysql`, or `postgresql`. Implies `--database external` when set on its own.                                                                          |
| `--db-host HOST`     | External DB host (FQDN or IP).                                                                                                                                                       |
| `--db-port PORT`     | External DB TCP port (defaults: 3306 for `mariadb`/`mysql`, 5432 for `postgresql`).                                                                                                  |
| `--db-name NAME`     | Database name (default: `bw_db`).                                                                                                                                                    |
| `--db-user USER`     | Database user (default: `bunkerweb`).                                                                                                                                                |
| `--db-password PASS` | Database password — required for `--database external`. Rules: 8+ chars, no quotes/backslash/backtick.                                                                               |
| `--db-ssl`           | Use SSL/TLS for the external DB connection.                                                                                                                                          |
| `--db-no-ssl`        | Do not use SSL/TLS for the external DB connection.                                                                                                                                   |
| `--db-ssl-verify`    | Verify the external DB server certificate.                                                                                                                                           |
| `--db-no-ssl-verify` | Use SSL but skip certificate verification.                                                                                                                                           |
| `--db-skip-probe`    | Do not probe external DB connectivity from this host. Useful when the engine client is not installed locally, or when the DB is only reachable from the scheduler's network segment. |

**Linux · Web UI Admin User (`--full` / `--manager` / `--ui-only` only):**

When no UI admin flag is provided, the interactive installer offers a Web UI admin-user prompt for UI-bearing install types. The default answer flips based on wizard state: **Yes** when the wizard is disabled (manager mode always; other modes when `--no-wizard` is passed) because otherwise the UI has no initial login. **No** when the wizard is enabled because the wizard collects the admin user on first boot. Operators can still opt in to pre-create the admin even with the wizard enabled, which skips the wizard's admin step.

| Option                     | Description                                                                                                                                                                         |
| -------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--ui-admin-user NAME`     | Pre-create the first Web UI admin user with this name (skips the setup wizard for the admin step).                                                                                  |
| `--ui-admin-password PASS` | Password for the admin user. Implies admin creation; the username defaults to `admin` if omitted. Auto-generated when omitted. Rules: 8+ chars, lower/upper/digit/special.          |
| `--no-ui-admin`            | Skip the admin-user creation prompt entirely. If the wizard is disabled, the UI remains without an initial login until credentials are configured another way.                      |
| `--ui-https-selfsigned`    | (`--manager`, or `--full` with `--ui-direct`) Generate a self-signed cert and enable HTTPS on the Web UI listener. Enabled by default for `--full --ui-direct` in interactive mode. |
| `--no-ui-https-selfsigned` | (`--manager`, or `--full` with `--ui-direct`) Disable self-signed HTTPS on the Web UI listener.                                                                                     |

**Linux · Web UI and API Listeners:**

| Option                | Description                                                                                                                                       |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--ui-direct`         | (`--full` only) Expose the Web UI directly on its own port instead of behind BunkerWeb. Disables the wizard. `--no-ui-reverse-proxy` is an alias. |
| `--ui-reverse-proxy`  | (`--full` only) Keep the Web UI behind BunkerWeb (default).                                                                                       |
| `--ui-listen-ip IP`   | (`--full` with `--ui-direct`) IPv4 address the Web UI binds to (default: the primary IP).                                                         |
| `--ui-listen-port N`  | (`--full` with `--ui-direct`) TCP port of the Web UI (default: `7000`).                                                                           |
| `--api-listen-ip IP`  | (`--full` or `--api-only`) IPv4 address the API service binds to (default: `127.0.0.1`; set a reachable IP to expose it).                         |
| `--api-listen-port N` | (`--full` or `--api-only`) TCP port of the API service (default: `8888`).                                                                         |

**Docker Options (with `--docker`):**

Combine `--docker` with an install type, for example `--docker --manager`. Re-running the script in a directory that already holds a stack it generated upgrades that stack in place.

| Option                    | Description                                                                                                  |
| ------------------------- | ------------------------------------------------------------------------------------------------------------ |
| `--docker`                | Deploy a Docker Compose stack instead of installing host packages.                                           |
| `--autoconf`              | Add the autoconf integration (`--full` only).                                                                |
| `--no-autoconf`           | Do not add the autoconf integration (default).                                                               |
| `--image-tag TAG`         | Docker image tag (default: derived from `--version`).                                                        |
| `--compose-dir PATH`      | Directory for `docker-compose.yml` and `.env` (default: current directory).                                  |
| `--syslog`, `--no-syslog` | (`--full` only) Collect or skip the local Web UI logs, see above.                                            |
| `--overwrite-compose`     | Back up and overwrite existing Compose files without prompting.                                              |
| `--install-docker`        | Install Docker with the official convenience script if it is missing.                                        |
| `--no-pull`               | Skip `docker compose pull` before starting the stack.                                                        |
| `--docker-wait-timeout N` | Seconds to wait for the stack to become ready (default: `600`).                                              |
| `--http-port N`           | Host HTTP port (default: `80`).                                                                              |
| `--https-port N`          | Host HTTPS/QUIC port (default: `443`).                                                                       |
| `--api-port N`            | Host port of the internal worker API (default `5000`, or `5443` with `--api-https`). |
| `--ui-port N`             | Host Web UI port (default: `7000`).                                                                          |
| `--fastapi-port N`        | Host port of the API service (default: `8888`).                                                              |
| `--api-token TOKEN`       | Shared API token, the same on every host. Required for non-interactive manager, worker and scheduler stacks. |
| `--database ENGINE`       | (`--full` and `--manager`) `mariadb` (default), `mysql`, `postgresql` or `external`, see above. `none` is refused. |
| `--database-uri URI`      | External `DATABASE_URI`. Required for non-interactive scheduler, Web UI and API stacks. With `--full` or `--manager`, it implies `--database external`. |
| `--db-*`                  | (`--full` and `--manager`) Connection options of `--database external`, see the Database Options table. With a bundled engine only `--db-password` applies. |

The port flags let you run several stacks on one host.

**Secrets via environment:**

Instead of passing a secret on the command line, where `ps` and `set -x` traces can show it, export it before running the script. The matching flag wins when both are given.

| Variable               | Same as               |
| ---------------------- | --------------------- |
| `BW_DB_PASSWORD`       | `--db-password`       |
| `BW_UI_ADMIN_PASSWORD` | `--ui-admin-password` |
| `BW_REDIS_PASSWORD`    | `--redis-password`    |
| `BW_API_TOKEN`         | `--api-token`         |
| `BW_DATABASE_URI`      | `--database-uri`      |

!!! warning "External database notes"

    - `--database external` requires `--db-engine`, `--db-host`, and `--db-password` in non-interactive mode. `--db-name` and `--db-user` have defaults.
    - For production, always pair `--db-ssl` with `--db-ssl-verify`. `--db-no-ssl-verify` accepts unauthenticated certificates and leaves the channel open to active MitM.
    - The installer probes connectivity once the DSN is built. If the engine client (`mariadb` / `mysql` / `psql`) is not installed locally, it warns and skips the probe. If the probe runs and fails, interactive mode asks whether to write the DSN anyway; non-interactive mode aborts unless `--db-skip-probe` is set.
    - Replace `YourStrongDbPassword` / `YourStrongUiPassw0rd!` in the examples below with values from a secrets manager before running the command.

**Example Usage:**

```bash
# Run in interactive mode (recommended for most users)
sudo ./install-bunkerweb.sh

# Non-interactive installation with defaults (full stack, wizard enabled)
sudo ./install-bunkerweb.sh --yes

# Install a Worker node interactively without the setup wizard
sudo ./install-bunkerweb.sh --worker --no-wizard

# Install a specific version
sudo ./install-bunkerweb.sh --version 1.6.21~rc1

# Manager setup with remote worker instances (optional at install time)
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11"

# Manager with HTTPS internal API communication
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11" --api-https

# Worker with custom DNS resolvers and HTTPS internal API
sudo ./install-bunkerweb.sh --worker --dns-resolvers "1.1.1.1 1.0.0.1" --api-https

# Full installation with CrowdSec and AppSec
sudo ./install-bunkerweb.sh --crowdsec-appsec

# Manager installation with CrowdSec enabled from the CLI
sudo ./install-bunkerweb.sh --manager --crowdsec

# Full installation using an existing Redis server
sudo ./install-bunkerweb.sh --redis-host redis.example.com --redis-password "your-strong-password"

# Full installation against an existing external MariaDB
sudo ./install-bunkerweb.sh --yes --no-wizard \
    --database external --db-engine mariadb \
    --db-host mariadb.example.com --db-port 3306 \
    --db-name bw_db --db-user bunkerweb --db-password 'YourStrongDbPassword' \
    --db-ssl --db-ssl-verify \
    --ui-admin-user admin --ui-admin-password 'YourStrongUiPassw0rd!'

# Full installation against an existing external PostgreSQL
sudo ./install-bunkerweb.sh --yes --no-wizard \
    --database external --db-engine postgresql \
    --db-host pg.example.com --db-port 5432 \
    --db-name bw_db --db-user bunkerweb --db-password 'YourStrongDbPassword' \
    --ui-admin-user admin --ui-admin-password 'YourStrongUiPassw0rd!'

# Pre-create the admin user on a full install (random password printed at the end)
sudo ./install-bunkerweb.sh --no-wizard --ui-admin-user admin

# Silent non-interactive installation
sudo ./install-bunkerweb.sh --quiet --yes

# Preview installation without executing
sudo ./install-bunkerweb.sh --dry-run

# Enable the API during easy install (non-interactive)
sudo ./install-bunkerweb.sh --yes --api

# Error: CrowdSec cannot be used with worker, scheduler-only, ui-only, or api-only installations
# sudo ./install-bunkerweb.sh --worker --crowdsec  # This will fail

# Error: API service not available for worker installations
# sudo ./install-bunkerweb.sh --worker --api  # This will fail

# Manager non-interactive install without initial workers (the installer warns; add workers later)
sudo ./install-bunkerweb.sh --manager --yes

# Install API-only mode
sudo ./install-bunkerweb.sh --api-only

# Manager with API service enabled
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11" --api
```

!!! warning "Important Notes on Option Compatibility"

    **CrowdSec Limitations:**

    - With Docker, `--crowdsec`, `--crowdsec-appsec` and `--no-crowdsec` require `--full` (default).
    - On Linux, use `--full` or enable CrowdSec on `--manager` with CLI flags.
    - They cannot be used with `--worker`, `--scheduler-only`, `--ui-only`, or `--api-only` installations

    **Redis Limitations:**

    - Redis options (`--redis`, `--redis-*`) are only compatible with `--full` (default) and `--manager` installation types
    - They cannot be used with `--worker`, `--scheduler-only`, `--ui-only`, or `--api-only` installations

    **API Service Availability:**

    - The external API service (port 8888) is available for `--full` and `--manager` (Linux) installation types
    - It is not available for `--worker`, `--scheduler-only`, or `--ui-only` installations
    - Use `--api-only` for a dedicated API service installation

    **Instances Requirements:**

    - The `--instances` option is only valid with `--manager` and `--scheduler-only` installation types
    - The list is optional during install; if it is empty, the installer warns and you can add workers later
    - Format: `--instances "192.168.1.10 192.168.1.11 192.168.1.12"`

    **Interactive vs Non-Interactive:**

    - Interactive mode (default) will prompt for missing required values
    - Non-interactive mode (`--yes`) still requires values that cannot be safely defaulted, such as `--manager-ip` for Worker installs and the minimum external database fields (`--db-engine`, `--db-host`, and `--db-password`)

#### CrowdSec Integration with the Script {#crowdsec-integration-with-the-script}

If you opt to install CrowdSec during the interactive setup or with the CLI flags, the script fully automates its integration with BunkerWeb:

- It adds the official CrowdSec repository and installs the agent.
- It creates a new acquisition file to make CrowdSec parse BunkerWeb's logs (`access.log`, `error.log`, and `modsec_audit.log`).
- It installs essential collections (`bunkerity/bunkerweb`) and parsers (`crowdsecurity/geoip-enrich`).
- It registers a bouncer for BunkerWeb and automatically configures the API key in `/etc/bunkerweb/variables.env`.
- If you also select the **AppSec Component**, it installs the `appsec-virtual-patching` and `appsec-generic-rules` collections and configures the AppSec endpoint for BunkerWeb.

This provides a seamless, out-of-the-box integration for powerful intrusion prevention.

#### RHEL considerations

!!! warning "External database support on RHEL-based systems"
    If you plan to use an external database (recommended for production), you must install the appropriate database client package:

    ```bash
    # For MariaDB
    sudo dnf install mariadb

    # For MySQL
    sudo dnf install mysql

    # For PostgreSQL
    sudo dnf install postgresql
    ```

    This is required for the BunkerWeb Scheduler to connect to your external database.

#### Debian/Ubuntu PostgreSQL backups {#debian-ubuntu-postgresql-backups}

!!! warning "PostgreSQL client major version"
    Debian 12 (Bookworm) ships PostgreSQL client 15; Debian 13 (Trixie), 17; Ubuntu 22.04 (Jammy), 14; Ubuntu 24.04 (Noble), 16; Ubuntu 26.04 (Resolute), 18. If your external PostgreSQL server has a newer major version, scheduled backups and `bwcli plugin backup save` fail with `server version mismatch` from `pg_dump`. Install the matching `postgresql-client-<N>` manually from the [official PGDG repository for Debian](https://www.postgresql.org/download/linux/debian/) or [Ubuntu](https://www.postgresql.org/download/linux/ubuntu/) on the host running the Scheduler or the backup command. Set `PG_MAJOR` below to your server's major version (`18` is an example); these commands install only the client, not a database server.

    ```bash
    sudo apt install curl ca-certificates
    sudo install -d /usr/share/postgresql-common/pgdg
    sudo curl -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc --fail https://www.postgresql.org/media/keys/ACCC4CF8.asc
    . /etc/os-release
    sudo tee /etc/apt/sources.list.d/pgdg.sources > /dev/null <<EOF
    Types: deb
    URIs: https://apt.postgresql.org/pub/repos/apt
    Suites: ${VERSION_CODENAME}-pgdg
    Architectures: $(dpkg --print-architecture)
    Components: main
    Signed-By: /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc
    EOF
    sudo apt update
    PG_MAJOR=18
    sudo apt install "postgresql-client-${PG_MAJOR}"
    pg_dump --version
    ```

    Check that `pg_dump --version` reports the matching client before running backups. The installer only displays this warning; it does not configure PGDG or install a newer client.

#### After installation

Once installation is complete, the script provides mode-specific next steps to help you get started with your BunkerWeb deployment.

**Installation Modes Overview:**

| Mode           | Components                 | Ports                                                                                                                     | Configuration Files                                                                                                         |
| -------------- | -------------------------- | ------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Full Stack     | BunkerWeb + Scheduler + UI | HTTP/HTTPS (80/443), UI (7000, behind BunkerWeb unless `--ui-direct`), Internal API (5000), Optional: External API (8888) | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/scheduler.env`, `/etc/bunkerweb/ui.env`, Optional: `/etc/bunkerweb/api.env` |
| Manager        | Scheduler + UI             | UI (7000, local only by default), Optional: External API (8888); reaches the workers' Internal API on port 5000           | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/scheduler.env`, `/etc/bunkerweb/ui.env`, Optional: `/etc/bunkerweb/api.env` |
| Worker         | BunkerWeb only             | HTTP/HTTPS (80/443), Internal API (5000, restricted to the manager IPs)                                                   | `/etc/bunkerweb/variables.env`                                                                                              |
| Scheduler Only | Scheduler                  | None; reaches the workers' Internal API on port 5000                                                                      | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/scheduler.env`                                                              |
| UI Only        | Web UI                     | UI (7000)                                                                                                                 | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/ui.env`                                                                     |
| API Only       | External API               | API (8888, local only by default)                                                                                         | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/api.env`                                                                    |

**With setup wizard enabled (Full Stack only):**

Until an administrator exists, anyone who reaches `/setup` can create that account: see [how to protect the setup wizard](quickstart-guide.md#protect-the-setup-wizard).

1. Access the setup wizard at: `https://your-server-ip/setup`
2. Follow the guided configuration to set up your first protected service
3. Configure SSL/TLS certificates and other security settings

**Without setup wizard:**

Depending on your installation type:

- **Full Stack**: Edit `/etc/bunkerweb/variables.env` for BunkerWeb settings, then reload the scheduler, which regenerates the configuration and reloads BunkerWeb: `sudo systemctl reload bunkerweb-scheduler`. Restart instead (`sudo systemctl restart bunkerweb bunkerweb-scheduler`) after changing `DATABASE_URI` or a scheduler option such as `HEALTHCHECK_INTERVAL`, `RELOAD_MIN_TIMEOUT` or the scheduler log settings, because the scheduler reads those only at startup.
- **Manager**: If you did not configure a database during install, configure the shared database connection (`DATABASE_URI`) for the Scheduler and Web UI. The Web UI listens on `127.0.0.1:7000` by default; expose it intentionally through a reverse proxy, SSH tunnel, or by changing `LISTEN_ADDR`.
- **Worker**: Edit `/etc/bunkerweb/variables.env` for BunkerWeb settings, then restart: `sudo systemctl restart bunkerweb`
- **Scheduler Only**: Configure `DATABASE_URI` in `/etc/bunkerweb/scheduler.env`, then restart: `sudo systemctl restart bunkerweb-scheduler`
- **UI Only**: Configure `DATABASE_URI` in `/etc/bunkerweb/ui.env`, then restart: `sudo systemctl restart bunkerweb-ui`
- **API Only**: Configure `DATABASE_URI` in `/etc/bunkerweb/api.env`, then restart: `sudo systemctl restart bunkerweb-api`

!!! info "Database Configuration"
    Standalone Manager, Scheduler, UI, and API deployments need a shared database using the `DATABASE_URI` setting. When the easy install script installs or wires a database for Full Stack or Manager mode, it writes `DATABASE_URI` to `/etc/bunkerweb/variables.env`; otherwise set it manually in the service environment files. The format is: `mariadb+pymysql://user:password@host:port/database` (or `postgresql://`, `mysql+pymysql://`, `sqlite:////path/to/db.sqlite`).

### Installation using package manager

On Debian, Ubuntu and RHEL, install **NGINX 1.30.9 before installing BunkerWeb**. Use the prebuilt packages from the [official NGINX repository](https://nginx.org/en/linux_packages.html). Compiling NGINX from source or using packages from different repositories will not work with the official prebuilt packages of BunkerWeb. However, you have the option to build BunkerWeb from source.

=== "Debian Bookworm/Trixie"

    The first step is to add NGINX official repository:

    ```shell
    sudo apt install -y curl gnupg2 ca-certificates lsb-release debian-archive-keyring && \
    curl https://nginx.org/keys/nginx_signing.key | gpg --dearmor \
    | sudo tee /usr/share/keyrings/nginx-archive-keyring.gpg >/dev/null && \
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] \
    http://nginx.org/packages/debian `lsb_release -cs` nginx" \
    | sudo tee /etc/apt/sources.list.d/nginx.list
    ```

    You should now be able to install NGINX 1.30.9:

    ```shell
    sudo apt update && \
    sudo apt install -y --allow-downgrades nginx=1.30.9-1~$(lsb_release -cs)
    ```

    !!! example "Disable the setup wizard"
        If you don't want to use the setup wizard of the web UI when BunkerWeb is installed, export the following variable:

        ```shell
        export UI_WIZARD=no
        ```

    And finally install BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.deb.sh | sudo bash && \
    sudo apt update && \
    sudo -E apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
    ```

    To prevent upgrading NGINX and/or BunkerWeb packages when executing `apt upgrade`, you can use the following command:

    ```shell
    sudo apt-mark hold nginx bunkerweb
    ```

=== "Ubuntu"

    The first step is to add NGINX official repository:

    ```shell
    sudo apt install -y curl gnupg2 ca-certificates lsb-release ubuntu-keyring && \
    curl https://nginx.org/keys/nginx_signing.key | gpg --dearmor \
    | sudo tee /usr/share/keyrings/nginx-archive-keyring.gpg >/dev/null && \
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] \
    http://nginx.org/packages/ubuntu `lsb_release -cs` nginx" \
    | sudo tee /etc/apt/sources.list.d/nginx.list
    ```

    You should now be able to install NGINX 1.30.9:

    ```shell
    sudo apt update && \
    sudo apt install -y --allow-downgrades nginx=1.30.9-1~$(lsb_release -cs)
    ```

    !!! example "Disable the setup wizard"
        If you don't want to use the setup wizard of the web UI when BunkerWeb is installed, export the following variable:

        ```shell
        export UI_WIZARD=no
        ```

    And finally install BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.deb.sh | sudo bash && \
    sudo apt update && \
    sudo -E apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
    ```

    To prevent upgrading NGINX and/or BunkerWeb packages when executing `apt upgrade`, you can use the following command:

    ```shell
    sudo apt-mark hold nginx bunkerweb
    ```

=== "Fedora"

    !!! info "Fedora Update Testing"
        If you can't find the NGINX version listed in the stable repository, you can enable the `updates-testing` repository:

        ```shell
        sudo dnf config-manager setopt updates-testing.enabled=1
        ```

    BunkerWeb packages for Fedora 44 and 45 require NGINX 1.30.9 from Fedora's repositories.

    ```shell
    sudo dnf install -y --allowerasing nginx-1.30.9
    ```

    !!! example "Disable the setup wizard"
        If you don't want to use the setup wizard of the web UI when BunkerWeb is installed, export the following variable:

        ```shell
        export UI_WIZARD=no
        ```

    And finally install BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.rpm.sh | sudo bash && \
	sudo dnf makecache && \
	sudo -E dnf install -y --allowerasing bunkerweb-1.6.21~rc1
    ```

    To prevent upgrading NGINX and/or BunkerWeb packages when executing `dnf upgrade`, you can use the following command:

    ```shell
    sudo dnf versionlock add nginx && \
    sudo dnf versionlock add bunkerweb
    ```

=== "RedHat"

    The first step is to add NGINX official repository. Create the following file at `/etc/yum.repos.d/nginx.repo`:

    ```conf
    [nginx-stable]
    name=nginx stable repo
    baseurl=http://nginx.org/packages/centos/$releasever/$basearch/
    gpgcheck=1
    enabled=1
    gpgkey=https://nginx.org/keys/nginx_signing.key
    module_hotfixes=true

    [nginx-mainline]
    name=nginx mainline repo
    baseurl=http://nginx.org/packages/mainline/centos/$releasever/$basearch/
    gpgcheck=1
    enabled=0
    gpgkey=https://nginx.org/keys/nginx_signing.key
    module_hotfixes=true
    ```

    You should now be able to install NGINX 1.30.9:

    ```shell
    sudo dnf install --allowerasing nginx-1.30.9
    ```

    The `bunkerweb` package depends on `ssdeep-libs`, which is only available from the EPEL repository, so enable it first:

    ```shell
    sudo dnf install -y epel-release
    ```

    On Red Hat Enterprise Linux itself, `epel-release` is not in the default repositories: install the EPEL release package as described in the [EPEL documentation](https://docs.fedoraproject.org/en-US/epel/getting-started/).

    !!! example "Disable the setup wizard"
        If you don't want to use the setup wizard of the web UI when BunkerWeb is installed, export the following variable:

        ```shell
        export UI_WIZARD=no
        ```

    And finally install BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.rpm.sh | sudo bash && \
    sudo dnf makecache && \
    sudo -E dnf install -y --allowerasing bunkerweb-1.6.21~rc1
    ```

    To prevent upgrading NGINX and/or BunkerWeb packages when executing `dnf upgrade`, you can use the following command, which first installs the `versionlock` plugin of `dnf`:

    ```shell
    sudo dnf install -y python3-dnf-plugin-versionlock && \
    sudo dnf versionlock add nginx && \
    sudo dnf versionlock add bunkerweb
    ```

### Configuration and service

Manual configuration of BunkerWeb is done by editing the `/etc/bunkerweb/variables.env` file:

```conf
MY_SETTING_1=value1
MY_SETTING_2=value2
...
```

When installed, BunkerWeb comes with three services `bunkerweb`, `bunkerweb-scheduler` and `bunkerweb-ui` that you can manage using `systemctl`.

If you manually edit the BunkerWeb configuration using `/etc/bunkerweb/variables.env` a reload of the `bunkerweb-scheduler` service (`sudo systemctl reload bunkerweb-scheduler`) will be enough to generate and reload the configuration without any downtime; a restart also works. But depending on the case (such as changing listening ports) you might need to restart the `bunkerweb` service.

The `bunkerweb` service's entrypoint also reads the following variable directly, outside the normal settings flow:

| Setting                  | Description                                                                                                                                                                                                             | Accepted values | Default |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------- | ------- |
| `KEEP_CONFIG_ON_RESTART` | Keep the previously generated configuration on restart of the `bunkerweb` service instead of rendering the loading configuration. With `yes`, the instance keeps enforcing its preserved configuration while it asks the scheduler for the latest one. If the preserved configuration fails to start, the instance falls back to the loading configuration until the scheduler pushes the latest one. Read from the environment or `/etc/bunkerweb/variables.env`, never from the database. | `yes` or `no`   | `no`    |

### Configuration management (Ansible, Puppet)

There is no official Ansible role or Puppet module for BunkerWeb, and the former `bunkerity/bunkerweb-ansible` role is archived and no longer maintained. The examples below were tested with ansible-core 2.16 and 2.14 and OpenVox (Puppet) 8 on Ubuntu 24.04 and Rocky Linux 9, with the default SQLite database. Treat them as a starting point and adapt them to your environment.

They assume the NGINX and BunkerWeb package repositories are already set up as in [Installation using package manager](#installation-using-package-manager), with EPEL on the RHEL family. Ansible's `apt` module also needs `python3-apt` on Debian and Ubuntu targets.

Whatever tool you use, the automation must:

- **Install NGINX and BunkerWeb in one transaction.** The `bunkerweb` package requires an exact NGINX version, so two separate installs fail on an upgrade while the packages are held.
- **Hold both packages, and hold them again after each upgrade.** apt drops the hold on a held package that it upgrades. On the RHEL family, the examples own every lock entry of exactly `nginx` and `bunkerweb`, whatever its form (for example `nginx-1.*` or `nginx-[12].*`), rewrite them to the installed versions on every run, and leave locks on other packages alone. The examples edit the list file the plugin is configured to use (`locklist` in `/etc/dnf/plugins/versionlock.conf`). Apply the hold after the install step on every run.
- **Set `UI_WIZARD=no` in the environment of the install**, to skip the setup wizard.
- **Write `/etc/bunkerweb/variables.env` after the package**, as the whole file, owned by `root:nginx` with mode `0660`. The package's install script resets the ownership of `/etc/bunkerweb` and creates a placeholder file, which yours replaces.
- **Apply changes by restarting only `bunkerweb-scheduler`, as the examples do.** The scheduler reads `variables.env` when it starts, so this applies the settings the scheduler handles, including those it reads only at startup such as `DATABASE_URI`, which a reload does not. NGINX keeps serving during the restart and the scheduler reloads it. The exceptions described in [Configuration and service](#configuration-and-service), changing listening ports and `KEEP_CONFIG_ON_RESTART`, still need a restart of `bunkerweb`, which the examples do not do. A restart right after a fresh install can take about 40 seconds (the log shows `Timeout while waiting scheduler to stop`), which is expected.

After a successful restart, the examples record the SHA-256 of the applied file in `/var/lib/bunkerweb-cm/variables.env.sha256` (the examples create `/var/lib/bunkerweb-cm` as `root:root 0700` and enforce that on every run) and restart whenever `variables.env` no longer matches it or the file is missing, so a run that stopped half way is finished by the next run. Deleting that file forces one restart on the next run. The restart also happens when that file is not a regular file owned by root. The examples never restart `bunkerweb`, so a change of listening ports still needs that restart by hand. On a clean rerun, Ansible reports `changed=0` and Puppet exits 0 (with `--detailed-exitcodes`, 2 means it changed something).

=== "Ansible"

    ```yaml
    # BunkerWeb Linux packages: install, hold, configure. Run: ansible-playbook bunkerweb.yml
    # Assumes the nginx.org and BunkerWeb repositories (and epel-release on RHEL family) are already set up.
    - hosts: all
      become: true
      vars:
        nginx_version: "1.30.9"
        bunkerweb_version: "1.6.21~rc1"
        bunkerweb_settings: # the whole /etc/bunkerweb/variables.env
          MULTISITE: "yes"
          SERVER_NAME: ""
          HTTP_PORT: "80"
          HTTPS_PORT: "443"
          API_LISTEN_IP: "127.0.0.1"
          DNS_RESOLVERS: "86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1"
      tasks:
        # BunkerWeb depends on an exact nginx version: install both in ONE transaction, even when they are held.
        - name: Install nginx and BunkerWeb (Debian family)
          ansible.builtin.apt:
            name: ["nginx={{ nginx_version }}-1~{{ ansible_facts['distribution_release'] }}", "bunkerweb={{ bunkerweb_version }}"]
            allow_downgrade: true
            allow_change_held_packages: true
          environment: { UI_WIZARD: "no" } # skips the setup wizard
          when: ansible_facts['os_family'] == 'Debian'
        - name: Hold both packages (Debian family)
          ansible.builtin.dpkg_selections: { name: "{{ item }}", selection: hold }
          loop: [nginx, bunkerweb]
          when: ansible_facts['os_family'] == 'Debian'

        - name: Install nginx and BunkerWeb (RHEL family)
          ansible.builtin.dnf:
            name: [python3-dnf-plugin-versionlock, "nginx-{{ nginx_version }}", "bunkerweb-{{ bunkerweb_version }}"]
            allowerasing: true
            allow_downgrade: true
            disable_plugin: [versionlock] # an existing lock would block the version change
          environment: { UI_WIZARD: "no" }
          when: ansible_facts['os_family'] == 'RedHat'
        - name: Lock exactly nginx and BunkerWeb at the installed versions (RHEL family)
          ansible.builtin.shell: |
            set -e
            # The versionlock list: the "locklist" setting of the [main] section, read as an INI parser reads it (a missing one fails the run).
            lockfile=$(python3 -c 'import configparser as c,sys;p=c.ConfigParser(strict=False,interpolation=None,delimiters="=");p.read_file(open(sys.argv[1]));print(p.get("main","locklist"))' /etc/dnf/plugins/versionlock.conf)
            [ "${lockfile#/}" != "$lockfile" ] || { echo "versionlock: locklist must be an absolute path, got: $lockfile" >&2; exit 1; }
            lockfile=$(readlink -f "$lockfile") # edit the real file, never a symlink to it
            [ -f "$lockfile" ] || { echo "versionlock: $lockfile is not a regular file" >&2; exit 1; }
            for pass in 1 2; do
              installed=$(rpm -q --qf '%{NAME}-%{EPOCHNUM}:%{VERSION}-%{RELEASE}.*\n' nginx bunkerweb)
              list=$(dnf versionlock list)
              # these two packages in any form, not nginx-module-*; grep status 1 is "no match", anything else fails the run
              locked=$(printf '%s\n' "$list" | grep -E '^!?(nginx|bunkerweb)([^-A-Za-z0-9_]|-[^A-Za-z]|$)' || [ $? = 1 ])
              [ "$(printf '%s\n' "$locked" | sort)" = "$(printf '%s\n' "$installed" | sort)" ] && exit 0
              [ $pass = 2 ] && { echo "versionlock entries left: $locked" >&2; exit 1; }
              # Build the complete new list in a copy (same directory, owner, mode and SELinux context), then publish it with one
              # rename: a read error leaves the list untouched, and the packages are never unlocked. The old entries are removed by
              # exact text: "dnf versionlock delete" reads nginx* as a glob and drops nginx-module-* locks too.
              tmp=$(mktemp "$lockfile.XXXXXX"); trap 'rm -f "$tmp"' EXIT
              cp -a "$lockfile" "$tmp"
              printf '%s\n' "$locked" | grep -vxFf - "$lockfile" >"$tmp" || [ $? = 1 ]
              printf '%s\n' "$installed" >>"$tmp"
              mv "$tmp" "$lockfile"
              echo "locks replaced"
            done
          register: lock
          changed_when: "'locks replaced' in lock.stdout"
          when: ansible_facts['os_family'] == 'RedHat'

        - name: Write variables.env, after the package (its install script resets ownership)
          ansible.builtin.copy:
            dest: /etc/bunkerweb/variables.env
            content: |
              {% for key, value in bunkerweb_settings.items() %}
              {{ key }}={{ value }}
              {% endfor %}
            owner: root
            group: nginx
            mode: "0660"
        - name: Enable and start BunkerWeb
          ansible.builtin.service: { name: "{{ item }}", state: started, enabled: true }
          loop: [bunkerweb, bunkerweb-scheduler]
        # Record what was applied, not what was written: restart the scheduler when the SHA-256 of variables.env differs
        # from the one stored after the last successful restart, so a run that stopped half way is finished by the next one.
        # The marker lives in a directory of its own: the package gives /var/lib/bunkerweb to nginx, and root must not write there.
        # A restart, not a reload: the scheduler reads variables.env when it starts, and a reload sent while it is
        # still starting is ignored. This does not restart bunkerweb (the scheduler reloads it): a change of listening
        # ports still needs "systemctl restart bunkerweb".
        - name: Create the marker directory, root only
          ansible.builtin.file: { path: /var/lib/bunkerweb-cm, state: directory, owner: root, group: root, mode: "0700" }
        - name: Apply the settings
          ansible.builtin.shell: |
            set -e
            dir=/var/lib/bunkerweb-cm
            applied=$dir/variables.env.sha256
            now=$(sha256sum /etc/bunkerweb/variables.env)
            # Trust the marker only as a regular file owned by root, never a symlink or a file planted before the directory was secured.
            [ -f $applied ] && [ ! -L $applied ] && [ "$(stat -c %u $applied)" = 0 ] && [ "$now" = "$(cat $applied)" ] && exit 0
            systemctl restart bunkerweb-scheduler
            tmp=$(mktemp $dir/.sha256.XXXXXX)
            echo "$now" >$tmp
            mv -fT $tmp $applied # a rename replaces a symlink instead of writing through it
            echo restarted
          register: apply
          changed_when: "'restarted' in apply.stdout"
    ```

    Save it as `bunkerweb.yml` and run:

    ```shell
    ansible-playbook -i <inventory> bunkerweb.yml
    ```

=== "Puppet"

    ```puppet
    # BunkerWeb Linux packages: install, hold, configure. Run: puppet apply bunkerweb.pp
    # Assumes the nginx.org and BunkerWeb repositories (and epel-release on RHEL family) are already set up.
    $nginx_version     = '1.30.9'
    $bunkerweb_version = '1.6.21~rc1'
    $settings = { # the whole /etc/bunkerweb/variables.env
      'MULTISITE'     => 'yes',
      'SERVER_NAME'   => '',
      'HTTP_PORT'     => '80',
      'HTTPS_PORT'    => '443',
      'API_LISTEN_IP' => '127.0.0.1',
      'DNS_RESOLVERS' => '86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1',
    }

    Exec { provider => shell, path => ['/usr/bin', '/bin', '/usr/sbin'] }

    # BunkerWeb depends on an exact nginx version: install both in ONE transaction, even when they are held.
    # That needs an exec: a package resource cannot pass UI_WIZARD=no (skips the setup wizard) or change held packages.
    if $facts['os']['family'] == 'Debian' {
      $nginx_pkg = "nginx=${nginx_version}-1~${facts['os']['distro']['codename']}"
      $install   = "apt-get install -y --allow-downgrades --allow-change-held-packages ${nginx_pkg} bunkerweb=${bunkerweb_version}"
      $installed = "test \"$(dpkg-query -W -f='\${Version} ' bunkerweb nginx)\" = \"${bunkerweb_version} ${nginx_version}-1~${facts['os']['distro']['codename']} \""
      $hold      = 'apt-mark hold nginx bunkerweb'
      $held      = 'apt-mark showhold | grep -qx nginx && apt-mark showhold | grep -qx bunkerweb'
    } else {
      $install   = "dnf install -y --allowerasing --disableplugin=versionlock python3-dnf-plugin-versionlock nginx-${nginx_version} bunkerweb-${bunkerweb_version}"
      $installed = "rpm -q python3-dnf-plugin-versionlock nginx-${nginx_version} bunkerweb-${bunkerweb_version}"
      # The lock entries of exactly nginx and bunkerweb, in any form, must equal the installed versions. CHECK=1 only checks.
      $lock = @(LOCK)
        set -e
        # The versionlock list: the "locklist" setting of the [main] section, read as an INI parser reads it (a missing one fails the run).
        lockfile=$(python3 -c 'import configparser as c,sys;p=c.ConfigParser(strict=False,interpolation=None,delimiters="=");p.read_file(open(sys.argv[1]));print(p.get("main","locklist"))' /etc/dnf/plugins/versionlock.conf)
        [ "${lockfile#/}" != "$lockfile" ] || { echo "versionlock: locklist must be an absolute path, got: $lockfile" >&2; exit 1; }
        lockfile=$(readlink -f "$lockfile") # edit the real file, never a symlink to it
        [ -f "$lockfile" ] || { echo "versionlock: $lockfile is not a regular file" >&2; exit 1; }
        for pass in 1 2; do
          installed=$(rpm -q --qf '%{NAME}-%{EPOCHNUM}:%{VERSION}-%{RELEASE}.*\n' nginx bunkerweb)
          list=$(dnf versionlock list)
          # these two packages in any form, not nginx-module-*; grep status 1 is "no match", anything else fails the run
          locked=$(printf '%s\n' "$list" | grep -E '^!?(nginx|bunkerweb)([^-A-Za-z0-9_]|-[^A-Za-z]|$)' || [ $? = 1 ])
          [ "$(printf '%s\n' "$locked" | sort)" = "$(printf '%s\n' "$installed" | sort)" ] && exit 0
          [ -n "$CHECK" ] && exit 1
          [ $pass = 2 ] && { echo "versionlock entries left: $locked" >&2; exit 1; }
          # Build the complete new list in a copy (same directory, owner, mode and SELinux context), then publish it with one
          # rename: a read error leaves the list untouched, and the packages are never unlocked. The old entries are removed by
          # exact text: "dnf versionlock delete" reads nginx* as a glob and drops nginx-module-* locks too.
          tmp=$(mktemp "$lockfile.XXXXXX"); trap 'rm -f "$tmp"' EXIT
          cp -a "$lockfile" "$tmp"
          printf '%s\n' "$locked" | grep -vxFf - "$lockfile" >"$tmp" || [ $? = 1 ]
          printf '%s\n' "$installed" >>"$tmp"
          mv "$tmp" "$lockfile"
          echo "locks replaced"
        done
        |- LOCK
      $hold      = $lock
      $held      = "CHECK=1\n${lock}"
    }

    exec { 'install':
      command     => $install,
      unless      => $installed,
      environment => ['UI_WIZARD=no', 'DEBIAN_FRONTEND=noninteractive'],
      timeout     => 900,
    }
    exec { 'hold':
      command => $hold,
      unless  => $held,
      require => Exec['install'],
    }
    # After the package: its install script resets ownership under /etc/bunkerweb.
    file { '/etc/bunkerweb/variables.env':
      owner   => 'root',
      group   => 'nginx',
      mode    => '0660',
      content => join($settings.map |$key, $value| { "${key}=${value}\n" }, ''),
      require => Exec['hold'],
    }
    service { 'bunkerweb':
      ensure  => running,
      enable  => true,
      require => Exec['install'],
    }
    service { 'bunkerweb-scheduler':
      ensure  => running,
      enable  => true,
      require => Exec['install'],
    }
    # Record what was applied, not what was written: restart the scheduler when the SHA-256 of variables.env differs from
    # the one stored after the last successful restart, so a run that stopped half way is finished by the next one.
    # The marker lives in a directory of its own: the package gives /var/lib/bunkerweb to nginx, and root must not write there.
    # A restart, not a reload: the scheduler reads variables.env when it starts, and a reload sent while it is still
    # starting is ignored. This does not restart bunkerweb (the scheduler reloads it): a change of listening ports
    # still needs "systemctl restart bunkerweb".
    file { '/var/lib/bunkerweb-cm':
      ensure => directory,
      owner  => 'root',
      group  => 'root',
      mode   => '0700',
    }
    exec { 'apply settings':
      # Trust the marker only as a regular file owned by root, never a symlink or a file planted before the directory was
      # secured. The marker is replaced by a rename, which replaces a symlink instead of writing through it.
      command => 'now=$(sha256sum /etc/bunkerweb/variables.env) && systemctl restart bunkerweb-scheduler && tmp=$(mktemp /var/lib/bunkerweb-cm/.sha256.XXXXXX) && echo "$now" >$tmp && mv -fT $tmp /var/lib/bunkerweb-cm/variables.env.sha256',
      unless  => 'f=/var/lib/bunkerweb-cm/variables.env.sha256; now=$(sha256sum /etc/bunkerweb/variables.env) && test -f $f && test ! -L $f && test "$(stat -c %u $f)" = 0 && test "$now" = "$(cat $f)"',
      require => [File['/etc/bunkerweb/variables.env', '/var/lib/bunkerweb-cm'], Service['bunkerweb-scheduler']],
    }
    ```

    Save it as `bunkerweb.pp` and run:

    ```shell
    sudo puppet apply bunkerweb.pp
    ```

To upgrade, change the two version variables (`nginx_version` and `bunkerweb_version` in Ansible, `$nginx_version` and `$bunkerweb_version` in Puppet) and run the automation again. It upgrades both packages in one transaction and puts the holds back.

The examples are not tested on Fedora, which uses DNF 5 and handles version locks differently.

### Transparent huge pages {#linux-transparent-huge-pages}

With transparent huge pages (THP) set to `always`, which is the default on some distributions, the kernel can turn memory that the NGINX workers share with the master into private 2 MB pages. After a reload, the new workers can then start with hundreds of MB more private memory (one report measured about 800 MB more per reload on Debian 12), and the scheduler can keep memory that its jobs no longer use, because a 2 MB page stays allocated as long as anything in it is in use. The setting belongs to the host kernel and is shared with every container on the host, so the same applies to Docker hosts.

Set it to `madvise`, so that only programs that ask for huge pages get them. Check the current value (the active one is in brackets):

```shell
cat /sys/kernel/mm/transparent_hugepage/enabled
```

Change it until the next reboot:

```shell
echo madvise | sudo tee /sys/kernel/mm/transparent_hugepage/enabled
```

Keep it across reboots with a systemd `tmpfiles.d` entry:

```shell
echo 'w /sys/kernel/mm/transparent_hugepage/enabled - - - - madvise' | sudo tee /etc/tmpfiles.d/thp.conf
```

or add `transparent_hugepage=madvise` to the kernel command line (for example in `GRUB_CMDLINE_LINUX` in `/etc/default/grub`, then regenerate the GRUB configuration).

### High availability

The scheduler can be detached from the BunkerWeb instance to provide high availability. In this case, the scheduler will be installed on a separate server and will be able to manage multiple BunkerWeb instances.

#### Manager

To install only the scheduler on a server, you can export the following variables before executing the BunkerWeb installation:

```shell
export MANAGER_MODE=yes
export UI_WIZARD=no
```

Alternatively, you can also export the following variables to only enable the scheduler:

```shell
export SERVICE_SCHEDULER=yes
export SERVICE_BUNKERWEB=no
export SERVICE_UI=no
```

#### Worker

On another server, to install only BunkerWeb, you can export the following variables before executing the BunkerWeb installation:

```shell
export WORKER_MODE=yes
```

Alternatively, you can also export the following variables to only enable BunkerWeb:

```shell
export SERVICE_BUNKERWEB=yes
export SERVICE_SCHEDULER=no
export SERVICE_UI=no
```

#### Web UI

The Web UI can be installed on a separate server to provide a dedicated interface for managing BunkerWeb instances. To install only the Web UI, you can export the following variables before executing the BunkerWeb installation:

```shell
export SERVICE_BUNKERWEB=no
export SERVICE_SCHEDULER=no
export SERVICE_UI=yes
```

## Docker autoconf

<figure markdown>
  ![Overview](assets/img/integration-autoconf.svg){ align=center, width="600" }
  <figcaption>Docker autoconf integration</figcaption>
</figure>

!!! info "Docker integration"
    The Docker autoconf integration is an "evolution" of the Docker one. Please read the [Docker integration section](#docker) first if needed.

An alternative approach is available to address the inconvenience of recreating the container every time there is an update. By utilizing another image called **autoconf**, you can automate the real-time reconfiguration of BunkerWeb without the need for container recreation.

To leverage this functionality, instead of defining environment variables for the BunkerWeb container, you can add **labels** to your web application containers. The **autoconf** image will then listen for Docker events and seamlessly handle the configuration updates for BunkerWeb.

This "*automagical*" process simplifies the management of BunkerWeb configurations. By adding labels to your web application containers, you can delegate the reconfiguration tasks to **autoconf** without the manual intervention of container recreation. This streamlines the update process and enhances convenience.

By adopting this approach, you can enjoy real-time reconfiguration of BunkerWeb without the hassle of container recreation, making it more efficient and user-friendly.

!!! info "Multisite mode"
    The Docker autoconf integration implies the use of **multisite mode**. Please refer to the [multisite section](concepts.md#multisite-mode) of the documentation for more information.

!!! info "Database backend"
    Please be aware that our instructions assume you are using MariaDB as the default database backend, as configured by the `DATABASE_URI` setting. However, we understand that you may prefer to utilize alternative backends for your Docker integration. If that is the case, rest assured that other database backends are still possible. See docker-compose files in the [misc/integrations folder](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) of the repository for more information.

To enable automated configuration updates, include an additional container called `bw-autoconf` in the stack. This container hosts the autoconf service, which manages dynamic configuration changes for BunkerWeb.

To support this functionality, use a dedicated "real" database backend (e.g., MariaDB, MySQL, or PostgreSQL) for synchronized configuration storage. By integrating `bw-autoconf` and a suitable database backend, you establish the infrastructure for seamless automated configuration management in BunkerWeb.

```yaml
x-bw-env: &bw-env
  # We use an anchor to avoid repeating the same settings for both containers
  AUTOCONF_MODE: "yes"
  API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.6.21-rc1
    ports:
      - "80:8080/tcp"
      - "443:8443/tcp"
      - "443:8443/udp" # QUIC
    labels:
      - "bunkerweb.INSTANCE=yes" # Mandatory label for the autoconf service to identify the BunkerWeb instance
    environment:
      <<: *bw-env
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-services

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    environment:
      <<: *bw-env
      BUNKERWEB_INSTANCES: "" # We don't need to specify the BunkerWeb instance here as they are automatically detected by the autoconf service
      SERVER_NAME: "" # The server name will be filled with services labels
      MULTISITE: "yes" # Mandatory setting for autoconf
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
    volumes:
      - bw-storage:/data # This is used to persist the cache and other data like backups
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db

  bw-autoconf:
    image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
    depends_on:
      - bunkerweb
      - bw-docker
    environment:
      AUTOCONF_MODE: "yes"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
      DOCKER_HOST: "tcp://bw-docker:2375" # The Docker socket
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-docker
      - bw-db

  bw-docker:
    image: tecnativa/docker-socket-proxy:nightly
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
    environment:
      CONTAINERS: "1"
      LOG_LEVEL: "warning"
    restart: "unless-stopped"
    networks:
      - bw-docker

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

volumes:
  bw-data:
  bw-storage:

networks:
  bw-universe:
    name: bw-universe
    ipam:
      driver: default
      config:
        - subnet: 10.20.30.0/24
  bw-services:
    name: bw-services
  bw-docker:
    name: bw-docker
  bw-db:
    name: bw-db
```

!!! info "Database in the `bw-db` network"
    The database container is intentionally not included in the `bw-universe` network. It is used by the `bw-autoconf` and `bw-scheduler` containers rather than directly by BunkerWeb. Therefore, the database container is part of the `bw-db` network, which enhances security by making external access to the database more challenging. **This deliberate design choice helps safeguard the database and strengthens the overall security perspective of the system**.

!!! warning "Using Docker in rootless mode"
    If you are using [Docker in rootless mode](https://docs.docker.com/engine/security/rootless), you will need to replace the mount of the docker socket with the following value: `$XDG_RUNTIME_DIR/docker.sock:/var/run/docker.sock:ro`.

### Autoconf container settings

The `bw-autoconf` controller watches your orchestrator and writes changes to the shared database.

#### Configuration sources and precedence

1. Environment variables (including Docker/Compose `environment:`)
2. Secrets in `/run/secrets/<VAR>` (auto-loaded by the entrypoint)
3. Built-in defaults

#### Configuration reference (power users)

##### Mode & runtime

| Setting                    | Description                                                                                                                                                                                        | Accepted values                         | Default                                |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------- | -------------------------------------- |
| `AUTOCONF_MODE`            | Enable the autoconf controller                                                                                                                                                                     | `yes` or `no`                           | `no`                                   |
| `SWARM_MODE`               | Watch Swarm services instead of Docker containers                                                                                                                                                  | `yes` or `no`                           | `no`                                   |
| `KUBERNETES_MODE`          | Watch Kubernetes ingresses/pods instead of Docker                                                                                                                                                  | `yes` or `no`                           | `no`                                   |
| `KUBERNETES_GATEWAY_MODE`  | Use the Gateway API controller for Kubernetes                                                                                                                                                      | `yes` or `no`                           | `no`                                   |
| `DOCKER_HOST`              | Docker socket / remote API URL                                                                                                                                                                     | e.g., `unix:///var/run/docker.sock`     | `unix:///var/run/docker.sock`          |
| `WAIT_RETRY_INTERVAL`      | Seconds between readiness checks for instances                                                                                                                                                     | Integer seconds                         | `5`                                    |
| `AUTOCONF_DISABLE_CLEANUP` | When `yes`, services and custom configs removed from the orchestrator are converted to draft instead of being hard-deleted, so they survive transient removals and can be deleted from the Web UI. | `yes` or `no`                           | `no`                                   |
| `LOG_SYSLOG_TAG`           | Syslog tag for autoconf logs                                                                                                                                                                       | String                                  | `bw-autoconf`                          |
| `TZ`                       | Time zone used for autoconf logs and timestamps                                                                                                                                                    | TZ database name (e.g., `Europe/Paris`) | unset (container default, usually UTC) |

##### Database & validation

| Setting                 | Description                                                                        | Accepted values         | Default                                   |
| ----------------------- | ---------------------------------------------------------------------------------- | ----------------------- | ----------------------------------------- |
| `DATABASE_URI`          | Primary database DSN (must match the scheduler DB)                                 | SQLAlchemy DSN          | `sqlite:////var/lib/bunkerweb/db.sqlite3` |
| `DATABASE_URI_READONLY` | Optional read-only DSN; autoconf falls back to read-only if this is all that works | SQLAlchemy DSN or empty | unset                                     |
| `IGNORE_REGEX_CHECK`    | Skip regex validation for settings coming from labels/annotations                  | `yes` or `no`           | `no`                                      |

##### Logging

| Setting                         | Description                                                | Accepted values                                 | Default                                   |
| ------------------------------- | ---------------------------------------------------------- | ----------------------------------------------- | ----------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Base log level / override                                  | `debug`, `info`, `warning`, `error`, `critical` | `info`                                    |
| `LOG_TYPES`                     | Destinations                                               | Space-separated `stderr`/`file`/`syslog`        | `stderr`                                  |
| `LOG_FILE_PATH`                 | Path for file logging (set when `LOG_TYPES` includes file) | File path                                       | unset (set your own when enabling `file`) |
| `LOG_SYSLOG_ADDRESS`            | Syslog target (`udp://host:514`, `tcp://host:514`, socket) | Host:port, proto-prefixed host, or path         | unset                                     |
| `LOG_SYSLOG_TAG`                | Syslog ident/tag                                           | String                                          | `bw-autoconf`                             |

##### Scope & discovery filters

| Setting                         | Description                                                                  | Accepted values                             | Default |
| ------------------------------- | ---------------------------------------------------------------------------- | ------------------------------------------- | ------- |
| `NAMESPACES`                    | Space-separated list of namespaces/projects to manage; unset means watch all | Space-separated strings                     | unset   |
| `DOCKER_IGNORE_LABELS`          | Skip containers/labels when collecting instances/services/configs            | Space/comma-separated full keys or suffixes | unset   |
| `SWARM_IGNORE_LABELS`           | Skip Swarm services/configs with matching labels                             | Space/comma-separated full keys or suffixes | unset   |
| `KUBERNETES_IGNORE_ANNOTATIONS` | Ignore ingress/pod annotations during discovery                              | Space/comma-separated full keys or suffixes | unset   |

##### Kubernetes-only

| Setting                                 | Description                                                                                                                                                                                      | Accepted values                                    | Default                           |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------- | --------------------------------- |
| `KUBERNETES_VERIFY_SSL`                 | Verify Kubernetes API TLS                                                                                                                                                                        | `yes` or `no`                                      | `yes`                             |
| `KUBERNETES_SSL_CA_CERT`                | Path to a custom CA bundle for the Kubernetes API                                                                                                                                                | File path                                          | unset                             |
| `USE_KUBERNETES_FQDN`                   | Use `<pod>.<ns>.pod.<domain>` instead of Pod IP as instance hostname                                                                                                                             | `yes` or `no`                                      | `yes`                             |
| `KUBERNETES_INGRESS_CLASS`              | Only process ingresses with this class                                                                                                                                                           | String                                             | unset (all classes)               |
| `KUBERNETES_GATEWAY_MODE`               | Use the Gateway API controller instead of Ingresses                                                                                                                                              | `yes` or `no`                                      | `no`                              |
| `KUBERNETES_GATEWAY_CLASS`              | Only process Gateways with this class                                                                                                                                                            | String                                             | unset (all classes)               |
| `KUBERNETES_SKIP_FOREIGN_CLASSES`       | When `yes` and no class filter is set, skip Ingresses and Gateways whose IngressClass or GatewayClass belongs to another controller. Needs get/list/watch on `ingressclasses` / `gatewayclasses` | `yes` or `no`                                      | `no`                              |
| `KUBERNETES_INGRESS_CONTROLLER`         | Controller id that marks an IngressClass as BunkerWeb's (`spec.controller`)                                                                                                                      | String                                             | `bunkerweb.io/ingress-controller` |
| `KUBERNETES_GATEWAY_CONTROLLER`         | Controller id that marks a GatewayClass as BunkerWeb's (`spec.controllerName`)                                                                                                                   | String                                             | `bunkerweb.io/gateway-controller` |
| `KUBERNETES_GATEWAY_API_VERSION`        | Gateway API version to use (auto-falls back if missing)                                                                                                                                          | `v1`, `v1beta1`, `v1beta2`, `v1alpha2`, `v1alpha1` | `v1`                              |
| `KUBERNETES_DOMAIN_NAME`                | Cluster domain suffix used when building upstream hosts                                                                                                                                          | String                                             | `cluster.local`                   |
| `KUBERNETES_SERVICE_PROTOCOL`           | Scheme used for generated reverse proxy hosts                                                                                                                                                    | `http` or `https`                                  | `http`                            |
| `BUNKERWEB_SERVICE_NAME`                | Service name to read when patching Ingress/Gateway status with the load balancer address                                                                                                         | String                                             | `bunkerweb`                       |
| `BUNKERWEB_NAMESPACE`                   | Namespace of that Service                                                                                                                                                                        | String                                             | `bunkerweb`                       |
| `KUBERNETES_REVERSE_PROXY_SUFFIX_START` | Starting index for generated `REVERSE_PROXY_HOST_n`/`REVERSE_PROXY_URL_n` on multi-path ingresses                                                                                                | Integer (>=0)                                      | `1`                               |

### Autoconf services

Once the stack is set up, you will be able to create the web application container and add the settings as labels using the "bunkerweb." prefix in order to automatically set up BunkerWeb:

```yaml
services:
  myapp:
    image: mywebapp:4.2
    networks:
      - bw-services
    labels:
      - "bunkerweb.MY_SETTING_1=value1"
      - "bunkerweb.MY_SETTING_2=value2"

networks:
  bw-services:
    external: true
    name: bw-services
```

#### Preserving services as drafts on removal {#autoconf-disable-cleanup}

By default, when a container, Swarm service, or Ingress managed by autoconf disappears from the orchestrator, its BunkerWeb service row (and any associated custom configs) is immediately deleted from the shared database. This is destructive: an operator cannot distinguish a genuine teardown from a transient glitch, and recovering requires recreating the service definition from scratch.

Setting `AUTOCONF_DISABLE_CLEANUP=yes` on the `bw-autoconf` container changes this behaviour:

- Services removed from the orchestrator are flipped to `is_draft = true` instead of being deleted. Their `services_settings` rows, custom configs, and job caches are preserved.
- Draft services are excluded from the rendered NGINX configuration (they are not served), so removing the orchestration object still takes the site offline — it just keeps the state around.
- If the same service is later re-registered by autoconf (same server name / Ingress host), it is automatically flipped back to online and republished; existing custom configs are reused.
- While a service is in this "drafted by autoconf" state, it can be deleted from the Web UI Services page — normally autoconf-owned services are undeletable from the UI, but the Delete button becomes enabled for draft autoconf services so operators can prune stale entries. Online autoconf services remain undeletable from the UI.

```yaml
services:
  bw-autoconf:
    image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
    environment:
      AUTOCONF_MODE: "yes"
      AUTOCONF_DISABLE_CLEANUP: "yes" # keep removed services as drafts
      DATABASE_URI: "mariadb+pymysql://bunkerweb:secret@bw-db:3306/db"
```

### Namespaces {#namespaces}

Starting from version `1.6.0`, BunkerWeb's Autoconf stacks now support namespaces. This feature enables you to manage multiple "*clusters*" of BunkerWeb instances and services on the same Docker host. To take advantage of namespaces, simply set the `NAMESPACE` label on your services. Here's an example:

```yaml
services:
  myapp:
    image: mywebapp:4.2
    networks:
      - bw-services
    labels:
      - "bunkerweb.NAMESPACE=my-namespace" # Set the namespace for the service
      - "bunkerweb.MY_SETTING_1=value1"
      - "bunkerweb.MY_SETTING_2=value2"

networks:
  bw-services:
    external: true
    name: bw-services
```

!!! info "Namespace behaviour"

    By default all Autoconf stacks listen to all namespaces. If you want to restrict a stack to specific namespaces, you can set the `NAMESPACES` environment variable in the `bw-autoconf` service:

    ```yaml
    ...
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        labels:
          - "bunkerweb.INSTANCE=yes"
          - "bunkerweb.NAMESPACE=my-namespace" # Set the namespace for the BunkerWeb instance so the autoconf service can detect it
      ...
      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
        environment:
          ...
          NAMESPACES: "my-namespace my-other-namespace" # Only listen to these namespaces
    ...
    ```

    Keep in mind that the `NAMESPACES` environment variable is a space-separated list of namespaces.

!!! warning "Namespace specifications"

    There can only be **one database** and **one Scheduler** per namespace. If you try to create multiple databases or Schedulers in the same namespace, the configurations will end up conflicting with each other.

    The Scheduler doesn't need the `NAMESPACE` label to work properly. It will only need the `DATABASE_URI` setting properly configured so that it can access the same database as the autoconf service.

## Kubernetes

<figure markdown>
  ![Overview](assets/img/integration-kubernetes.svg){ align=center, width="600" }
  <figcaption>Kubernetes integration</figcaption>
</figure>

To automate the configuration of BunkerWeb instances in a Kubernetes environment,
the autoconf service serves as an [Ingress controller](https://kubernetes.io/docs/concepts/services-networking/ingress-controllers/) or a [Gateway API controller](https://kubernetes.io/docs/concepts/services-networking/gateway/).
It configures the BunkerWeb instances based on [Ingress resources](https://kubernetes.io/docs/concepts/services-networking/ingress/)
and also monitors other Kubernetes objects, such as [ConfigMap](https://kubernetes.io/docs/concepts/configuration/configmap/), for custom configurations.

!!! example "Gateway API mode"
    Gateway API mode is currently **beta**.

    Make sure the Gateway API CRDs are installed in your cluster (see the [Gateway API installation guide](https://gateway-api.sigs.k8s.io/guides/getting-started/#installing-gateway-api)).

    If you use the Kubernetes Gateway API, set `KUBERNETES_MODE=yes` and `KUBERNETES_GATEWAY_MODE=yes`.

    The controller will watch `Gateway`, `HTTPRoute`, `GRPCRoute`, `TLSRoute`, `TCPRoute`, and `UDPRoute` resources instead of `Ingress` objects. You can optionally limit what it processes with `KUBERNETES_GATEWAY_CLASS` and choose `KUBERNETES_GATEWAY_API_VERSION` (`v1`, `v1beta1`, `v1beta2`, `v1alpha2`, or `v1alpha1`).

    `GRPCRoute` support is currently **experimental** in BunkerWeb.

    If your Service name is not `bunkerweb`, set `BUNKERWEB_SERVICE_NAME` so status patching reads the correct Service.

!!! info "ConfigMap reconciliation"
    - The ingress controller only manages ConfigMaps that carry the `bunkerweb.io/CONFIG_TYPE` annotation.
    - Add `bunkerweb.io/CONFIG_SITE` when you want to scope the configuration to a single service (the server name must already exist);
      omit it to apply the configuration globally.
    - Removing the annotation or deleting the ConfigMap removes the related custom configuration from BunkerWeb.

For an optimal setup, it is recommended to define BunkerWeb as a **[DaemonSet](https://kubernetes.io/docs/concepts/workloads/controllers/daemonset/)**,
which ensures that a pod is created on all nodes,
while the **autoconf and scheduler** are defined as **single replicated [Deployment](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)**.

Given the presence of multiple BunkerWeb instances,
it is necessary to establish a shared data store implemented as a [Redis](https://redis.io/) or [Valkey](https://valkey.io/) service.
This service will be utilized by the instances to cache and share data among themselves.
Further information about the Redis/Valkey settings can be found [here](features.md#redis).

!!! info "Where Redis settings go (scheduler-driven config)"
    On Kubernetes the **scheduler** is the component that reads settings and generates the
    configuration it pushes to the BunkerWeb instances; the instances do not read Redis settings from
    their own pod environment. With the Helm chart, configure Redis under `settings.redis` — including
    Redis Sentinel via `settings.redis.redisSentinelHosts` and `settings.redis.redisSentinelMaster`
    (chart ≥ v1.0.21) — or on `scheduler.extraEnvs` for any setting without a dedicated key. When
    using Sentinel you do **not** need `REDIS_HOST` (the master is resolved through the Sentinels).
    Setting these only on `bunkerweb.extraEnvs` has no effect.

    ```yaml
    redis:
      enabled: false        # external Redis/Sentinel cluster
    settings:
      redis:
        useRedis: "yes"
        redisSentinelHosts: "redis-node-01.redis:26379 redis-node-02.redis:26379 redis-node-03.redis:26379"
        redisSentinelMaster: "mymaster"
        # redisPassword / redisSentinelPassword if your master/sentinels require auth
    ```

!!! info "Database backend"
    Please be aware that our instructions assume you are using MariaDB as the default database backend,
    as configured by the `DATABASE_URI` setting.
    However, we understand that you may prefer to utilize alternative backends for your Docker integration.
    If that is the case, rest assured that other database backends are still possible.
    See docker-compose files in the [misc/integrations folder](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations)
    of the repository for more information.

    Clustered database backends setup are out-of-the-scope of this documentation.

Please ensure that the autoconf services have access to the Kubernetes API.
It is recommended to utilize [RBAC authorization](https://kubernetes.io/docs/reference/access-authn-authz/rbac/) for this purpose.

!!! warning "Custom CA for Kubernetes API"
    If you use a custom CA for your Kubernetes API, you can mount a bundle file containing your intermediate(s) and root certificates on the ingress controller and set the `KUBERNETES_SSL_CA_CERT` environment value to the path of the bundle inside the container. Alternatively, even if it's not recommended, you can disable certificate verification by setting the `KUBERNETES_SSL_VERIFY` environment variable of the ingress controller to `no` (default is `yes`).

Additionally, **it is crucial to set the `KUBERNETES_MODE` environment variable to `yes` when utilizing the Kubernetes integration**. This variable is mandatory for proper functionality. If you are using the Gateway API, also set `KUBERNETES_GATEWAY_MODE=yes`.

### Installation methods {#kubernetes-installation}

#### Using helm chart (recommended)

The recommended way to install Kubernetes is to use the Helm chart available at `https://repo.bunkerweb.io/charts`:

```shell
helm repo add bunkerweb https://repo.bunkerweb.io/charts
```

You can then use the bunkerweb helm chart from that repository:

```shell
helm install -f myvalues.yaml mybunkerweb bunkerweb/bunkerweb
```

The full list of values are listed in the [charts/bunkerweb/values.yaml file](https://github.com/bunkerity/bunkerweb-helm/blob/main/charts/bunkerweb/values.yaml) of the [bunkerity/bunkerweb-helm repository](https://github.com/bunkerity/bunkerweb-helm).

#### Sidecar Container + Helm

This documentation explains how to deploy BunkerWeb as a sidecar to protect your Kubernetes applications. In this architecture, each application has its own BunkerWeb container acting as a security reverse proxy.

##### Architecture

```mermaid
flowchart TB

  %% ---------- Styles ----------
  classDef scheduler     fill:#eef2ff,stroke:#4c1d95,stroke-width:1px,rx:6px,ry:6px;
  classDef podContainer  fill:none,stroke:#9ca3af,stroke-width:1px,stroke-dasharray:6 3,rx:6px,ry:6px;
  classDef component     fill:#f9fafb,stroke:#6b7280,stroke-width:1px,rx:4px,ry:4px;
  classDef lb            fill:#e0f2fe,stroke:#0369a1,stroke-width:1px,rx:6px,ry:6px;

  %% ---------- Top: Scheduler ----------
  SCHED["BunkerWeb Scheduler (centralized)<br/>+ UI + MariaDB + Redis"]:::scheduler

  %% ---------- Pods Group ----------
  subgraph PODS["Pods"]
    %% Application Pod 1 ----------
    subgraph POD1["Application Pod"]
      BW1["BunkerWeb"]:::component
      APP1["Application<br/>(port 80)"]:::component
      BW1 -->|legitimate requests| APP1
    end
    class POD1 podContainer

    %% Application Pod 2 ----------
    subgraph POD2["Application Pod"]
      BW2["BunkerWeb"]:::component
      APP2["Application<br/>(port XX)"]:::component
      BW2 -->|legitimate requests| APP2
    end
    class POD2 podContainer
  end

  %% ---------- Load Balancer (bottom) ----------
  LB["Load Balancer"]:::lb

  %% ---------- Wiring (visible, semantic) ----------
  %% The Scheduler controls the BunkerWeb instances (API)
  SCHED -->|API 5000| BW1
  SCHED -->|API 5000| BW2

  %% The load balancer sends traffic to BunkerWeb
  LB -->|HTTP/HTTPS| BW1
  LB -->|HTTP/HTTPS| BW2

  %% ---------- Layout helper (hidden) ----------
  %% Place the load balancer under the entire PODS group
  PODS --> LB
  linkStyle 6 stroke-width:0px,stroke:transparent;
```

##### Prerequisites

- A working Kubernetes cluster
- Helm 3.x installed
- BunkerWeb Helm chart deployed with:
  - `scheduler` enabled
  - `ui` enabled
  - `mariadb` enabled (to store configurations)
  - `redis` enabled (for synchronization)
  - `controller` enabled (recommended for automatic sidecar discovery)
  - `bunkerweb.replicas: 0` (no standalone deployment)

##### Sidecar Discovery Modes

BunkerWeb offers two modes for sidecar discovery:

###### Mode 1: Automatic Discovery (Controller - Recommended)

The **BunkerWeb controller** automatically discovers pods with BunkerWeb sidecars without manual configuration.

**Advantages:**
- ✅ Automatic discovery of new sidecars
- ✅ No need to manually maintain `BUNKERWEB_INSTANCES`
- ✅ Automatic scaling

**Configuration:**

1. Enable the controller in `values.yaml`:
```yaml
controller:
  enabled: true
  tag: "1.6.21~rc1"
```

2. For each sidecar, add:
   - **Pod annotation**: `bunkerweb.io/INSTANCE: "yes"`
   - **Environment variable**: `KUBERNETES_MODE: "yes"`

!!! warning "Set `API_TOKEN` on Kubernetes"

    The internal API on port 5000 is a privileged control plane: it serves `/ping`, `/reload`, `/confs` and `/stop`. Pod IPs are dynamic, so `API_WHITELIST_IP` has to cover the cluster's pod CIDR and cannot by itself keep other workloads out. Set `API_TOKEN` on the BunkerWeb pods and every component that calls them, including the Scheduler, Web UI, and API service if deployed, and keep it in a Secret; without it, any pod that can reach port 5000 can drive the data plane.

    Create the Secret in every namespace that runs a BunkerWeb pod, replacing `your-namespace` as needed:

    ```bash
    kubectl create secret generic bunkerweb-api --namespace your-namespace --from-literal=token="$(openssl rand -hex 32)"
    ```

    Use the same token in the BunkerWeb pods and every instance API caller. Omitting it from a caller prevents that component from using the instance API:

    ```yaml
    scheduler:
      extraEnvs:
        - name: API_TOKEN
          valueFrom:
            secretKeyRef:
              name: bunkerweb-api
              key: token
    bunkerweb:
      extraEnvs:
        - name: API_TOKEN
          valueFrom:
            secretKeyRef:
              name: bunkerweb-api
              key: token
    ui:
      extraEnvs:
        - name: API_TOKEN
          valueFrom:
            secretKeyRef:
              name: bunkerweb-api
              key: token
    ```

    Narrow `API_WHITELIST_IP` to your cluster's actual pod CIDR rather than the full RFC1918 span wherever you know it.

    The whitelist and token are the layers every cluster gets. On a CNI that enforces `NetworkPolicy`, also close port 5000 to everything but the callers while leaving the served ports open. The sidecar pod below is selected by the Deployment's `app: nginx-bw` label, not by its `bunkerweb.io/INSTANCE` annotation; adapt the selector to your own Deployment label. Allow only the Scheduler and the Web UI as callers; if you deploy the API service too, add whatever `app` label its own pods carry, since this example defines none. Port 9113 stays open because the sidecar above exposes metrics on it. The rule covers the whole internal API, the plugin routes included, since they share the `bwapi` server whose access phase checks the token first. Port 5443 is there for `API_LISTEN_HTTPS`, and 5000 stays open with it: the API certificate reaches the worker through the cache push over the HTTP API, and NGINX brings the TLS listener up only once that file has arrived.

    ```yaml
    apiVersion: networking.k8s.io/v1
    kind: NetworkPolicy
    metadata:
      name: bunkerweb-api
      namespace: bunkerweb
    spec:
      podSelector:
        matchLabels:
          app: nginx-bw
      policyTypes: [Ingress]
      ingress:
        - ports:
            - protocol: TCP
              port: 8080
            - protocol: TCP
              port: 8443
            - protocol: TCP
              port: 9113
        - from:
            - podSelector:
                matchExpressions:
                  - key: app
                    operator: In
                    values: [bunkerweb-scheduler, bunkerweb-ui]
          ports:
            - protocol: TCP
              port: 5000
            - protocol: TCP
              port: 5443
    ```

  ```yaml
  apiVersion: apps/v1
  kind: Deployment
  metadata:
    name: nginx-bunkerweb
    namespace: bunkerweb
  spec:
    replicas: 1
    selector:
      matchLabels:
        app: nginx-bw
    template:
      metadata:
        labels:
          app: nginx-bw
        annotations:
          # Mandatory annotation for auto-discovery when using bunkerweb-controller
          bunkerweb.io/INSTANCE: "yes"
      spec:
        containers:
          # Random WebApp you want to protect
          - name: nginx
            image: nginx:latest
            ports:
              - containerPort: 80
          # Sidecar BunkerWeb
          - name: bunkerweb
            image: bunkerity/bunkerweb:1.6.21-rc1
            ports:
              - containerPort: 8080
                name: entrypoint
              - containerPort: 5000
                name: bwapi
              - containerPort: 9113
                name: metrics
            env:
              - name: API_WHITELIST_IP
                value: "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
              - name: API_TOKEN
                valueFrom:
                  secretKeyRef:
                    name: bunkerweb-api
                    key: token
              - name: KUBERNETES_MODE
                value: "yes"
  ---
  apiVersion: v1
  kind: Service
  metadata:
    name: nginx-bunkerweb
    namespace: bunkerweb
  spec:
    type: ClusterIP
    selector:
      app: nginx-bw
    ports:
      - name: http
        port: 80
        targetPort: 8080 # BunkerWeb exposed port
  ```

3. **No need for headless service** - the controller communicates directly with pods

4. **No need** to manually configure the scheduler with `BUNKERWEB_INSTANCES` - the controller handles discovery

###### Mode 2: Manual Configuration (BUNKERWEB_INSTANCES)

Explicit configuration of each instance via the `BUNKERWEB_INSTANCES` environment variable.

**Advantages:**
- ✅ Precise control over managed instances
- ✅ Useful for complex multi-namespace environments

**Configuration:**

See the following sections for details.

##### Step 1: Scheduler Configuration

The BunkerWeb scheduler is the central component that distributes configurations to all sidecars.

###### Option A: With Controller (Recommended)

If you're using the controller for automatic discovery, **no special configuration is needed** for the scheduler. The controller will automatically detect pods with the `bunkerweb.io/INSTANCE: "yes"` annotation.

###### Option B: Manual Configuration with `BUNKERWEB_INSTANCES`

In your BunkerWeb chart `values.yaml`, configure the `BUNKERWEB_INSTANCES` environment variable with the URLs of all your headless services:

```yaml
scheduler:
  tag: "1.6.21~rc1"
  extraEnvs:
    - name: BUNKERWEB_INSTANCES
      value: "http://app1-bunkerweb-workers.namespace.svc.cluster.local:5000 http://app2-bunkerweb-workers.namespace.svc.cluster.local:5000"
```

**Important:**
- Separate URLs with spaces
- Use port **5000** (BunkerWeb internal API)
- Format: `http://<service-name>.<namespace>.svc.cluster.local:5000`

##### Step 2: Creating the Deployment with Sidecar

###### Deployment Structure with Controller (Automatic Mode - Recommended)

**Recommended configuration** with automatic discovery:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: my-app-bunkerweb
  namespace: your-namespace
spec:
  replicas: 1
  selector:
    matchLabels:
      app: my-app
  template:
    metadata:
      labels:
        app: my-app
      annotations:
        bunkerweb.io/INSTANCE: "yes"  # Enable automatic discovery
    spec:
      containers:
        # Your application
        - name: my-app
          image: my-image:latest
          ports:
            - containerPort: 80  # Port your app listens on

        # BunkerWeb Sidecar
        - name: bunkerweb
          image: bunkerity/bunkerweb:1.6.21-rc1
          ports:
            - containerPort: 8080  # Exposed HTTP port
            - containerPort: 5000  # Internal API (mandatory)
          env:
            - name: KUBERNETES_MODE
              value: "yes"  # Enable Kubernetes mode
            - name: API_WHITELIST_IP
              value: "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
            - name: API_TOKEN
              valueFrom:
                secretKeyRef:
                  name: bunkerweb-api
                  key: token
            - name: MULTISITE
              value: "yes"
            - name: USE_REVERSE_PROXY
              value: "yes"
            - name: LOG_LEVEL
              value: "info"
```

**Key points for automatic mode:**
- ✅ **Mandatory annotation**: `bunkerweb.io/INSTANCE: "yes"` at pod level
- ✅ **Mandatory environment variable**: `KUBERNETES_MODE: "yes"`
- ✅ **No headless service needed**: the controller communicates directly with pods via Kubernetes API
- ✅ **No need to manually configure** `BUNKERWEB_INSTANCES`

###### Deployment Structure without Controller (Manual Mode)

If you're not using the controller:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: my-app-bunkerweb
  namespace: your-namespace
spec:
  replicas: 1
  selector:
    matchLabels:
      app: my-app
  template:
    metadata:
      labels:
        app: my-app
    spec:
      containers:
        # Your application
        - name: my-app
          image: my-image:latest
          ports:
            - containerPort: 80  # Port your app listens on

        # BunkerWeb Sidecar
        - name: bunkerweb
          image: bunkerity/bunkerweb:1.6.21-rc1
          ports:
            - containerPort: 8080  # Exposed HTTP port
            - containerPort: 5000  # Internal API (mandatory)
          env:
            - name: API_WHITELIST_IP
              value: "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
            - name: API_TOKEN
              valueFrom:
                secretKeyRef:
                  name: bunkerweb-api
                  key: token
```

###### Important Environment Variables

| Variable                  | Value                                                 | Description                                                                                                                                                                 |
| ------------------------- | ----------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `KUBERNETES_MODE`         | `yes`                                                 | **Mandatory** for automatic discovery via the controller                                                                                                                    |
| `KUBERNETES_GATEWAY_MODE` | `yes` or `no` (if using Gateway API)                  | Use Gateway API mode                                                                                                                                                        |
| `API_WHITELIST_IP`        | `127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16` | IPs allowed to access the API. Narrow this to the cluster's actual pod CIDR and pair it with `API_TOKEN`; the whitelist alone does not isolate the API from other workloads |
| `API_TOKEN`               | *(from a Secret)*                                     | Required on Kubernetes: must match on the BunkerWeb pods and every instance API caller, including the Scheduler, Web UI, and API service if deployed                        |

##### Step 3: Creating Services

###### ClusterIP Service (external exposure)

Service to expose your application through BunkerWeb:

```yaml
apiVersion: v1
kind: Service
metadata:
  name: my-app-bunkerweb
  namespace: your-namespace
spec:
  type: ClusterIP  # or LoadBalancer depending on your needs
  selector:
    app: my-app
  ports:
    - name: http
      port: 80
      targetPort: 8080  # BunkerWeb port
```

###### Headless Service (internal API) - Conditional

**Only required in manual mode (without controller)**:

```yaml
apiVersion: v1
kind: Service
metadata:
  name: my-app-bunkerweb-workers
  namespace: your-namespace
spec:
  clusterIP: None  # Headless service
  selector:
    app: my-app
  ports:
    - name: bwapi
      protocol: TCP
      port: 5000
      targetPort: 5000
```

**Important:**
- ⚠️ **Not required with controller** - the controller communicates directly with pods via Kubernetes API
- ✅ **Mandatory without controller** - this service name must be manually added to `BUNKERWEB_INSTANCES`
- The `selector` must match your deployment labels

##### Step 4: Reverse Proxy Configuration

You have **two options** to configure the reverse proxy:

###### Option A: Via Web Interface (UI)

1. Access the BunkerWeb UI
2. Go to the **"Services"**
3. Create a new service with:
   - **Server name**: `my-app.example.com`
   - **Reverse proxy host**: `http://127.0.0.1:80` (or your app's port)
   - **Use reverse proxy**: `yes`
4. Save

The scheduler will automatically send the configuration to the sidecar via the API (port 5000).

###### Option B: Via Environment Variables

Add these variables in the `bunkerweb` container:

```yaml
env:
  - name: MULTISITE
    value: "yes"
  - name: SERVER_NAME
    value: "my-app.example.com"
  - name: my-app.example.com_USE_REVERSE_PROXY
    value: "yes"
  - name: my-app.example.com_REVERSE_PROXY_HOST
    value: "http://127.0.0.1:80"
  - name: my-app.example.com_REVERSE_PROXY_URL
    value: "/"
```

**Note:** The UI option is recommended for centralized and dynamic management.

##### Step 5: Deployment

###### With Controller (Automatic Mode - Recommended)

1. **Deploy your application with the sidecar**:
   ```bash
   kubectl apply -f my-app-deployment.yaml
   ```

   Make sure that:
   - The annotation `bunkerweb.io/INSTANCE: "yes"` is present in `template.metadata.annotations`
   - The variable `KUBERNETES_MODE: "yes"` is defined in the bunkerweb container

2. **Verify that the controller detects the sidecar**:
   ```bash
   kubectl logs -n bunkerweb deployment/bunkerweb-controller -f
   ```
   You should see logs indicating the discovery of the new pod.

3. **Create the reverse proxy configuration** via the BunkerWeb UI

4. **Test your application**:
   ```bash
   curl -H "Host: my-app.example.com" http://<service-ip>
   ```

###### Without Controller (Manual Mode)

1. **Deploy your application with the sidecar**:
   ```bash
   kubectl apply -f my-app-deployment.yaml
   ```

2. **Add the headless service to `BUNKERWEB_INSTANCES`**:
   Update your `values.yaml` and upgrade the Helm chart:
   ```bash
   helm upgrade bunkerweb bunkerity/bunkerweb -n bunkerweb -f values.yaml
   ```

3. **Verify that the scheduler detects the sidecar**:
   ```bash
   kubectl logs -n bunkerweb deployment/bunkerweb-scheduler -f
   ```
   You should see logs indicating the connection to the new worker.

4. **Create the reverse proxy configuration** via the BunkerWeb UI

5. **Test your application**:
   ```bash
   curl -H "Host: my-app.example.com" http://<service-ip>
   ```

###### Common Issues

| Issue                            | Cause                                     | Solution                                                   |
| -------------------------------- | ----------------------------------------- | ---------------------------------------------------------- |
| Scheduler can't find the sidecar | Missing or misconfigured headless service | Verify the service exists and is in `BUNKERWEB_INSTANCES`  |
| 502 Bad Gateway error            | App is not accessible from BunkerWeb      | Verify the reverse proxy URL is correct (`127.0.0.1:port`) |
| Configuration not applied        | Sidecar didn't receive the config         | Check scheduler and sidecar logs                           |
| Port 5000 not accessible         | Port not exposed in the container         | Add `- containerPort: 5000` in the bunkerweb container     |

##### Adding a New Application

###### With Controller (Automatic Mode)

To add a new application protected by BunkerWeb:

1. **Create a new deployment** with the BunkerWeb sidecar with:
   - Annotation `bunkerweb.io/INSTANCE: "yes"` in `template.metadata.annotations`
   - Environment variable `KUBERNETES_MODE: "yes"` in the bunkerweb container

2. **Create only the ClusterIP service** (no headless service needed!)

3. **Apply the deployment**:
   ```bash
   kubectl apply -f new-app-deployment.yaml
   ```

4. **The controller automatically detects the new pod** - no chart redeployment needed!

5. **Configure the reverse proxy** in the UI

###### Without Controller (Manual Mode)

To add a new application protected by BunkerWeb:

1. **Create a new deployment** with the BunkerWeb sidecar (as described above)

2. **Create both services** (ClusterIP + Headless)

3. **Add the new headless service** to `BUNKERWEB_INSTANCES`:
   ```yaml
   extraEnvs:
     - name: BUNKERWEB_INSTANCES
       value: "http://app1-workers.ns.svc.cluster.local:5000 http://app2-workers.ns.svc.cluster.local:5000"
   ```

4. **Redeploy the chart**:
   ```bash
   helm upgrade bunkerweb bunkerity/bunkerweb -n bunkerweb -f values.yaml
   ```

5. **Configure the reverse proxy** in the UI or via env vars

##### Best Practices

✅ **Use the controller** for automatic sidecar discovery (simpler, no headless service needed)
✅ **Use a single centralized scheduler** to manage all sidecars
✅ **Always add the annotation** `bunkerweb.io/INSTANCE: "yes"` and environment variable `KUBERNETES_MODE: "yes"` when using controller mode
✅ **No headless service needed with controller** - only ClusterIP service is sufficient
✅ **Use the UI** to manage configurations (more flexible)
✅ **Define resource limits** for containers
✅ **Use Kubernetes secrets** for sensitive configurations
✅ **Check logs** of scheduler and sidecars regularly


#### Full YAML files

Instead of using the helm chart, you can also use the YAML boilerplates inside the [misc/integrations folder](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) of the GitHub repository. Please note that we highly recommend to use the helm chart instead.

!!! warning "DNS_RESOLVERS must name the cluster DNS Service"

    Give `DNS_RESOLVERS` the cluster DNS Service, whose ClusterIP is stable for the life of the Service, and never a pod IP. nginx resolves that value once, when it parses its configuration, and reuses the address it got until the next reload, so anything pod-scoped keeps working only until those pods move: a rolling CoreDNS restart then leaves every lookup timing out. On a stock cluster the Service is `kube-dns.kube-system.svc.cluster.local`, including when CoreDNS is the implementation behind it.

### Ingress resources

Once the BunkerWeb Kubernetes stack is successfully set up and operational (refer to the autoconf logs for detailed information), you can proceed with deploying web applications within the cluster and declaring your Ingress resource.

It is important to note that the BunkerWeb settings need to be specified as annotations for the Ingress resource. For the domain part, please use the special value **`bunkerweb.io`**. By including the appropriate annotations, you can configure BunkerWeb accordingly for the Ingress resource.

!!! tip "Ignoring noisy annotations"
    When some annotations should not impact autoconf, set `KUBERNETES_IGNORE_ANNOTATIONS` on the controller deployment. Provide a space- or comma-separated list of annotation keys (for example `bunkerweb.io/EXTRA_FOO`) or just the suffix (`EXTRA_FOO`). Matching annotations are stripped from ingress-derived settings, and pods carrying them are skipped entirely during instance discovery.

!!! info "TLS support"
    BunkerWeb ingress controller fully supports custom HTTPS certificates using the tls spec as shown in the example. Configuring solutions such as `cert-manager` to automatically generate tls secrets is out of the scope of this documentation.

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: my-ingress
  annotations:
    # Will be applied to all host in this ingress
    bunkerweb.io/MY_SETTING: "value"
    # Will only be applied to the www.example.com host
    bunkerweb.io/www.example.com_MY_SETTING: "value"
spec:
  # TLS is optional, you can also use builtin Let's Encrypt for example
  # tls:
  #   - hosts:
  #       - www.example.com
  #     secretName: secret-example-tls
  rules:
    - host: www.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: svc-my-app
                port:
                  number: 8000
...
```

### Gateway resources

When Gateway API mode is enabled, you can declare `Gateway`, `HTTPRoute`, `GRPCRoute`, `TLSRoute`, `TCPRoute`, and `UDPRoute` resources.
BunkerWeb settings are provided as `bunkerweb.io/<SETTING>` annotations on the `HTTPRoute`/`GRPCRoute`; to scope a setting to a host,
use `bunkerweb.io/<hostname>_<SETTING>`. The `hostnames` field drives the server names. For `TCPRoute`/`UDPRoute` (and `TLSRoute` without `hostnames`), BunkerWeb generates a server name like `<route>.<namespace>.<protocol>`. See [Gateway class](#gateway-class).
Annotations on the `Gateway` itself apply to all routes attached to it, while annotations on an `HTTPRoute`/`GRPCRoute` only apply to that route.
You can still scope gateway annotations to a specific server name using `bunkerweb.io/<hostname>_<SETTING>`, and they will only apply if that route/server name exists.

#### Supported resources

- Resources: `HTTPRoute`, `GRPCRoute` (experimental), `TLSRoute`, `TCPRoute`, and `UDPRoute`.
- Rules: only the first rule is used for `TLSRoute`, `TCPRoute`, and `UDPRoute`.
- Backends: `Service` only, first `backendRef` per rule.

#### Protocols and TLS

- Listener protocols: `HTTP`/`HTTPS` for `HTTPRoute` and `GRPCRoute`, `TLS` for `TLSRoute`, `TCP` for `TCPRoute`, and `UDP` for `UDPRoute`.
- TLS: certificates via listener `certificateRefs` with `HTTPS` or `TLS` + `mode: Terminate` (Passthrough is not supported for termination). `TLSRoute` runs in stream mode.

!!! tip "Stream route server name"
    For `TLSRoute`, `TCPRoute`, and `UDPRoute`, you can override the generated server name by setting `bunkerweb.io/SERVER_NAME` on the route.

!!! note "Experimental Channel for advanced routes"
    If you intend to use `GRPCRoute`, `TLSRoute`, `TCPRoute`, or `UDPRoute`, install the Experimental Channel CRDs: https://gateway-api.sigs.k8s.io/guides/getting-started/#install-experimental-channel

!!! info "TLS support"
    TLS termination is handled via the `Gateway` listeners and their `certificateRefs` (TLS secrets) for `HTTPRoute` with `HTTPS` or `TLS` + `mode: Terminate`. `TLSRoute` runs in stream mode.

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: my-gateway
spec:
  gatewayClassName: bunkerweb
  listeners:
    - name: http
      protocol: HTTP
      port: 80
      hostname: www.example.com
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: my-route
  annotations:
    # Will be applied to all hostnames in this route
    bunkerweb.io/MY_SETTING: "value"
    # Will only be applied to the www.example.com host
    bunkerweb.io/www.example.com_MY_SETTING: "value"
spec:
  parentRefs:
    - name: my-gateway
  hostnames:
    - www.example.com
  rules:
    - matches:
        - path:
            type: PathPrefix
            value: /
      backendRefs:
        - name: svc-my-app
          port: 8000
```

### Namespaces {#namespaces_1}

Starting from version `1.6.0`, BunkerWeb's autoconf stacks now support namespaces. This feature enables you to manage multiple clusters of BunkerWeb instances and services on the same Kubernetes cluster. To take advantage of namespaces, simply set the `namespace` metadata field on your BunkerWeb instances and services. Here's an example:

```yaml
apiVersion: apps/v1
kind: DaemonSet
metadata:
  name: bunkerweb
  namespace: my-namespace # Set the namespace for the BunkerWeb instance
...
```

!!! info "Namespace behaviour"

    By default all Autoconf stacks listen to all namespaces. If you want to restrict a stack to specific namespaces, you can set the `NAMESPACES` environment variable in the `bunkerweb-controller` deployment:

    ```yaml
    ...
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: bunkerweb-controller
      namespace: my-namespace # Set the namespace for the Controller
    spec:
      replicas: 1
      strategy:
        type: Recreate
      selector:
        matchLabels:
          app: bunkerweb-controller
      template:
        metadata:
          labels:
            app: bunkerweb-controller
        spec:
          serviceAccountName: sa-bunkerweb
          containers:
            - name: bunkerweb-controller
              image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
              imagePullPolicy: Always
              env:
                - name: NAMESPACES
                  value: "my-namespace my-other-namespace" # Only listen to these namespaces
                ...
    ...
    ```

    Keep in mind that the `NAMESPACES` environment variable is a space-separated list of namespaces.

!!! warning "Namespace specifications"

    There can only be **one database** and **one Scheduler** per namespace. If you try to create multiple databases or Schedulers in the same namespace, the configurations will end up conflicting with each other.

    The Scheduler doesn't need the `NAMESPACE` annotation to work properly. It will only need the `DATABASE_URI` setting properly configured so that it can access the same database as the autoconf service.

### Ingress class

When installed using the official methods in the documentation, BunkerWeb comes with the following `IngressClass` definition:

```yaml
apiVersion: networking.k8s.io/v1
kind: IngressClass
metadata:
  name: bunkerweb
spec:
  controller: bunkerweb.io/ingress-controller
```

In order to restrict the `Ingress` resources monitored by the ingress controller, you can set the `KUBERNETES_INGRESS_CLASS` environment variable with the value `bunkerweb`. Then, you can leverage the `ingressClassName` directive in your `Ingress` definitions:

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: my-ingress
  annotations:
    bunkerweb.io/MY_SETTING: "value"
    bunkerweb.io/www.example.com_MY_SETTING: "value"
spec:
  ingressClassName: bunkerweb
  rules:
    - host: www.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: svc-my-app
                port:
                  number: 8000
```

When `KUBERNETES_INGRESS_CLASS` is unset, set `KUBERNETES_SKIP_FOREIGN_CLASSES=yes` to leave alone Ingresses that belong to another controller instead of serving all of them. An Ingress is processed when it has no class, when its class names an `IngressClass` object that does not exist, or when that object's `spec.controller` matches `KUBERNETES_INGRESS_CONTROLLER`; it is skipped when the object exists and points to another controller. The legacy `kubernetes.io/ingress.class` annotation is read the same way when `ingressClassName` is unset. This needs `get`/`list`/`watch` on `ingressclasses`; without that RBAC the controller logs one warning and processes every Ingress, as if the flag were `no`. Turning the flag on can stop serving an Ingress that kept a stale class (for example a leftover `nginx` `IngressClass` after removing ingress-nginx): set `ingressClassName: bunkerweb` on it, or delete the stale `IngressClass`.

### Gateway class {#gateway-class}

When using the Gateway API, BunkerWeb expects a `GatewayClass` that points to its controller:

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: GatewayClass
metadata:
  name: bunkerweb
spec:
  controllerName: bunkerweb.io/gateway-controller
```

To restrict which `Gateway` resources are monitored, set `KUBERNETES_GATEWAY_CLASS` (for example, `bunkerweb`) and use the matching
`gatewayClassName` in your `Gateway` resources:

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: my-gateway
spec:
  gatewayClassName: bunkerweb
  listeners:
    - name: http
      protocol: HTTP
      port: 80
      hostname: www.example.com
```

The same `KUBERNETES_SKIP_FOREIGN_CLASSES` rules apply to Gateways: with `KUBERNETES_GATEWAY_CLASS` unset, a Gateway is skipped when its `gatewayClassName` names a `GatewayClass` whose `spec.controllerName` is not `KUBERNETES_GATEWAY_CONTROLLER`. Without `get`/`list`/`watch` on `gatewayclasses`, the controller logs one warning and processes every Gateway.

BunkerWeb also writes the status of the `GatewayClass`, `Gateway` and route resources it owns (`Accepted`, `Programmed`, listeners and route parents), so tools such as `kubectl wait` and Argo CD see them as ready. Installs that do not use the Helm chart must grant `get`, `list` and `watch` on `gatewayclasses`, and `patch` on the `status` subresource of `gateways`, `gatewayclasses` and the route kinds (`httproutes`, `grpcroutes`, `tlsroutes`, `tcproutes`, `udproutes`). Without them the controller still applies the configuration, logs a warning and writes no status.

### Custom domain name

If you use a custom domain name for your Kubernetes cluster different than the default `kubernetes.local` one, you can set the value using the `KUBERNETES_DOMAIN_NAME` environment variable on the scheduler container.

### Use with existing ingress controller

!!! info "Keeping both existing ingress controller and BunkerWeb"

    This is a use-case where you want to keep an existing ingress controller such as the nginx one. Typical traffic flow will be: Load Balancer => Ingress Controller => BunkerWeb => Application.

#### nginx ingress controller install

Install ingress nginx helm repo:

```bash
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update
```

Install nginx ingress controller with default values (might not work on your own cluster out-of-the-box, please check the [documentation](https://kubernetes.github.io/ingress-nginx/)):

```bash
helm install --namespace nginx --create-namespace nginx ingress-nginx/ingress-nginx
```

Extract IP address of LB:

```bash
kubectl get svc nginx-ingress-nginx-controller -n nginx -o jsonpath='{.status.loadBalancer.ingress[0].ip}'
```

Setup DNS entries to IP of LB (e.g `bunkerweb` subdomain for BW UI and `myapp` for application):

```bash
$ nslookup bunkerweb.example.com
Server:         172.26.112.1
Address:        172.26.112.1#53

Non-authoritative answer:
Name:   bunkerweb.example.com
Address: 1.2.3.4
$ nslookup myapp.example.com
Server:         172.26.112.1
Address:        172.26.112.1#53

Non-authoritative answer:
Name:   myapp.example.com
Address: 1.2.3.4
```

**BunkerWeb install**

Install BunkerWeb helm repo:

```bash
helm repo add bunkerweb https://repo.bunkerweb.io/charts
helm repo update
```

Create `values.yaml` file:

```yaml
# Here we will setup the values needed to setup BunkerWeb behind an existing ingress controller
# Traffic flow with BW: LB => existing Ingress Controller => BunkerWeb => Service
# Traffic flow without BW: LB => existing Ingress Controller => Service

# Global settings
settings:
  misc:
    # Replace with your DNS resolver
    # to get it: kubectl exec in a random pod then cat /etc/resolv.conf
    # if you have an IP as nameserver then do a reverse DNS lookup: nslookup <IP>
    # most of the time it's kube-dns.kube-system.svc.cluster.local, which is the Service
    # CoreDNS sits behind on a stock cluster
    dnsResolvers: "kube-dns.kube-system.svc.cluster.local"
  kubernetes:
    # We only consider Ingress resources with ingressClass bunkerweb to avoid conflicts with existing ingress controller
    ingressClass: "bunkerweb"
    # Optional: you can choose namespace(s) where BunkerWeb will listen for Ingress/ConfigMap changes
    # Default (blank value) is all namespaces
    namespaces: ""

# Override the bunkerweb-external service type to ClusterIP
# Since we don't need to expose it to the outside world
# We will use the existing ingress controller to route traffic to BunkerWeb
service:
  type: ClusterIP

# BunkerWeb settings
bunkerweb:
  tag: 1.6.21~rc1

# Scheduler settings
scheduler:
  tag: 1.6.21~rc1
  extraEnvs:
    # Enable real IP module to get real IP of clients
    - name: USE_REAL_IP
      value: "yes"

# Controller settings
controller:
  tag: 1.6.21~rc1

# UI settings
ui:
  tag: 1.6.21~rc1
```

Install BunkerWeb with custom values:

```bash
helm install --namespace bunkerweb --create-namespace -f values.yaml bunkerweb bunkerweb/bunkerweb
```

Check logs and wait until everything is ready.

**Web UI install**

Setup the following ingress (assuming nginx controller is installed):

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: ui-bunkerweb
  # Replace with your namespace of BW if needed
  namespace: bunkerweb
  annotations:
    # HTTPS is mandatory for web UI even if traffic is internal
    nginx.ingress.kubernetes.io/backend-protocol: "HTTPS"
    # We must set SNI so BW can serve the right vhost
    # Replace with your domain
    nginx.ingress.kubernetes.io/proxy-ssl-name: "bunkerweb.example.com"
    nginx.ingress.kubernetes.io/proxy-ssl-server-name: "on"
spec:
  # Only served by nginx controller and not BW
  ingressClassName: nginx
  # Uncomment and edit if you want to use your own certificate
  # tls:
  # - hosts:
  #   - bunkerweb.example.com
  #   secretName: tls-secret
  rules:
  # Replace with your domain
  - host: bunkerweb.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            # Created by Helm chart
            name: bunkerweb-ui
            port:
              # Using HTTPS port is mandatory for UI
              number: 443
```

And you can now proceed to the setup wizard by browsing to `https://bunkerweb.example.com/setup`. Until an administrator exists, anyone who reaches `/setup` can create that account: see [how to protect the setup wizard](quickstart-guide.md#protect-the-setup-wizard).

**Protecting existing application**

**First of all, you will need to go to Global Settings, select the SSL plugin and then disable the Auto redirect HTTP to HTTPS. Please note that you only need to do it one time.**

Let's assume that you have an application in the `myapp` namespace which is accessible using the `myapp-service` service on port `5000`.

You will need to add a new service on the web UI and fill the required information:

- Server name: the public facing domain of your application (e.g. `myapp.example.com`)
- SSL/TLS: your ingress controller takes care of that part so don't enable it on BunkerWeb since traffic is internal within the cluster
- Reverse proxy host: the full URL of your application within the cluster (e.g. `http://myapp-service.myapp.svc.cluster.local:5000`)

Once the new service has been added, you can now declare an Ingress resource for that service and route it to the BunkerWeb service on HTTP port:

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: myapp
  # Replace with your namespace of BW if needed
  namespace: bunkerweb
spec:
  # Only served by nginx controller and not BW
  ingressClassName: nginx
  # Uncomment and edit if you want to use your own certificate
  # tls:
  # - hosts:
  #   - myapp.example.com
  #   secretName: tls-secret
  rules:
  # Replace with your domain
  - host: myapp.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            # Created by Helm chart
            name: bunkerweb-external
            port:
              number: 80
```

You can visit `http(s)://myapp.example.com`, which is now protected with BunkerWeb 🛡️

### Migrate from nginx ingress controller {#migrate-from-nginx-ingress-controller}

#### Introduction

This practical guide walks you through migrating your **NGINX Ingress** resources to **BunkerWeb**. It focuses on converting your existing Kubernetes manifests with usage examples.

**Prerequisites**: BunkerWeb must be installed in your cluster (see [installation methods](#kubernetes-installation)).

#### Migration Strategy

Recommended Approach: _Coexistence_

1. **Install BunkerWeb in parallel** with NGINX Ingress
2. **Duplicate your Ingress** with the `bunkerweb` class
3. **Test** with the BunkerWeb LoadBalancer IP
4. **Switch DNS** once validated
5. **Delete** old NGINX Ingress resources

#### Migration Workflow

```bash
# 1. Backup your current Ingress
kubectl get ingress --all-namespaces -o yaml > nginx-ingress-backup.yaml

# 2. Convert and create new BunkerWeb Ingress
kubectl apply -f bunkerweb-ingress.yaml

# 3. Test with BunkerWeb IP
BUNKERWEB_IP=$(kubectl get svc -n bunkerweb bunkerweb-external -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
curl -H "Host: your-domain.com" http://$BUNKERWEB_IP

# 4. Once validated, switch DNS then delete the old one
kubectl delete ingress <old-ingress> -n <namespace>
```

---

#### Example 1: Standard Ingress

##### Scenarios

A simple web application with automatic HTTPS via cert-manager.

=== "NGINX Ingress"

    ```yaml title="nginx-ingress.yaml"
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: webapp-ingress
      namespace: production
      annotations:
        kubernetes.io/ingress.class: "nginx"
        cert-manager.io/cluster-issuer: "letsencrypt-prod"
    spec:
      tls:
      - hosts:
        - webapp.example.com
        secretName: webapp-tls
      rules:
      - host: webapp.example.com
        http:
          paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: webapp-service
                port:
                  number: 80
    ```

=== "BunkerWeb Ingress"

    ```yaml title="bunkerweb-ingress.yaml"
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: webapp-ingress
      namespace: production
      annotations:
        # BunkerWeb automatic Let's Encrypt (alternative to cert-manager)
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # OR keep cert-manager (comment out AUTO_LETS_ENCRYPT above)
        # cert-manager.io/cluster-issuer: "letsencrypt-prod"
    spec:
      ingressClassName: bunkerweb  # Main change: Ingress class
      tls:
      - hosts:
        - webapp.example.com
        secretName: webapp-tls
      rules:
      - host: webapp.example.com
        http:
          paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: webapp-service
                port:
                  number: 80
    ```

##### Key Differences

| Aspect           | NGINX                                    | BunkerWeb                              |
| ---------------- | ---------------------------------------- | -------------------------------------- |
| Ingress Class    | `kubernetes.io/ingress.class` annotation | `ingressClassName` field               |
| SSL Certificates | cert-manager required                    | cert-manager OR built-in Let's Encrypt |
| Security         | None by default                          | WAF enabled by default                 |

---

#### Example 2: Ingress with Annotations

##### Scenarios

REST API with rate limiting, CORS, HTTPS redirection, and timeout configuration.

=== "NGINX Ingress"

    ```yaml title="nginx-ingress.yaml"
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: api-ingress
      namespace: production
      annotations:
        kubernetes.io/ingress.class: "nginx"
        cert-manager.io/cluster-issuer: "letsencrypt-prod"

        # HTTPS redirection
        nginx.ingress.kubernetes.io/ssl-redirect: "true"
        nginx.ingress.kubernetes.io/force-ssl-redirect: "true"

        # CORS
        nginx.ingress.kubernetes.io/enable-cors: "true"
        nginx.ingress.kubernetes.io/cors-allow-origin: "https://app.example.com,https://admin.example.com"
        nginx.ingress.kubernetes.io/cors-allow-methods: "GET, POST, PUT, DELETE, OPTIONS"
        nginx.ingress.kubernetes.io/cors-allow-credentials: "true"

        # Rate limiting
        nginx.ingress.kubernetes.io/limit-rps: "20"
        nginx.ingress.kubernetes.io/limit-burst-multiplier: "5"

        # Timeouts and size
        nginx.ingress.kubernetes.io/proxy-connect-timeout: "10"
        nginx.ingress.kubernetes.io/proxy-send-timeout: "60"
        nginx.ingress.kubernetes.io/proxy-read-timeout: "60"
        nginx.ingress.kubernetes.io/proxy-body-size: "20m"

        # Headers
        nginx.ingress.kubernetes.io/proxy-set-headers: "custom-headers"
    spec:
      tls:
      - hosts:
        - api.example.com
        secretName: api-tls
      rules:
      - host: api.example.com
        http:
          paths:
          - path: /v1
            pathType: Prefix
            backend:
              service:
                name: api-service
                port:
                  number: 8080
    ```

=== "BunkerWeb Ingress"

    ```yaml title="bunkerweb-ingress.yaml"
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: api-ingress
      namespace: production
      annotations:
        # Automatic SSL
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # HTTPS redirection
        bunkerweb.io/REDIRECT_HTTP_TO_HTTPS: "yes"

        # CORS
        bunkerweb.io/USE_CORS: "yes"
        bunkerweb.io/CORS_ALLOW_ORIGIN: "^https://(app|admin).example.com$"
        bunkerweb.io/CORS_ALLOW_METHODS: "GET, POST, PUT, DELETE, OPTIONS"
        bunkerweb.io/CORS_ALLOW_CREDENTIALS: "yes"

        # Rate limiting
        bunkerweb.io/USE_LIMIT_REQ: "yes"
        bunkerweb.io/LIMIT_REQ_URL: "/"
        bunkerweb.io/LIMIT_REQ_RATE: "20r/s"

        # Timeouts
        bunkerweb.io/REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
        bunkerweb.io/REVERSE_PROXY_SEND_TIMEOUT: "60s"
        bunkerweb.io/REVERSE_PROXY_READ_TIMEOUT: "60s"

        # Max body size
        bunkerweb.io/MAX_CLIENT_SIZE: "20m"

        # Custom headers
        bunkerweb.io/CUSTOM_HEADER: "X-API-Version: v1"

        # Additional security (BunkerWeb bonus)
        bunkerweb.io/USE_MODSECURITY: "yes"
        bunkerweb.io/USE_BAD_BEHAVIOR: "yes"
    spec:
      ingressClassName: bunkerweb
      tls:
      - hosts:
        - api.example.com
        secretName: api-tls
      rules:
      - host: api.example.com
        http:
          paths:
          - path: /v1
            pathType: Prefix
            backend:
              service:
                name: api-service
                port:
                  number: 8080
    ```

##### Annotation Conversion

| Feature        | NGINX Ingress                         | BunkerWeb Ingress                                                                 |
| -------------- | ------------------------------------- | --------------------------------------------------------------------------------- |
| HTTPS Redirect | `ssl-redirect: "true"`                | `REDIRECT_HTTP_TO_HTTPS: "yes"`                                                   |
| CORS Enable    | `enable-cors: "true"`                 | `USE_CORS: "yes"`                                                                 |
| CORS Origins   | `cors-allow-origin: "https://..."`    | `CORS_ALLOW_ORIGIN: "^https://..."` (PCRE regular expression or `*` or `self`)    |
| CORS Methods   | `cors-allow-methods: "GET, POST"`     | `CORS_ALLOW_METHODS: "GET, POST"`                                                 |
| Rate Limiting  | `limit-rps: "20"`                     | `USE_LIMIT_REQ: "yes"` + `LIMIT_REQ_URL: "/"` + `LIMIT_REQ_RATE: "20r/s"`         |
| Timeouts       | `proxy-*-timeout: "60"`               | `REVERSE_PROXY_*_TIMEOUT: "60s"`                                                  |
| Body Size      | `proxy-body-size: "20m"`              | `MAX_CLIENT_SIZE: "20m"`                                                          |
| Custom Headers | `proxy-set-headers: "custom-headers"` | `CUSTOM_HEADER: "Header-Name: value"` (multiple annotations for multiple headers) |
| Security       | N/A                                   | `USE_MODSECURITY: "yes"` + `USE_BAD_BEHAVIOR: "yes"`                              |

---

#### Example 3: Ingress with Custom NGINX Configuration

##### Scenarios

Application with custom NGINX rules via `configuration-snippet`: complex rewrite rules, authentication, special headers.

=== "NGINX Ingress"

    ```yaml title="nginx-ingress.yaml"
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: custom-app-ingress
      namespace: production
      annotations:
        kubernetes.io/ingress.class: "nginx"
        cert-manager.io/cluster-issuer: "letsencrypt-prod"

        # Basic authentication
        nginx.ingress.kubernetes.io/auth-type: basic
        nginx.ingress.kubernetes.io/auth-secret: basic-auth
        nginx.ingress.kubernetes.io/auth-realm: "Authentication Required"

        # IP whitelist
        nginx.ingress.kubernetes.io/whitelist-source-range: "10.0.0.0/8,172.16.0.0/12"

        # Custom configuration via snippet
        nginx.ingress.kubernetes.io/configuration-snippet: |
          # Custom rewrite
          rewrite ^/old-path/(.*)$ /new-path/$1 permanent;

          # Conditional headers
          if ($request_uri ~* ^/api/) {
            add_header X-API-Gateway "true";
          }

          # Block certain user agents
          if ($http_user_agent ~* (bot|crawler|spider)) {
            return 403;
          }

          # Cache for assets
          location ~* \.(jpg|jpeg|png|gif|ico|css|js)$ {
            expires 7d;
            add_header Cache-Control "public, immutable";
          }

          # Concurrent connection limit
          limit_conn addr 10;

          # Proxy to external service for a path
          location /external-api {
            proxy_pass https://external-service.com;
            proxy_set_header Host external-service.com;
          }
    spec:
      tls:
      - hosts:
        - custom-app.example.com
        secretName: custom-app-tls
      rules:
      - host: custom-app.example.com
        http:
          paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: custom-app-service
                port:
                  number: 80

    ---
    # ConfigMap for authentication
    apiVersion: v1
    kind: Secret
    metadata:
      name: basic-auth
      namespace: production
    type: Opaque
    data:
      auth: dXNlcjokYXByMSRIRzJLbkZNTyR5ZnBmRUxYVXFTSGg0ME5pRC8uNGcuCg==  # user:password
    ```

=== "BunkerWeb Ingress"

    <!-- ###### Option A: Using BunkerWeb Native Features -->

    ```yaml title="bunkerweb-ingress.yaml"
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: custom-app-ingress
      namespace: production
      annotations:
        # SSL
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # Basic authentication (native BunkerWeb)
        bunkerweb.io/USE_AUTH_BASIC: "yes"
        bunkerweb.io/AUTH_BASIC_LOCATION: "sitewide" # Or "/secure" or "^~ /admin/"
        bunkerweb.io/AUTH_BASIC_USER: "user"
        bunkerweb.io/AUTH_BASIC_PASSWORD: "password"  # Or use a Secret
        bunkerweb.io/AUTH_BASIC_USER_1: "user1"
        bunkerweb.io/AUTH_BASIC_PASSWORD_1: "otherpassword"  # Or use a Secret
        bunkerweb.io/AUTH_BASIC_TEXT: "Authentication Required"

        # IP whitelist (native BunkerWeb)
        bunkerweb.io/WHITELIST_IP: "10.0.0.0/8 172.16.0.0/12"

        # User-Agent blocking (native BunkerWeb)
        bunkerweb.io/USE_BAD_BEHAVIOR: "yes"
        bunkerweb.io/BLACKLIST_USER_AGENT: "bot crawler spider" # Or PCRE regex

        # Cache (native BunkerWeb)
        bunkerweb.io/USE_CLIENT_CACHE: "yes"
        bunkerweb.io/CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|css|js|otf|ttf|eot|woff|woff2"
        bunkerweb.io/CLIENT_CACHE_CONTROL: "public, max-age=15552000" # Value for the Cache-Control HTTP header
        bunkerweb.io/CLIENT_CACHE_ETAG: "yes" # Enable ETag header

        # Connection limit
        bunkerweb.io/USE_LIMIT_CONN: "yes"
        bunkerweb.io/LIMIT_CONN_MAX_HTTP1: "10"
        bunkerweb.io/LIMIT_CONN_MAX_HTTP2: "100"
        bunkerweb.io/LIMIT_CONN_MAX_HTTP3: "100"
    spec:
      ingressClassName: bunkerweb
      tls:
      - hosts:
        - custom-app.example.com
        secretName: custom-app-tls
      rules:
      - host: custom-app.example.com
        http:
          paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: custom-app-service
                port:
                  number: 80
    ```

=== "BunkerWeb Ingress with ConfigMap"

    <!-- ###### Option B: Using ConfigMaps for Custom Configuration -->

    For rules without direct equivalents (complex rewrites, external proxy), use a ConfigMap:

    ```yaml title="bunkerweb-ingress-configmap.yaml"
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: custom-app-ingress
      namespace: production
      annotations:
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # Native features
        bunkerweb.io/USE_AUTH_BASIC: "yes"
        bunkerweb.io/AUTH_BASIC_LOCATION: "sitewide" # Or "/secure" or "^~ /admin/"
        bunkerweb.io/AUTH_BASIC_USER: "user"
        bunkerweb.io/AUTH_BASIC_PASSWORD: "password"  # Or use a Secret
        bunkerweb.io/AUTH_BASIC_USER_1: "user1"
        bunkerweb.io/AUTH_BASIC_PASSWORD_1: "otherpassword"  # Or use a Secret
        bunkerweb.io/AUTH_BASIC_TEXT: "Authentication Required"

        bunkerweb.io/WHITELIST_IP: "10.0.0.0/8 172.16.0.0/12"

        bunkerweb.io/USE_BAD_BEHAVIOR: "yes"

        bunkerweb.io/BLACKLIST_USER_AGENT: "bot crawler spider" # Or PCRE regex
    spec:
      ingressClassName: bunkerweb
      tls:
      - hosts:
        - custom-app.example.com
        secretName: custom-app-tls
      rules:
      - host: custom-app.example.com
        http:
          paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: custom-app-service
                port:
                  number: 80

    ---
    # ConfigMap for custom NGINX configuration
    apiVersion: v1
    kind: ConfigMap
    metadata:
      name: custom-app-nginx-config
      namespace: production
      annotations:
        # Indicate this is an HTTP config for this site
        bunkerweb.io/CONFIG_TYPE: "http"
        bunkerweb.io/CONFIG_SITE: "custom-app.example.com"
    data:
      custom-rules.conf: |
        # Custom rewrite
        rewrite ^/old-path/(.*)$ /new-path/$1 permanent;

        # Conditional headers for APIs
        location ^~ /api/ {
          add_header X-API-Gateway "true";
          proxy_pass http://custom-app-service.production.svc.cluster.local;
        }

        # Cache for static assets
        location ~* \.(jpg|jpeg|png|gif|ico|css|js)$ {
          expires 7d;
          add_header Cache-Control "public, immutable";
          proxy_pass http://custom-app-service.production.svc.cluster.local;
        }

        # Proxy to external service
        location /external-api {
          proxy_pass https://external-service.com;
          proxy_set_header Host external-service.com;
          proxy_ssl_server_name on;
        }
    ```

##### Comparison: Native Features vs ConfigMap

| NGINX Rule                 | BunkerWeb Approach                          |
| -------------------------- | ------------------------------------------- |
| `auth-type: basic`         | ✅ Native annotation: `USE_AUTH_BASIC`       |
| `whitelist-source-range`   | ✅ Native annotation: `WHITELIST_IP`         |
| `if ($http_user_agent ~*)` | ✅ Native annotation: `BLACKLIST_USER_AGENT` |
| `expires 7d` for cache     | ✅ Native annotation: `USE_CLIENT_CACHE`     |
| `limit_conn addr 10`       | ✅ Native annotation: `USE_LIMIT_CONN`       |
| Complex `rewrite`          | ⚠️ ConfigMap: `CONFIG_TYPE: http`            |
| Custom `location`          | ⚠️ ConfigMap: `CONFIG_TYPE: http`            |
| External `proxy_pass`      | ⚠️ ConfigMap: `CONFIG_TYPE: http`            |

## Swarm

<figure markdown>
  ![Overview](assets/img/integration-swarm.svg){ align=center, width="600" }
  <figcaption>Docker Swarm integration</figcaption>
</figure>

!!! warning "Deprecated"
    The Swarm integration is deprecated and will be removed in a future release. Please consider using the [Kubernetes integration](#kubernetes) instead.

!!! tip "PRO support"
    **If you need Swarm support**, please contact us at [contact@bunkerity.com](mailto:contact@bunkerity.com) or via the [contact form](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc).

!!! info "Docker autoconf"
    The Swarm integration is similar to the Docker autoconf one (but with services instead of containers). Please read the [Docker autoconf integration section](#docker-autoconf) first if needed.

To enable automatic configuration of BunkerWeb instances, the **autoconf** service requires access to the Docker API. This service listens for Docker Swarm events, such as service creation or deletion, and seamlessly configures the **BunkerWeb instances** in real-time without any downtime. It also monitors other Swarm objects, such as [configs](https://docs.docker.com/engine/swarm/configs/), for custom configurations.

Similar to the [Docker autoconf integration](#docker-autoconf), configuration for web services is defined using labels that start with the **bunkerweb**  prefix.

For an optimal setup, it is recommended to schedule the **BunkerWeb service** as a ***global service*** on all nodes, while the **autoconf, scheduler, and Docker API proxy services** should be scheduled as ***single replicated services***. Please note that the Docker API proxy service needs to be scheduled on a manager node unless you configure it to use a remote API (which is not covered in the documentation).

Since multiple instances of BunkerWeb are running, a shared data store implemented as a [Redis](https://redis.io/) or [Valkey](https://valkey.io/) service must be created. These instances will utilize the Redis/Valkey service to cache and share data. Further details regarding the Redis/Valkey settings can be found [here](features.md#redis).

As for the database volume, the documentation does not specify a specific approach. Choosing either a shared folder or a specific driver for the database volume is dependent on your unique use-case and is left as an exercise for the reader.

!!! info "Database backend"
    Please be aware that our instructions assume you are using MariaDB as the default database backend, as configured by the `DATABASE_URI` setting. However, we understand that you may prefer to utilize alternative backends for your Docker integration. If that is the case, rest assured that other database backends are still possible. See docker-compose files in the [misc/integrations folder](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) of the repository for more information.

    Clustered database backends setup are out-of-the-scope of this documentation.

Here is the stack boilerplate that you can deploy using `docker stack deploy`:

```yaml
x-bw-env: &bw-env
  # We use an anchor to avoid repeating the same settings for both services
  SWARM_MODE: "yes"
  API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.6.21-rc1
    ports:
      - published: 80
        target: 8080
        mode: host
        protocol: tcp
      - published: 443
        target: 8443
        mode: host
        protocol: tcp
      - published: 443
        target: 8443
        mode: host
        protocol: udp # QUIC
    environment:
      <<: *bw-env
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-services
    deploy:
      mode: global
      placement:
        constraints:
          - "node.role == worker"
      labels:
        - "bunkerweb.INSTANCE=yes" # Mandatory label for the autoconf service to identify the BunkerWeb instance

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    environment:
      <<: *bw-env
      BUNKERWEB_INSTANCES: "" # We don't need to specify the BunkerWeb instance here as they are automatically detected by the autoconf service
      SERVER_NAME: "" # The server name will be filled with services labels
      MULTISITE: "yes" # Mandatory setting for autoconf
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
      USE_REDIS: "yes"
      REDIS_HOST: "bw-redis"
    volumes:
      - bw-storage:/data # This is used to persist the cache and other data like backups
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-db
    deploy:
      placement:
        constraints:
          - "node.role == worker"

  bw-autoconf:
    image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
    environment:
      SWARM_MODE: "yes"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
      DOCKER_HOST: "tcp://bw-docker:2375" # The Docker socket
    restart: "unless-stopped"
    networks:
      - bw-universe
      - bw-docker
      - bw-db
    deploy:
      placement:
        constraints:
          - "node.role == worker"

  bw-docker:
    image: tecnativa/docker-socket-proxy:nightly
    environment:
      CONFIGS: "1"
      CONTAINERS: "1"
      SERVICES: "1"
      SWARM: "1"
      TASKS: "1"
      LOG_LEVEL: "warning"
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
    restart: "unless-stopped"
    networks:
      - bw-docker
    deploy:
      placement:
        constraints:
          - "node.role == manager"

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
    deploy:
      placement:
        constraints:
          - "node.role == worker"

  bw-redis:
    image: redis:8-alpine
    restart: "unless-stopped"
    networks:
      - bw-universe
    deploy:
      placement:
        constraints:
          - "node.role == worker"

volumes:
  bw-data:
  bw-storage:

networks:
  bw-universe:
    name: bw-universe
    driver: overlay
    attachable: true
    ipam:
      config:
        - subnet: 10.20.30.0/24
  bw-services:
    name: bw-services
    driver: overlay
    attachable: true
  bw-docker:
    name: bw-docker
    driver: overlay
    attachable: true
  bw-db:
    name: bw-db
    driver: overlay
    attachable: true
```

!!! info "Swarm mandatory setting"
    Please note that the `SWARM_MODE: "yes"` environment variable is mandatory when using the Swarm integration.

!!! tip "Skipping labelled services"
  Need to exclude a Swarm service from autoconf? Set `SWARM_IGNORE_LABELS` on the controller. Supply a space- or comma-separated list of label keys (e.g. `bunkerweb.SERVER_NAME`) or suffixes (`SERVER_NAME`) and any service carrying those labels will be ignored during discovery.

### Swarm services

Once the BunkerWeb Swarm stack is set up and running (see autoconf and scheduler logs for more information), you will be able to deploy web applications in the cluster and use labels to dynamically configure BunkerWeb:

```yaml
services:
  myapp:
    image: mywebapp:4.2
    networks:
      - bw-services
    deploy:
      placement:
        constraints:
          - "node.role==worker"
      labels:
        - "bunkerweb.MY_SETTING_1=value1"
        - "bunkerweb.MY_SETTING_2=value2"

networks:
  bw-services:
    external: true
    name: bw-services
```

### Namespaces {#namespaces_2}

Starting from version `1.6.0`, BunkerWeb's Autoconf stacks now support namespaces. This feature enables you to manage multiple "*clusters*" of BunkerWeb instances and services on the same Docker host. To take advantage of namespaces, simply set the `NAMESPACE` label on your services. Here's an example:

```yaml
services:
  myapp:
    image: mywebapp:4.2
    networks:
      - bw-services
    deploy:
      placement:
        constraints:
          - "node.role==worker"
      labels:
        - "bunkerweb.NAMESPACE=my-namespace" # Set the namespace for the service
        - "bunkerweb.MY_SETTING_1=value1"
        - "bunkerweb.MY_SETTING_2=value2"

networks:
  bw-services:
    external: true
    name: bw-services
```

!!! info "Namespace behaviour"

    By default all Autoconf stacks listen to all namespaces. If you want to restrict a stack to specific namespaces, you can set the `NAMESPACES` environment variable in the `bw-autoconf` service:

    ```yaml
    ...
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ...
        deploy:
          mode: global
          placement:
            constraints:
              - "node.role == worker"
          labels:
            - "bunkerweb.INSTANCE=yes"
            - "bunkerweb.NAMESPACE=my-namespace" # Set the namespace for the BunkerWeb instance
      ...
      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
        environment:
          NAMESPACES: "my-namespace my-other-namespace" # Only listen to these namespaces
          ...
        deploy:
          placement:
            constraints:
              - "node.role == worker"
    ...
    ```

    Keep in mind that the `NAMESPACES` environment variable is a space-separated list of namespaces.

!!! warning "Namespace specifications"

    There can only be **one database** and **one Scheduler** per namespace. If you try to create multiple databases or Schedulers in the same namespace, the configurations will end up conflicting with each other.

    The Scheduler doesn't need the `NAMESPACE` label to work properly. It will only need the `DATABASE_URI` setting properly configured so that it can access the same database as the autoconf service.

## Terraform

### Introduction

The Terraform provider for BunkerWeb allows you to manage your BunkerWeb instances, services, and configurations through Infrastructure as Code (IaC). This provider interacts with the BunkerWeb API to automate the deployment and management of your security configurations.

### Prerequisites

- [Terraform](https://developer.hashicorp.com/terraform/downloads) >= 1.12
- A BunkerWeb instance with API enabled
- An API token or basic authentication credentials

### Installation

The provider is available on the [Terraform Registry](https://registry.terraform.io/providers/bunkerity/bunkerweb/latest). Add it to your Terraform configuration:

```terraform
terraform {
  required_providers {
    bunkerweb = {
      source  = "bunkerity/bunkerweb"
      version = "~> 0.0.2"
    }
  }
}
```

### Configuration

#### Bearer Token Authentication (recommended)

```terraform
provider "bunkerweb" {
  api_endpoint = "https://bunkerweb.example.com:8888"
  api_token    = var.bunkerweb_token
}
```

#### Basic Authentication

```terraform
provider "bunkerweb" {
  api_endpoint = "https://bunkerweb.example.com:8888"
  api_username = var.bunkerweb_username
  api_password = var.bunkerweb_password
}
```

### Usage Examples

#### Create a Web Service

```terraform
resource "bunkerweb_service" "app" {
  server_name = "app.example.com"

  variables = {
    upstream = "10.0.0.12:8080"
    mode     = "production"
  }
}
```

#### Register an Instance

```terraform
resource "bunkerweb_instance" "worker1" {
  hostname     = "worker-1.internal"
  name         = "Worker 1"
  port         = 8080
  listen_https = true
  https_port   = 8443
  server_name  = "worker-1.internal"
  method       = "api"
}
```

#### Configure a Global Setting

```terraform
resource "bunkerweb_global_config_setting" "retry" {
  key   = "retry_limit"
  value = "10"
}
```

#### Ban an IP Address

```terraform
resource "bunkerweb_ban" "suspicious_ip" {
  ip       = "192.0.2.100"
  reason   = "Multiple failed login attempts"
  duration = 3600  # 1 hour in seconds
}
```

#### Custom Configuration

```terraform
resource "bunkerweb_config" "custom_rules" {
  service_id = "app.example.com"
  type       = "http"
  name       = "custom-rules.conf"
  content    = file("${path.module}/configs/custom-rules.conf")
}
```

### Available Resources

The provider exposes the following resources:

- **bunkerweb_service**: Web service management
- **bunkerweb_instance**: Instance registration and management
- **bunkerweb_global_config_setting**: Global configuration
- **bunkerweb_config**: Custom configurations
- **bunkerweb_ban**: IP banning management
- **bunkerweb_plugin**: Plugin installation and management

### Data Sources

Data sources allow reading existing information:

- **bunkerweb_service**: Read an existing service
- **bunkerweb_global_config**: Read global configuration
- **bunkerweb_plugins**: List available plugins
- **bunkerweb_cache**: Cache information
- **bunkerweb_jobs**: Scheduled jobs status

### Ephemeral Resources

For one-time operations:

- **bunkerweb_run_jobs**: Trigger jobs on demand
- **bunkerweb_instance_action**: Execute actions on instances (reload, stop, etc.)
- **bunkerweb_service_snapshot**: Capture service state
- **bunkerweb_config_upload**: Bulk configuration upload

### Complete Example

Here's an example of a complete infrastructure with BunkerWeb:

```terraform
terraform {
  required_providers {
    bunkerweb = {
      source  = "bunkerity/bunkerweb"
      version = "~> 0.0.1"
    }
  }
}

provider "bunkerweb" {
  api_endpoint = "https://bunkerweb.example.com:8888"
  api_token    = var.bunkerweb_token
}

# Global configuration
resource "bunkerweb_global_config_setting" "rate_limit" {
  key   = "rate_limit"
  value = "10r/s"
}

# Main service
resource "bunkerweb_service" "webapp" {
  server_name = "webapp.example.com"

  variables = {
    upstream          = "10.0.1.10:8080"
    mode              = "production"
    auto_lets_encrypt = "yes"
    use_modsecurity   = "yes"
    use_antibot       = "cookie"
  }
}

# API service with different configuration
resource "bunkerweb_service" "api" {
  server_name = "api.example.com"

  variables = {
    upstream        = "10.0.1.20:3000"
    mode            = "production"
    use_cors        = "yes"
    cors_allow_origin = "*"
  }
}

# Worker instance
resource "bunkerweb_instance" "worker1" {
  hostname     = "bw-worker-1.internal"
  name         = "Production Worker 1"
  port         = 8080
  listen_https = true
  https_port   = 8443
  server_name  = "bw-worker-1.internal"
  method       = "api"
}

# Custom configuration for webapp service
resource "bunkerweb_config" "custom_security" {
  service_id = bunkerweb_service.webapp.id
  type       = "http"
  name       = "custom-security.conf"
  content    = <<-EOT
    # Custom security headers
    add_header X-Frame-Options "DENY" always;
    add_header X-Content-Type-Options "nosniff" always;
  EOT
}

# Ban a suspicious IP
resource "bunkerweb_ban" "blocked_ip" {
  ip       = "203.0.113.50"
  reason   = "Detected malicious activity"
  duration = 86400  # 24 hours
}

output "webapp_service_id" {
  value = bunkerweb_service.webapp.id
}

output "api_service_id" {
  value = bunkerweb_service.api.id
}
```

### Additional Resources

- [Complete provider documentation](https://registry.terraform.io/providers/bunkerity/bunkerweb/latest/docs)
- [GitHub Repository](https://github.com/bunkerity/terraform-provider-bunkerweb)
- [Usage Examples](https://github.com/bunkerity/terraform-provider-bunkerweb/tree/main/examples)
- [BunkerWeb API Documentation](https://docs.bunkerweb.io/1.6/api/)

### Support and Contribution

To report bugs or suggest improvements, visit the [provider's GitHub repository](https://github.com/bunkerity/terraform-provider-bunkerweb/issues).


## Microsoft Azure

<figure markdown>
  ![Overview](assets/img/integration-azure.webp){ align=center, width="600" }
  <figcaption>Azure integration</figcaption>
</figure>

!!! info "Recommended VM size"
    Please be aware while you choose the SKU of the VM. You must select a SKU compatible with Gen2 VM and we recommend starting at B2s or Ds2 series for optimal use.

You can easily deploy BunkerWeb on your Azure subscription in several ways:

- Azure CLI in Cloud Shell
- Azure ARM Template
- Azure portal via the Marketplace

=== "Cloud Shell"

    Create a resource group. Replace value `RG_NAME`

    ```bash
    az group create --name "RG_NAME" --location "LOCATION"
    ```

    Create a VM with `Standard_B2s` SKU in the location of the resource group. Replace values `RG_NAME`, `VM_NAME`, `VNET_NAME`, `SUBNET_NAME`

    ```bash

    az vm create --resource-group "RG_NAME" --name "VM_NAME" --image bunkerity:bunkerweb:bunkerweb:latest --accept-term --generate-ssh-keys --vnet-name "VNET_NAME" --size Standard_B2s --subnet "SUBNET_NAME"
    ```

    Full command. Replace values `RG_NAME`, `VM_NAME`, `LOCATION`, `HOSTNAME`, `USERNAME`, `PUBLIC_IP`, `VNET_NAME`, `SUBNET_NAME`, `NSG_NAME`

    ```bash
    az vm create --resource-group "RG_NAME" --name "VM_NAME" --location "LOCATION" --image bunkerity:bunkerweb:bunkerweb:latest --accept-term --generate-ssh-keys --computer-name "HOSTNAME" --admin-username "USERNAME" --public-ip-address "PUBLIC_IP" --public-ip-address-allocation Static --size Standard_B2s --public-ip-sku Standard --os-disk-delete-option Delete --nic-delete-option Delete --vnet-name "VNET_NAME" --subnet "SUBNET_NAME" --nsg "NSG_NAME"
    ```

=== "ARM Template"

    !!! info "Permissions requirement"
        To deploy a ARM template, you need write access on the resources you're deploying and access to all operations on the Microsoft.Resources/deployments resource type.
        To deploy a virtual machine, you need Microsoft.Compute/virtualMachines/write and Microsoft.Resources/deployments/* permissions. The what-if operation has the same permission requirements.

    Deploy the ARM Template:

    [![Deploy to Azure](assets/img/integration-azure-deploy.svg)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2Fbunkerity%2Fbunkerweb%2Fmaster%2Fmisc%2Fintegrations%2Fazure-arm-template.json){:target="_blank"}

=== "Marketplace"

    Login in [Azure portal](https://portal.azure.com){:target="_blank"}.

    Get BunkerWeb from the [Create resource menu](https://portal.azure.com/#view/Microsoft_Azure_Marketplace/GalleryItemDetailsBladeNopdl/id/bunkerity.bunkerweb){:target="_blank"}.

    You can also go through the [Marketplace](https://azuremarketplace.microsoft.com/fr-fr/marketplace/apps/bunkerity.bunkerweb?tab=Overview){:target="_blank"}.

You can access the setup wizard by browsing the `https://your-ip-address/setup` URI of your virtual machine. Until an administrator exists, anyone who reaches `/setup` can create that account: see [how to protect the setup wizard](quickstart-guide.md#protect-the-setup-wizard).

## Building from source

This guide explains how to build BunkerWeb artefacts from source.

### Scope

This section covers:

- Community container images (`bunkerweb`, `scheduler`, `autoconf`, `ui`, `api`, `all-in-one`)
- Linux packages (`.deb`, `.rpm`)

All commands are expected to be run from the repository root.

FreeBSD users: BunkerWeb is available as an official port, see <https://www.freshports.org/www/bunkerweb/>.

### Build Standards

- Build from a clean, up-to-date working tree.
- Use the version from `src/VERSION` (packaging scripts read it automatically).
- Keep artefacts reproducible by using the provided scripts and Dockerfiles.

### Prerequisites

- For containers and Linux packages:
- Docker (Buildx recommended)

### Artefact Matrix

| Artefact                     | Build path                                        | Main command                              |
| ---------------------------- | ------------------------------------------------- | ----------------------------------------- |
| Community container images   | `src/*/Dockerfile`                                | `docker build -f <Dockerfile> -t <tag> .` |
| Linux packages (`deb`/`rpm`) | `src/linux/Dockerfile-*` + `src/linux/package.sh` | `./src/linux/package.sh <linux> <arch>`   |

### Build Community Container Images

#### Image targets

| Image        | Dockerfile                  |
| ------------ | --------------------------- |
| `bunkerweb`  | `src/bw/Dockerfile`         |
| `scheduler`  | `src/scheduler/Dockerfile`  |
| `autoconf`   | `src/autoconf/Dockerfile`   |
| `ui`         | `src/ui/Dockerfile`         |
| `api`        | `src/api/Dockerfile`        |
| `all-in-one` | `src/all-in-one/Dockerfile` |

#### Build one image

```sh
docker build -f src/bw/Dockerfile -t local/bunkerweb:dev .
```

#### Build all community images

```sh
set -e

for image in bunkerweb scheduler autoconf ui api all-in-one; do
  case "$image" in
    bunkerweb) dockerfile="src/bw/Dockerfile" ;;
    scheduler) dockerfile="src/scheduler/Dockerfile" ;;
    autoconf) dockerfile="src/autoconf/Dockerfile" ;;
    ui) dockerfile="src/ui/Dockerfile" ;;
    api) dockerfile="src/api/Dockerfile" ;;
    all-in-one) dockerfile="src/all-in-one/Dockerfile" ;;
  esac
  docker build -f "$dockerfile" -t "local/$image:dev" .
done
```

#### Development-only build argument (not for production)

Use this only for local iteration on images that support minification args (`bw`, `ui`, `all-in-one`).
It reduces build time by skipping asset minification, but it does not produce production-grade artefacts.

```sh
docker build -f src/all-in-one/Dockerfile \
  --build-arg SKIP_MINIFY=yes \
  -t local/all-in-one:dev .
```

### Build Linux Packages (`.deb` / `.rpm`)

Linux package generation can be done directly with Docker in 2 steps:

1. Build the package builder image for your distro.
2. Run that image with a host output directory mounted to `/data`.

#### Supported distro identifiers

- `ubuntu`
- `ubuntu-noble`
- `ubuntu-jammy`
- `debian-bookworm`
- `debian-trixie`
- `fedora-44`
- `fedora-45`
- `rhel-8`
- `rhel-9`
- `rhel-10`

=== "Quick local method (recommended)"

    This is the simplest community workflow for local package builds.
    In `-v <host-dir>:/data`, you can choose any host directory you want.
    Generated package files are exported by the container into that same host directory.

    === "Build a `.deb` (Ubuntu example)"

        ```sh
        docker build \
          -t bunkerweb_ubuntu \
          -f src/linux/Dockerfile-ubuntu . && \
        docker run --rm \
          -v "$(pwd)/out/deb:/data" \
          bunkerweb_ubuntu
        ```

        Output:

        - `<your-chosen-host-dir>/bunkerweb.deb` (for the example above: `$(pwd)/out/deb/bunkerweb.deb`)

    === "Build an `.rpm` (Fedora example)"

        ```sh
        docker build \
          -t bunkerweb_fedora44 \
          -f src/linux/Dockerfile-fedora-44 . && \
        docker run --rm \
          -v "$(pwd)/out/rpm:/data" \
          bunkerweb_fedora44
        ```

        Output:

        - `<your-chosen-host-dir>/bunkerweb.rpm` (for the example above: `$(pwd)/out/rpm/bunkerweb.rpm`)

    ##### Development flags (not for production)

    Use these only for local development and troubleshooting:

    - `SKIP_MINIFY=yes` (`docker build --build-arg`): skips static asset minification to speed up builds; output is less optimized.
    - `FPM_DEBUG=yes` (`docker run -e`): enables verbose FPM/debug logs during package creation.
    - `FPM_SKIP_COMPRESSION=yes` (`docker run -e`): disables package compression to speed up packaging and simplify inspection; output packages are larger.

    Do not use these flags for release artefacts intended for users.

    !!! example "Development / troubleshooting example"

        Use this only when debugging package generation (verbose FPM logs, no compression). You can still choose any host directory mounted to `/data`, and artefacts will be written there.

        ```sh
        docker build --build-arg SKIP_MINIFY=yes \
          -t bunkerweb_ubuntu \
          -f src/linux/Dockerfile-ubuntu . && \
        docker run --rm \
          -e FPM_DEBUG=yes \
          -e FPM_SKIP_COMPRESSION=yes \
          -v "$(pwd)/out/deb:/data" \
          bunkerweb_ubuntu
        ```

=== "Scripted method (`package.sh`)"

    Use this if you want the repository naming convention in `package-<linux>/`.

    #### Step 1: build builder image

    Example (`ubuntu`):

    ```sh
    docker build -f src/linux/Dockerfile-ubuntu -t local/bunkerweb-ubuntu:latest .
    ```

    #### Step 2: build package

    ```sh
    chmod +x src/linux/package.sh
    ./src/linux/package.sh ubuntu amd64
    ```

    Artefacts are written to `package-<linux>/`.

    Examples:

    ```sh
    # Debian/Ubuntu package
    docker build -f src/linux/Dockerfile-debian-bookworm -t local/bunkerweb-debian-bookworm:latest .
    ./src/linux/package.sh debian-bookworm amd64

    # RPM package
    docker build -f src/linux/Dockerfile-fedora-44 -t local/bunkerweb-fedora-44:latest .
    ./src/linux/package.sh fedora-44 x86_64
    ```

    !!! abstract "Notes"

        - For RPM, use Linux arch naming (`x86_64`, `aarch64`, ...).
        - For DEB, use Debian arch naming (`amd64`, `arm64`, ...).
        - `curl` is a runtime requirement for scheduler ACME integrations (notably ZeroSSL/EAB flows).
        - Dockerfiles for Linux package builders are preconfigured with their package type:
          - Debian/Ubuntu Dockerfiles run `fpm.sh deb`
          - Fedora/RHEL Dockerfiles run `fpm.sh rpm`

### CI Parity (Reference)

If you want local builds to match CI behaviour, use these workflow references:

- Container builds: `.github/workflows/container-build.yml`
- Linux package builds: `.github/workflows/linux-build.yml`

### Publish Artefacts

Security baseline:

- Never paste real tokens/passwords directly in command lines or shell history.
- Prefer interactive login prompts for local/manual publishing.
- Use short-lived tokens with minimum required scopes.
- Use CI secret stores for automation.
- Unset sensitive environment variables after publishing.

#### Publish Docker images (`docker.io` and `ghcr.io`)

Set your image metadata:

```sh
export VERSION="$(cat src/VERSION)"
export DOCKERHUB_ORG="<dockerhub-org-or-user>"
export GHCR_ORG="<github-org-or-user>"
```

Authenticate registries:

```sh
docker login docker.io
docker login ghcr.io -u "<github-user>"
```

!!! abstract "Notes"

    - The `docker login` commands above prompt for credentials securely (hidden input).
    - For automated pipelines, read credentials from CI secrets and avoid hardcoded values.

Tag and push one image (example: `all-in-one`):

```sh
docker tag local/all-in-one:dev docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:$VERSION
docker tag local/all-in-one:dev ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:$VERSION

docker push docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:$VERSION
docker push ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:$VERSION
```

Optional rolling tag (`latest`) for stable releases only:

```sh
docker tag local/all-in-one:dev docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:latest
docker tag local/all-in-one:dev ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:latest

docker push docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:latest
docker push ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:latest
```

#### Publish Linux packages to Packagecloud

Install and authenticate the `package_cloud` CLI, then upload generated packages.

Install CLI first:

```sh
# Debian/Ubuntu
sudo apt-get update
sudo apt-get install -y ruby-full build-essential
sudo gem install package_cloud

# Fedora/RHEL
sudo dnf install -y ruby rubygems gcc make
sudo gem install package_cloud
```

```sh
export PACKAGECLOUD_REPO="<owner>/<repo>"
read -r -s -p "Packagecloud token: " PACKAGECLOUD_TOKEN
echo
export PACKAGECLOUD_TOKEN
```

Examples:

```sh
# Ubuntu/Debian
package_cloud push "$PACKAGECLOUD_REPO/ubuntu/jammy" package-ubuntu/*.deb
package_cloud push "$PACKAGECLOUD_REPO/debian/bookworm" package-debian-bookworm/*.deb

# Fedora/RHEL
package_cloud push "$PACKAGECLOUD_REPO/fedora/44" package-fedora-44/*.rpm
package_cloud push "$PACKAGECLOUD_REPO/el/9" package-rhel-9/*.rpm
```

!!! abstract "Notes"

    - Use the correct distribution path expected by your Packagecloud repository.
    - Upload only release artefacts; avoid development flags (`SKIP_MINIFY`, `FPM_DEBUG`, `FPM_SKIP_COMPRESSION`) for publish builds.
    - Verify repository retention, metadata, and signing policy before publishing.
    - Run `unset PACKAGECLOUD_TOKEN` once uploads are complete.

!!! tip "Quick Validation"

    ```sh
    # Check generated package files
    ls -lh package-*/*.{deb,rpm} 2>/dev/null || true
    ls -lh bunkerweb-*.pkg 2>/dev/null || true

    # Check local images
    docker image ls | grep -E 'local/(bunkerweb|scheduler|autoconf|ui|api|all-in-one)'
    ```
