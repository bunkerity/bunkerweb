# 集成

## BunkerWeb 云

<figure markdown>
  ![概述](assets/img/bunkerweb-cloud.png){ align=center, width="600" }
  <figcaption>BunkerWeb 云</figcaption>
</figure>

BunkerWeb Cloud 是一种托管的 Web 应用程序防火墙 (WAF) 和反向代理解决方案，使您无需在基础设施中安装 BunkerWeb 即可保护您的 Web 应用程序。通过订阅 BunkerWeb Cloud，您将受益于托管在云端的完整 BunkerWeb 堆栈，并拥有专用资源（8GB RAM，**每**实例 2 CPU，跨 2 个实例复制以实现高可用性，标准版）。

### 主要优势

订购您的 [BunkerWeb Cloud 实例](https://panel.bunkerweb.io/store/bunkerweb-cloud?utm_campaign=self&utm_source=doc)并获得：

- **即时部署**：无需在您的基础设施中进行安装
- **高可用性**：具有自动负载均衡的复制实例
- **集成监控**：访问 Grafana 以进行日志和指标可视化
- **可扩展性**：适应繁重工作负载的专用资源
- **增强的安全性**：针对 Web 威胁的实时 WAF 保护

如果您对 BunkerWeb Cloud 服务感兴趣，请随时[联系我们](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc)，以便我们讨论您的需求。

### 架构概述

#### 简单架构 - 单一服务

```mermaid
graph LR
    A[客户端] -->|HTTPS| B[example.com]
    B -->|DNS 解析| C[负载均衡器54984654.bunkerweb.cloud]
    C -->|流量| D[BunkerWeb CloudWAF + 反向代理]
    D -->|HTTPS/HTTP| E[服务器 example.com客户端基础设施]

    style C fill:#e1f5fe,color:#222
    style D fill:#f3e5f5,color:#222
    style E fill:#e8f5e8,color:#222
```

#### 复杂架构 - 多服务

```mermaid
graph LR
    A[客户端] -->|HTTPS| B[example.comother-example.coman-other-example.com]
    B -->|DNS 解析| C[负载均衡器54984654.bunkerweb.cloud]
    C -->|流量| D[BunkerWeb CloudWAF + 反向代理SSL SNI 已启用]
    D -->|带 SNI 的 HTTPS| E[客户端网关反向代理/LB]
    E -->|内部路由| F[服务 1]
    E -->|内部路由| G[服务 2]
    E -->|内部路由| H[服务 N]

    style C fill:#e1f5fe,color:#222
    style D fill:#f3e5f5,color:#222
    style E fill:#fff3e0,color:#222
    style F fill:#e8f5e8,color:#222
    style G fill:#e8f5e8,color:#222
    style H fill:#e8f5e8,color:#222
```

### 初始配置

#### 1. 管理界面访问

订阅 BunkerWeb Cloud 后，您将收到：

- **BunkerWeb UI 访问 URL**：用于配置服务的界面
- **负载均衡器端点**：格式为 `http://[ID].bunkerweb.cloud` 的唯一 URL
- **Grafana 访问权限**：监控界面和指标可视化
- **分配的资源**：2 个实例，每个实例 8GB RAM 和 2 CPU

#### 2. 首次连接

1. 连接到 BunkerWeb Cloud 界面
2. 配置要保护的服务
3. 访问 Grafana 以可视化您的 BunkerWeb 日志和指标

### DNS 配置

#### 流量重定向到 BunkerWeb Cloud

为了使您的域流量由 BunkerWeb Cloud 处理，您必须配置 DNS 记录：

**所需配置：**

```dns
example.com.        IN  CNAME  54984654.bunkerweb.cloud.
www.example.com.    IN  CNAME  54984654.bunkerweb.cloud.
```

**重要提示：** 将 `54984654` 替换为您在订阅期间提供的负载均衡器标识符。

#### 配置验证

验证 DNS 解析：

```bash
dig example.com
nslookup example.com
```

结果应指向您的 BunkerWeb Cloud 端点。

### 服务配置

#### 单一服务

对于托管在您基础设施上的简单服务：

**在 BunkerWeb UI 中的配置：**

1. **Server Name**：`example.com`
2. **Use Reverse Proxy**：`yes`
3. **Reverse Proxy Host**：`185.87.1.100:443`（您的服务器 IP）

您可以在[反向代理文档](https://docs.bunkerweb.io/1.6/settings/#reverse-proxy)中找到所有配置选项

#### 带 SNI 的多服务

##### 为什么要启用 SNI？

当出现以下情况时，服务器名称指示 (SNI) 是**必不可少**的：

- 多个域指向同一个后端基础设施
- 您的基础设施托管多个具有不同 SSL 证书的服务
- 您在客户端使用了反向代理/网关

##### SNI 配置

**在 BunkerWeb UI 中，针对每个服务：**

```yaml
# 服务 1
SERVICE_NAME: example-com
SERVER_NAME: example.com
REVERSE_PROXY_HOST: https://gateway.internal.domain.com
REVERSE_PROXY_PORT: 443
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: example.com

# 服务 2
SERVICE_NAME: other-example-com
SERVER_NAME: other-example.com
REVERSE_PROXY_HOST: https://gateway.internal.domain.com
REVERSE_PROXY_PORT: 443
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: other-example.com
```

您可以在[反向代理文档](https://docs.bunkerweb.io/1.6/settings/#reverse-proxy)中找到所有配置选项

##### SNI 技术细节

SNI 允许 BunkerWeb Cloud：

1. 在 TLS 连接期间**识别目标服务**
2. **将正确的域名传输**到后端
3. **允许客户端网关**选择正确的证书
4. **正确路由**到适当的服务

**未启用 SNI：**

```mermaid
graph LR
    A[客户端] --> B[BunkerWeb]
    B --> C["网关 (默认证书)"]
    C --> D[SSL 错误]

    style B fill:#f3e5f5,color:#222
    style C fill:#fff3e0,color:#222
    style D fill:#ff4d4d,color:#fff,stroke:#b30000,stroke-width:2px
```

**已启用 SNI：**

```mermaid
graph LR
    A[客户端] --> B[BunkerWeb]
    B --> C["网关 (example.com 特定证书)"]
    C --> D[正确服务]

    style B fill:#f3e5f5,color:#222
    style C fill:#e8f5e8,color:#222
    style D fill:#e8f5e8,color:#222
```

### SSL/TLS 和 SNI 管理

#### SSL 证书

##### BunkerWeb Cloud 侧

BunkerWeb Cloud 自动管理：

- 您的域的 Let's Encrypt 证书
- 自动续订
- 优化的 TLS 配置

##### 客户端基础设施侧

**重要建议：**

1. **使用 HTTPS** 进行 BunkerWeb 与您的服务之间的通信
2. **管理您自己的证书**在您的基础设施上
3. **正确配置 SNI**在您的网关/反向代理上

#### 详细的 SNI 配置

##### 用例：带网关的基础设施

如果您的架构如下所示：

```mermaid
graph LR
    A[BunkerWeb Cloud] --> B[客户端网关]
    B --> C[服务 1]
    B --> D[服务 2]
    B --> E[服务 3]

    style A fill:#f3e5f5,color:#222
    style B fill:#fff3e0,color:#222
    style C fill:#e8f5e8,color:#222
    style D fill:#e8f5e8,color:#222
    style E fill:#e8f5e8,color:#222
```

**BunkerWeb 侧所需的配置：**

```yaml
# example.com 的配置
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: example.com
REVERSE_PROXY_SSL_VERIFY: no  # 如果客户端是自签名证书
REVERSE_PROXY_HEADERS: Host $host

# api.example.com 的配置
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: api.example.com
REVERSE_PROXY_SSL_VERIFY: no
REVERSE_PROXY_HEADERS: Host $host
```

### 客户端网关配置

#### 概述

当您的架构使用客户端的网关/反向代理将流量路由到多个服务时，需要特定的配置来支持 SNI 并确保与 BunkerWeb Cloud 的安全通信。

#### 按技术分类的配置

##### Nginx

<details>
<summary>Nginx 配置</summary>

```nginx
# 支持多服务 SNI 的配置
server {
    listen 443 ssl http2;
    server_name example.com;

    ssl_certificate /path/to/example.com.crt;
    ssl_certificate_key /path/to/example.com.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256;
    ssl_prefer_server_ciphers off;

    # 安全标头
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

        # 超时设置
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

        # API 特定配置
        proxy_buffering off;
        proxy_request_buffering off;
    }
}
```

</details>

##### Traefik

<details>
<summary>Traefik 配置</summary>

**使用 Docker Compose：**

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

**动态配置 (dynamic.yml)：**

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

如果您在 `dynamic.yml` 中定义中间件，通常只需更新该文件即可，因为 Traefik 会自动重新加载文件提供程序的更改。如果您通过 Docker 标签定义中间件，则必须重新创建受影响的容器，Docker 才会把更新后的标签提供给 Traefik。

</details>

##### Apache

<details>
<summary>Apache 配置</summary>

```apache
# 带 SNI 的 Apache 配置
<VirtualHost *:443>
    ServerName example.com
    DocumentRoot /var/www/html

    # SSL 配置
    SSLEngine on
    SSLProtocol all -SSLv3 -TLSv1 -TLSv1.1
    SSLCipherSuite ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256
    SSLHonorCipherOrder off
    SSLCertificateFile /path/to/example.com.crt
    SSLCertificateKeyFile /path/to/example.com.key

    # 安全标头
    Header always set X-Frame-Options DENY
    Header always set X-Content-Type-Options nosniff
    Header always set X-XSS-Protection "1; mode=block"
    Header always set Strict-Transport-Security "max-age=31536000; includeSubDomains"

    # 反向代理配置
    ProxyPass / http://service1:8080/
    ProxyPassReverse / http://service1:8080/
    ProxyPreserveHost On

    # 自定义标头
    ProxyPassReverse / http://service1:8080/
    ProxyPassReverseInterpolateEnv On

    <Proxy *>
        Require all granted
    </Proxy>

    # 日志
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

    # API 特定配置
    ProxyTimeout 300
    ProxyBadHeader Ignore

    ErrorLog ${APACHE_LOG_DIR}/api.example.com_error.log
    CustomLog ${APACHE_LOG_DIR}/api.example.com_access.log combined
</VirtualHost>

# 所需模块配置
LoadModule ssl_module modules/mod_ssl.so
LoadModule proxy_module modules/mod_proxy.so
LoadModule proxy_http_module modules/mod_proxy_http.so
LoadModule headers_module modules/mod_headers.so
```

</details>

##### HAProxy

<details>
<summary>HAProxy 配置</summary>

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

    # SSL 配置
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

    # 安全标头
    http-response set-header X-Frame-Options DENY
    http-response set-header X-Content-Type-Options nosniff
    http-response set-header X-XSS-Protection "1; mode=block"
    http-response set-header Strict-Transport-Security "max-age=31536000; includeSubDomains"

    # 基于 SNI 的路由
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

# 统计界面（可选）
listen stats
    bind *:8404
    stats enable
    stats uri /stats
    stats refresh 30s
    stats admin if TRUE
```

</details>

#### SSL 配置验证

测试 SSL 配置：

```bash
# SSL 连接测试
openssl s_client -connect your-domain.com:443 -servername your-domain.com

# 标头验证
curl -I https://your-domain.com

# SNI 测试
curl -H "Host: example.com" https://54984654.bunkerweb.cloud
```

#### 网关最佳实践

1. **运行状况检查**：为您的服务配置运行状况检查
2. **负载均衡**：使用多个实例以实现高可用性
3. **监控**：监控您的网关指标
4. **安全标头**：添加适当的安全标头
5. **超时**：配置适当的超时以避免阻塞

### BunkerWeb Cloud IP 白名单

#### 为什么要配置白名单？

为了进一步保护您的基础设施，建议在客户端基础设施侧配置 BunkerWeb Cloud IP 地址的白名单。这确保只有来自 BunkerWeb Cloud 的流量才能到达您的后端服务。

我们建议在防火墙级别（iptables 等）进行白名单设置。

#### 要列入白名单的 BunkerWeb Cloud IP 地址

**允许的 IP 地址列表：**

更新的列表可在此处获得：https://repo.bunkerweb.io/cloud/ips

```
# BunkerWeb Cloud IP 地址
4.233.128.18
20.19.161.132
```

#### 按技术分类的白名单配置

##### Nginx

<details>
<summary>Nginx 配置</summary>

```nginx
# 在您的服务器配置中
server {
    listen 443 ssl;
    server_name example.com;

    # BunkerWeb Cloud IP 白名单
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

# 使用 geo 模块进行更灵活的配置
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

    # ... 其余配置
}
```

</details>

##### Traefik

<details>
<summary>Traefik 配置</summary>

```yaml
# dynamic.yml 中的配置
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

**使用 Docker Compose 标签：**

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
<summary>Apache 配置</summary>

```apache
<VirtualHost *:443>
    ServerName example.com

    # BunkerWeb Cloud IP 白名单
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

    # 拒绝访问日志配置
    LogFormat "%h %l %u %t \"%r\" %>s %O \"%{Referer}i\" \"%{User-Agent}i\"" combined
    CustomLog logs/access.log combined
    ErrorLog logs/error.log
</VirtualHost>

# 使用 mod_authz_core 的替代配置
<VirtualHost *:443>
    ServerName api.example.com

    <Directory />
        <RequireAny>
            Require ip 192.168.1.0/24
            Require ip 10.0.0.0/16
            Require ip 172.16.0.0/12
        </RequireAny>
    </Directory>

    # ... 其余配置
</VirtualHost>
```

</details>

##### HAProxy

<details>
<summary>HAProxy 配置</summary>

```haproxy
# haproxy.cfg 中的配置
frontend bunkerweb_frontend
    bind *:443 ssl crt /path/to/certificates/

    # BunkerWeb Cloud 白名单 ACL
    acl bunkerweb_ips src 192.168.1.0/24 10.0.0.0/16 172.16.0.0/12

    # 阻止除非是 BunkerWeb Cloud
    http-request deny unless bunkerweb_ips

    # 安全标头
    http-response set-header X-Frame-Options DENY
    http-response set-header X-Content-Type-Options nosniff

    # 路由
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

##### 系统防火墙 (iptables)

<details>
<summary>iptables 配置</summary>

```bash
#!/bin/bash
# BunkerWeb Cloud 白名单的 iptables 配置脚本

# 清除现有规则
iptables -F
iptables -X

# 默认策略
iptables -P INPUT DROP
iptables -P FORWARD DROP
iptables -P OUTPUT ACCEPT

# 允许环回
iptables -A INPUT -i lo -j ACCEPT

# 允许已建立的连接
iptables -A INPUT -m state --state ESTABLISHED,RELATED -j ACCEPT

# HTTPS 允许 BunkerWeb Cloud IP
iptables -A INPUT -p tcp --dport 443 -s 192.168.1.0/24 -j ACCEPT
iptables -A INPUT -p tcp --dport 443 -s 10.0.0.0/16 -j ACCEPT
iptables -A INPUT -p tcp --dport 443 -s 172.16.0.0/12 -j ACCEPT

# 允许 HTTP 用于 Let's Encrypt（可选）
iptables -A INPUT -p tcp --dport 80 -j ACCEPT

# 允许 SSH（适应您的需求）
iptables -A INPUT -p tcp --dport 22 -j ACCEPT

# 调试日志
iptables -A INPUT -j LOG --log-prefix "DROPPED: "

# 保存规则
iptables-save > /etc/iptables/rules.v4

echo "iptables 配置已成功应用"
```

</details>

#### 白名单最佳实践

1. **监控拒绝**：监控被阻止的访问尝试
2. **定期更新**：保持 IP 列表最新
3. **定期测试**：验证白名单是否正常工作
4. **文档**：记录 IP 更改
5. **警报**：配置 BunkerWeb IP 更改的警报
6. **备份**：保留备份配置以防万一

### REAL_IP 配置和客户端地址恢复

#### 为什么要配置 REAL_IP？

当使用 BunkerWeb Cloud 作为反向代理时，您的后端应用程序看到的 IP 地址是 BunkerWeb Cloud 的 IP 地址，而不是真实客户端的 IP 地址。要检索真实的客户端 IP 地址，需要进行特定配置。

#### BunkerWeb Cloud 侧配置

在 BunkerWeb UI 中，配置 Real IP：

```yaml
USE_REAL_IP: yes # 默认为 no
REAL_IP_FROM: 192.168.0.0/16 172.16.0.0/12 10.0.0.0/8 # 默认
REAL_IP_HEADER: X-Forwarded-For # 默认
REAL_IP_RECURSIVE: yes # 默认
# 如果在 BunkerWeb 前面还使用了 Cloudflare 代理的示例
REAL_IP_FROM_URLS: https://www.cloudflare.com/ips-v4/ https://www.cloudflare.com/ips-v6/
```

您可以在[Real Ip 文档](https://docs.bunkerweb.io/1.6/settings/#real-ip)中找到所有配置选项

#### 客户端基础设施侧配置

##### Nginx

<details>
<summary>Nginx REAL_IP 配置</summary>

```nginx
# 配置受信任的 IP 地址 (BunkerWeb Cloud)
set_real_ip_from 4.233.128.18/32
set_real_ip_from 20.19.161.132/32

# 用于检索真实 IP 的标头
real_ip_header X-Real-IP;

# 使用 X-Forwarded-For 的替代方案
# real_ip_header X-Forwarded-For;

server {
    listen 443 ssl http2;
    server_name example.com;

    # SSL 配置
    ssl_certificate /path/to/example.com.crt;
    ssl_certificate_key /path/to/example.com.key;

    location / {
        proxy_pass http://service1:8080;

        # 将真实 IP 标头转发到后端
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # 使用真实客户端 IP 记录日志
        access_log /var/log/nginx/access.log combined;
    }
}

# 带真实 IP 的自定义日志格式
log_format real_ip '$remote_addr - $remote_user [$time_local] '
                   '"$request" $status $body_bytes_sent '
                   '"$http_referer" "$http_user_agent" '
                   'real_ip="$realip_remote_addr"';
```

</details>

##### Apache

<details>
<summary>Apache REAL_IP 配置</summary>

```apache
# 加载 mod_remoteip 模块
LoadModule remoteip_module modules/mod_remoteip.so

<VirtualHost *:443>
    ServerName example.com

    # SSL 配置
    SSLEngine on
    SSLCertificateFile /path/to/example.com.crt
    SSLCertificateKeyFile /path/to/example.com.key

    # 配置受信任的 IP 地址
    RemoteIPHeader X-Real-IP
    RemoteIPTrustedProxy 4.233.128.18/32
    RemoteIPTrustedProxy 20.19.161.132/32

    # 使用 X-Forwarded-For 的替代方案
    # RemoteIPHeader X-Forwarded-For

    # 反向代理配置
    ProxyPass / http://service1:8080/
    ProxyPassReverse / http://service1:8080/
    ProxyPreserveHost On

    # 转发 IP 标头
    ProxyPassReverse / http://service1:8080/
    ProxyPassReverseInterpolateEnv On

    # 带真实 IP 的日志
    LogFormat "%a %l %u %t \"%r\" %>s %O \"%{Referer}i\" \"%{User-Agent}i\"" combined_real_ip
    CustomLog logs/access.log combined_real_ip
    ErrorLog logs/error.log
</VirtualHost>
```

</details>

##### HAProxy

<details>
<summary>HAProxy REAL_IP 配置</summary>

```haproxy
global
    maxconn 4096
    log stdout local0

defaults
    mode http
    option httplog
    option dontlognull
    option forwardfor

    # 带真实 IP 的日志格式
    log-format "%ci:%cp [%t] %ft %b/%s %Tq/%Tw/%Tc/%Tr/%Ta %ST %B %CC %CS %tsc %ac/%fc/%bc/%sc/%rc %sq/%bq %hr %hs %{+Q}r"

frontend https_frontend
    bind *:443 ssl crt /etc/ssl/certs/

    # BunkerWeb Cloud IP 白名单
    acl bunkerweb_ips src 4.233.128.18/32 20.19.161.132/32
    http-request deny unless bunkerweb_ips

    # 从标头捕获真实 IP
    capture request header X-Real-IP len 15
    capture request header X-Forwarded-For len 50

    # 路由
    acl is_example hdr(host) -i example.com
    use_backend app_servers if is_example

    default_backend app_servers

backend app_servers
    balance roundrobin

    # 添加/保留真实 IP 标头
    http-request set-header X-Original-Forwarded-For %[req.hdr(X-Forwarded-For)]
    http-request set-header X-Client-IP %[req.hdr(X-Real-IP)]

    server app1 service1:8080 check
    server app2 service2:8080 check backup
```

</details>

##### Traefik

<details>
<summary>Traefik REAL_IP 配置</summary>

```yaml
# dynamic.yml 中的配置
http:
  middlewares:
    real-ip:
      ipWhiteList:
        sourceRange:
          - "4.233.128.18/32"
          - "20.19.161.132/32"
        ipStrategy:
          depth: 2  # 受信任代理的数量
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

**traefik.yml (静态) 中的配置：**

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

#### 测试和验证

##### 配置验证

```bash
# 测试 1：检查接收到的标头
curl -H "X-Real-IP: 203.0.113.1" \
     -H "X-Forwarded-For: 203.0.113.1, 192.168.1.100" \
     https://example.com/test-ip

# 测试 2：分析日志
tail -f /var/log/nginx/access.log | grep "203.0.113.1"

# 测试 3：从不同来源测试
curl -v https://example.com/whatismyip
```

#### REAL_IP 最佳实践

1. **安全**：仅信任来自已知来源 (BunkerWeb Cloud) 的 IP 标头
2. **验证**：始终验证标头中接收到的 IP 地址
3. **日志记录**：记录代理 IP 和真实 IP 以进行调试
4. **回退**：如果缺少标头，始终有一个默认值
5. **测试**：定期测试 IP 检测是否正常工作
6. **监控**：监控 IP 模式以检测异常

#### REAL_IP 故障排除

##### 常见问题

1. **IP 总是显示 BunkerWeb 的**：检查受信任代理配置
2. **缺少标头**：检查 BunkerWeb Cloud 侧配置
3. **无效 IP**：实施严格的 IP 验证
4. **日志不正确**：检查日志格式和 real_ip 模块配置

##### 诊断命令

__测试 IP 检测__

```bash
curl -H "X-Real-IP: 1.2.3.4" https://your-domain.com/debug-headers
```

### 监控和可观测性

#### Grafana 访问

您的托管 Grafana 实例使您可以访问：

##### 可用指标

1. **流量概览**

  - 每秒请求数
  - HTTP 状态码
  - 请求地理位置
2. **安全**

  - 被阻止的攻击尝试
  - 检测到的威胁类型
  - 触发的 WAF 规则
3. **性能指标**

  - 请求延迟
  - 后端响应时间
  - 资源利用率

##### 可用日志

1. **访问日志**：所有 HTTP/HTTPS 请求
2. **安全日志**：安全事件和阻止
3. **错误日志**：应用程序和系统错误

##### 警报配置

为以下情况配置 Grafana 警报：

- 异常流量峰值
- 5xx 错误增加
- DDoS 攻击检测
- 后端健康故障

### 最佳实践

#### 安全

1. **使用 HTTPS** 进行所有后端通信
2. **实施 IP 白名单**（如果可能）
3. **配置适当的超时**
4. **启用压缩**以优化性能

#### 性能

1. **优化缓存配置**
2. **使用 HTTP/2** 在客户端
3. **配置运行状况检查** 为您的后端
4. **定期监控指标**

### 故障排除

#### 常见问题

##### 1. SSL/TLS 错误

**症状：** SSL 证书错误

**解决方案：**

```bash
# 检查 SNI 配置
openssl s_client -connect backend.com:443 -servername example.com

# 检查后端证书
openssl x509 -in certificate.crt -text -noout
```

##### 2. 后端超时

**症状：** 504 Gateway Timeout 错误

**解决方案：**

- 增加 `REVERSE_PROXY_CONNECT_TIMEOUT` & `REVERSE_PROXY_SEND_TIMEOUT`
- 检查后端健康状况
- 优化应用程序性能

##### 3. 路由问题

**症状：** 提供错误的服务

**解决方案：**

- 检查 `SERVER_NAME` 配置
- 验证 SNI 配置
- 检查 `Host` 标头

#### 诊断命令

```bash
# 连接测试
curl -v https://your-domain.com

# 使用自定义标头测试
curl -H "Host: example.com" -v https://54984654.bunkerweb.cloud

# DNS 验证
dig +trace example.com

# SSL 测试
openssl s_client -connect example.com:443 -servername example.com
```

#### 技术支持

如需任何技术帮助：

1. **检查日志**在 Grafana 中
2. **验证配置**在 BunkerWeb UI 中
3. **联系支持**并提供配置详细信息和错误日志

## 一体化 (AIO) 镜像 {#all-in-one-aio-image}

<figure markdown>
  ![AIO 架构图占位符](assets/img/aio-graph-placeholder.png){ align=center, width="600" }
  <figcaption>BunkerWeb 一体化架构 (AIO)</figcaption>
</figure>

### 部署 {#deployment}

要部署一体化容器，您只需运行以下命令：

```shell
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

默认情况下，容器暴露：

- 8080/tcp 用于 HTTP
- 8443/tcp 用于 HTTPS
- 8443/udp 用于 QUIC
- 7000/tcp 用于在没有 BunkerWeb 前置的情况下的 Web UI 访问（不建议在生产环境中使用）
- 当 `SERVICE_API=yes` 时，8888/tcp 用于 API（内部使用；建议通过 BunkerWeb 作为反向代理暴露，而不是直接发布）

All-In-One 镜像内置了多个服务，可以使用环境变量进行控制：

- `SERVICE_UI=yes`（默认）- 启用 Web UI 服务
- `SERVICE_SCHEDULER=yes`（默认）- 启用调度器服务
- `SERVICE_API=no`（默认）- 禁用 API 服务（FastAPI 控制平面）
- `AUTOCONF_MODE=no`（默认）- 启用 autoconf 服务
- `USE_REDIS=yes`（默认）- 启用内置的 [Redis](#redis-integration) 实例
- `USE_CROWDSEC=no`（默认）- 默认禁用 [CrowdSec](#crowdsec-integration) 集成
- `HIDE_SERVICE_LOGS=`（可选）- 以逗号分隔的服务列表，用于在容器日志中静默这些服务。可接受的值：`api`、`autoconf`、`bunkerweb`、`crowdsec`、`redis`、`scheduler`、`ui`、`nginx.access`、`nginx.error`、`modsec`。
- **日志记录**：All-in-one 镜像会将每个服务的 stdout 和 stderr 输出到容器输出。请使用 `docker logs bunkerweb-aio`（或您偏好的容器日志驱动）查看并轮转日志：该镜像不会为其 Python 服务写入磁盘日志文件。

需要一个命名卷（或绑定挂载）来持久化容器内 `/data` 目录下的 SQLite 数据库、缓存和备份：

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

!!! warning "使用本地文件夹存储持久化数据"
    一体化容器以内置的 **非特权用户（UID 101、GID 101）** 运行各项服务。这能够提升安全性：即便组件被攻破，也无法在宿主机上获得 root 权限（UID/GID 0）。

    如果挂载了一个**本地文件夹**，请确保目录权限允许该非特权用户写入：

    ```shell
    mkdir bw-data && \
    chown root:101 bw-data && \
    chmod 770 bw-data
    ```

    如果目录已存在，可以执行：

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    在使用 [Docker 无根模式](https://docs.docker.com/engine/security/rootless) 或 [Podman](https://podman.io/) 时，容器内的 UID/GID 会被重新映射。请先检查自己的 `subuid` 与 `subgid` 范围：

    ```shell
    grep ^$(whoami): /etc/subuid && \
    grep ^$(whoami): /etc/subgid
    ```

    例如，如果起始值是 **100000**，对应的映射 UID/GID 将是 **100100**（100000 + 100）：

    ```shell
    mkdir bw-data && \
    sudo chgrp 100100 bw-data && \
    chmod 770 bw-data
    ```

    或者，如果目录已存在：

    ```shell
    sudo chgrp -R 100100 bw-data && \
    sudo chmod -R 770 bw-data
    ```

### API 集成

一体化镜像内嵌了 BunkerWeb API。它默认是禁用的，可以通过设置 `SERVICE_API=yes` 来启用。

!!! warning "安全"
    API 是一个特权控制平面。不要直接将其暴露在互联网上。请将其保留在内部网络上，使用 `API_WHITELIST_IPS` 限制源 IP，要求身份验证（`API_TOKEN` 或 API 用户 + Biscuit），并最好通过 BunkerWeb 作为反向代理在一个难以猜测的路径上访问它。

快速启用（独立）— 发布 API 端口；仅用于测试：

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

推荐（在 BunkerWeb 之后）— 不要发布 `8888`；而是反向代理它：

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
      api.example.com_REVERSE_PROXY_HOST: "http://127.0.0.1:8888" # 内部 API 端点

      # API 设置
      SERVICE_API: "yes"
      # 设置强壮的凭据并且只允许可信的 IP/网络（详见下文）
      API_USERNAME: "changeme"
      API_PASSWORD: "StrongP@ssw0rd"
      API_ROOT_PATH: "/api-<unguessable>" # 需与 REVERSE_PROXY_URL 保持一致

      # 默认停用 UI；改为 "yes" 可启用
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

有关身份验证、权限 (ACL)、速率限制、TLS 和配置选项的详细信息，请参阅 [API 文档](api.md)。

### 访问设置向导

在创建管理员之前，任何能访问 `/setup` 的人都可以创建该账户：请参阅[如何保护设置向导](quickstart-guide.md#protect-the-setup-wizard)。

默认情况下，当您首次运行 AIO 容器时，设置向导会自动启动。要访问它，请按照以下步骤操作：

1.  **启动 AIO 容器**，如[上文](#deployment)所述，确保 `SERVICE_UI=yes` (默认)。
2.  通过您的主要 BunkerWeb 端点**访问 UI**，例如 `https://your-domain`。

> 请按照[快速入门指南](quickstart-guide.md#complete-the-setup-wizard)中的后续步骤设置 Web UI。

### Redis 集成 {#redis-integration}

BunkerWeb **一体化**镜像开箱即用地包含了 Redis，用于[持久化封禁和报告](advanced.md#persistence-of-bans-and-reports)。请注意：

- 只有在 `USE_REDIS=yes` **且** `REDIS_HOST` 保持默认值 (`127.0.0.1`/`localhost`) 时，内置 Redis 服务才会启动。
- 它仅监听容器的回环接口，因此只能被容器内部的进程访问，其他容器或宿主机无法直接访问。
- 仅当你已经准备好外部 Redis/Valkey 终端时才覆盖 `REDIS_HOST`，否则内置实例将不会启动。
- 若要完全禁用 Redis，请设置 `USE_REDIS=no`。
- **配置优先级（重要）：** 内置 Redis 从 `/var/lib/bunkerweb/redis-runtime.conf` 启动，该文件在启动时通过复制 `/etc/redis.conf` 并**仅为配置文件未指定的指令**追加环境变量驱动的默认值生成。因此挂载的自定义 `/etc/redis.conf` 始终优先；下列环境变量仅用于填补缺失。
- **内存调优：** 默认值遵循 [Redis 最佳实践](features.md#redis-best-practices)——`maxmemory 256mb` 与 `maxmemory-policy volatile-lru`。当配置文件未固定这些值时，可通过 `REDIS_MAXMEMORY` 和 `REDIS_MAXMEMORY_POLICY` 覆盖。
- **持久化覆盖：** `REDIS_APPENDONLY=yes|no` 切换 AOF（默认 `yes`）；RDB 快照通过 `REDIS_SAVE` 以及可选的 `REDIS_SAVE_0`、`REDIS_SAVE_1`、…… 配置，每个变量提供一对 `save <秒> <变更>`（例如 `REDIS_SAVE_0="900 1"`、`REDIS_SAVE_1="300 10"`）。一旦设置其中任意一个，就会替换内置的 `900 1 / 300 10 / 60 10000` 默认集；空值会写出 `save ""`，禁用 RDB。当配置文件自身已声明 `save` 时忽略。
- **认证：** 当 `REDIS_PASSWORD` 被设置且配置文件尚未定义 `requirepass` 时，内置 Redis 将以 `requirepass` 启动，使 BunkerWeb 客户端和服务端保持一致。内置服务端仅支持默认用户——仅当连接启用 ACL 的外部 Redis 时才设置 `REDIS_USERNAME`。
- Redis 日志在 Docker 日志和 `/var/log/bunkerweb/redis.log` 中以 `[REDIS]` 前缀出现。

### 日志保留 {#aio-log-retention}

与其他 Docker 镜像不同，一体化镜像会将 `access.log`、`error.log` 和 `modsec_audit.log` 保留为 `/var/log/bunkerweb/` 下的真实文件。日志流会读取这些文件，为每一行添加前缀并应用 `HIDE_SERVICE_LOGS`，内置的 CrowdSec 解析器和 Web UI 的日志查看器也会从磁盘读取它们。

- 该镜像内置 `logrotate`，并在 supervisor 下每小时运行一次。轮转失败会在容器日志中以 `[LOGROTATE]` 前缀报告。
- 策略与 Linux 软件包安装的相同，位于 `/etc/logrotate.d/bunkerweb`：任何匹配 `/var/log/bunkerweb/*.log` 的文件都会每天轮转，若超过 100 MB 则提前轮转，保留十四个编号的历史版本，并使用 `copytruncate` 进行轮转。
- `copytruncate` 会原地清空文件而不是重命名它，因此文件会保留其 inode。日志流、CrowdSec 解析器和日志查看器无需重启即可在轮转后继续跟踪它，并且 ModSecurity 会持续写入正确的文件，即使它从未重新打开其审计日志。
- 如需更改阈值或历史版本数量，请将您自己的文件挂载到 `/etc/logrotate.d/bunkerweb`。如需完全禁用轮转并自行管理保留策略，请将一个空文件挂载到同一路径；将卷挂载到 `/var/log/bunkerweb` 只会改变数据的存放位置，并不会阻止容器内运行的 `logrotate` 继续对其进行轮转。

参见[日志文件保留策略](advanced.md#log-file-retention)，了解其他集成方式如何处理这一点。

### CrowdSec 集成 {#crowdsec-integration}

BunkerWeb **一体化** Docker 镜像完全集成了 CrowdSec——无需额外的容器或手动设置。请按照以下步骤在您的部署中启用、配置和扩展 CrowdSec。

默认情况下，CrowdSec 是**禁用**的。要开启它，只需添加 `USE_CROWDSEC` 环境变量：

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

* **内置的 CrowdSec 代理仅在**容器设置了无前缀的环境变量 `USE_CROWDSEC=yes` 且 `CROWDSEC_API` 指向本地时才会启动。仅为单个服务启用 CrowdSec（`www.example.com_USE_CROWDSEC=yes`）不会启动它。
*   当 `USE_CROWDSEC=yes` 时，入口点将：

    1.  **注册**并**启动**本地 CrowdSec 代理（通过 `cscli`）。
    2.  **安装或升级**默认的集合和解析器。
    3.  **配置** `crowdsec-bunkerweb-bouncer/v1.6` 拦截器。

!!! warning "注册会将您的实例接入 CrowdSec 中央 API"

    第 1 步会将代理注册到 CrowdSec 的中央 API（CAPI），这是一个双向交换。您的实例会**接收**社区封禁列表，同时会为每一条由未修改的 Hub 场景触发的告警**发送**信号：场景名称、哈希与版本、决策时间戳、机器标识，以及攻击者 IP 地址和可用时的地理位置数据。自定义场景、被修改的场景和手动决策不会被发送。如需纯本地部署，请参阅[禁用中央 API](#禁用中央-api)。

---

#### 默认集合和解析器

在首次启动时（或升级后），这些资产会自动安装并保持最新：

| 类型       | 名称                                    | 目的                                                                                                                                                         |
| ---------- | --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **集合**   | `bunkerity/bunkerweb`                   | 保护 Nginx 服务器免受各种基于 HTTP 的攻击，从暴力破解到注入尝试。                                                                                            |
| **集合**   | `crowdsecurity/appsec-virtual-patching` | 提供一个动态更新的 WAF 风格规则集，针对已知的 CVE，每日自动修补以保护 Web 应用程序免受新发现的漏洞影响。                                                     |
| **集合**   | `crowdsecurity/appsec-generic-rules`    | 对 `crowdsecurity/appsec-virtual-patching` 进行补充，提供针对通用应用层攻击模式的启发式规则——例如枚举、路径遍历和自动化探测——填补了尚无 CVE 特定规则的空白。 |
| **解析器** | `crowdsecurity/geoip-enrich`            | 用 GeoIP 上下文丰富事件                                                                                                                                      |

<details>
<summary><strong>内部工作原理</strong></summary>

入口点脚本调用：

```bash
cscli hub update
cscli install collection bunkerity/bunkerweb
cscli install collection crowdsecurity/appsec-virtual-patching
cscli install collection crowdsecurity/appsec-generic-rules
cscli install parser     crowdsecurity/geoip-enrich
```

</details>

!!! info "Docker 中看不到集合？"
    如果在容器内执行 `cscli collections list` 仍然看不到 `bunkerity/bunkerweb`，请运行 `docker exec -it bunkerweb-aio cscli hub update`，然后重启容器（`docker restart bunkerweb-aio`），以刷新本地 hub 缓存。

---

#### 添加额外的集合

需要更多的覆盖范围？使用一个以空格分隔的 Hub 集合列表来定义 `CROWDSEC_EXTRA_COLLECTIONS`：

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

!!! info "内部工作原理"

    脚本会遍历每个名称并根据需要进行安装或升级——无需手动步骤。

---

#### 禁用特定解析器

如果您想保留默认设置但明确禁用一个或多个解析器，请通过 `CROWDSEC_DISABLE_PARSERS` 提供一个以空格分隔的列表：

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

注意：
- 该列表在安装/更新所需项目后应用；只有您列出的解析器会被移除。
- 使用 `cscli parsers list` 显示的 hub slug（例如，`crowdsecurity/geoip-enrich`）。

---

#### 禁用中央 API {#禁用中央-api}

若要选择退出 Central API 和 Console 注册（不发送任何信号，也不拉取社区黑名单），请将 `DISABLE_ONLINE_API` 设为 `true`。这不会停止 hub 更新：无论此设置如何，collection 和 parser 目录仍会从 CrowdSec hub 获取：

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

这与 CrowdSec 官方镜像使用的变量名相同，现有配置可以直接沿用。

注意事项：
- 您的实例将停止**发送**攻击信号，也不再**接收**社区封禁列表。本地检测与处置不受影响：已安装的场景照常运行并继续封禁。
- 该设置在每次启动时读取，因此之后可以重新启用。如果实例此前已注册，禁用时会删除已存储的凭据，重新启用时会再次注册。
- 仅在 CrowdSec 于容器内运行时生效。若 `CROWDSEC_API` 指向远程实例，则以该实例的中央 API 设置为准。

---

#### 定期 Hub 更新

默认情况下，`cscli hub update` 和集合升级仅在 all-in-one 容器启动时运行。若要在容器重启之间保持 AppSec 虚拟补丁、场景和解析器为最新状态，可设置 `CROWDSEC_HUB_AUTO_UPDATE=yes` 启用定期更新：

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

注意事项：
- `CROWDSEC_HUB_AUTO_UPDATE` 默认为 `no`（设为 `yes` 或 `true` 启用）。
- `CROWDSEC_HUB_UPDATE_INTERVAL` 指定更新间隔秒数（默认 `86400`，即 24 小时；最小值 `3600`，即 1 小时——低于 `3600` 的值会被自动限制为 `3600`，以避免高频请求 CrowdSec Hub）。上次成功运行的时间戳保存在 `/var/lib/crowdsec` 下，因此容器重启或重载不会导致定时更新被无限推迟。
- 以 `nginx` 用户运行 `cscli hub update` 和 `cscli hub upgrade`，重新应用 `CROWDSEC_DISABLE_PARSERS`（注意：CrowdSec 会将移除了依赖项的集合标记为 tainted，并在未加 `--force` 时跳过其升级），在停止 CrowdSec 之前先用 `crowdsec -t -no-api` 校验磁盘上的配置，仅在 hub 条目或数据文件发生变化时重启受管理的 `crowdsec` 进程（不会重启 NGINX），并在重启后探测 LAPI（以及启用时的本地 AppSec）是否就绪。
- **重启窗口：** 在 `crowdsec` 重启期间（通常为数秒，较慢硬件上会更久），Local API（`127.0.0.1:8000`）和 AppSec（`127.0.0.1:7422`）会短暂不可用，日志采集也会暂停。在 `stream` 模式下，已缓存的 IP 决策会继续生效；在 `live` 模式下，未命中的 IP 查询会回退到已恢复的决策并在通常情况下放行，但如果无法刷新执行检查点，则会返回封禁。对于启用了 AppSec 的服务，此窗口期内的请求将按 `CROWDSEC_APPSEC_FAILURE_ACTION` 处理（`passthrough` 会跳过 AppSec 检查；`deny` 会按回退动作拒绝请求）。
- 仅在 CrowdSec 运行于容器内时生效（`USE_CROWDSEC=yes` 且 `CROWDSEC_API` 指向本地）。更新器日志以 `[CROWDSEC-HUB]` 为前缀，并受 `HIDE_SERVICE_LOGS` 中的 `crowdsec` 键控制。

---

#### AppSec 开关

CrowdSec [AppSec](https://docs.crowdsec.net/docs/appsec/intro/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) 功能——由 `appsec-virtual-patching` 和 `appsec-generic-rules` 集合提供支持——**默认启用**。

要**禁用**所有 AppSec (WAF/虚拟补丁) 功能，请设置：

```bash
-e CROWDSEC_APPSEC_URL=""
```

这实际上会关闭 AppSec 端点，因此不会应用任何规则。

---

#### 外部 CrowdSec API

如果您操作一个远程 CrowdSec 实例，请将容器指向您的 API：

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

*   当 `CROWDSEC_API` 不是 `127.0.0.1` 或 `localhost` 时，将跳过**本地注册**。
*   使用外部 API 时，**AppSec** 默认是禁用的。要启用它，请将 `CROWDSEC_APPSEC_URL` 设置为您期望的端点。
*   拦截器注册仍然会针对远程 API 进行。
*   要重用现有的拦截器密钥，请提供 `CROWDSEC_API_KEY` 并附上您预先生成的令牌。

---

!!! tip "更多选项"
    有关所有 CrowdSec 选项的全面介绍（自定义场景、日志、故障排除等），请参阅 [BunkerWeb CrowdSec 插件文档](features.md#crowdsec)或访问[官方 CrowdSec 网站](https://www.crowdsec.net/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs)。

## Docker {#docker}

<figure markdown>
  ![概述](assets/img/integration-docker.svg){ align=center, width="600" }
  <figcaption>Docker 集成</figcaption>
</figure>

使用 BunkerWeb 作为 [Docker](https://www.docker.com/) 容器提供了一种方便直接的方法来测试和使用该解决方案，特别是如果您已经熟悉 Docker 技术。

为了方便您的 Docker 部署，我们在 [Docker Hub](https://hub.docker.com/r/bunkerity/bunkerweb) 上提供了支持多种架构的预构建镜像。这些预构建镜像经过优化，可用于以下架构：

- x64 (64位)
- x86
- armv8 (ARM 64位)
- armv7 (ARM 32位)

通过从 Docker Hub 获取这些预构建镜像，您可以快速在您的 Docker 环境中拉取并运行 BunkerWeb，无需进行广泛的配置或设置过程。这种简化的方法让您能够专注于利用 BunkerWeb 的功能，而无需不必要的复杂性。

无论您是进行测试、开发应用程序还是在生产中部署 BunkerWeb，Docker 容器化选项都提供了灵活性和易用性。采用这种方法使您能够充分利用 BunkerWeb 的功能，同时利用 Docker 技术的优势。

```shell
docker pull bunkerity/bunkerweb:1.6.21-rc1
```

Docker 镜像也可在 [GitHub packages](https://github.com/orgs/bunkerity/packages?repo_name=bunkerweb) 上找到，可以使用 `ghcr.io` 仓库地址下载：

```shell
docker pull ghcr.io/bunkerity/bunkerweb:1.6.21-rc1
```

Docker 集成的关键概念包括：

- **环境变量**：使用环境变量轻松配置 BunkerWeb。这些变量允许您自定义 BunkerWeb 行为的各个方面，例如网络设置、安全选项和其他参数。
- **调度器容器**：使用一个名为[调度器](concepts.md#scheduler)的专用容器来管理配置和执行作业。
- **网络**：Docker 网络在 BunkerWeb 的集成中扮演着至关重要的角色。这些网络有两个主要目的：向客户端公开端口以及连接到上游 Web 服务。通过公开端口，BunkerWeb 可以接受来自客户端的传入请求，允许他们访问受保护的 Web 服务。此外，通过连接到上游 Web 服务，BunkerWeb 可以高效地路由和管理流量，提供增强的安全性和性能。

!!! info "数据库后端"
    请注意，我们的说明假设您正在使用 SQLite 作为默认的数据库后端，这是由 `DATABASE_URI` 设置配置的。但是，也支持其他数据库后端。有关更多信息，请参阅仓库的 [misc/integrations 文件夹](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations)中的 docker-compose 文件。

### Docker 镜像标签 {#docker-image-tags}

每个镜像都以相同的标签发布到 Docker Hub（`bunkerity/`）、GHCR（`ghcr.io/bunkerity/`）和 GitLab 镜像仓库（`registry.gitlab.com/bunkerity/bunkerweb/`）。`X.Y` 表示次版本号，例如 `1.6`；`X.Y.Z` 表示完整版本号，例如 `1.6.18`。

| 标签                              | 指向                                         | 适用场景                                 |
| --------------------------------- | -------------------------------------------- | ---------------------------------------- |
| `X.Y.Z`、`X.Y.Z-rcN`              | 某个确定的正式版本或候选版本，永不移动       | 生产环境：请固定使用这些标签             |
| `latest`                          | 所有次版本中最新的稳定版本                   | 快速测试：新的次版本发布后会随之跳转     |
| `X.Y`                             | 该次版本中最新的稳定版本                     | 跟随某个次版本并获取其补丁版本           |
| `X.Y-edge`                        | 该次版本中最新的候选版本或稳定版本           | 提前试用下一个版本，稳定后继续跟随       |
| `X.Y-rc`、`X.Y-beta`、`X.Y-alpha` | 该次版本中最新的候选版本、Beta 版或 Alpha 版 | 测试某个次版本的预发布版本               |
| `rc`、`beta`                      | 最后发布的候选版本或 Beta 版，不区分版本号；重新发布旧版本会使标签回退 | 旧名称：请优先使用上面按次版本区分的标签 |
| `testing`                         | 来自 staging 流水线的最新构建（`staging` 和 `fix-cve` 分支或手动运行） | 测试尚未发布的更改，切勿用于生产环境     |
| `dev`                             | 来自 dev 流水线的最新构建（`dev` 分支或手动运行） | 贡献者使用，切勿用于生产环境             |

只有第一行是不可变的。其他标签会在发布新构建时移动，因此生产环境请使用完整版本标签，并有计划地更新。

### 环境变量

设置通过 Docker 环境变量传递给调度器：

```yaml
...
services:
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    environment:
      - MY_SETTING=value
      - ANOTHER_SETTING=another value
    volumes:
      - bw-storage:/data # 用于持久化缓存和备份等其他数据
...
```

!!! info "完整列表"
    有关环境变量的完整列表，请参阅文档的[设置部分](features.md)。

!!! tip "跳过带标签的容器"
    当某个容器应被 autoconf 忽略时，请在控制器上设置 `DOCKER_IGNORE_LABELS`。提供以空格或逗号分隔的标签键列表（例如 `bunkerweb.SERVER_NAME`）或仅提供后缀（`SERVER_NAME`）。任何带有匹配标签的容器或自定义配置来源在发现过程中都会被跳过，并且在转换设置时会忽略该标签。

!!! info "KEEP_CONFIG_ON_RESTART"
    与上述设置不同，`KEEP_CONFIG_ON_RESTART` 由 `bunkerweb` 容器自身的入口点直接从其进程环境中读取，而不是从调度器或数据库读取，因此必须在 `bunkerweb` 容器本身上设置。设置为 `yes` 可在容器重启时保留之前生成的配置，而不是渲染加载配置。如果保留的配置无法启动，实例会回退到加载配置，直到调度器推送最新配置。被中断的配置安装（容器被终止、内存不足）不会被保留：下次启动时会改为渲染加载配置。默认值为 `no`。

### 使用 Docker secrets

与其通过环境变量传递敏感设置，不如将它们存储为 Docker secrets。对于每个您想要保护的设置，创建一个名称与设置键（大写）匹配的 Docker secret。BunkerWeb 的入口点脚本会自动从 `/run/secrets` 加载 secrets 并将它们导出为环境变量。

示例：
```bash
# 为 ADMIN_PASSWORD 创建一个 Docker secret
echo "S3cr3tP@ssw0rd" | docker secret create ADMIN_PASSWORD -
```

部署时挂载 secrets：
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

这确保了敏感设置不会出现在环境和日志中。

### 调度器

[调度器](concepts.md#scheduler) 在其自己的容器中运行，该容器也可在 Docker Hub 上找到：

```shell
docker pull bunkerity/bunkerweb-scheduler:1.6.21-rc1
```

!!! info "BunkerWeb 设置"

    自 `1.6.0` 版本起，调度器容器是您定义 BunkerWeb 设置的地方。然后，调度器将配置推送到 BunkerWeb 容器。

    ⚠ **重要提示**：所有与 API 相关的设置（例如 `API_HTTP_PORT`、`API_LISTEN_IP`、`API_SERVER_NAME`、`API_WHITELIST_IP`，如果您使用 `API_TOKEN` 的话也包括它）**也必须在 BunkerWeb 容器中定义**。这些设置必须在两个容器中保持一致；否则，BunkerWeb 容器将不接受来自调度器的 API 请求。

    ```yaml
    x-bw-api-env: &bw-api-env
      # 我们使用一个锚点来避免在两个容器中重复相同的设置
      API_HTTP_PORT: "5000" # 默认值
      API_LISTEN_IP: "0.0.0.0" # 默认值
      API_SERVER_NAME: "bwapi" # 默认值
      API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24" # 根据您的网络设置来配置
      # 可选的令牌；如果设置，调度器会发送 Authorization: Bearer <token>
      API_TOKEN: ""

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        environment:
          # 这将为 BunkerWeb 容器设置 API
          <<: *bw-api-env
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          # 这将为调度器容器设置 API
          <<: *bw-api-env
        volumes:
          - bw-storage:/data # 用于持久化缓存和备份等其他数据
        restart: "unless-stopped"
        networks:
          - bw-universe
    ...
    ```

需要一个卷来存储调度器使用的 SQLite 数据库和备份：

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

!!! warning "为持久化数据使用本地文件夹"
    调度器在容器内以**UID 101 和 GID 101 的非特权用户**身份运行。这增强了安全性：万一漏洞被利用，攻击者将不会拥有完全的 root (UID/GID 0) 权限。

    但是，如果您为持久化数据使用**本地文件夹**，您必须**设置正确的权限**，以便非特权用户可以向其中写入数据。例如：

    ```shell
    mkdir bw-data && \
    chown root:101 bw-data && \
    chmod 770 bw-data
    ```

    或者，如果文件夹已经存在：

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    如果您正在使用[无根模式的 Docker](https://docs.docker.com/engine/security/rootless) 或 [Podman](https://podman.io/)，容器中的 UID 和 GID 将映射到主机上不同的 UID 和 GID。您首先需要检查您的初始 subuid 和 subgid：

    ```shell
    grep ^$(whoami): /etc/subuid && \
    grep ^$(whoami): /etc/subgid
    ```

    例如，如果您的值为 **100000**，则映射的 UID/GID 将为 **100100** (100000 + 100)：

    ```shell
    mkdir bw-data && \
    sudo chgrp 100100 bw-data && \
    chmod 770 bw-data
    ```

    或者如果文件夹已经存在：

    ```shell
    sudo chgrp -R 100100 bw-data && \
    sudo chmod -R 770 bw-data
    ```

### 调度器容器设置

调度器是控制面的 worker，会读取设置、渲染配置并推送到 BunkerWeb 实例。配置在此集中，包含默认值和可接受值。

#### 配置来源与优先级

1. 环境变量（包含 Docker/Compose `environment:`）
2. `/run/secrets/<VAR>` 下的 secrets（由 entrypoint 自动加载）
3. 内置默认值

#### 配置参考（高级用户）

##### 运行时与安全

| Setting                         | 描述                                                                                                                                                                                           | 接受的值                                | 默认值                        |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------- | ----------------------------- |
| `HEALTHCHECK_INTERVAL`          | 调度器健康检查的间隔秒数                                                                                                                                                                       | 整秒                                    | `30`                          |
| `RELOAD_MIN_TIMEOUT`            | 连续两次 reload 之间的最小秒数                                                                                                                                                                 | 整秒                                    | `5`                           |
| `SEND_FILES_MIN_TIMEOUT`        | 推送配置和缓存目录时的最小读取超时；显式设定的值绝不会被降低，仅由服务数量推导出的超时值会被限制在 120 秒以内，因此实际生效的超时取两者中较大者。连接超时固定为 5 秒，正文发送有其独立的超时。 | 整秒                                    | `30`                          |
| `DISABLE_CONFIGURATION_TESTING` | 应用前跳过配置测试                                                                                                                                                                             | `yes` 或 `no`                           | `no`                          |
| `IGNORE_FAIL_SENDING_CONFIG`    | 即便部分实例未收到配置也继续                                                                                                                                                                   | `yes` 或 `no`                           | `no`                          |
| `IGNORE_REGEX_CHECK`            | 跳过设置的正则校验（与 autoconf 共享）                                                                                                                                                         | `yes` 或 `no`                           | `no`                          |
| `SCHEDULER_MAX_WORKERS`         | 调度器作业执行器的最大工作线程数。每个运行线程可占用一个数据库连接，从而限制调度器侧的连接池压力。若解析值超过 `DATABASE_POOL_SIZE` + `DATABASE_POOL_MAX_OVERFLOW`，启动时会输出警告。         | 正整数                                  | `min(8, max(2, cpu_count*2))` |
| `TZ`                            | 调度器日志、类 cron 任务、备份和时间戳使用的时区                                                                                                                                               | TZ 数据库名（如 `UTC`、`Europe/Paris`） | unset（容器默认，通常为 UTC） |

##### 数据库

| Setting                 | 描述                                           | 接受的值              | 默认值                                    |
| ----------------------- | ---------------------------------------------- | --------------------- | ----------------------------------------- |
| `DATABASE_URI`          | 主数据库 DSN（与 autoconf 和实例共享）         | SQLAlchemy DSN        | `sqlite:////var/lib/bunkerweb/db.sqlite3` |
| `DATABASE_URI_READONLY` | 可选只读 DSN；若只有它可用，调度器会降级为只读 | SQLAlchemy DSN 或留空 | unset                                     |

##### 日志

| Setting                         | 描述                                                                                                                                                          | 接受的值                                        | 默认值                                                                         |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------- | ------------------------------------------------------------------------------ |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | 基础/覆盖日志级别                                                                                                                                             | `debug`, `info`, `warning`, `error`, `critical` | `info`                                                                         |
| `LOG_TYPES`                     | 目标                                                                                                                                                          | 空格分隔 `stderr`/`file`/`syslog`               | `stderr`                                                                       |
| `SCHEDULER_LOG_TO_FILE`         | 兼容旧配置的便捷选项：设置后，如果 `LOG_TYPES` 包含 `file` 且您没有显式设置 `LOG_FILE_PATH`，则 `LOG_FILE_PATH` 默认使用 `/var/log/bunkerweb/scheduler.log`。 | `yes` 或 `no`                                   | `no`                                                                           |
| `LOG_FILE_PATH`                 | 自定义日志路径（当 `LOG_TYPES` 包含 `file` 时使用）                                                                                                           | 文件路径                                        | 当 `LOG_TYPES` 包含 `file` 时为 `/var/log/bunkerweb/scheduler.log`，否则 unset |
| `LOG_SYSLOG_ADDRESS`            | Syslog 目标（`udp://host:514`、`tcp://host:514` 或 socket 路径）                                                                                              | Host:port、带协议前缀的主机或 socket            | unset                                                                          |
| `LOG_SYSLOG_TAG`                | Syslog 标识/tag                                                                                                                                               | 字符串                                          | `bw-scheduler`                                                                 |

### UI 容器设置

UI 容器同样遵循 `TZ`，用于本地化日志和计划任务（例如 UI 发起的清理任务）。

| Setting | 描述                    | 接受的值                                | 默认值                        |
| ------- | ----------------------- | --------------------------------------- | ----------------------------- |
| `TZ`    | UI 日志和计划动作的时区 | TZ 数据库名（如 `UTC`、`Europe/Paris`） | unset（容器默认，通常为 UTC） |

#### 日志

| Setting                         | 描述                                                                    | 接受的值                                        | 默认值                                                           |
| ------------------------------- | ----------------------------------------------------------------------- | ----------------------------------------------- | ---------------------------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | 基础日志级别 / 覆盖                                                     | `debug`, `info`, `warning`, `error`, `critical` | `info`                                                           |
| `LOG_TYPES`                     | 目标                                                                    | 空格分隔的 `stderr`/`file`/`syslog`             | `stderr`                                                         |
| `LOG_FILE_PATH`                 | 文件日志路径（当 `LOG_TYPES` 含 `file` 或 `CAPTURE_OUTPUT=yes` 时使用） | 文件路径                                        | 当启用 file/capture 时为 `/var/log/bunkerweb/ui.log`，否则 unset |
| `LOG_SYSLOG_ADDRESS`            | Syslog 目标（`udp://host:514`、`tcp://host:514`、socket）               | Host:port、带协议前缀的主机或路径               | unset                                                            |
| `LOG_SYSLOG_TAG`                | Syslog 标识/tag                                                         | 字符串                                          | `bw-ui`                                                          |
| `CAPTURE_OUTPUT`                | 将 Gunicorn stdout/stderr 发送到配置的日志输出                          | `yes` 或 `no`                                   | `no`                                                             |

### 网络

默认情况下，BunkerWeb 容器在（容器内部）**8080/tcp** 端口上监听 **HTTP**，在 **8443/tcp** 端口上监听 **HTTPS**，在 **8443/udp** 端口上监听 **QUIC**。

!!! warning "在无根模式或使用 Podman 时的特权端口"
    如果您正在使用[无根模式的 Docker](https://docs.docker.com/engine/security/rootless) 并希望将特权端口（< 1024），如 80 和 443，重定向到 BunkerWeb，请参阅[此处](https://docs.docker.com/engine/security/rootless/#exposing-privileged-ports)的先决条件。

    如果您正在使用 [Podman](https://podman.io/)，可以降低非特权端口的最小数量：
    ```shell
    sudo sysctl net.ipv4.ip_unprivileged_port_start=1
    ```

使用 Docker 集成时，典型的 BunkerWeb 堆栈包含以下容器：

- BunkerWeb
- 调度器
- 您的服务

出于深度防御的目的，我们强烈建议创建至少三个不同的 Docker 网络：

- `bw-services`：用于 BunkerWeb 和您的 Web 服务
- `bw-universe`：用于 BunkerWeb 和调度器
- `bw-db`：用于数据库（如果您正在使用）

为了保护调度器和 BunkerWeb API 之间的通信，**请授权 API 调用**。使用 `API_WHITELIST_IP` 设置来指定允许的 IP 地址和子网。为了更强的保护，请在两个容器中设置 `API_TOKEN`；调度器将自动包含 `Authorization: Bearer <token>`。

**强烈建议为 `bw-universe` 网络使用静态子网**以增强安全性。通过实施这些措施，您可以确保只有授权的源才能访问 BunkerWeb API，从而降低未经授权的访问或恶意活动的风险：

```yaml
x-bw-api-env: &bw-api-env
  # 我们使用一个锚点来避免在两个容器中重复相同的设置
  API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
  API_TOKEN: "" # 可选的 API 令牌
  # 可选的 API 令牌，用于经过身份验证的 API 访问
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
      BUNKERWEB_INSTANCES: "bunkerweb" # 这个设置是强制性的，用来指定 BunkerWeb 实例
    volumes:
      - bw-storage:/data # 用于持久化缓存和备份等其他数据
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
        - subnet: 10.20.30.0/24 # 静态子网，以便只有授权的源可以访问 BunkerWeb API
  bw-services:
    name: bw-services
```

### 完整的 compose 文件

```yaml
x-bw-api-env: &bw-api-env
  # 我们使用一个锚点来避免在两个容器中重复相同的设置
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
      BUNKERWEB_INSTANCES: "bunkerweb" # 这个设置是强制性的，用来指定 BunkerWeb 实例
      SERVER_NAME: "www.example.com"
    volumes:
      - bw-storage:/data # 用于持久化缓存和备份等其他数据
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
        - subnet: 10.20.30.0/24 # 静态子网，以便只有授权的源可以访问 BunkerWeb API
  bw-services:
    name: bw-services
```

### 从源代码构建

或者，如果您更喜欢亲自动手，您可以选择直接从[源代码](https://github.com/bunkerity/bunkerweb)构建 Docker 镜像。从源代码构建镜像可以让您对部署过程有更大的控制和定制。但是，请注意，这种方法可能需要一些时间才能完成，具体取决于您的硬件配置（如果需要，您可以去喝杯咖啡 ☕）。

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
  ![概述](assets/img/integration-linux.svg){ align=center, width="600" }
  <figcaption>Linux 集成</figcaption>
</figure>

支持 BunkerWeb 的 Linux 发行版（amd64/x86_64 和 arm64/aarch64 架构）包括：

- Debian 12 "Bookworm"
- Debian 13 "Trixie"
- Ubuntu 22.04 "Jammy"
- Ubuntu 24.04 "Noble"
- Ubuntu 26.04 "Resolute Raccoon"
- Fedora 44 和 45
- Red Hat Enterprise Linux (RHEL)、CentOS、Rocky Linux 和 AlmaLinux 8, 9 和 10

### 简易安装脚本

为了简化安装体验，BunkerWeb 提供了一个简易安装脚本，可以自动处理整个设置过程，包括 NGINX 安装、仓库配置和服务设置。

#### 快速开始

要开始使用，请下载安装脚本及其校验和，然后在运行前验证脚本的完整性。

```bash
# 下载脚本及其校验和
curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

# 验证校验和
sha256sum -c install-bunkerweb.sh.sha256

# 如果检查成功，则运行脚本
chmod +x install-bunkerweb.sh
sudo ./install-bunkerweb.sh
```

!!! danger "安全提示"
    **在运行安装脚本之前，请务必验证其完整性。**

    下载校验和文件，并使用像 `sha256sum` 这样的工具来确认脚本没有被更改或篡改。

    如果校验和验证失败，**请不要执行该脚本**——它可能不安全。

#### 通过代理安装

运行安装程序前，请导出 `HTTP_PROXY` 和 `HTTPS_PROXY`（或 `http_proxy` 和 `https_proxy`），以通过正向代理进行下载、仓库配置、签名密钥获取以及软件包管理器请求。可选的 `NO_PROXY`（或 `no_proxy`）列出绕过代理的主机。两种形式都设置时，小写变量的值优先。提升权限时请保留这些变量，例如：

```bash
export HTTP_PROXY=http://proxy.example.com:3128
export HTTPS_PROXY=http://proxy.example.com:3128
sudo --preserve-env=HTTP_PROXY,HTTPS_PROXY,NO_PROXY,http_proxy,https_proxy,no_proxy ./install-bunkerweb.sh
```

您的 sudo 策略必须允许保留这些变量。这些设置仅适用于安装程序；请在 `/etc/bunkerweb/variables.env` 中单独配置 BunkerWeb 运行时使用的代理设置。

拉取 Docker 镜像还需要为 Docker 守护进程配置代理，例如通过 systemd 配置片段 `/etc/systemd/system/docker.service.d/http-proxy.conf`。

#### 工作原理

简易安装脚本是一个强大的工具，旨在简化在全新的 Linux 系统上设置 BunkerWeb 的过程。它会自动执行以下关键步骤：

1.  **系统分析**：检测您的操作系统并对照支持的发行版列表进行验证。
2.  **安装定制**：在交互模式下，它会提示您选择安装类型（一体化、管理器、工作节点等），并决定是否启用基于 Web 的设置向导。
3.  **可选集成**：提供自动安装和配置 [CrowdSec 安全引擎](#crowdsec-integration-with-the-script)以及 Redis/Valkey（用于共享缓存与会话数据）的选项。
4.  **依赖管理**：从官方源安装 BunkerWeb 所需的正确版本的 NGINX，并锁定版本以防止意外升级。
5.  **BunkerWeb 安装**：添加 BunkerWeb 软件包仓库，安装必要的软件包，并锁定版本。
6.  **服务配置**：根据您选择的安装类型设置并启用 `systemd` 服务。
7.  **安装后指导**：提供清晰的后续步骤，帮助您开始使用新的 BunkerWeb 实例。

#### 交互式安装

当不带任何选项运行时，脚本会进入一个交互模式，引导您完成设置过程。交互流程采用由 [gum](https://github.com/charmbracelet/gum) 提供的内联 TUI —— 方向键菜单（带 `❯` 光标）、掩码密码字段。

!!! info "首次交互运行时以临时方式获取 gum"
    在首次需要交互提示时，安装器会下载 gum，并在脚本运行期间从临时目录执行 —— **不会进行任何系统级安装**：

    - 通过 HTTPS（TLS 1.2+，拒绝 HTTP 重定向，连接超时 10 秒 / 总超时 30 秒）从 [GitHub 发布页](https://github.com/charmbracelet/gum/releases) 下载官方 `gum_${VERSION}_${ARCH}.tar.gz`。
    - 使用**脚本中固定的 SHA256**（本地信任锚 —— 脚本本身的校验和与 gum 二进制必须同时匹配）校验该归档。
    - 若已安装 `cosign`：还会使用 sigstore 包（`checksums.txt.sigstore.json`），针对 Charm 的 GitHub-Actions 发布工作流身份（`https://github.com/charmbracelet/meta/.github/workflows/goreleaser.yml@refs/heads/main`，为 `charmbracelet/gum` 仓库签发）校验上游 `checksums.txt` 作为纵深防御，并交叉确认所固定的哈希与 Charm 为此确切归档发布的值一致。
    - 将二进制解压到可执行的临时目录（默认 `/var/tmp/bw-gum.XXXXXX`；当 `/var/tmp` 被挂载为 `noexec` 时则使用 `/tmp`、`$XDG_RUNTIME_DIR` 或 `$HOME/.cache`）。
    - 在脚本运行期间将该临时目录加入 `PATH`，并在脚本退出时通过 `EXIT` trap 删除（在 `set -e` 失败或信号中断时同样有效）。

    **安装器退出后磁盘上保留的内容：** 没有。无 `/etc/apt/sources.list.d/charm.list`、`apt`/`rpm` 中没有 GPG 密钥、`/usr/bin`/`/usr/local/bin` 中没有 `gum` 二进制、没有包数据库记录。安装器从不注册任何第三方 apt 或 dnf 源。

    若无法使用 gum（离线主机、网络故障、SHA256 不匹配、cosign 校验失败（例如 cosign 2.2.x 版本过旧而无法读取 sigstore 包），或终端不响应控制序列查询），安装器会使用系统中已经存在的 `whiptail`（在 Debian/Ubuntu 云镜像上通常通过 `newt` 包预装）。若 gum 与 whiptail 均不可用，则回退到**纯文本提示**。

使用 `--no-tui`（或设置 `BW_INSTALL_TUI=no`）跳过所有 TUI 层级；使用 `--tui` 在无可用 TUI 时中止。**离线（air-gapped）安装**：组合 `--no-tui` 与 `--yes` 以及相应的 `--*` 标志（密钥可来自 `BW_DB_PASSWORD`、`BW_UI_ADMIN_PASSWORD`、`BW_REDIS_PASSWORD`、`BW_API_TOKEN` 和 `BW_DATABASE_URI` 环境变量，参见下文“通过环境变量传递密钥”）；TUI 层不会发起任何网络调用。

如果安装器通过管道运行（`curl … | bash`）或 stdin 不是 TTY，它会以清晰的错误退出，而不会静默接受每个默认值；此时请使用 `--yes` 配合相应的 `--*` 标志进行非交互式安装。

您将被要求做出以下选择：

1.  **安装类型**：选择您想要安装的组件。
    *   **完整堆栈（默认）**：一个一体化的安装，包括 BunkerWeb、调度器和 Web UI。
    *   **管理器**：安装调度器和 Web UI，用于管理一个或多个远程 BunkerWeb 工作节点。(Linux) 可选择包含 API 服务。
    *   **工作节点**：仅安装 BunkerWeb 实例，可由远程管理器管理。
    *   **仅调度器**：仅安装调度器组件。
    *   **仅 Web UI**：仅安装 Web UI 组件。
    *   **仅 API**：仅安装 API 服务以便进行编程访问。
2.  **工作节点实例**：对于管理器和仅调度器安装，输入您的 BunkerWeb 工作节点的 IP 地址或主机名。安装时此列表是可选的；如果留空，安装器会给出警告，您可以稍后再添加工作节点。
3.  **管理器 API 访问**：对于管理器，接受检测到的本地 IPv4 地址作为内部 API 访问的白名单，或输入单个本地 IPv4 地址（不接受子网）。对于工作节点，输入控制它的管理器/调度器的 IP 地址。
4.  **DNS 解析器**：对于完整堆栈、管理器和工作节点安装，您可以在列表中选择 DNS 提供商：**DNS4EU** 和 **Cloudflare** 默认选中，**Quad9**、**Google** 和 **Custom**（自定义解析器 IP）可选。结果写入 `DNS_RESOLVERS`。
5.  **内部 API HTTPS**：对于完整堆栈、管理器和工作节点安装，选择是否为调度器/管理器与 BunkerWeb/工作节点实例之间的内部 API 通信启用 HTTPS（默认：仅 HTTP）。
6.  (Linux) **Web UI 暴露方式**：对于完整堆栈安装，选择将 Web UI 置于 BunkerWeb 之后并使用 80/443 端口（默认），或直接在其自己的 IP 地址和端口（默认 `7000`）上暴露。直接暴露会禁用设置向导，在安装期间提供创建管理员用户的选项（默认回答为是），询问监听地址和端口，并提供自签名 HTTPS（默认启用）。
7.  **设置向导**：当所选模式包含 Web UI 并支持向导时，选择是否启用基于 Web 的配置向导。管理器模式始终禁用向导，Web UI 直接暴露时同样如此。
8.  **管理器 Web UI**：对于管理器安装，选择安装后是否启动 Web UI 服务。
9.  **Web UI 管理员用户**：对于包含 UI 的安装，选择是否预先创建第一个管理员用户。当向导被禁用时，安装器默认创建。
10. (Linux) **管理器 Web UI HTTPS**：对于启动 Web UI 的管理器安装，选择是否使用自签名证书在本地 Web UI 监听器上启用 HTTPS。
11. **CrowdSec 集成**：安装程序会在完整堆栈安装时询问是否启用 CrowdSec。在 Linux 上，也可以通过命令行选项为管理器启用 CrowdSec。
12. (Linux) **API 服务**：对于完整堆栈和管理器安装，选择是否启用可选的外部 API 服务。在 Linux 安装中，它默认是禁用的。
13. (Linux) **API 监听地址和端口**：当 API 服务运行时（启用 API 的完整堆栈，或仅 API），选择它绑定的 IPv4 地址和 TCP 端口（默认 `127.0.0.1:8888`）。
14. **CrowdSec AppSec**：如果您选择安装 CrowdSec，您还可以启用应用程序安全 (AppSec) 组件，它增加了 WAF 功能。
15. **Redis/Valkey 集成**：启用 Redis/Valkey 以在节点之间共享会话、指标和安全数据，实现无缝集群与负载均衡。您可以本地安装（选择 Redis 或 Valkey、管理器的绑定地址、密码和内存上限），或指向现有服务器。仅适用于完整堆栈和管理器安装。
16. **数据库**：对于完整堆栈和管理器安装，选择本地安装 MariaDB 或 PostgreSQL、使用现有的外部数据库，或在 Linux 上选择 `none`（SQLite）。使用 Docker 时可选 MariaDB、MySQL、PostgreSQL 或现有的外部数据库。

#### 使用 Docker Compose 收集 Web UI 本地日志

对于**完整 Docker 安装**（标准模式或 `--autoconf`），安装程序可以在本地收集日志供 Web UI 使用。全新的交互式安装默认选择**是**；无人值守安装请通过 `--syslog` 或 `--no-syslog` 明确选择：

```bash
sudo ./install-bunkerweb.sh --docker --full --yes --syslog
sudo ./install-bunkerweb.sh --docker --full --yes --no-syslog
```

启用后，生成的堆栈会在内部 `bw-universe` 网络上添加 `bw-syslog` 收集器，不会将其 syslog 端口发布到主机。日志保存在持久化 `bw-logs` 卷中并挂载到 `bw-ui`；`syslog-ng.conf` 会生成在 `docker-compose.yml` 旁边。BunkerWeb 组件仍会同时向标准错误输出日志，因此 `docker compose logs` 仍然可用。生成的配置使用固定文件名和有限轮转（每个文件约 100 MB，保留 7 次轮转）。

该选择以 `BW_INSTALL_SYSLOG=yes|no` 保存到 `.env` 中，并在升级和重新运行时保留，除非显式覆盖。禁用时，只有安装程序管理的收集器会在更新后的堆栈就绪后被删除；`bw-logs` 历史记录和配置文件会保留。操作员编辑过的 Compose 和 syslog-ng 文件不会被静默替换。

#### 使用 Docker Compose 安装 CrowdSec {#crowdsec-with-docker-compose}

**完整 Docker 安装**（标准模式或 `--autoconf`）支持使用 `--crowdsec` 仅启用引擎，或使用 `--crowdsec-appsec` 同时启用 AppSec。两者都需要 Docker Compose 2.23.1 或更高版本。全新交互式安装时，两个问题的默认回答都是**是**。使用 `--yes` 时，两项功能默认关闭。

默认情况下，CrowdSec 会向其中央 API 注册，接收社区封禁列表，并为未经修改的 Hub 场景触发的每条警报发送一个信号。要停止发送信号，请在持久卷 `crowdsec-config` 的 `/etc/crowdsec/config.yaml.local` 文件中将 `api.server.online_client.sharing` 设为 `false`，然后重启 CrowdSec。

如果您自行编写 Compose 文件，请在 `CROWDSEC_API` 和 `CROWDSEC_APPSEC_URL` 中使用带点的主机名（例如网络别名 `crowdsec.bunkerweb.internal`），因为容器停止时，Docker 会将不带点的名称转发给宿主机的 DNS 服务器，每个请求都要等待解析结果。

启用 CrowdSec 会自动启用 `bw-syslog`。CrowdSec 以只读方式从 `bw-logs` 读取访问日志和错误日志。BunkerWeb 通过内部网络执行 CrowdSec 的决策。安装程序不会向主机发布 CrowdSec 端口。

重新运行安装程序时，`.env`（权限为 0600）中的选项和 Bouncer 密钥会保留。旧版堆栈只有在明确启用后才会使用 CrowdSec。使用 `--no-crowdsec` 时，安装程序会在更新后的堆栈就绪后移除其管理的容器，并保留卷和密钥。若要同时停止收集日志，请加上 `--no-syslog`。

#### Docker Compose 中的 Redis 和网络设置 {#redis-and-networking-with-docker-compose}

完整安装默认内置 Redis。使用 `--redis-flavor valkey` 选择 Valkey，使用 `--redis-maxmemory` 更改 256 MB 的内存上限，使用 `--redis-maxmemory-policy` 更改默认的 `volatile-lru` 策略。Redis 和 Valkey 使用独立的数据卷。切换时会保留原来的卷，不会迁移数据。

如需连接外部服务器，请使用 `--redis-host HOST` 及下方的连接选项。建议通过 `BW_REDIS_PASSWORD` 提供密码，避免在命令行中暴露密码。更换主机时请重新提供凭据和 TLS 选项。使用 `--no-redis` 禁用 Redis，或使用 `--redis` 恢复内置服务。安装程序会将这些选择保存在 `.env`（权限 0600）中。

新安装的管理器默认仅在主 IPv4 地址为私有地址时发布 TCP 端口 6379。否则，无人值守安装默认跳过 Redis。如果明确要求安装内置 Redis 却未指定 `--redis-bind IP`，安装将停止。如需使用内置 Redis，请通过 `--redis-bind IP` 指定工作节点可访问的地址，或在提示时输入该地址。安装程序会生成必须使用的密码。**仅允许专用网络中的可信工作节点访问。Redis 流量未经加密。** 现有管理器会继续使用私有服务，直到您指定 Redis 选项。使用 `--scheduler-only` 时，Redis 仍为私有服务，远程工作节点无法通过服务名访问它。

在完整安装和工作节点上，`--dns-resolvers "IP1 IP2"` 设置 BunkerWeb 容器的上游 DNS 服务器 IPv4 地址。Docker 保留 `127.0.0.11` 用于解析服务名。使用 `--dns-resolvers default` 恢复默认设置。

在完整安装中启用 `--api-https`，或在管理器和工作节点上同时启用此选项。工作节点发布 TCP 端口 5443，取代 5000。如果自定义了 `--api-port`，请在管理器的 `--instances` 中注明该端口，例如 `worker.example.org:6500`。仅允许管理器访问。配置证书期间，内部 API 可能使用 HTTP。使用 `--no-api-https` 恢复 HTTP。

#### Docker Compose 中的 Web UI 和 API {#web-ui-and-api-with-docker-compose}

完整安装（包括 `--autoconf`）可用 `--api` 添加 `bw-api`，默认发布到 `127.0.0.1:8888`，使用共享数据库。通过 `--api-listen-ip` 和 `--api-listen-port`（别名 `--fastapi-port`）更改主机地址和端口。`--no-api` 在堆栈就绪后移除受管容器，保留数据卷和凭据。如果启动超时，请检查端口并重试。Docker 管理器不支持添加该服务。

完整安装默认由 BunkerWeb 通过内部 HTTP 代理 Web UI。`--no-wizard` 清空 `UI_HOST` 并禁用默认设置代理。如果尚未配置 UI 服务，请使用 `--enable-wizard` 或 `--ui-direct` 恢复访问。直接模式将 HTTP 发布到 `127.0.0.1:7000`，并将容器监听端口改为 7001，使原来指向 `bw-ui:7000` 的代理无法再访问 UI。请检查自定义路由。使用 `--ui-reverse-proxy` 切回代理模式。通过 `--ui-listen-ip` 和 `--ui-listen-port`（别名 `--ui-port`）更改主机地址和端口。

管理器和仅 UI 模式支持 UI 监听选项，仅 API 模式支持 API 监听选项。这三种模式仍默认发布到所有网络接口。只允许受信任的客户端通过 HTTP 访问。由于启动期间的临时服务器使用 HTTP，Docker 模式拒绝 `--ui-https-selfsigned`。远程访问请使用 TLS 代理。

Docker 将选项保存在 `.env`（0600）中，默认创建管理员。`--no-ui-admin` 省略凭据并保留已有账户。要恢复创建，请指定 `--ui-admin-user`，建议同时使用 `BW_UI_ADMIN_PASSWORD`。**如果数据库中没有管理员，任何能访问 UI 的人都可以创建首个管理员账户。** 请在启动前限制访问。禁用设置代理不会移除应用的 `/setup` 路由。

#### 使用 Docker Compose 选择数据库 {#database-with-docker-compose}

对于**完整 Docker 安装**（`--docker --full`，带或不带 `--autoconf`，以及 `--docker --manager`），请用 `--database` 选择数据库。交互式安装程序会提出同样的问题，并预选 `mariadb`。

| 值                  | 数据库                                                         |
| ------------------- | -------------------------------------------------------------- |
| `mariadb`（默认）   | 内置 `bw-db` 容器中的 MariaDB。                                |
| `mysql`             | 内置 `bw-db` 容器中的 MySQL。                                  |
| `postgresql`        | 内置 `bw-db` 容器中的 PostgreSQL。                             |
| `external`          | 不创建数据库容器。BunkerWeb 连接到您已有的服务器，见下面的示例。 |

```bash
# 内置 PostgreSQL 容器
sudo ./install-bunkerweb.sh --docker --yes --database postgresql

# 现有外部服务器
sudo ./install-bunkerweb.sh --docker --yes --database external \
    --db-engine mariadb --db-host db.example.com --db-password 'YourStrongDbPassword'
```

使用内置引擎时，`--db-password` 设置 `bunkerweb` 用户的密码（至少 8 个字符，仅限字母、数字和 `. _ ~ -`）；省略时会生成随机密码。`--db-*` 连接选项和 `--database-uri` 只适用于 `--database external`。单独使用 `--database-uri` 也会选择 `external`。安装程序从不在主机上探测外部服务器，因此 `--db-skip-probe` 没有效果。

`--docker` 下拒绝 `--database none`（SQLite）：调度器、Web UI 和 autoconf 在各自独立的容器中运行，需要一个它们都能访问的数据库服务器。

在现有堆栈上重新运行脚本会保留其数据库引擎，在此选项出现之前创建的堆栈按 MariaDB 处理。请求其他引擎时，脚本会在更改任何内容之前停止，因为数据不会迁移。重新运行时若给出另一个 `--database-uri`，或完整的 `--db-engine`、`--db-host` 和 `--db-password`，会替换已保存的 `DATABASE_URI`，并重新创建使用它的服务，不会拉取镜像。只给出部分连接选项会被拒绝。

当名为 `<project>_bw-data` 的卷已存在时，使用内置数据库的全新安装会被拒绝，其中 `<project>` 是由 Compose 目录名（小写）得出的 Compose 项目名：同名的旧堆栈留下了该卷，新数据库会挂载其中的数据。请从名称不同的目录安装，或在不再需要旧数据时自行执行 `docker volume rm <project>_bw-data` 删除该卷。当目录中有一个并非由本脚本写入的 `.env` 时，该检查同样适用。脚本会在每次 Compose 调用中传入该堆栈的项目名（其 `.env` 中的 `COMPOSE_PROJECT_NAME`，否则为目录名），因此您在 shell 中导出的 `COMPOSE_PROJECT_NAME` 会被忽略并给出提示，除非它指向现有堆栈所属的项目：此时脚本会在不做任何更改的情况下停止，您需将该名称写入 `.env` 中的 `COMPOSE_PROJECT_NAME=` 行。`.env` 中定义的每个变量也优先于您在 shell 中导出的同名变量，但六个 Docker 客户端设置（`DOCKER_HOST`、`DOCKER_CONTEXT`、`DOCKER_CONFIG`、`DOCKER_TLS`、`DOCKER_TLS_VERIFY`、`DOCKER_CERT_PATH`）除外，脚本和 Compose 都从您的 shell 读取它们。在该目录中手动运行 `docker compose` 之前，请先对其余变量执行 `unset`。

调度器会等待内置数据库：`bw-db` 带有健康检查，`bw-scheduler` 仅在其健康后才启动（`depends_on` 配合 `condition: service_healthy`），因此首次启动不再输出 `Can't connect to database ... retrying` 警告。由旧版本生成的堆栈会在下次运行时获得这两项，`bw-db` 会基于其数据卷重新创建，除非您修改过 `docker-compose.yml`（已修改的文件会原样保留）。每次运行在重写 `.env` 和 `docker-compose.yml` 之前，都会将它们复制为 `.env.bak.<timestamp>` 和 `docker-compose.yml.bak.<timestamp>`（权限 `0600`）。`.env.bak.<timestamp>` 仍包含之前的 `DATABASE_URI` 和密码：新配置正常工作后，请使用 `shred -u` 将其删除。

#### 命令行选项

对于非交互式或自动化设置，可以使用命令行标志来控制脚本：

**通用选项：**

| 选项                    | 描述                                                                                                                                      |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `-v, --version VERSION` | 指定要安装的 BunkerWeb 版本（例如 `1.6.20`）。                                                                                        |
| `-w, --enable-wizard`   | 启用设置向导。                                                                                                                            |
| `-n, --no-wizard`       | 禁用设置向导。                                                                                                                            |
| `-y, --yes`             | 以非交互模式运行，对所有提示使用默认答案。                                                                                                |
| `--tui`                 | 要求使用 TUI（下载的 gum 或已有的 whiptail），若没有可用的 TUI 则中止。                                                                   |
| `--no-tui`              | 禁用所有 TUI 层级并使用旧式纯文本提示。等同于 `BW_INSTALL_TUI=no`。                                                                       |
| `-f, --force`           | 即使在不受支持的操作系统版本上，也强制继续安装。                                                                                          |
| `--force-type-change`   | 升级时允许 `--<type>` 与检测到的安装类型不同（仅用于有意的 HA 迁移）。                                                                    |
| `-q, --quiet`           | 静默安装（抑制输出；隐含 `--yes`）。                                                                                                      |
| `--api`, `--enable-api` | (`--docker --full` → `bw-api`) 启用 API (FastAPI) systemd 服务（默认禁用）。                                                                                             |
| `--no-api`              | 明确禁用 API 服务。                                                                                                                       |
| `--server-ip IP\|FQDN`  | 安装后 URL 中显示的主机：IPv4 地址或主机名（1-253 个字符，由 `A-Z a-z 0-9 . -` 组成）。其他任何值都会被忽略并给出警告，同时自动检测地址。 |
| `--epel`                | 在 RHEL 系列发行版上，如果缺少则安装 `epel-release`。                                                                                     |
| `--no-epel`             | 在 RHEL 系列发行版上不安装 `epel-release`。                                                                                               |
| `--restart-install`     | 丢弃中断运行遗留的已保存状态并重新开始。                                                                                                  |
| `-h, --help`            | 显示包含所有可用选项的帮助信息。                                                                                                          |
| `--dry-run`             | 显示将要安装的内容，但不实际执行。                                                                                                        |

如果存在中断的全新安装遗留的已保存状态，脚本会从该状态继续，并保留已保存的设置。再次传入且取值不同的选项会先被列出：交互式运行会在 Resume / Start over / Cancel 菜单之前显示它们（Resume 保留已保存的值，Start over 使用新的值）；无人值守运行（`--yes`、`--quiet`）会在安装任何内容之前以退出码 1 停止，并保留已保存的状态。不带这些选项重新运行即可使用已保存的值继续，或添加 `--restart-install` 以使用新的值从头开始。密码、密钥和令牌在此列表中会被隐藏，只显示选项名称（安装程序仍会在最后的摘要中打印它生成的凭据）。如果某个 `BW_*` 密码变量（`BW_DB_PASSWORD`、`BW_UI_ADMIN_PASSWORD`、`BW_REDIS_PASSWORD`）与已保存的值冲突，而您想使用已保存的设置继续，请在重新运行前用 `unset` 取消该变量。

**安装类型：**

| 选项               | 描述                                                  |
| ------------------ | ----------------------------------------------------- |
| `--full`           | 完整堆栈安装（BunkerWeb、调度器、UI）。这是默认选项。 |
| `--manager`        | 安装调度器和 UI 以管理远程工作节点。                  |
| `--worker`         | 仅安装 BunkerWeb 实例。                               |
| `--scheduler-only` | 仅安装调度器组件。                                    |
| `--ui-only`        | 仅安装 Web UI 组件。                                  |
| `--api-only`       | 仅安装 API 服务（端口 8888）。                        |

**安全集成：**

| 选项                    | 描述                                               |
| ----------------------- | -------------------------------------------------- |
| `--crowdsec`            | 安装并配置 CrowdSec 安全引擎。                     |
| `--no-crowdsec`         | 跳过 CrowdSec 安装。                               |
| `--crowdsec-appsec`     | 安装带有 AppSec 组件的 CrowdSec（包括 WAF 功能）。 |
| `--redis`               | 本地安装并配置 Redis。                             |
| `--no-redis`            | 跳过 Redis 集成。                                  |
| `--redis-flavor FLAVOR` | 本地安装的类型：`redis`（默认）或 `valkey`。       |

**高级选项：**

| 选项                              | 描述                                                                                         |
| --------------------------------- | -------------------------------------------------------------------------------------------- |
| `--instances "IP1 IP2"`           | 以空格分隔的 BunkerWeb 实例列表（管理器/调度器模式下可选；可在安装后添加工作节点）。         |
| `--manager-ip IPs`                | (Linux) 管理器/调度器 IP 白名单（在非交互模式下的工作节点中为必需）。管理器只使用给出的第一个 IPv4。 |
| `--dns-resolvers "IP1 IP2"`       | (Linux) 自定义 DNS 解析器 IP（用于完整、管理器或工作节点安装）。                                     |
| `--api-https`                     | 为内部 API 通信启用 HTTPS（默认：仅 HTTP）。                                                 |
| `--backup-dir PATH`               | 升级前存储自动备份的目录。                                                                   |
| `--no-auto-backup`                | 跳过自动备份（您必须手动完成）。                                                             |
| `--redis-host HOST`               | 现有 Redis/Valkey 服务器的主机。                                                             |
| `--redis-port PORT`               | 现有 Redis/Valkey 服务器的端口。                                                             |
| `--redis-database DB`             | Redis 数据库编号。                                                                           |
| `--redis-username USER`           | Redis 用户名（Redis 6+）。                                                                   |
| `--redis-password PASS`           | Redis 密码。                                                                                 |
| `--redis-bind IP`                 | (Linux) 本地管理器安装的 Redis/Valkey 绑定地址（提示默认值：`0.0.0.0`）。                            |
| `--redis-no-password`             | (Linux) 当 Redis/Valkey 绑定到回环地址之外时，跳过自动生成的 `requirepass`。                         |
| `--redis-maxmemory MB`            | 内存上限（MB）；`0` 或 `unlimited` 保持发行版默认值。                                        |
| `--redis-maxmemory-policy POLICY` | 本地 Redis/Valkey 的淘汰策略（默认：`volatile-lru`）。                                       |
| `--redis-ssl`                     | 为 Redis 连接启用 SSL/TLS。                                                                  |
| `--redis-no-ssl`                  | 禁用 Redis 连接的 SSL/TLS。                                                                  |
| `--redis-ssl-verify`              | 验证 Redis SSL 证书。                                                                        |
| `--redis-no-ssl-verify`           | 不验证 Redis SSL 证书。                                                                      |

**数据库选项（仅限 `--full` / `--manager`）：**

此表适用于主机安装。使用 `--docker` 时，请参阅[使用 Docker Compose 选择数据库](#database-with-docker-compose)。

| 选项                 | 描述                                                                                                      |
| -------------------- | --------------------------------------------------------------------------------------------------------- |
| `--database ENGINE`  | 策略：`mariadb` 或 `postgresql`（在本地自动安装）、`external`（使用现有的远程数据库）、`none`（SQLite）。 |
| `--db-engine ENGINE` | 外部数据库引擎：`mariadb`、`mysql` 或 `postgresql`。单独设置时隐含 `--database external`。                |
| `--db-host HOST`     | 外部数据库主机（FQDN 或 IP）。                                                                            |
| `--db-port PORT`     | 外部数据库 TCP 端口（默认：`mariadb`/`mysql` 为 3306，`postgresql` 为 5432）。                            |
| `--db-name NAME`     | 数据库名称（默认：`bw_db`）。                                                                             |
| `--db-user USER`     | 数据库用户（默认：`bunkerweb`）。                                                                         |
| `--db-password PASS` | 数据库密码：`--database external` 必需。规则：至少 8 个字符，不含引号、反斜杠或反引号。                   |
| `--db-ssl`           | 外部数据库连接使用 SSL/TLS。                                                                              |
| `--db-no-ssl`        | 外部数据库连接不使用 SSL/TLS。                                                                            |
| `--db-ssl-verify`    | 验证外部数据库服务器证书。                                                                                |
| `--db-no-ssl-verify` | 使用 SSL 但跳过证书验证。                                                                                 |
| `--db-skip-probe`    | 不从此主机探测外部数据库的连通性。适用于本地未安装该引擎客户端，或数据库仅能从调度器所在网段访问的情况。  |

**Linux · Web UI 管理员用户（仅限 `--full` / `--manager` / `--ui-only`）：**

未提供任何 UI 管理员标志时，交互式安装器会为包含 UI 的安装类型提供 Web UI 管理员用户提示。默认答案取决于向导状态：向导被禁用时为**是**（管理器模式始终如此；其他模式在传入 `--no-wizard` 时如此），否则 UI 没有初始登录凭据；向导启用时为**否**，因为向导会在首次启动时收集管理员用户。即使启用了向导，操作员仍可选择预先创建管理员，这会跳过向导的管理员步骤。

| 选项                       | 描述                                                                                                                                      |
| -------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `--ui-admin-user NAME`     | 使用此名称预先创建第一个 Web UI 管理员用户（跳过设置向导的管理员步骤）。                                                                  |
| `--ui-admin-password PASS` | 管理员用户的密码。隐含创建管理员；省略时用户名默认为 `admin`。省略时自动生成。规则：至少 8 个字符，包含小写字母/大写字母/数字/特殊字符。  |
| `--no-ui-admin`            | 完全跳过管理员用户创建提示。如果向导被禁用，则在通过其他方式配置凭据之前，UI 没有初始登录凭据。                                           |
| `--ui-https-selfsigned`    | （`--manager`，或带 `--ui-direct` 的 `--full`）生成自签名证书并在 Web UI 监听器上启用 HTTPS。交互模式下对 `--full --ui-direct` 默认启用。 |
| `--no-ui-https-selfsigned` | （`--manager`，或带 `--ui-direct` 的 `--full`）在 Web UI 监听器上禁用自签名 HTTPS。                                                       |

**Linux · Web UI 与 API 监听器：**

| 选项                  | 描述                                                                                                                         |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `--ui-direct`         | （仅限 `--full`）将 Web UI 直接暴露在其自己的端口上，而不是置于 BunkerWeb 之后。禁用向导。`--no-ui-reverse-proxy` 是其别名。 |
| `--ui-reverse-proxy`  | （仅限 `--full`）保持 Web UI 位于 BunkerWeb 之后（默认）。                                                                   |
| `--ui-listen-ip IP`   | （带 `--ui-direct` 的 `--full`）Web UI 绑定的 IPv4 地址（默认：主 IP）。                                                     |
| `--ui-listen-port N`  | （带 `--ui-direct` 的 `--full`）Web UI 的 TCP 端口（默认：`7000`）。                                                         |
| `--api-listen-ip IP`  | （`--full` 或 `--api-only`）API 服务绑定的 IPv4 地址（默认：`127.0.0.1`；设置为可访问的 IP 以对外暴露）。                    |
| `--api-listen-port N` | （`--full` 或 `--api-only`）API 服务的 TCP 端口（默认：`8888`）。                                                            |

**Docker 选项（配合 `--docker`）：**

将 `--docker` 与安装类型组合使用，例如 `--docker --manager`。在已包含由该脚本生成的堆栈的目录中重新运行脚本，会就地升级该堆栈。

| 选项                      | 描述                                                                      |
| ------------------------- | ------------------------------------------------------------------------- |
| `--docker`                | 部署 Docker Compose 堆栈，而不是在主机上安装软件包。                      |
| `--autoconf`              | 添加 autoconf 集成（仅限 `--full`）。                                     |
| `--no-autoconf`           | 不添加 autoconf 集成（默认）。                                            |
| `--image-tag TAG`         | Docker 镜像标签（默认：由 `--version` 推导）。                            |
| `--compose-dir PATH`      | `docker-compose.yml` 和 `.env` 所在的目录（默认：当前目录）。             |
| `--syslog`, `--no-syslog` | （仅限 `--full`）收集或跳过 Web UI 本地日志，见上文。                     |
| `--overwrite-compose`     | 备份并覆盖现有的 Compose 文件，不再询问。                                 |
| `--install-docker`        | 如果缺少 Docker，则使用官方便捷脚本安装。                                 |
| `--no-pull`               | 启动堆栈前跳过 `docker compose pull`。                                    |
| `--docker-wait-timeout N` | 等待堆栈就绪的秒数（默认：`600`）。                                       |
| `--http-port N`           | 主机 HTTP 端口（默认：`80`）。                                            |
| `--https-port N`          | 主机 HTTPS/QUIC 端口（默认：`443`）。                                     |
| `--api-port N`            | 工作节点内部 API 的主机端口（默认为 `5000`，使用 `--api-https` 时为 `5443`）。 |
| `--ui-port N`             | 主机 Web UI 端口（默认：`7000`）。                                        |
| `--fastapi-port N`        | API 服务的主机端口（默认：`8888`）。                                      |
| `--api-token TOKEN`       | 共享 API 令牌，所有主机上相同。非交互式管理器、工作节点和调度器堆栈必需。 |
| `--database ENGINE`       | （`--full` 和 `--manager`）`mariadb`（默认）、`mysql`、`postgresql` 或 `external`，见上文。`none` 会被拒绝。 |
| `--database-uri URI`      | 外部 `DATABASE_URI`。非交互式调度器、Web UI 和 API 堆栈必需。与 `--full` 或 `--manager` 一起使用时，等同于 `--database external`。 |
| `--db-*`                  | （`--full` 和 `--manager`）`--database external` 的连接选项，见数据库选项表。使用内置引擎时，只有 `--db-password` 适用。 |

端口标志可让您在同一主机上运行多个堆栈。

**通过环境变量传递密钥：**

不要在命令行上传递密钥（`ps` 和 `set -x` 跟踪可能会显示它），请在运行脚本前将其导出。同时提供时，对应的标志优先。

| 变量                   | 等同于                |
| ---------------------- | --------------------- |
| `BW_DB_PASSWORD`       | `--db-password`       |
| `BW_UI_ADMIN_PASSWORD` | `--ui-admin-password` |
| `BW_REDIS_PASSWORD`    | `--redis-password`    |
| `BW_API_TOKEN`         | `--api-token`         |
| `BW_DATABASE_URI`      | `--database-uri`      |

!!! warning "外部数据库说明"

    - 非交互模式下，`--database external` 需要 `--db-engine`、`--db-host` 和 `--db-password`。`--db-name` 和 `--db-user` 有默认值。
    - 在生产环境中，请始终将 `--db-ssl` 与 `--db-ssl-verify` 搭配使用。`--db-no-ssl-verify` 会接受未经验证的证书，使通道暴露于主动中间人攻击之下。
    - 构建 DSN 后，安装器会探测一次连通性。如果本地未安装该引擎客户端（`mariadb` / `mysql` / `psql`），它会发出警告并跳过探测。如果探测运行但失败，交互模式会询问是否仍写入 DSN；非交互模式会中止，除非设置了 `--db-skip-probe`。
    - 在运行命令之前，请将下面示例中的 `YourStrongDbPassword` / `YourStrongUiPassw0rd!` 替换为来自密钥管理器的值。

**用法示例：**

```bash
# 以交互模式运行（推荐给大多数用户）
sudo ./install-bunkerweb.sh

# 使用默认设置进行非交互式安装（完整堆栈，启用向导）
sudo ./install-bunkerweb.sh --yes

# 以交互方式安装一个不带设置向导的工作节点
sudo ./install-bunkerweb.sh --worker --no-wizard

# 安装一个特定版本
sudo ./install-bunkerweb.sh --version 1.6.21~rc1

# 带有远程工作实例的管理器设置（安装时可选）
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11"

# 具有内部 HTTPS API 通信的管理器
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11" --api-https

# 具有自定义 DNS 解析器和内部 HTTPS API 的工作节点
sudo ./install-bunkerweb.sh --worker --dns-resolvers "1.1.1.1 1.0.0.1" --api-https

# 带有 CrowdSec 和 AppSec 的完整安装
sudo ./install-bunkerweb.sh --crowdsec-appsec

# 通过 CLI 启用 CrowdSec 的管理器安装
sudo ./install-bunkerweb.sh --manager --crowdsec

# 使用现有 Redis 服务器的完整安装
sudo ./install-bunkerweb.sh --redis-host redis.example.com --redis-password "your-strong-password"

# 针对现有外部 MariaDB 的完整安装
sudo ./install-bunkerweb.sh --yes --no-wizard \
    --database external --db-engine mariadb \
    --db-host mariadb.example.com --db-port 3306 \
    --db-name bw_db --db-user bunkerweb --db-password 'YourStrongDbPassword' \
    --db-ssl --db-ssl-verify \
    --ui-admin-user admin --ui-admin-password 'YourStrongUiPassw0rd!'

# 针对现有外部 PostgreSQL 的完整安装
sudo ./install-bunkerweb.sh --yes --no-wizard \
    --database external --db-engine postgresql \
    --db-host pg.example.com --db-port 5432 \
    --db-name bw_db --db-user bunkerweb --db-password 'YourStrongDbPassword' \
    --ui-admin-user admin --ui-admin-password 'YourStrongUiPassw0rd!'

# 在完整安装时预先创建管理员用户（结束时会打印随机密码）
sudo ./install-bunkerweb.sh --no-wizard --ui-admin-user admin

# 静默非交互式安装
sudo ./install-bunkerweb.sh --quiet --yes

# 预览安装而不执行
sudo ./install-bunkerweb.sh --dry-run

# 在简易安装期间启用 API（非交互式）
sudo ./install-bunkerweb.sh --yes --api

# 错误：CrowdSec 不能用于工作节点、仅调度器、仅 UI 或仅 API 安装
# sudo ./install-bunkerweb.sh --worker --crowdsec  # 这将失败

# 错误：API 服务不适用于工作节点安装
# sudo ./install-bunkerweb.sh --worker --api  # 这将失败

# 管理器非交互式安装且没有初始工作节点（安装器会给出警告；稍后再添加工作节点）
sudo ./install-bunkerweb.sh --manager --yes

# 安装仅 API 模式
sudo ./install-bunkerweb.sh --api-only

# 启用 API 服务的管理器
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11" --api
```

!!! warning "关于选项兼容性的重要说明"

    **CrowdSec 限制：**

    - 在 Docker 模式下，`--crowdsec`、`--crowdsec-appsec` 和 `--no-crowdsec` 仅适用于 `--full`（默认）。
    - 在 Linux 上，可使用 `--full`，也可以通过命令行选项为 `--manager` 启用 CrowdSec。
    - 它们不能与 `--worker`、`--scheduler-only`、`--ui-only` 或 `--api-only` 安装一起使用

    **Redis 限制：**

    - Redis 选项（`--redis`, `--redis-*`）仅与 `--full`（默认）和 `--manager` 安装类型兼容
    - 它们不能与 `--worker`, `--scheduler-only`, `--ui-only` 或 `--api-only` 安装一起使用

    **API 服务可用性：**

    - 外部 API 服务（端口 8888）适用于 `--full` 和 `--manager` (Linux) 安装类型
    - 它不适用于 `--worker`, `--scheduler-only` 或 `--ui-only` 安装
    - 使用 `--api-only` 进行专用的 API 服务安装

    **Instances 要求：**

    - `--instances` 选项仅对 `--manager` 和 `--scheduler-only` 安装类型有效
    - 安装时该列表是可选的；如果为空，安装器会给出警告，您可以稍后再添加工作节点
    - 格式：`--instances "192.168.1.10 192.168.1.11 192.168.1.12"`

    **交互式与非交互式：**

    - 交互模式（默认）将提示输入缺失的必需值
    - 非交互模式（`--yes`）仍然要求提供无法安全地使用默认值的项，例如工作节点安装的 `--manager-ip`，以及外部数据库所需的最少字段（`--db-engine`、`--db-host` 和 `--db-password`）

#### CrowdSec 与脚本的集成 {#crowdsec-integration-with-the-script}

如果您选择在交互式设置过程中安装 CrowdSec，脚本会完全自动化其与 BunkerWeb 的集成：

- 它会添加官方的 CrowdSec 仓库并安装代理。
- 它会创建一个新的采集文件，让 CrowdSec 解析 BunkerWeb 的日志（`access.log`、`error.log` 和 `modsec_audit.log`）。
- 它会安装必要的集合（`bunkerity/bunkerweb`）和解析器（`crowdsecurity/geoip-enrich`）。
- 它会为 BunkerWeb 注册一个拦截器，并自动在 `/etc/bunkerweb/variables.env` 中配置 API 密钥。
- 如果您还选择了**AppSec 组件**，它会安装 `appsec-virtual-patching` 和 `appsec-generic-rules` 集合，并为 BunkerWeb 配置 AppSec 端点。

这提供了一个无缝、开箱即用的集成，以实现强大的入侵防护。

#### RHEL 注意事项

!!! warning "RHEL-based 系统上的外部数据库支持"
    如果您计划使用外部数据库（推荐用于生产环境），您必须安装相应的数据库客户端软件包：

    ```bash
    # 对于 MariaDB
    sudo dnf install mariadb

    # 对于 MySQL
    sudo dnf install mysql

    # 对于 PostgreSQL
    sudo dnf install postgresql
    ```

    这是 BunkerWeb 调度器连接到您的外部数据库所必需的。

#### Debian/Ubuntu 上的 PostgreSQL 备份 {#debian-ubuntu-postgresql-backups}

!!! warning "PostgreSQL 客户端主版本"
    Debian 12（Bookworm）提供 PostgreSQL 客户端 15；Debian 13（Trixie）为 17；Ubuntu 22.04（Jammy）为 14；Ubuntu 24.04（Noble）为 16；Ubuntu 26.04（Resolute）为 18。如果外部 PostgreSQL 服务器的主版本更新，计划备份和 `bwcli plugin backup save` 会因 `pg_dump` 的 `server version mismatch` 错误而失败。请在运行调度器或备份命令的主机上，从 [Debian 的 PGDG 官方仓库](https://www.postgresql.org/download/linux/debian/)或 [Ubuntu 的 PGDG 官方仓库](https://www.postgresql.org/download/linux/ubuntu/)手动安装匹配的 `postgresql-client-<N>`。将下方的 `PG_MAJOR` 设置为服务器的主版本（`18` 仅为示例）；这些命令只安装客户端，不安装数据库服务器。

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

    运行备份前，请检查 `pg_dump --version` 是否显示匹配的客户端版本。安装脚本仅显示此警告，不会配置 PGDG 或安装更新的客户端。

#### 安装后

安装完成后，脚本会提供针对所选模式的后续步骤，帮助您开始使用 BunkerWeb 部署。

**安装模式概览：**

| 模式     | 组件                    | 端口                                                                                                                   | 配置文件                                                                                                                |
| -------- | ----------------------- | ---------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| 完整堆栈 | BunkerWeb + 调度器 + UI | HTTP/HTTPS (80/443)，UI (7000，位于 BunkerWeb 之后，使用 `--ui-direct` 时除外)，内部 API (5000)，可选：外部 API (8888) | `/etc/bunkerweb/variables.env`、`/etc/bunkerweb/scheduler.env`、`/etc/bunkerweb/ui.env`，可选：`/etc/bunkerweb/api.env` |
| 管理器   | 调度器 + UI             | UI (7000，默认仅限本地)，可选：外部 API (8888)；通过 5000 端口访问工作节点的内部 API                                   | `/etc/bunkerweb/variables.env`、`/etc/bunkerweb/scheduler.env`、`/etc/bunkerweb/ui.env`，可选：`/etc/bunkerweb/api.env` |
| 工作节点 | 仅 BunkerWeb            | HTTP/HTTPS (80/443)，内部 API (5000，仅限管理器 IP)                                                                    | `/etc/bunkerweb/variables.env`                                                                                          |
| 仅调度器 | 调度器                  | 无；通过 5000 端口访问工作节点的内部 API                                                                               | `/etc/bunkerweb/variables.env`、`/etc/bunkerweb/scheduler.env`                                                          |
| 仅 UI    | Web UI                  | UI (7000)                                                                                                              | `/etc/bunkerweb/variables.env`、`/etc/bunkerweb/ui.env`                                                                 |
| 仅 API   | 外部 API                | API (8888，默认仅限本地)                                                                                               | `/etc/bunkerweb/variables.env`、`/etc/bunkerweb/api.env`                                                                |

**启用设置向导（仅限完整堆栈）：**

在创建管理员之前，任何能访问 `/setup` 的人都可以创建该账户：请参阅[如何保护设置向导](quickstart-guide.md#protect-the-setup-wizard)。

1.  在以下地址访问设置向导：`https://your-server-ip/setup`
2.  按照引导配置来设置您的第一个受保护的服务
3.  配置 SSL/TLS 证书和其他安全设置

**未启用设置向导：**

根据您的安装类型：

- **完整堆栈**：编辑 `/etc/bunkerweb/variables.env` 配置 BunkerWeb 设置，然后重新加载调度器，它会重新生成配置并重新加载 BunkerWeb：`sudo systemctl reload bunkerweb-scheduler`。修改 `DATABASE_URI` 或调度器选项（如 `HEALTHCHECK_INTERVAL`、`RELOAD_MIN_TIMEOUT` 或调度器日志设置）后，请改为重启（`sudo systemctl restart bunkerweb bunkerweb-scheduler`），因为调度器仅在启动时读取这些设置。
- **管理器**：如果安装期间没有配置数据库，请为调度器和 Web UI 配置共享的数据库连接（`DATABASE_URI`）。Web UI 默认监听 `127.0.0.1:7000`；请通过反向代理、SSH 隧道或修改 `LISTEN_ADDR` 有意地对外暴露它。
- **工作节点**：编辑 `/etc/bunkerweb/variables.env` 配置 BunkerWeb 设置，然后重启：`sudo systemctl restart bunkerweb`
- **仅调度器**：在 `/etc/bunkerweb/scheduler.env` 中配置 `DATABASE_URI`，然后重启：`sudo systemctl restart bunkerweb-scheduler`
- **仅 UI**：在 `/etc/bunkerweb/ui.env` 中配置 `DATABASE_URI`，然后重启：`sudo systemctl restart bunkerweb-ui`
- **仅 API**：在 `/etc/bunkerweb/api.env` 中配置 `DATABASE_URI`，然后重启：`sudo systemctl restart bunkerweb-api`

!!! info "数据库配置"
    独立的管理器、调度器、UI 和 API 部署需要使用 `DATABASE_URI` 设置的共享数据库。当简易安装脚本为完整堆栈或管理器模式安装或配置数据库时，会将 `DATABASE_URI` 写入 `/etc/bunkerweb/variables.env`；否则请在服务环境文件中手动设置。格式为：`mariadb+pymysql://user:password@host:port/database`（或 `postgresql://`、`mysql+pymysql://`、`sqlite:////path/to/db.sqlite`）。

### 使用软件包管理器安装 {#installation-using-package-manager}

在 Debian、Ubuntu 和 RHEL 上，请**先安装 NGINX 1.30.9，再安装 BunkerWeb**。请使用[官方 NGINX 仓库](https://nginx.org/en/linux_packages.html)的预构建包。从源代码编译 NGINX 或使用来自不同仓库的包将无法与 BunkerWeb 的官方预构建包一起工作。但是，您可以选择从源代码构建 BunkerWeb。

=== "Debian Bookworm/Trixie"

    第一步是添加 NGINX 官方仓库：

    ```shell
    sudo apt install -y curl gnupg2 ca-certificates lsb-release debian-archive-keyring && \
    curl https://nginx.org/keys/nginx_signing.key | gpg --dearmor \
    | sudo tee /usr/share/keyrings/nginx-archive-keyring.gpg >/dev/null && \
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] \
    http://nginx.org/packages/debian `lsb_release -cs` nginx" \
    | sudo tee /etc/apt/sources.list.d/nginx.list
    ```

    您现在应该能够安装 NGINX 1.30.9：

    ```shell
    sudo apt update && \
    sudo apt install -y --allow-downgrades nginx=1.30.9-1~$(lsb_release -cs)
    ```

    !!! example "禁用设置向导"
        如果您不希望在安装 BunkerWeb 时使用 Web UI 的设置向导，请导出以下变量：

        ```shell
        export UI_WIZARD=no
        ```

    最后安装 BunkerWeb 1.6.21~rc1：

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.deb.sh | sudo bash && \
    sudo apt update && \
    sudo -E apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
    ```

    要防止在执行 `apt upgrade` 时升级 NGINX 和/或 BunkerWeb 包，您可以使用以下命令：

    ```shell
    sudo apt-mark hold nginx bunkerweb
    ```

=== "Ubuntu"

    第一步是添加 NGINX 官方仓库：

    ```shell
    sudo apt install -y curl gnupg2 ca-certificates lsb-release ubuntu-keyring && \
    curl https://nginx.org/keys/nginx_signing.key | gpg --dearmor \
    | sudo tee /usr/share/keyrings/nginx-archive-keyring.gpg >/dev/null && \
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] \
    http://nginx.org/packages/ubuntu `lsb_release -cs` nginx" \
    | sudo tee /etc/apt/sources.list.d/nginx.list
    ```

    您现在应该能够安装 NGINX 1.30.9：

    ```shell
    sudo apt update && \
    sudo apt install -y --allow-downgrades nginx=1.30.9-1~$(lsb_release -cs)
    ```

    !!! example "禁用设置向导"
        如果您不希望在安装 BunkerWeb 时使用 Web UI 的设置向导，请导出以下变量：

        ```shell
        export UI_WIZARD=no
        ```

    最后安装 BunkerWeb 1.6.21~rc1：

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.deb.sh | sudo bash && \
    sudo apt update && \
    sudo -E apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
    ```

    要防止在执行 `apt upgrade` 时升级 NGINX 和/或 BunkerWeb 包，您可以使用以下命令：

    ```shell
    sudo apt-mark hold nginx bunkerweb
    ```

=== "Fedora"

    !!! info "Fedora 更新测试"
        如果您在稳定仓库中找不到列出的 NGINX 版本，可以启用 `updates-testing` 仓库：

        ```shell
        sudo dnf config-manager setopt updates-testing.enabled=1
        ```

    Fedora 44 和 45 的 BunkerWeb 软件包需要使用 Fedora 仓库中的 NGINX 1.30.9。

    ```shell
    sudo dnf install -y --allowerasing nginx-1.30.9
    ```

    !!! example "禁用设置向导"
        如果您不希望在安装 BunkerWeb 时使用 Web UI 的设置向导，请导出以下变量：

        ```shell
        export UI_WIZARD=no
        ```

    最后安装 BunkerWeb 1.6.21~rc1：

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.rpm.sh | sudo bash && \
	sudo dnf makecache && \
	sudo -E dnf install -y --allowerasing bunkerweb-1.6.21~rc1
    ```

    要防止在执行 `dnf upgrade` 时升级 NGINX 和/或 BunkerWeb 包，您可以使用以下命令：

    ```shell
    sudo dnf versionlock add nginx && \
    sudo dnf versionlock add bunkerweb
    ```

=== "RedHat"

    第一步是添加 NGINX 官方仓库。在 `/etc/yum.repos.d/nginx.repo` 处创建以下文件：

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

    您现在应该能够安装 NGINX 1.30.9：

    ```shell
    sudo dnf install --allowerasing nginx-1.30.9
    ```

    `bunkerweb` 软件包依赖 `ssdeep-libs`，该软件包仅在 EPEL 仓库中提供，因此请先启用它：

    ```shell
    sudo dnf install -y epel-release
    ```

    在 Red Hat Enterprise Linux 本身上，默认仓库中没有 `epel-release`：请按照 [EPEL 文档](https://docs.fedoraproject.org/en-US/epel/getting-started/)中的说明安装 EPEL 发布包。

    !!! example "禁用设置向导"
        如果您不希望在安装 BunkerWeb 时使用 Web UI 的设置向导，请导出以下变量：

        ```shell
        export UI_WIZARD=no
        ```

    最后安装 BunkerWeb 1.6.21~rc1：

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.rpm.sh | sudo bash && \
    sudo dnf makecache && \
    sudo -E dnf install -y --allowerasing bunkerweb-1.6.21~rc1
    ```

    要防止在执行 `dnf upgrade` 时升级 NGINX 和/或 BunkerWeb 包，您可以使用以下命令，它会先安装 `dnf` 的 `versionlock` 插件：

    ```shell
    sudo dnf install -y python3-dnf-plugin-versionlock && \
    sudo dnf versionlock add nginx && \
    sudo dnf versionlock add bunkerweb
    ```

### 配置和服务 {#configuration-and-service}

BunkerWeb 的手动配置是通过编辑 `/etc/bunkerweb/variables.env` 文件来完成的：

```conf
MY_SETTING_1=value1
MY_SETTING_2=value2
...
```

安装后，BunkerWeb 带有三个服务 `bunkerweb`、`bunkerweb-scheduler` 和 `bunkerweb-ui`，您可以使用 `systemctl` 来管理它们。

如果您手动编辑了 BunkerWeb 的配置（使用 `/etc/bunkerweb/variables.env`），重新加载 `bunkerweb-scheduler` 服务（`sudo systemctl reload bunkerweb-scheduler`）就足以生成并重新加载配置，而不会有任何停机时间；重启也可以。但在某些情况下（例如更改监听端口），您可能需要重启 `bunkerweb` 服务。

`bunkerweb` 服务的入口点还会在正常设置流程之外，直接读取以下变量：

| 设置                     | 描述                                                                                                                                    | 可选值        | 默认值 |
| ------------------------ | --------------------------------------------------------------------------------------------------------------------------------------- | ------------- | ------ |
| `KEEP_CONFIG_ON_RESTART` | 重启 `bunkerweb` 服务时保留之前生成的配置，而不是重新渲染加载配置。如果保留的配置无法启动，实例会回退到加载配置，直到调度器推送最新配置。从环境变量或 `/etc/bunkerweb/variables.env` 读取，绝不从数据库读取。 | `yes` 或 `no` | `no`   |

### 配置管理 (Ansible, Puppet)

BunkerWeb 没有官方的 Ansible 角色或 Puppet 模块，原先的 `bunkerity/bunkerweb-ansible` 角色已归档，不再维护。下面的示例已在 Ubuntu 24.04 和 Rocky Linux 9 上使用 ansible-core 2.16 与 2.14 以及 OpenVox (Puppet) 8 测试过，测试使用默认的 SQLite 数据库。请将它们作为起点，并根据您的环境进行调整。

示例假设 NGINX 和 BunkerWeb 的软件包仓库已按[使用软件包管理器安装](#installation-using-package-manager)中的步骤配置好，RHEL 系列还需要 EPEL。在 Debian 和 Ubuntu 目标主机上，Ansible 的 `apt` 模块还需要 `python3-apt`。

无论使用哪种工具，自动化都必须：

- **在同一个事务中安装 NGINX 和 BunkerWeb。** `bunkerweb` 软件包要求精确匹配的 NGINX 版本，因此在软件包被锁定时，分两次单独安装会在升级时失败。
- **锁定这两个软件包，并在每次升级后重新锁定。** apt 在升级被锁定的软件包时会取消其锁定。在 RHEL 系列上，示例管理名称恰好为 `nginx` 和 `bunkerweb` 的每一条锁定条目，无论其形式如何（例如 `nginx-1.*` 或 `nginx-[12].*`），每次运行都会将它们改写为已安装的版本，其他软件包的锁定保持不变。因此每次运行都要在安装步骤之后设置锁定。示例编辑插件配置所使用的列表文件（`/etc/dnf/plugins/versionlock.conf` 中的 `locklist`）。
- **在安装环境中设置 `UI_WIZARD=no`**，以跳过设置向导。
- **在软件包之后写入 `/etc/bunkerweb/variables.env`**，作为完整文件，所有者为 `root:nginx`，权限为 `0660`。软件包的安装脚本会重置 `/etc/bunkerweb` 的所有者并创建一个占位文件，您的文件会将其替换。
- **只通过重启 `bunkerweb-scheduler` 应用更改，示例就是这样做的。** 调度器在启动时读取 `variables.env`，因此这会应用调度器处理的设置，包括它仅在启动时读取的设置（例如 `DATABASE_URI`），而重载不会应用这些设置。重启期间 NGINX 继续提供服务，由调度器重新加载它。[配置和服务](#configuration-and-service)中说明的例外情况，即更改监听端口和 `KEEP_CONFIG_ON_RESTART`，仍然需要重启 `bunkerweb`，示例不会这样做。全新安装后立即重启可能需要约 40 秒（日志会显示 `Timeout while waiting scheduler to stop`），这是正常现象。

重启成功后，示例会把已应用文件的 SHA-256 记录在 `/var/lib/bunkerweb-cm/variables.env.sha256` 中（示例会将 `/var/lib/bunkerweb-cm` 创建为 `root:root 0700`，并在每次运行时强制保持），并在 `variables.env` 与其不再一致或该文件缺失时重启，因此中途中断的运行会由下一次运行完成。删除该文件会强制下一次运行重启一次。如果该文件不是 root 所有的常规文件，也会重启。示例从不重启 `bunkerweb`，因此更改监听端口仍需手动执行该重启。在没有更改的重新运行中，Ansible 报告 `changed=0`，Puppet 以 0 退出（使用 `--detailed-exitcodes` 时，2 表示它做了更改）。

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

    将其保存为 `bunkerweb.yml` 并运行：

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

    将其保存为 `bunkerweb.pp` 并运行：

    ```shell
    sudo puppet apply bunkerweb.pp
    ```

升级时，修改两个版本变量（Ansible 中为 `nginx_version` 和 `bunkerweb_version`，Puppet 中为 `$nginx_version` 和 `$bunkerweb_version`），然后再次运行自动化。它会在同一个事务中升级这两个软件包，并重新设置锁定。

这些示例未在 Fedora 上测试过，Fedora 使用 DNF 5，处理版本锁定的方式不同。

### 透明大页 {#linux-transparent-huge-pages}

当透明大页（THP）设置为 `always`（部分发行版的默认值）时，内核可以把 NGINX worker 与主进程共享的内存转换成私有的 2 MB 页。重新加载后，新的 worker 启动时可能多出数百 MB 私有内存（有报告在 Debian 12 上测得每次重新加载约多出 800 MB），调度器也可能保留其任务已不再使用的内存，因为只要 2 MB 页中仍有内容在使用，该页就保持分配状态。该设置属于主机内核，并由主机上的所有容器共享，因此同样适用于 Docker 主机。

请将其设置为 `madvise`，这样只有主动请求大页的程序才会获得大页。查看当前值（生效的值带方括号）：

```shell
cat /sys/kernel/mm/transparent_hugepage/enabled
```

修改至下次重启之前：

```shell
echo madvise | sudo tee /sys/kernel/mm/transparent_hugepage/enabled
```

使用 systemd 的 `tmpfiles.d` 条目让它在重启后保持：

```shell
echo 'w /sys/kernel/mm/transparent_hugepage/enabled - - - - madvise' | sudo tee /etc/tmpfiles.d/thp.conf
```

或者在内核命令行中加入 `transparent_hugepage=madvise`（例如写入 `/etc/default/grub` 的 `GRUB_CMDLINE_LINUX`，然后重新生成 GRUB 配置）。

### 高可用性

调度器可以与 BunkerWeb 实例分离，以提供高可用性。在这种情况下，调度器将安装在一台独立的服务器上，并能够管理多个 BunkerWeb 实例。

#### 管理器

要仅在服务器上安装调度器，您可以在执行 BunkerWeb 安装之前导出以下变量：

```shell
export MANAGER_MODE=yes
export UI_WIZARD=no
```

或者，您也可以导出以下变量以仅启用调度器：

```shell
export SERVICE_SCHEDULER=yes
export SERVICE_BUNKERWEB=no
export SERVICE_UI=no
```

#### 工作节点

在另一台服务器上，要仅安装 BunkerWeb，您可以在执行 BunkerWeb 安装之前导出以下变量：

```shell
export WORKER_MODE=yes
```

或者，您也可以导出以下变量以仅启用 BunkerWeb：

```shell
export SERVICE_BUNKERWEB=yes
export SERVICE_SCHEDULER=no
export SERVICE_UI=no
```

#### Web UI

Web UI 可以安装在一台独立的服务器上，以提供一个专门用于管理 BunkerWeb 实例的界面。要仅安装 Web UI，您可以在执行 BunkerWeb 安装之前导出以下变量：

```shell
export SERVICE_BUNKERWEB=no
export SERVICE_SCHEDULER=no
export SERVICE_UI=yes
```

## Docker 自动配置 {#docker-autoconf}

<figure markdown>
  ![概述](assets/img/integration-autoconf.svg){ align=center, width="600" }
  <figcaption>Docker 自动配置集成</figcaption>
</figure>

!!! info "Docker 集成"
    Docker 自动配置集成是 Docker 集成的一个“演进”。如果需要，请先阅读[Docker 集成部分](#docker)。

有一种替代方法可以解决每次更新时都需要重新创建容器的不便。通过使用另一个名为 **autoconf** 的镜像，您可以自动实时重新配置 BunkerWeb，而无需重新创建容器。

要利用此功能，您可以为您的 Web 应用程序容器添加**标签**，而不是为 BunkerWeb 容器定义环境变量。然后，**autoconf** 镜像将监听 Docker 事件，并无缝处理 BunkerWeb 的配置更新。

这个“*自动化*”过程简化了 BunkerWeb 配置的管理。通过为您的 Web 应用程序容器添加标签，您可以将重新配置任务委托给 **autoconf**，而无需手动干预容器的重新创建。这简化了更新过程并增强了便利性。

通过采用这种方法，您可以享受 BunkerWeb 的实时重新配置，而无需重新创建容器的麻烦，使其更高效、更用户友好。

!!! info "多站点模式"
    Docker 自动配置集成意味着使用**多站点模式**。有关更多信息，请参阅文档的[多站点部分](concepts.md#multisite-mode)。

!!! info "数据库后端"
    请注意，我们的说明假设您正在使用 MariaDB 作为默认的数据库后端，这是由 `DATABASE_URI` 设置配置的。但是，我们理解您可能更喜欢为您的 Docker 集成使用其他后端。如果是这样，请放心，其他数据库后端仍然是可行的。有关更多信息，请参阅仓库的 [misc/integrations 文件夹](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations)中的 docker-compose 文件。

要启用自动配置更新，请在堆栈中包含一个名为 `bw-autoconf` 的额外容器。此容器承载自动配置服务，该服务管理 BunkerWeb 的动态配置更改。

为了支持此功能，请使用一个专用的“真实”数据库后端（例如，MariaDB、MySQL 或 PostgreSQL）进行同步配置存储。通过集成 `bw-autoconf` 和合适的数据库后端，您为 BunkerWeb 中无缝的自动配置管理建立了基础设施。

```yaml
x-bw-env: &bw-env
  # 我们使用一个锚点来避免在两个容器中重复相同的设置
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
      - "bunkerweb.INSTANCE=yes" # 自动配置服务识别 BunkerWeb 实例的强制性标签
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
      BUNKERWEB_INSTANCES: "" # 我们不需要在这里指定 BunkerWeb 实例，因为它们由自动配置服务自动检测
      SERVER_NAME: "" # 服务器名称将由服务标签填充
      MULTISITE: "yes" # 自动配置的强制性设置
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # 记得为数据库设置一个更强的密码
    volumes:
      - bw-storage:/data # 用于持久化缓存和备份等其他数据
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
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # 记得为数据库设置一个更强的密码
      DOCKER_HOST: "tcp://bw-docker:2375" # Docker 套接字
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
    # 我们设置了最大允许的数据包大小以避免大查询的问题
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "changeme" # 记得为数据库设置一个更强的密码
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

!!! info "数据库在 `bw-db` 网络中"
    数据库容器有意未包含在 `bw-universe` 网络中。它由 `bw-autoconf` 和 `bw-scheduler` 容器使用，而不是直接由 BunkerWeb 使用。因此，数据库容器是 `bw-db` 网络的一部分，这通过使对数据库的外部访问更具挑战性来增强安全性。**这种刻意的设计选择有助于保护数据库并加强系统的整体安全视角**。

!!! warning "在无根模式下使用 Docker"
    如果您正在使用[无根模式的 Docker](https://docs.docker.com/engine/security/rootless)，您需要将 docker 套接字的挂载替换为以下值：`$XDG_RUNTIME_DIR/docker.sock:/var/run/docker.sock:ro`。

### Autoconf 容器设置

`bw-autoconf` 控制器监控编排器并将变更写入共享数据库。

#### 配置来源与优先级

1. 环境变量（包括 Docker/Compose 的 `environment:`）
2. `/run/secrets/<VAR>` 下的 secrets（entrypoint 自动加载）
3. 内置默认值

#### 配置参考（高级）

##### 模式与运行时

| Setting                    | 描述                                                                                                                                   | 接受的值                           | 默认值                        |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------- | ----------------------------- |
| `AUTOCONF_MODE`            | 启用 autoconf 控制器                                                                                                                   | `yes` 或 `no`                      | `no`                          |
| `SWARM_MODE`               | 监控 Swarm 服务而非 Docker 容器                                                                                                        | `yes` 或 `no`                      | `no`                          |
| `KUBERNETES_MODE`          | 监控 Kubernetes ingress/pod 而非 Docker                                                                                                | `yes` 或 `no`                      | `no`                          |
| `KUBERNETES_GATEWAY_MODE`  | 启用 Kubernetes Gateway API 控制器                                                                                                     | `yes` 或 `no`                      | `no`                          |
| `DOCKER_HOST`              | Docker 套接字 / 远程 API URL                                                                                                           | 例如 `unix:///var/run/docker.sock` | `unix:///var/run/docker.sock` |
| `WAIT_RETRY_INTERVAL`      | 实例就绪检查之间的秒数                                                                                                                 | 整秒                               | `5`                           |
| `AUTOCONF_DISABLE_CLEANUP` | 设为 `yes` 时，从编排器中移除的服务及自定义配置将被转换为草稿（draft），而不是硬删除，因而可以在瞬时移除后保留，并可通过 Web UI 删除。 | `yes` 或 `no`                      | `no`                          |
| `LOG_SYSLOG_TAG`           | Autoconf 日志的 syslog tag                                                                                                             | 字符串                             | `bw-autoconf`                 |
| `TZ`                       | Autoconf 日志和时间戳使用的时区                                                                                                        | TZ 数据库名（如 `Europe/Paris`）   | unset（容器默认，通常为 UTC） |

##### 数据库与校验

| Setting                 | 描述                                                | 接受的值              | 默认值                                    |
| ----------------------- | --------------------------------------------------- | --------------------- | ----------------------------------------- |
| `DATABASE_URI`          | 主数据库 DSN（必须与调度器数据库匹配）              | SQLAlchemy DSN        | `sqlite:////var/lib/bunkerweb/db.sqlite3` |
| `DATABASE_URI_READONLY` | 可选只读 DSN；若只有它可用，autoconf 将退回只读模式 | SQLAlchemy DSN 或留空 | unset                                     |
| `IGNORE_REGEX_CHECK`    | 跳过来自标签/注解的设置的正则校验                   | `yes` 或 `no`         | `no`                                      |

##### 日志

| Setting                         | 描述                                                      | 接受的值                                        | 默认值                          |
| ------------------------------- | --------------------------------------------------------- | ----------------------------------------------- | ------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | 基础日志级别 / 覆盖                                       | `debug`, `info`, `warning`, `error`, `critical` | `info`                          |
| `LOG_TYPES`                     | 目标                                                      | 空格分隔的 `stderr`/`file`/`syslog`             | `stderr`                        |
| `LOG_FILE_PATH`                 | 文件日志路径（当 `LOG_TYPES` 包含 `file` 时使用）         | 文件路径                                        | unset（启用 `file` 时自行设置） |
| `LOG_SYSLOG_ADDRESS`            | Syslog 目标（`udp://host:514`、`tcp://host:514`、socket） | Host:port、带协议前缀的主机或路径               | unset                           |
| `LOG_SYSLOG_TAG`                | Syslog 标识/tag                                           | 字符串                                          | `bw-autoconf`                   |

##### 作用域与发现过滤

| Setting                         | 描述                                          | 接受的值                       | 默认值 |
| ------------------------------- | --------------------------------------------- | ------------------------------ | ------ |
| `NAMESPACES`                    | 需管理的命名空间/项目（空格分隔）；空表示全部 | 空格分隔字符串                 | unset  |
| `DOCKER_IGNORE_LABELS`          | 收集实例/服务/配置时忽略这些容器/标签         | 用空格或逗号分隔的完整键或后缀 | unset  |
| `SWARM_IGNORE_LABELS`           | 忽略带匹配标签的 Swarm 服务/配置              | 用空格或逗号分隔的完整键或后缀 | unset  |
| `KUBERNETES_IGNORE_ANNOTATIONS` | 发现时忽略 ingress/pod 注解                   | 用空格或逗号分隔的完整键或后缀 | unset  |

##### 仅 Kubernetes

| Setting                                 | 描述                                                                                                                                                                    | 接受的值                                           | 默认值                            |
| --------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------- | --------------------------------- |
| `KUBERNETES_VERIFY_SSL`                 | 校验 Kubernetes API 的 TLS                                                                                                                                              | `yes` 或 `no`                                      | `yes`                             |
| `KUBERNETES_SSL_CA_CERT`                | Kubernetes API 自定义 CA bundle 路径                                                                                                                                    | 文件路径                                           | unset                             |
| `USE_KUBERNETES_FQDN`                   | 使用 `<pod>.<ns>.pod.<domain>` 而不是 Pod IP 作为实例主机名                                                                                                             | `yes` 或 `no`                                      | `yes`                             |
| `KUBERNETES_INGRESS_CLASS`              | 仅处理该类的 ingress                                                                                                                                                    | 字符串                                             | unset（全部）                     |
| `KUBERNETES_GATEWAY_MODE`               | 使用 Gateway API 控制器而非 Ingress                                                                                                                                     | `yes` 或 `no`                                      | `no`                              |
| `KUBERNETES_GATEWAY_CLASS`              | 仅处理该类的 Gateway                                                                                                                                                    | 字符串                                             | unset（全部）                     |
| `KUBERNETES_SKIP_FOREIGN_CLASSES`       | 为 `yes` 且未设置类过滤器时，跳过其 IngressClass 或 GatewayClass 属于其他控制器的 Ingress 和 Gateway。需要对 `ingressclasses` / `gatewayclasses` 的 get/list/watch 权限 | `yes` 或 `no`                                      | `no`                              |
| `KUBERNETES_INGRESS_CONTROLLER`         | 标记某个 IngressClass 属于 BunkerWeb 的控制器 id（`spec.controller`）                                                                                                   | 字符串                                             | `bunkerweb.io/ingress-controller` |
| `KUBERNETES_GATEWAY_CONTROLLER`         | 标记某个 GatewayClass 属于 BunkerWeb 的控制器 id（`spec.controllerName`）                                                                                               | 字符串                                             | `bunkerweb.io/gateway-controller` |
| `KUBERNETES_GATEWAY_API_VERSION`        | 使用的 Gateway API 版本（缺失时自动回退）                                                                                                                               | `v1`、`v1beta1`、`v1beta2`、`v1alpha2`、`v1alpha1` | `v1`                              |
| `KUBERNETES_DOMAIN_NAME`                | 构建上游主机时使用的集群域名后缀                                                                                                                                        | 字符串                                             | `cluster.local`                   |
| `KUBERNETES_SERVICE_PROTOCOL`           | 生成的反向代理主机所用的协议                                                                                                                                            | `http` 或 `https`                                  | `http`                            |
| `BUNKERWEB_SERVICE_NAME`                | 在补丁 Ingress/Gateway 状态时读取的 Service 名称                                                                                                                        | 字符串                                             | `bunkerweb`                       |
| `BUNKERWEB_NAMESPACE`                   | 该 Service 的命名空间                                                                                                                                                   | 字符串                                             | `bunkerweb`                       |
| `KUBERNETES_REVERSE_PROXY_SUFFIX_START` | 多路径 ingress 生成 `REVERSE_PROXY_HOST_n`/`REVERSE_PROXY_URL_n` 的起始索引                                                                                             | 整数 (>=0)                                         | `1`                               |

### 自动配置服务

一旦堆栈设置好，您将能够创建 Web 应用程序容器，并使用“bunkerweb.”前缀将设置添加为标签，以便自动设置 BunkerWeb：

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

#### 在移除时将服务保留为草稿 {#autoconf-disable-cleanup}

默认情况下，当 autoconf 管理的容器、Swarm 服务或 Ingress 从编排器中消失时，其在 BunkerWeb 共享数据库中的服务条目（以及任何关联的自定义配置）会被立即删除。这种行为具有破坏性：操作者无法区分临时性移除和有意下线，恢复服务需要从零重新定义。

在 `bw-autoconf` 容器上设置 `AUTOCONF_DISABLE_CLEANUP=yes` 后：

- 从编排器中移除的服务不再被删除，而是被翻转为 `is_draft = true`。其 `services_settings` 记录、自定义配置和任务缓存都会被保留。
- 草稿状态的服务会从生成的 NGINX 配置中排除（不会对外提供服务），因此移除编排对象仍然会让站点下线，只是状态被保留下来。
- 若该服务之后被 autoconf 再次登记（相同的 server name / Ingress host），它会自动被重新置为在线并重新发布；已有的自定义配置会被复用。
- 当服务处于此"由 autoconf 转为草稿"状态时，可以通过 Web UI 的 **Services** 页面将其删除——通常 autoconf 所属的服务在 UI 中不可删除，但对 autoconf 草稿服务的 **Delete** 按钮会启用，方便操作者清理失效条目。在线状态的 autoconf 服务仍然无法从 UI 中删除。

```yaml
services:
  bw-autoconf:
    image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
    environment:
      AUTOCONF_MODE: "yes"
      AUTOCONF_DISABLE_CLEANUP: "yes" # 将被移除的服务保留为草稿
      DATABASE_URI: "mariadb+pymysql://bunkerweb:secret@bw-db:3306/db"
```

### 命名空间 {#namespaces}

从 `1.6.0` 版本开始，BunkerWeb 的自动配置堆栈现在支持命名空间。此功能使您能够在同一个 Docker 主机上管理多个 BunkerWeb 实例和服务的“*集群*”。要利用命名空间，只需在您的服务上设置 `NAMESPACE` 标签。这是一个示例：

```yaml
services:
  myapp:
    image: mywebapp:4.2
    networks:
      - bw-services
    labels:
      - "bunkerweb.NAMESPACE=my-namespace" # 为服务设置命名空间
      - "bunkerweb.MY_SETTING_1=value1"
      - "bunkerweb.MY_SETTING_2=value2"

networks:
  bw-services:
    external: true
    name: bw-services
```

!!! info "命名空间行为"

    默认情况下，所有自动配置堆栈都监听所有命名空间。如果您想将一个堆栈限制在特定的命名空间，可以在 `bw-autoconf` 服务中设置 `NAMESPACES` 环境变量：

    ```yaml
    ...
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        labels:
          - "bunkerweb.INSTANCE=yes"
          - "bunkerweb.NAMESPACE=my-namespace" # 为 BunkerWeb 实例设置命名空间，以便自动配置服务可以检测到它
      ...
      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
        environment:
          ...
          NAMESPACES: "my-namespace my-other-namespace" # 只监听这些命名空间
    ...
    ```

    请记住，`NAMESPACES` 环境变量是一个以空格分隔的命名空间列表。

!!! warning "命名空间规范"

    每个命名空间只能有**一个数据库**和**一个调度器**。如果您尝试在同一个命名空间中创建多个数据库或调度器，配置最终会相互冲突。

    调度器不需要 `NAMESPACE` 标签即可正常工作。它只需要正确配置 `DATABASE_URI` 设置，以便它可以访问与自动配置服务相同的数据库。

## Kubernetes

<figure markdown>
  ![概述](assets/img/integration-kubernetes.svg){ align=center, width="600" }
  <figcaption>Kubernetes 集成</figcaption>
</figure>

为了在 Kubernetes 环境中自动化 BunkerWeb 实例的配置，
autoconf 服务充当一个 [Ingress 控制器](https://kubernetes.io/docs/concepts/services-networking/ingress-controllers/) 或 [Gateway API 控制器](https://kubernetes.io/docs/concepts/services-networking/gateway/)。
它根据 [Ingress 资源](https://kubernetes.io/docs/concepts/services-networking/ingress/) 配置 BunkerWeb 实例，
并监控其他 Kubernetes 对象，例如 [ConfigMap](https://kubernetes.io/docs/concepts/configuration/configmap/)，以获取自定义配置。

!!! example "Gateway API 模式"
    Gateway API 模式目前处于 **beta**。

    请确保集群已安装 Gateway API 的 CRD（参见 [Gateway API 安装指南](https://gateway-api.sigs.k8s.io/guides/getting-started/#installing-gateway-api)）。

    如果你使用 Kubernetes Gateway API，请设置 `KUBERNETES_MODE=yes` 和 `KUBERNETES_GATEWAY_MODE=yes`。

    控制器将监控 `Gateway`、`HTTPRoute`、`GRPCRoute`、`TLSRoute`、`TCPRoute` 和 `UDPRoute` 资源，而不是 `Ingress` 对象。你可以通过 `KUBERNETES_GATEWAY_CLASS` 限制处理范围，并选择 `KUBERNETES_GATEWAY_API_VERSION`（`v1`、`v1beta1`、`v1beta2`、`v1alpha2` 或 `v1alpha1`）。

    BunkerWeb 对 `GRPCRoute` 的支持目前为 **实验性**。

    如果你的 Service 名称不是 `bunkerweb`，请设置 `BUNKERWEB_SERVICE_NAME` 以便状态补丁读取正确的 Service。

!!! info "ConfigMap 同步"
    - Ingress 控制器仅管理带有 `bunkerweb.io/CONFIG_TYPE` 注解的 ConfigMap。
    - 如果需要将配置限定到单个服务（服务器名必须已存在），请添加 `bunkerweb.io/CONFIG_SITE`；
      未设置时表示全局应用。
    - 删除该注解或删除 ConfigMap 会移除对应的自定义配置。

为了获得最佳设置，建议将 BunkerWeb 定义为一个 **[DaemonSet](https://kubernetes.io/docs/concepts/workloads/controllers/daemonset/)**，这样可以确保在所有节点上都创建一个 pod，而将 **autoconf 和 scheduler** 定义为**单个副本的 [Deployment](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)**。

鉴于存在多个 BunkerWeb 实例，有必要建立一个共享数据存储，实现为一个 [Redis](https://redis.io/) 或 [Valkey](https://valkey.io/) 服务。这些实例将利用该服务来缓存和共享彼此之间的数据。有关 Redis/Valkey 设置的更多信息，请参见[此处](features.md#redis)。

!!! info "Redis 设置应放在哪里（由 scheduler 驱动的配置）"
    在 Kubernetes 上，由 **scheduler** 读取设置并生成配置，再推送到 BunkerWeb 实例；实例不会从自身的
    Pod 环境读取 Redis 设置。使用 Helm chart 时，请在 `settings.redis` 下配置 Redis——包括通过
    `settings.redis.redisSentinelHosts` 和 `settings.redis.redisSentinelMaster` 配置 Redis Sentinel
    （chart ≥ v1.0.21）——或对没有专用键的任何设置使用 `scheduler.extraEnvs`。使用 Sentinel 时**无需**
    `REDIS_HOST`（主节点通过 Sentinels 解析）。仅在 `bunkerweb.extraEnvs` 上设置它们将不起作用。

    ```yaml
    redis:
      enabled: false        # 外部 Redis/Sentinel 集群
    settings:
      redis:
        useRedis: "yes"
        redisSentinelHosts: "redis-node-01.redis:26379 redis-node-02.redis:26379 redis-node-03.redis:26379"
        redisSentinelMaster: "mymaster"
        # 如主节点/哨兵需要鉴权，请设置 redisPassword / redisSentinelPassword
    ```

!!! info "数据库后端"
    请注意，我们的说明假设您正在使用 MariaDB 作为默认的数据库后端，这是由 `DATABASE_URI` 设置配置的。但是，我们理解您可能更喜欢为您的 Docker 集成使用其他后端。如果是这样，请放心，其他数据库后端仍然是可行的。有关更多信息，请参阅仓库的 [misc/integrations 文件夹](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations)中的 docker-compose 文件。

    集群数据库后端的设置超出了本文档的范围。

请确保自动配置服务有权访问 Kubernetes API。建议为此目的利用 [RBAC 授权](https://kubernetes.io/docs/reference/access-authn-authz/rbac/)。

!!! warning "Kubernetes API 的自定义 CA"
    如果您为您的 Kubernetes API 使用自定义 CA，您可以在 ingress 控制器上挂载一个包含您的中间证书和根证书的捆绑文件，并将 `KUBERNETES_SSL_CA_CERT` 环境变量的值设置为容器内捆绑文件的路径。或者，即使不推荐，您也可以通过将 ingress 控制器的 `KUBERNETES_SSL_VERIFY` 环境变量设置为 `no`（默认为 `yes`）来禁用证书验证。

此外，**在使用 Kubernetes 集成时，将 `KUBERNETES_MODE` 环境变量设置为 `yes` 至关重要**。此变量是正常运行所必需的。如果你使用 Gateway API，还需要设置 `KUBERNETES_GATEWAY_MODE=yes`。

### 安装方法 {#kubernetes-installation}

#### 使用 helm chart（推荐）

安装 Kubernetes 的推荐方法是使用位于 `https://repo.bunkerweb.io/charts` 的 Helm chart：

```shell
helm repo add bunkerweb https://repo.bunkerweb.io/charts
```

然后您可以使用该仓库中的 bunkerweb helm chart：

```shell
helm install -f myvalues.yaml mybunkerweb bunkerweb/bunkerweb
```

值的完整列表在 [bunkerity/bunkerweb-helm 仓库](https://github.com/bunkerity/bunkerweb-helm) 的 [charts/bunkerweb/values.yaml 文件](https://github.com/bunkerity/bunkerweb-helm/blob/main/charts/bunkerweb/values.yaml) 中列出。

#### Sidecar Container + Helm

This documentation explains how to deploy BunkerWeb as a sidecar to protect your Kubernetes applications. In this architecture, each application has its own BunkerWeb container acting as a security reverse proxy.

##### Architecture

```mermaid
flowchart TB

  %% ---------- 样式 ----------
  classDef scheduler     fill:#eef2ff,stroke:#4c1d95,stroke-width:1px,rx:6px,ry:6px;
  classDef podContainer  fill:none,stroke:#9ca3af,stroke-width:1px,stroke-dasharray:6 3,rx:6px,ry:6px;
  classDef component     fill:#f9fafb,stroke:#6b7280,stroke-width:1px,rx:4px,ry:4px;
  classDef lb            fill:#e0f2fe,stroke:#0369a1,stroke-width:1px,rx:6px,ry:6px;

  %% ---------- 顶部：调度器 ----------
  SCHED["BunkerWeb 调度器（集中式）<br/>+ UI + MariaDB + Redis"]:::scheduler

  %% ---------- Pods 组 ----------
  subgraph PODS["Pod 组"]
    %% 应用 Pod 1 ----------
    subgraph POD1["应用 Pod"]
      BW1["BunkerWeb"]:::component
      APP1["应用程序<br/>(端口 80)"]:::component
      BW1 -->|合法请求| APP1
    end
    class POD1 podContainer

    %% 应用 Pod 2 ----------
    subgraph POD2["应用 Pod"]
      BW2["BunkerWeb"]:::component
      APP2["应用程序<br/>(端口 XX)"]:::component
      BW2 -->|合法请求| APP2
    end
    class POD2 podContainer
  end

  %% ---------- 底部：负载均衡器 ----------
  LB["负载均衡器"]:::lb

  %% ---------- 连线（可见，语义） ----------
  %% 调度器通过 API 控制 BunkerWeb 实例
  SCHED -->|API 5000| BW1
  SCHED -->|API 5000| BW2

  %% 负载均衡器将流量发送到 BunkerWeb
  LB -->|HTTP/HTTPS| BW1
  LB -->|HTTP/HTTPS| BW2

  %% ---------- 布局辅助（隐藏） ----------
  %% 将负载均衡器放置在整个 PODS 组之下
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

    白名单和令牌是每个集群都应具备的两层防护。在会强制执行 `NetworkPolicy` 的 CNI 上，还应将 5000 端口关闭给所有非调用方，同时保持服务端口开放。下面的 sidecar Pod 通过其 Deployment 的 `app: nginx-bw` 标签选择，而不是通过 `bunkerweb.io/INSTANCE` 注解选择；请根据您自己的 Deployment 标签调整选择器。仅允许 Scheduler 和 Web UI 作为调用方；如果您还部署了 API 服务，请补充其自身 Pod 所带的 `app` 标签，本示例并未定义该标签。9113 端口保持开放，因为上面的 sidecar 在该端口暴露指标。 该规则覆盖整个内部 API，包括插件注册的路由，因为它们共用 `bwapi` server，其 access 阶段会先校验令牌。5443 端口用于 `API_LISTEN_HTTPS`，同时 5000 端口保持开放：API 证书通过 HTTP API 的缓存推送到达 worker，NGINX 只有在该文件到达后才会启用 TLS 监听器。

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

#### 完整的 YAML 文件

除了使用 helm chart，您还可以使用 GitHub 仓库中 [misc/integrations 文件夹](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations)内的 YAML 样板文件。请注意，我们强烈建议您改用 helm chart。

!!! warning "DNS_RESOLVERS 必须填写集群的 DNS Service"

    请将 `DNS_RESOLVERS` 设为集群的 DNS Service，其 ClusterIP 在该 Service 的整个生命周期内保持不变，切勿填写 Pod IP。nginx 只会在解析自身配置时解析该值一次，并一直沿用当时得到的地址，直到下一次重载：因此任何与 Pod 绑定的地址只在这些 Pod 迁移之前有效，此后 CoreDNS 的滚动重启会让所有解析都超时。在标准集群上，该 Service 为 `kube-dns.kube-system.svc.cluster.local`，即使其背后的实现是 CoreDNS 也是如此。

### Ingress 资源

一旦 BunkerWeb Kubernetes 堆栈成功设置并运行（有关详细信息，请参阅自动配置日志），您就可以继续在集群内部署 Web 应用程序并声明您的 Ingress 资源。

需要注意的是，BunkerWeb 设置需要作为 Ingress 资源的注解来指定。对于域部分，请使用特殊值 **`bunkerweb.io`**。通过包含适当的注解，您可以相应地为 Ingress 资源配置 BunkerWeb。

!!! tip "忽略嘈杂的注解"
    当某些注解不应影响 autoconf 时，请在控制器部署中设置 `KUBERNETES_IGNORE_ANNOTATIONS`。提供以空格或逗号分隔的注解键列表（例如 `bunkerweb.io/EXTRA_FOO`）或仅后缀（`EXTRA_FOO`）。匹配的注解将从 ingress 派生的设置中剥离，并且在实例发现期间完全跳过携带它们的 pod。

!!! info "TLS 支持"
    BunkerWeb ingress 控制器完全支持使用 tls 规范的自定义 HTTPS 证书，如示例所示。配置诸如 `cert-manager` 之类的解决方案以自动生成 tls secret 超出了本文档的范围。

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: my-ingress
  annotations:
    # 将应用于此 ingress 中的所有主机
    bunkerweb.io/MY_SETTING: "value"
    # 将仅应用于 www.example.com 主机
    bunkerweb.io/www.example.com_MY_SETTING: "value"
spec:
  # TLS 是可选的，您也可以使用内置的 Let's Encrypt 等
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

### Gateway 资源

当使用 Gateway API 模式时，你可以声明 `Gateway`、`HTTPRoute`、`GRPCRoute`、`TLSRoute`、`TCPRoute` 与 `UDPRoute` 资源。
在 `HTTPRoute`/`GRPCRoute` 上通过 `bunkerweb.io/<SETTING>` 注解提供 BunkerWeb 配置；如需限定到某个主机，
使用 `bunkerweb.io/<hostname>_<SETTING>`。`hostnames` 字段用于驱动服务器名称。对于 `TCPRoute`/`UDPRoute`（以及没有 `hostnames` 的 `TLSRoute`），BunkerWeb 会生成类似 `<route>.<namespace>.<protocol>` 的服务器名称。参见 [Gateway 类](#gateway-class)。
`Gateway` 上的注解会应用到其挂载的所有路由，而 `HTTPRoute`/`GRPCRoute` 上的注解仅作用于该路由。
你也可以用 `bunkerweb.io/<hostname>_<SETTING>` 将 Gateway 注解限定到某个服务器名；只有当该路由/服务器名存在时才会生效。

#### 支持的资源

- 资源：`HTTPRoute`、`GRPCRoute`（实验性）、`TLSRoute`、`TCPRoute`、`UDPRoute`。
- 规则：`TLSRoute`、`TCPRoute` 和 `UDPRoute` 只使用第一条规则。
- 后端：仅 `Service`，每条规则只取第一个 `backendRef`。

#### 协议与 TLS

- Listener 协议：`HTTP`/`HTTPS` 用于 `HTTPRoute` 和 `GRPCRoute`，`TLS` 用于 `TLSRoute`，`TCP` 用于 `TCPRoute`，`UDP` 用于 `UDPRoute`。
- TLS：通过 listener 的 `certificateRefs`，仅 `HTTPS` 或 `TLS` + `mode: Terminate`（不支持 Passthrough 终止）。`TLSRoute` 运行在 stream 模式。

!!! tip "Stream 路由的服务器名称"
    对于 `TLSRoute`、`TCPRoute` 和 `UDPRoute`，你可以通过设置 `bunkerweb.io/SERVER_NAME` 来覆盖生成的服务器名称。

!!! note "Experimental Channel（高级路由）"
    如果你打算使用 `GRPCRoute`、`TLSRoute`、`TCPRoute` 或 `UDPRoute`，请安装 Experimental Channel CRD： https://gateway-api.sigs.k8s.io/guides/getting-started/#install-experimental-channel

!!! info "TLS 支持"
    `HTTPRoute` 使用 `HTTPS` 或 `TLS` + `mode: Terminate` 时，TLS 终止通过 `Gateway` 的 listeners 及其 `certificateRefs`（TLS secrets）完成。`TLSRoute` 运行在 stream 模式。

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
    # 应用于该路由内所有 hostnames
    bunkerweb.io/MY_SETTING: "value"
    # 仅应用于 www.example.com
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

### 命名空间 {#namespaces_1}

从 `1.6.0` 版本开始，BunkerWeb 的自动配置堆栈现在支持命名空间。此功能使您能够在同一个 Kubernetes 集群上管理多个 BunkerWeb 实例和服务的集群。要利用命名空间，只需在您的 BunkerWeb 实例和服务上设置 `namespace` 元数据字段。这是一个示例：

```yaml
apiVersion: apps/v1
kind: DaemonSet
metadata:
  name: bunkerweb
  namespace: my-namespace # 为 BunkerWeb 实例设置命名空间
...
```

!!! info "命名空间行为"

    默认情况下，所有自动配置堆栈都监听所有命名空间。如果您想将一个堆栈限制在特定的命名空间，可以在 `bunkerweb-controller` 部署中设置 `NAMESPACES` 环境变量：

    ```yaml
    ...
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: bunkerweb-controller
      namespace: my-namespace # 为控制器设置命名空间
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
                  value: "my-namespace my-other-namespace" # 只监听这些命名空间
                ...
    ...
    ```

    请记住，`NAMESPACES` 环境变量是一个以空格分隔的命名空间列表。

!!! warning "命名空间规范"

    每个命名空间只能有**一个数据库**和**一个调度器**。如果您尝试在同一个命名空间中创建多个数据库或调度器，配置最终会相互冲突。

    调度器不需要 `NAMESPACE` 注解即可正常工作。它只需要正确配置 `DATABASE_URI` 设置，以便它可以访问与自动配置服务相同的数据库。

### Ingress 类

当使用文档中的官方方法安装时，BunkerWeb 带有以下 `IngressClass` 定义：

```yaml
apiVersion: networking.k8s.io/v1
kind: IngressClass
metadata:
  name: bunkerweb
spec:
  controller: bunkerweb.io/ingress-controller
```

为了限制 ingress 控制器监控的 `Ingress` 资源，您可以将 `KUBERNETES_INGRESS_CLASS` 环境变量的值设置为 `bunkerweb`。然后，您可以在您的 `Ingress` 定义中利用 `ingressClassName` 指令：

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

未设置 `KUBERNETES_INGRESS_CLASS` 时，设置 `KUBERNETES_SKIP_FOREIGN_CLASSES=yes` 可让属于其他控制器的 Ingress 保持不变，而不是全部处理。以下情况会被处理：没有类；类指向不存在的 `IngressClass` 对象；或该对象的 `spec.controller` 与 `KUBERNETES_INGRESS_CONTROLLER` 相符。若该对象存在且指向其他控制器，则会被跳过。未设置 `ingressClassName` 时，旧版注解 `kubernetes.io/ingress.class` 按相同方式读取。此功能需要对 `ingressclasses` 的 `get`/`list`/`watch` 权限；若缺少该 RBAC，控制器只记录一条警告并处理所有 Ingress，效果等同于设为 `no`。开启此设置可能导致保留过期类的 Ingress 不再被处理（例如移除 ingress-nginx 后残留的 `nginx` `IngressClass`）：将其 `ingressClassName` 设为 `bunkerweb`，或删除过期的 `IngressClass`。

### Gateway 类 {#gateway-class}

当使用 Gateway API 时，BunkerWeb 需要一个指向其控制器的 `GatewayClass`：

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: GatewayClass
metadata:
  name: bunkerweb
spec:
  controllerName: bunkerweb.io/gateway-controller
```

若要限制被监控的 `Gateway` 资源，请设置 `KUBERNETES_GATEWAY_CLASS`（例如 `bunkerweb`），并在 `Gateway` 资源中
使用匹配的 `gatewayClassName`：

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

相同的 `KUBERNETES_SKIP_FOREIGN_CLASSES` 规则也适用于 Gateway：未设置 `KUBERNETES_GATEWAY_CLASS` 时，若 Gateway 的 `gatewayClassName` 指向的 `GatewayClass` 的 `spec.controllerName` 不是 `KUBERNETES_GATEWAY_CONTROLLER`，该 Gateway 会被跳过。若缺少对 `gatewayclasses` 的 `get`/`list`/`watch` 权限，控制器只记录一条警告并处理所有 Gateway。

BunkerWeb 还会写入其所管理的 `GatewayClass`、`Gateway` 和路由资源的状态（`Accepted`、`Programmed`、监听器和路由 parents），使 `kubectl wait` 和 Argo CD 等工具将其视为就绪。不使用 Helm chart 的安装必须授予 `gatewayclasses` 的 `get`、`list` 和 `watch` 权限，以及 `gateways`、`gatewayclasses` 和各路由类型（`httproutes`、`grpcroutes`、`tlsroutes`、`tcproutes`、`udproutes`）的 `status` 子资源的 `patch` 权限。缺少这些权限时，控制器仍会应用配置，记录一条警告，但不会写入状态。

### 自定义域名

如果您为您的 Kubernetes 集群使用不同于默认 `kubernetes.local` 的自定义域名，您可以在调度器容器上使用 `KUBERNETES_DOMAIN_NAME` 环境变量来设置该值。

### 与现有 ingress 控制器一起使用

!!! info "同时保留现有 ingress 控制器和 BunkerWeb"

    这是一个您希望保留现有 ingress 控制器（例如 nginx）的用例。典型的流量流将是：负载均衡器 => Ingress 控制器 => BunkerWeb => 应用程序。

#### nginx ingress 控制器安装

安装 ingress nginx helm 仓库：

```bash
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update
```

使用默认值安装 nginx ingress 控制器（可能无法在您自己的集群上开箱即用，请查看[文档](https://kubernetes.github.io/ingress-nginx/)）：

```bash
helm install --namespace nginx --create-namespace nginx ingress-nginx/ingress-nginx
```

提取 LB 的 IP 地址：

```bash
kubectl get svc nginx-ingress-nginx-controller -n nginx -o jsonpath='{.status.loadBalancer.ingress[0].ip}'
```

设置 DNS 条目指向 LB 的 IP（例如 `bunkerweb` 子域用于 BW UI，`myapp` 用于应用程序）：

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

**BunkerWeb 安装**

安装 BunkerWeb helm 仓库：

```bash
helm repo add bunkerweb https://repo.bunkerweb.io/charts
helm repo update
```

创建 `values.yaml` 文件：

```yaml
# 这里我们将设置在现有 ingress 控制器后面设置 BunkerWeb 所需的值
# 带 BW 的流量流：LB => 现有 Ingress 控制器 => BunkerWeb => 服务
# 不带 BW 的流量流：LB => 现有 Ingress 控制器 => 服务

# 全局设置
settings:
  misc:
    # 替换为您的 DNS 解析器
    # 获取方法：在任意 pod 中执行 kubectl exec，然后 cat /etc/resolv.conf
    # 如果您的 nameserver 是一个 IP，则执行反向 DNS 查找：nslookup <IP>
    # 大多数情况下是 kube-dns.kube-system.svc.cluster.local，在标准集群上
    # CoreDNS 正是位于该 Service 之后
    dnsResolvers: "kube-dns.kube-system.svc.cluster.local"
  kubernetes:
    # 我们只考虑带有 ingressClass bunkerweb 的 Ingress 资源，以避免与现有 ingress 控制器冲突
    ingressClass: "bunkerweb"
    # 可选：您可以选择 BunkerWeb 将监听 Ingress/ConfigMap 更改的命名空间
    # 默认值（空白）是所有命名空间
    namespaces: ""

# 覆盖 bunkerweb-external 服务类型为 ClusterIP
# 因为我们不需要将其暴露给外部世界
# 我们将使用现有的 ingress 控制器将流量路由到 BunkerWeb
service:
  type: ClusterIP

# BunkerWeb 设置
bunkerweb:
  tag: 1.6.21~rc1

# 调度器设置
scheduler:
  tag: 1.6.21~rc1
  extraEnvs:
    # 启用 real IP 模块以获取客户端的真实 IP
    - name: USE_REAL_IP
      value: "yes"

# 控制器设置
controller:
  tag: 1.6.21~rc1

# UI 设置
ui:
  tag: 1.6.21~rc1
```

使用自定义值安装 BunkerWeb：

```bash
helm install --namespace bunkerweb --create-namespace -f values.yaml bunkerweb bunkerweb/bunkerweb
```

检查日志并等待一切就绪。

**Web UI 安装**

设置以下 ingress（假设已安装 nginx 控制器）：

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: ui-bunkerweb
  # 如果需要，替换为您的 BW 命名空间
  namespace: bunkerweb
  annotations:
    # 即使流量是内部的，Web UI 也必须使用 HTTPS
    nginx.ingress.kubernetes.io/backend-protocol: "HTTPS"
    # 我们必须设置 SNI，以便 BW 可以提供正确的虚拟主机
    # 替换为您的域名
    nginx.ingress.kubernetes.io/proxy-ssl-name: "bunkerweb.example.com"
    nginx.ingress.kubernetes.io/proxy-ssl-server-name: "on"
spec:
  # 仅由 nginx 控制器提供服务，而不是 BW
  ingressClassName: nginx
  # 如果要使用自己的证书，请取消注释并进行编辑
  # tls:
  # - hosts:
  #   - bunkerweb.example.com
  #   secretName: tls-secret
  rules:
  # 替换为您的域名
  - host: bunkerweb.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            # 由 Helm chart 创建
            name: bunkerweb-ui
            port:
              # UI 必须使用 HTTPS 端口
              number: 443
```

现在您可以通过浏览 `https://bunkerweb.example.com/setup` 进入设置向导。在创建管理员之前，任何能访问 `/setup` 的人都可以创建该账户：请参阅[如何保护设置向导](quickstart-guide.md#protect-the-setup-wizard)。

**保护现有应用程序**

**首先，您需要进入全局设置，选择 SSL 插件，然后禁用自动将 HTTP 重定向到 HTTPS。请注意，您只需要执行一次。**

假设您在 `myapp` 命名空间中有一个应用程序，该应用程序可以通过 `myapp-service` 服务在端口 `5000` 上访问。

您需要在 Web UI 上添加一个新服务并填写所需信息：

- 服务器名称：您的应用程序的公共域名（例如 `myapp.example.com`）
- SSL/TLS：您的 ingress 控制器负责该部分，因此不要在 BunkerWeb 上启用它，因为流量在集群内部
- 反向代理主机：您在集群内的应用程序的完整 URL（例如 `http://myapp-service.myapp.svc.cluster.local:5000`）

添加新服务后，您现在可以为该服务声明一个 Ingress 资源，并将其路由到 BunkerWeb 服务的 HTTP 端口：

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: myapp
  # 如果需要，替换为您的 BW 命名空间
  namespace: bunkerweb
spec:
  # 仅由 nginx 控制器提供服务，而不是 BW
  ingressClassName: nginx
  # 如果要使用自己的证书，请取消注释并进行编辑
  # tls:
  # - hosts:
  #   - myapp.example.com
  #   secretName: tls-secret
  rules:
  # 替换为您的域名
  - host: myapp.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            # 由 Helm chart 创建
            name: bunkerweb-external
            port:
              number: 80
```

您可以访问 `http(s)://myapp.example.com`，现在它已受到 BunkerWeb 的保护 🛡️


### 从 nginx ingress 控制器迁移 {#migrate-from-nginx-ingress-controller}

#### 简介

本实用指南将引导您将 **NGINX Ingress** 资源迁移到 **BunkerWeb**。它专注于转换您现有的 Kubernetes 清单，并提供使用示例。

**前提条件**：BunkerWeb 必须安装在您的集群中（参见[安装方法](#kubernetes-installation)）。

#### 迁移策略

推荐方法：_共存_

1. **并行安装 BunkerWeb** 与 NGINX Ingress
2. **复制您的 Ingress** 使用 `bunkerweb` 类
3. **测试** BunkerWeb LoadBalancer IP
4. **切换 DNS** 验证通过后
5. **删除** 旧的 NGINX Ingress 资源

#### 迁移工作流

```bash
# 1. 备份当前的 Ingress
kubectl get ingress --all-namespaces -o yaml > nginx-ingress-backup.yaml

# 2. 转换并创建新的 BunkerWeb Ingress
kubectl apply -f bunkerweb-ingress.yaml

# 3. 使用 BunkerWeb IP 测试
BUNKERWEB_IP=$(kubectl get svc -n bunkerweb bunkerweb-external -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
curl -H "Host: your-domain.com" http://$BUNKERWEB_IP

# 4. 验证通过后，切换 DNS 然后删除旧的
kubectl delete ingress <old-ingress> -n <namespace>
```

---

#### 示例 1：标准 Ingress

##### 场景

通过 cert-manager 实现自动 HTTPS 的简单 Web 应用程序。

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
        # BunkerWeb 自动 Let's Encrypt（cert-manager 的替代方案）
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # 或保留 cert-manager（注释掉上面的 AUTO_LETS_ENCRYPT）
        # cert-manager.io/cluster-issuer: "letsencrypt-prod"
    spec:
      ingressClassName: bunkerweb  # 主要变化：Ingress 类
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

##### 关键差异

| 方面       | NGINX                              | BunkerWeb                         |
| ---------- | ---------------------------------- | --------------------------------- |
| Ingress 类 | `kubernetes.io/ingress.class` 注解 | `ingressClassName` 字段           |
| SSL 证书   | 需要 cert-manager                  | cert-manager 或内置 Let's Encrypt |
| 安全性     | 默认无                             | 默认启用 WAF                      |

---

#### 示例 2：带注解的 Ingress

##### 场景

具有速率限制、CORS、HTTPS 重定向和超时配置的 REST API。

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

        # HTTPS 重定向
        nginx.ingress.kubernetes.io/ssl-redirect: "true"
        nginx.ingress.kubernetes.io/force-ssl-redirect: "true"

        # CORS
        nginx.ingress.kubernetes.io/enable-cors: "true"
        nginx.ingress.kubernetes.io/cors-allow-origin: "https://app.example.com,https://admin.example.com"
        nginx.ingress.kubernetes.io/cors-allow-methods: "GET, POST, PUT, DELETE, OPTIONS"
        nginx.ingress.kubernetes.io/cors-allow-credentials: "true"

        # 速率限制
        nginx.ingress.kubernetes.io/limit-rps: "20"
        nginx.ingress.kubernetes.io/limit-burst-multiplier: "5"

        # 超时和大小
        nginx.ingress.kubernetes.io/proxy-connect-timeout: "10"
        nginx.ingress.kubernetes.io/proxy-send-timeout: "60"
        nginx.ingress.kubernetes.io/proxy-read-timeout: "60"
        nginx.ingress.kubernetes.io/proxy-body-size: "20m"

        # 请求头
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
        # 自动 SSL
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # HTTPS 重定向
        bunkerweb.io/REDIRECT_HTTP_TO_HTTPS: "yes"

        # CORS
        bunkerweb.io/USE_CORS: "yes"
        bunkerweb.io/CORS_ALLOW_ORIGIN: "^https://(app|admin).example.com$"
        bunkerweb.io/CORS_ALLOW_METHODS: "GET, POST, PUT, DELETE, OPTIONS"
        bunkerweb.io/CORS_ALLOW_CREDENTIALS: "yes"

        # 速率限制
        bunkerweb.io/USE_LIMIT_REQ: "yes"
        bunkerweb.io/LIMIT_REQ_URL: "/"
        bunkerweb.io/LIMIT_REQ_RATE: "20r/s"

        # 超时
        bunkerweb.io/REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
        bunkerweb.io/REVERSE_PROXY_SEND_TIMEOUT: "60s"
        bunkerweb.io/REVERSE_PROXY_READ_TIMEOUT: "60s"

        # 最大请求体大小
        bunkerweb.io/MAX_CLIENT_SIZE: "20m"

        # 自定义请求头
        bunkerweb.io/CUSTOM_HEADER: "X-API-Version: v1"

        # 额外的安全性（BunkerWeb 附加功能）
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

##### 注解转换

| 功能         | NGINX Ingress                         | BunkerWeb Ingress                                                         |
| ------------ | ------------------------------------- | ------------------------------------------------------------------------- |
| HTTPS 重定向 | `ssl-redirect: "true"`                | `REDIRECT_HTTP_TO_HTTPS: "yes"`                                           |
| 启用 CORS    | `enable-cors: "true"`                 | `USE_CORS: "yes"`                                                         |
| CORS 来源    | `cors-allow-origin: "https://..."`    | `CORS_ALLOW_ORIGIN: "^https://..."`（PCRE 正则表达式或 `*` 或 `self`）    |
| CORS 方法    | `cors-allow-methods: "GET, POST"`     | `CORS_ALLOW_METHODS: "GET, POST"`                                         |
| 速率限制     | `limit-rps: "20"`                     | `USE_LIMIT_REQ: "yes"` + `LIMIT_REQ_URL: "/"` + `LIMIT_REQ_RATE: "20r/s"` |
| 超时         | `proxy-*-timeout: "60"`               | `REVERSE_PROXY_*_TIMEOUT: "60s"`                                          |
| 请求体大小   | `proxy-body-size: "20m"`              | `MAX_CLIENT_SIZE: "20m"`                                                  |
| 自定义请求头 | `proxy-set-headers: "custom-headers"` | `CUSTOM_HEADER: "Header-Name: value"`（多个注解可设置多个请求头）         |
| 安全性       | 无                                    | `USE_MODSECURITY: "yes"` + `USE_BAD_BEHAVIOR: "yes"`                      |

---

#### 示例 3：带自定义 NGINX 配置的 Ingress

##### 场景

通过 `configuration-snippet` 使用自定义 NGINX 规则的应用程序：复杂的重写规则、身份验证、特殊请求头。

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

        # 基本身份验证
        nginx.ingress.kubernetes.io/auth-type: basic
        nginx.ingress.kubernetes.io/auth-secret: basic-auth
        nginx.ingress.kubernetes.io/auth-realm: "Authentication Required"

        # IP 白名单
        nginx.ingress.kubernetes.io/whitelist-source-range: "10.0.0.0/8,172.16.0.0/12"

        # 通过代码片段自定义配置
        nginx.ingress.kubernetes.io/configuration-snippet: |
          # 自定义重写
          rewrite ^/old-path/(.*)$ /new-path/$1 permanent;

          # 条件请求头
          if ($request_uri ~* ^/api/) {
            add_header X-API-Gateway "true";
          }

          # 阻止某些用户代理
          if ($http_user_agent ~* (bot|crawler|spider)) {
            return 403;
          }

          # 资源缓存
          location ~* \.(jpg|jpeg|png|gif|ico|css|js)$ {
            expires 7d;
            add_header Cache-Control "public, immutable";
          }

          # 并发连接限制
          limit_conn addr 10;

          # 代理到外部服务的路径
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
    # 身份验证的 ConfigMap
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

    <!-- ###### 选项 A：使用 BunkerWeb 原生功能 -->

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

        # 基本身份验证（BunkerWeb 原生）
        bunkerweb.io/USE_AUTH_BASIC: "yes"
        bunkerweb.io/AUTH_BASIC_LOCATION: "sitewide" # 或 "/secure" 或 "^~ /admin/"
        bunkerweb.io/AUTH_BASIC_USER: "user"
        bunkerweb.io/AUTH_BASIC_PASSWORD: "password"  # 或使用 Secret
        bunkerweb.io/AUTH_BASIC_USER_1: "user1"
        bunkerweb.io/AUTH_BASIC_PASSWORD_1: "otherpassword"  # 或使用 Secret
        bunkerweb.io/AUTH_BASIC_TEXT: "Authentication Required"

        # IP 白名单（BunkerWeb 原生）
        bunkerweb.io/WHITELIST_IP: "10.0.0.0/8 172.16.0.0/12"

        # User-Agent 阻止（BunkerWeb 原生）
        bunkerweb.io/USE_BAD_BEHAVIOR: "yes"
        bunkerweb.io/BLACKLIST_USER_AGENT: "bot crawler spider" # 或 PCRE 正则

        # 缓存（BunkerWeb 原生）
        bunkerweb.io/USE_CLIENT_CACHE: "yes"
        bunkerweb.io/CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|css|js|otf|ttf|eot|woff|woff2"
        bunkerweb.io/CLIENT_CACHE_CONTROL: "public, max-age=15552000" # Cache-Control HTTP 请求头的值
        bunkerweb.io/CLIENT_CACHE_ETAG: "yes" # 启用 ETag 请求头

        # 连接限制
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

=== "BunkerWeb Ingress + ConfigMap"

    <!-- ###### 选项 B：使用 ConfigMap 进行自定义配置 -->

    对于没有直接等效的规则（复杂重写、外部代理），使用 ConfigMap：

    ```yaml title="bunkerweb-ingress-configmap.yaml"
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: custom-app-ingress
      namespace: production
      annotations:
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # 原生功能
        bunkerweb.io/USE_AUTH_BASIC: "yes"
        bunkerweb.io/AUTH_BASIC_LOCATION: "sitewide" # 或 "/secure" 或 "^~ /admin/"
        bunkerweb.io/AUTH_BASIC_USER: "user"
        bunkerweb.io/AUTH_BASIC_PASSWORD: "password"  # 或使用 Secret
        bunkerweb.io/AUTH_BASIC_USER_1: "user1"
        bunkerweb.io/AUTH_BASIC_PASSWORD_1: "otherpassword"  # 或使用 Secret
        bunkerweb.io/AUTH_BASIC_TEXT: "Authentication Required"

        bunkerweb.io/WHITELIST_IP: "10.0.0.0/8 172.16.0.0/12"

        bunkerweb.io/USE_BAD_BEHAVIOR: "yes"

        bunkerweb.io/BLACKLIST_USER_AGENT: "bot crawler spider" # 或 PCRE 正则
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
    # 自定义 NGINX 配置的 ConfigMap
    apiVersion: v1
    kind: ConfigMap
    metadata:
      name: custom-app-nginx-config
      namespace: production
      annotations:
        # 指示这是此站点的 HTTP 配置
        bunkerweb.io/CONFIG_TYPE: "http"
        bunkerweb.io/CONFIG_SITE: "custom-app.example.com"
    data:
      custom-rules.conf: |
        # 自定义重写
        rewrite ^/old-path/(.*)$ /new-path/$1 permanent;

        # API 的条件请求头
        location ^~ /api/ {
          add_header X-API-Gateway "true";
          proxy_pass http://custom-app-service.production.svc.cluster.local;
        }

        # 静态资源缓存
        location ~* \.(jpg|jpeg|png|gif|ico|css|js)$ {
          expires 7d;
          add_header Cache-Control "public, immutable";
          proxy_pass http://custom-app-service.production.svc.cluster.local;
        }

        # 代理到外部服务
        location /external-api {
          proxy_pass https://external-service.com;
          proxy_set_header Host external-service.com;
          proxy_ssl_server_name on;
        }
    ```

##### 比较：原生功能 vs ConfigMap

| NGINX 规则                 | BunkerWeb 方法                     |
| -------------------------- | ---------------------------------- |
| `auth-type: basic`         | ✅ 原生注解：`USE_AUTH_BASIC`       |
| `whitelist-source-range`   | ✅ 原生注解：`WHITELIST_IP`         |
| `if ($http_user_agent ~*)` | ✅ 原生注解：`BLACKLIST_USER_AGENT` |
| 缓存的 `expires 7d`        | ✅ 原生注解：`USE_CLIENT_CACHE`     |
| `limit_conn addr 10`       | ✅ 原生注解：`USE_LIMIT_CONN`       |
| 复杂的 `rewrite`           | ⚠️ ConfigMap：`CONFIG_TYPE: http`   |
| 自定义 `location`          | ⚠️ ConfigMap：`CONFIG_TYPE: http`   |
| 外部 `proxy_pass`          | ⚠️ ConfigMap：`CONFIG_TYPE: http`   |

## Swarm

<figure markdown>
  ![概述](assets/img/integration-swarm.svg){ align=center, width="600" }
  <figcaption>Docker Swarm 集成</figcaption>
</figure>

!!! warning "已弃用"
    Swarm 集成已弃用，并将在未来版本中删除。请考虑改用 [Kubernetes 集成](#kubernetes)。

!!! tip "PRO 支持"
    **如果您需要 Swarm 支持**，请通过 [contact@bunkerity.com](mailto:contact@bunkerity.com) 或[联系表单](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc)与我们联系。

!!! info "Docker 自动配置"
    Swarm 集成与 Docker 自动配置集成类似（但使用服务而不是容器）。如果需要，请先阅读[Docker 自动配置集成部分](#docker-autoconf)。

为了实现 BunkerWeb 实例的自动配置，**autoconf** 服务需要访问 Docker API。该服务监听 Docker Swarm 事件，例如服务的创建或删除，并实时无缝地配置 **BunkerWeb 实例**，而不会造成任何停机。它还监控其他 Swarm 对象，例如用于自定义配置的 [configs](https://docs.docker.com/engine/swarm/configs/)。

与 [Docker autoconf 集成](#docker-autoconf)类似，Web 服务的配置是使用以 **bunkerweb** 前缀开头的标签来定义的。

为了获得最佳设置，建议将 **BunkerWeb 服务**调度为所有节点上的***全局服务***，而将 **autoconf、scheduler 和 Docker API 代理服务**调度为***单个副本的服务***。请注意，Docker API 代理服务需要调度在管理器节点上，除非您将其配置为使用远程 API（这不在文档的讨论范围内）。

由于运行着多个 BunkerWeb 实例，必须创建一个共享数据存储，实现为 [Redis](https://redis.io/) 或 [Valkey](https://valkey.io/) 服务。这些实例将利用 Redis/Valkey 服务来缓存和共享数据。有关 Redis/Valkey 设置的更多详细信息，请参见[此处](features.md#redis)。

至于数据库卷，文档并未指定具体的方法。为数据库卷选择共享文件夹或特定驱动程序取决于您的独特用例，留给读者自行决定。

!!! info "数据库后端"
    请注意，我们的说明假设您正在使用 MariaDB 作为默认的数据库后端，这是由 `DATABASE_URI` 设置配置的。但是，我们理解您可能更喜欢为您的 Docker 集成使用其他后端。如果是这样，请放心，其他数据库后端仍然是可行的。有关更多信息，请参阅仓库的 [misc/integrations 文件夹](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations)中的 docker-compose 文件。

    集群数据库后端的设置超出了本文档的范围。

这是您可以使用 `docker stack deploy` 部署的堆栈样板：

```yaml
x-bw-env: &bw-env
  # 我们使用一个锚点来避免在两个服务中重复相同的设置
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
        - "bunkerweb.INSTANCE=yes" # autoconf 服务识别 BunkerWeb 实例的强制性标签

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    environment:
      <<: *bw-env
      BUNKERWEB_INSTANCES: "" # 我们不需要在这里指定 BunkerWeb 实例，因为它们由 autoconf 服务自动检测
      SERVER_NAME: "" # 服务器名称将由服务标签填充
      MULTISITE: "yes" # autoconf 的强制性设置
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # 记得为数据库设置一个更强的密码
      USE_REDIS: "yes"
      REDIS_HOST: "bw-redis"
    volumes:
      - bw-storage:/data # 用于持久化缓存和备份等其他数据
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
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # 记得为数据库设置一个更强的密码
      DOCKER_HOST: "tcp://bw-docker:2375" # Docker 套接字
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
    # 我们设置了最大允许的数据包大小以避免大查询的问题
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "changeme" # 记得为数据库设置一个更强的密码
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

!!! info "Swarm 强制设置"
    请注意，在使用 Swarm 集成时，`SWARM_MODE: "yes"` 环境变量是强制性的。

!!! tip "跳过带标签的服务"
    需要让 autoconf 排除某个 Swarm 服务？请在控制器上设置 `SWARM_IGNORE_LABELS`。提供以空格或逗号分隔的标签键列表（例如 `bunkerweb.SERVER_NAME`）或后缀（`SERVER_NAME`），任何带有这些标签的服务在发现过程中都会被忽略。

### Swarm 服务

一旦 BunkerWeb Swarm 堆栈设置并运行（有关更多信息，请参阅 autoconf 和 scheduler 日志），您将能够在该集群中部署 Web 应用程序，并使用标签来动态配置 BunkerWeb：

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

### 命名空间 {#namespaces_2}

从 `1.6.0` 版本开始，BunkerWeb 的自动配置堆栈现在支持命名空间。此功能使您能够在同一个 Docker 主机上管理多个 BunkerWeb 实例和服务的“*集群*”。要利用命名空间，只需在您的服务上设置 `NAMESPACE` 标签。这是一个示例：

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
        - "bunkerweb.NAMESPACE=my-namespace" # 为服务设置命名空间
        - "bunkerweb.MY_SETTING_1=value1"
        - "bunkerweb.MY_SETTING_2=value2"

networks:
  bw-services:
    external: true
    name: bw-services
```

!!! info "命名空间行为"

    默认情况下，所有自动配置堆栈都监听所有命名空间。如果您想将一个堆栈限制在特定的命名空间，可以在 `bw-autoconf` 服务中设置 `NAMESPACES` 环境变量：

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
            - "bunkerweb.NAMESPACE=my-namespace" # 为 BunkerWeb 实例设置命名空间
      ...
      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
        environment:
          NAMESPACES: "my-namespace my-other-namespace" # 只监听这些命名空间
          ...
        deploy:
          placement:
            constraints:
              - "node.role == worker"
    ...
    ```

    请记住，`NAMESPACES` 环境变量是一个以空格分隔的命名空间列表。

!!! warning "命名空间规范"

    每个命名空间只能有**一个数据库**和**一个调度器**。如果您尝试在同一个命名空间中创建多个数据库或调度器，配置最终会相互冲突。

    调度器不需要 `NAMESPACE` 标签即可正常工作。它只需要正确配置 `DATABASE_URI` 设置，以便它可以访问与自动配置服务相同的数据库。

## Terraform

### 简介

BunkerWeb 的 Terraform Provider 允许您通过基础设施即代码（IaC）管理 BunkerWeb 实例、服务和配置。该 Provider 与 BunkerWeb API 交互,自动化部署和管理您的安全配置。

### 先决条件

- [Terraform](https://developer.hashicorp.com/terraform/downloads) >= 1.12
- 已启用 API 的 BunkerWeb 实例
- API 令牌或基本身份验证凭据

### 安装

该 Provider 可在 [Terraform Registry](https://registry.terraform.io/providers/bunkerity/bunkerweb/latest) 上获得。将其添加到您的 Terraform 配置中:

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

### 配置

#### Bearer Token 身份验证(推荐)

```terraform
provider "bunkerweb" {
  api_endpoint = "https://bunkerweb.example.com:8888"
  api_token    = var.bunkerweb_token
}
```

#### 基本身份验证

```terraform
provider "bunkerweb" {
  api_endpoint = "https://bunkerweb.example.com:8888"
  api_username = var.bunkerweb_username
  api_password = var.bunkerweb_password
}
```

### 使用示例

#### 创建 Web 服务

```terraform
resource "bunkerweb_service" "app" {
  server_name = "app.example.com"

  variables = {
    upstream = "10.0.0.12:8080"
    mode     = "production"
  }
}
```

#### 注册实例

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

#### 配置全局设置

```terraform
resource "bunkerweb_global_config_setting" "retry" {
  key   = "retry_limit"
  value = "10"
}
```

#### 封禁 IP 地址

```terraform
resource "bunkerweb_ban" "suspicious_ip" {
  ip       = "192.0.2.100"
  reason   = "Multiple failed login attempts"
  duration = 3600  # 1小时(秒)
}
```

#### 自定义配置

```terraform
resource "bunkerweb_config" "custom_rules" {
  service_id = "app.example.com"
  type       = "http"
  name       = "custom-rules.conf"
  content    = file("${path.module}/configs/custom-rules.conf")
}
```

### 可用资源

该 Provider 提供以下资源:

- **bunkerweb_service**: Web 服务管理
- **bunkerweb_instance**: 实例注册和管理
- **bunkerweb_global_config_setting**: 全局配置
- **bunkerweb_config**: 自定义配置
- **bunkerweb_ban**: IP 封禁管理
- **bunkerweb_plugin**: 插件安装和管理

### 数据源

数据源允许读取现有信息:

- **bunkerweb_service**: 读取现有服务
- **bunkerweb_global_config**: 读取全局配置
- **bunkerweb_plugins**: 列出可用插件
- **bunkerweb_cache**: 缓存信息
- **bunkerweb_jobs**: 计划作业状态

### 临时资源

用于一次性操作:

- **bunkerweb_run_jobs**: 按需触发作业
- **bunkerweb_instance_action**: 在实例上执行操作(重新加载、停止等)
- **bunkerweb_service_snapshot**: 捕获服务状态
- **bunkerweb_config_upload**: 批量配置上传

### 完整示例

以下是使用 BunkerWeb 的完整基础设施示例:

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

# 全局配置
resource "bunkerweb_global_config_setting" "rate_limit" {
  key   = "rate_limit"
  value = "10r/s"
}

# 主服务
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

# 具有不同配置的 API 服务
resource "bunkerweb_service" "api" {
  server_name = "api.example.com"

  variables = {
    upstream        = "10.0.1.20:3000"
    mode            = "production"
    use_cors        = "yes"
    cors_allow_origin = "*"
  }
}

# Worker 实例
resource "bunkerweb_instance" "worker1" {
  hostname     = "bw-worker-1.internal"
  name         = "Production Worker 1"
  port         = 8080
  listen_https = true
  https_port   = 8443
  server_name  = "bw-worker-1.internal"
  method       = "api"
}

# webapp 服务的自定义配置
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

# 封禁可疑 IP
resource "bunkerweb_ban" "blocked_ip" {
  ip       = "203.0.113.50"
  reason   = "Detected malicious activity"
  duration = 86400  # 24小时
}

output "webapp_service_id" {
  value = bunkerweb_service.webapp.id
}

output "api_service_id" {
  value = bunkerweb_service.api.id
}
```

### 其他资源

- [完整 Provider 文档](https://registry.terraform.io/providers/bunkerity/bunkerweb/latest/docs)
- [GitHub 仓库](https://github.com/bunkerity/terraform-provider-bunkerweb)
- [使用示例](https://github.com/bunkerity/terraform-provider-bunkerweb/tree/main/examples)
- [BunkerWeb API 文档](https://docs.bunkerweb.io/1.6/api/)

### 支持和贡献

要报告错误或提出改进建议,请访问 [Provider 的 GitHub 仓库](https://github.com/bunkerity/terraform-provider-bunkerweb/issues)。


## Microsoft Azure

<figure markdown>
  ![概述](assets/img/integration-azure.webp){ align=center, width="600" }
  <figcaption>Azure 集成</figcaption>
</figure>

!!! info "推荐的虚拟机大小"
    请在选择虚拟机的 SKU 时注意。您必须选择与 Gen2 虚拟机兼容的 SKU，我们建议从 B2s 或 Ds2 系列开始以获得最佳使用效果。

您可以轻松地通过多种方式在您的 Azure 订阅上部署 BunkerWeb：

- Cloud Shell 中的 Azure CLI
- Azure ARM 模板
- 通过 Marketplace 的 Azure 门户

=== "Cloud Shell"

    创建一个资源组。替换值 `RG_NAME`

    ```bash
    az group create --name "RG_NAME" --location "LOCATION"
    ```

    在资源组的位置创建一个 `Standard_B2s` SKU 的虚拟机。替换值 `RG_NAME`, `VM_NAME`, `VNET_NAME`, `SUBNET_NAME`

    ```bash

    az vm create --resource-group "RG_NAME" --name "VM_NAME" --image bunkerity:bunkerweb:bunkerweb:latest --accept-term --generate-ssh-keys --vnet-name "VNET_NAME" --size Standard_B2s --subnet "SUBNET_NAME"
    ```

    完整命令。替换值 `RG_NAME`, `VM_NAME`, `LOCATION`, `HOSTNAME`, `USERNAME`, `PUBLIC_IP`, `VNET_NAME`, `SUBNET_NAME`, `NSG_NAME`

    ```bash
    az vm create --resource-group "RG_NAME" --name "VM_NAME" --location "LOCATION" --image bunkerity:bunkerweb:bunkerweb:latest --accept-term --generate-ssh-keys --computer-name "HOSTNAME" --admin-username "USERNAME" --public-ip-address "PUBLIC_IP" --public-ip-address-allocation Static --size Standard_B2s --public-ip-sku Standard --os-disk-delete-option Delete --nic-delete-option Delete --vnet-name "VNET_NAME" --subnet "SUBNET_NAME" --nsg "NSG_NAME"
    ```

=== "ARM 模板"

    !!! info "权限要求"
        要部署 ARM 模板，您需要对您正在部署的资源具有写入权限，并有权访问 Microsoft.Resources/deployments 资源类型的所有操作。
        要部署虚拟机，您需要 Microsoft.Compute/virtualMachines/write 和 Microsoft.Resources/deployments/* 权限。what-if 操作具有相同的权限要求。

    部署 ARM 模板：

    [![部署到 Azure](assets/img/integration-azure-deploy.svg)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2Fbunkerity%2Fbunkerweb%2Fmaster%2Fmisc%2Fintegrations%2Fazure-arm-template.json){:target="_blank"}

=== "Marketplace"

    登录到 [Azure 门户](https://portal.azure.com){:target="_blank"}。

    从[创建资源菜单](https://portal.azure.com/#view/Microsoft_Azure_Marketplace/GalleryItemDetailsBladeNopdl/id/bunkerity.bunkerweb){:target="_blank"}获取 BunkerWeb。

    您也可以通过 [Marketplace](https://azuremarketplace.microsoft.com/fr-fr/marketplace/apps/bunkerity.bunkerweb?tab=Overview){:target="_blank"}。

您可以通过浏览虚拟机的 `https://your-ip-address/setup` URI 来访问设置向导。在创建管理员之前，任何能访问 `/setup` 的人都可以创建该账户：请参阅[如何保护设置向导](quickstart-guide.md#protect-the-setup-wizard)。

## 从源码构建

本指南介绍如何从源码构建 BunkerWeb 构建产物。

### 范围

本节涵盖：

- 社区容器镜像（`bunkerweb`、`scheduler`、`autoconf`、`ui`、`api`、`all-in-one`）
- Linux 软件包（`.deb`、`.rpm`）

所有命令均应在仓库根目录中执行。

FreeBSD 用户：BunkerWeb 已作为官方 port 提供，参见 <https://www.freshports.org/www/bunkerweb/>。

### 构建标准

- 请从干净且最新的工作树进行构建。
- 使用 `src/VERSION` 中的版本号（打包脚本会自动读取）。
- 使用提供的脚本和 Dockerfile，确保构建产物可复现。

### 前置条件

- 对于容器和 Linux 软件包：
- Docker（推荐使用 Buildx）

### 构建产物矩阵

| 构建产物                    | 构建路径                                          | 主要命令                                  |
| --------------------------- | ------------------------------------------------- | ----------------------------------------- |
| 社区容器镜像                | `src/*/Dockerfile`                                | `docker build -f <Dockerfile> -t <tag> .` |
| Linux 软件包（`deb`/`rpm`） | `src/linux/Dockerfile-*` + `src/linux/package.sh` | `./src/linux/package.sh <linux> <arch>`   |

### 构建社区容器镜像

#### 镜像目标

| 镜像         | Dockerfile                  |
| ------------ | --------------------------- |
| `bunkerweb`  | `src/bw/Dockerfile`         |
| `scheduler`  | `src/scheduler/Dockerfile`  |
| `autoconf`   | `src/autoconf/Dockerfile`   |
| `ui`         | `src/ui/Dockerfile`         |
| `api`        | `src/api/Dockerfile`        |
| `all-in-one` | `src/all-in-one/Dockerfile` |

#### 构建单个镜像

```sh
docker build -f src/bw/Dockerfile -t local/bunkerweb:dev .
```

#### 构建所有社区镜像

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

#### 仅用于开发的构建参数（不要用于生产环境）

仅在本地迭代支持最小化参数的镜像（`bw`、`ui`、`all-in-one`）时使用此选项。
它通过跳过静态资源最小化来缩短构建时间，但不会生成适用于生产环境的构建产物。

```sh
docker build -f src/all-in-one/Dockerfile \
  --build-arg SKIP_MINIFY=yes \
  -t local/all-in-one:dev .
```

### 构建 Linux 软件包（`.deb` / `.rpm`）

可以直接使用 Docker 分两步生成 Linux 软件包：

1. 为你的发行版构建软件包构建器镜像。
2. 运行该镜像，并将主机输出目录挂载到 `/data`。

#### 支持的发行版标识符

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

=== "快速本地方法（推荐）"

    这是本地构建软件包最简单的社区工作流。
    在 `-v <host-dir>:/data` 中，你可以选择任意主机目录。
    生成的软件包文件会由容器导出到同一个主机目录。

    === "构建 `.deb`（Ubuntu 示例）"

        ```sh
        docker build \
          -t bunkerweb_ubuntu \
          -f src/linux/Dockerfile-ubuntu . && \
        docker run --rm \
          -v "$(pwd)/out/deb:/data" \
          bunkerweb_ubuntu
        ```

        输出：

        - `<your-chosen-host-dir>/bunkerweb.deb`（对于上面的示例：`$(pwd)/out/deb/bunkerweb.deb`）

    === "构建 `.rpm`（Fedora 示例）"

        ```sh
        docker build \
          -t bunkerweb_fedora44 \
          -f src/linux/Dockerfile-fedora-44 . && \
        docker run --rm \
          -v "$(pwd)/out/rpm:/data" \
          bunkerweb_fedora44
        ```

        输出：

        - `<your-chosen-host-dir>/bunkerweb.rpm`（对于上面的示例：`$(pwd)/out/rpm/bunkerweb.rpm`）

    ##### 开发选项（不要用于生产环境）

    仅将这些选项用于本地开发和故障排查：

    - `SKIP_MINIFY=yes`（`docker build --build-arg`）：跳过静态资源最小化以加快构建速度；输出的优化程度较低。
    - `FPM_DEBUG=yes`（`docker run -e`）：在创建软件包时启用详细的 FPM/调试日志。
    - `FPM_SKIP_COMPRESSION=yes`（`docker run -e`）：禁用软件包压缩以加快打包并简化检查；生成的软件包会更大。

    不要对面向用户的发布构建产物使用这些选项。
    !!! example "开发 / 故障排查示例"

        仅在调试软件包生成时使用此配置（详细 FPM 日志、不压缩）。你仍可选择任意挂载到 `/data` 的主机目录，构建产物将写入该目录。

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

=== "脚本方式（`package.sh`）"

    如果你希望在 `package-<linux>/` 中使用仓库的命名约定，请使用此方法。

    #### 第 1 步：构建构建器镜像

    示例（`ubuntu`）：

    ```sh
    docker build -f src/linux/Dockerfile-ubuntu -t local/bunkerweb-ubuntu:latest .
    ```

    #### 第 2 步：构建软件包

    ```sh
    chmod +x src/linux/package.sh
    ./src/linux/package.sh ubuntu amd64
    ```

    构建产物会写入 `package-<linux>/`。

    示例：

    ```sh
    # Debian/Ubuntu package
    docker build -f src/linux/Dockerfile-debian-bookworm -t local/bunkerweb-debian-bookworm:latest .
    ./src/linux/package.sh debian-bookworm amd64

    # RPM package
    docker build -f src/linux/Dockerfile-fedora-44 -t local/bunkerweb-fedora-44:latest .
    ./src/linux/package.sh fedora-44 x86_64
    ```

    !!! abstract "注意事项"

        - 对于 RPM，请使用 Linux 架构命名（`x86_64`、`aarch64` 等）。
        - 对于 DEB，请使用 Debian 架构命名（`amd64`、`arm64` 等）。
        - `curl` 是 scheduler ACME 集成的运行时依赖（尤其是 ZeroSSL/EAB 流程）。
        - Linux 软件包构建器的 Dockerfile 已预配置对应的软件包类型：
          - Debian/Ubuntu Dockerfile 运行 `fpm.sh deb`
          - Fedora/RHEL Dockerfile 运行 `fpm.sh rpm`

### 与 CI 保持一致（参考）

如果希望本地构建与 CI 的行为一致，请参考以下工作流：

- 容器构建：`.github/workflows/container-build.yml`
- Linux 软件包构建：`.github/workflows/linux-build.yml`

### 发布构建产物

安全基线：

- 切勿直接在命令行或 shell 历史记录中粘贴真实的令牌/密码。
- 本地/手动发布时，优先使用交互式登录提示。
- 使用权限范围最小的短期令牌。
- 自动化流程应使用 CI 密钥存储。
- 发布完成后取消设置敏感环境变量。

#### 发布 Docker 镜像（`docker.io` 和 `ghcr.io`）

设置镜像元数据：

```sh
export VERSION="$(cat src/VERSION)"
export DOCKERHUB_ORG="<dockerhub-org-or-user>"
export GHCR_ORG="<github-org-or-user>"
```

登录镜像仓库：

```sh
docker login docker.io
docker login ghcr.io -u "<github-user>"
```

!!! abstract "注意事项"

    - 上述 `docker login` 命令会以安全方式提示输入凭据（输入内容隐藏）。
    - 对于自动化流水线，请从 CI 密钥中读取凭据，避免使用硬编码值。

为一个镜像添加标签并推送（示例：`all-in-one`）：

```sh
docker tag local/all-in-one:dev docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:$VERSION
docker tag local/all-in-one:dev ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:$VERSION

docker push docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:$VERSION
docker push ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:$VERSION
```

可选的滚动标签（`latest`），仅用于稳定版本：

```sh
docker tag local/all-in-one:dev docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:latest
docker tag local/all-in-one:dev ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:latest

docker push docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:latest
docker push ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:latest
```

#### 将 Linux 软件包发布到 Packagecloud

安装并认证 `package_cloud` CLI，然后上传生成的软件包。

首先安装 CLI：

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

示例：

```sh
# Ubuntu/Debian
package_cloud push "$PACKAGECLOUD_REPO/ubuntu/jammy" package-ubuntu/*.deb
package_cloud push "$PACKAGECLOUD_REPO/debian/bookworm" package-debian-bookworm/*.deb

# Fedora/RHEL
package_cloud push "$PACKAGECLOUD_REPO/fedora/44" package-fedora-44/*.rpm
package_cloud push "$PACKAGECLOUD_REPO/el/9" package-rhel-9/*.rpm
```

!!! abstract "注意事项"

    - 使用 Packagecloud 仓库所要求的正确发行版路径。
    - 仅上传发布构建产物；用于发布的构建应避免使用开发选项（`SKIP_MINIFY`、`FPM_DEBUG`、`FPM_SKIP_COMPRESSION`）。
    - 发布前请检查仓库的保留策略、元数据和签名策略。
    - 上传完成后运行 `unset PACKAGECLOUD_TOKEN`。

!!! tip "快速验证"

    ```sh
    # Check generated package files
    ls -lh package-*/*.{deb,rpm} 2>/dev/null || true
    ls -lh bunkerweb-*.pkg 2>/dev/null || true

    # Check local images
    docker image ls | grep -E 'local/(bunkerweb|scheduler|autoconf|ui|api|all-in-one)'
    ```
