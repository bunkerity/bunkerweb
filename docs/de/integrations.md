# Integrationen

## BunkerWeb Cloud

<figure markdown>
  ![Übersicht](assets/img/bunkerweb-cloud.png){ align=center, width="600" }
  <figcaption>BunkerWeb Cloud</figcaption>
</figure>

BunkerWeb Cloud ist eine verwaltete Web Application Firewall (WAF) und Reverse-Proxy-Lösung, mit der Sie Ihre Webanwendungen sichern können, ohne BunkerWeb in Ihrer Infrastruktur zu installieren. Wenn Sie BunkerWeb Cloud abonnieren, profitieren Sie von einem vollständigen BunkerWeb-Stack, der in der Cloud gehostet wird und über dedizierte Ressourcen verfügt (8 GB RAM, 2 CPU **pro** Instanz, repliziert auf 2 Instanzen für Hochverfügbarkeit, Standardangebot).

### Hauptvorteile

Bestellen Sie Ihre [BunkerWeb Cloud-Instanz](https://panel.bunkerweb.io/store/bunkerweb-cloud?utm_campaign=self&utm_source=doc) und erhalten Sie Zugriff auf:

- **Sofortige Bereitstellung**: Keine Installation in Ihrer Infrastruktur erforderlich
- **Hochverfügbarkeit**: Replizierte Instanzen mit automatischem Lastausgleich
- **Integrierte Überwachung**: Zugriff auf Grafana zur Visualisierung von Protokollen und Metriken
- **Skalierbarkeit**: Dedizierte Ressourcen, die an hohe Arbeitslasten angepasst sind
- **Erhöhte Sicherheit**: Echtzeit-WAF-Schutz vor Webbedrohungen

Wenn Sie am BunkerWeb Cloud-Angebot interessiert sind, zögern Sie nicht, uns zu [kontaktieren](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc), damit wir Ihre Bedürfnisse besprechen können.

### Architekturübersicht

#### Einfache Architektur - Einzelner Dienst

```mermaid
graph LR
    A[Client] -->|HTTPS| B[beispiel.de]
    B -->|DNS-Auflösung| C[Load Balancer54984654.bunkerweb.cloud]
    C -->|Verkehr| D[BunkerWeb CloudWAF + Reverse Proxy]
    D -->|HTTPS/HTTP| E[Server beispiel.deClient-Infrastruktur]

    style C fill:#e1f5fe,color:#222
    style D fill:#f3e5f5,color:#222
    style E fill:#e8f5e8,color:#222
```

#### Komplexe Architektur - Multi-Dienste

```mermaid
graph LR
    A[Clients] -->|HTTPS| B[beispiel.deanderes-beispiel.deein-anderes-beispiel.de]
    B -->|DNS-Auflösung| C[Load Balancer54984654.bunkerweb.cloud]
    C -->|Verkehr| D[BunkerWeb CloudWAF + Reverse ProxySSL SNI Aktiviert]
    D -->|HTTPS mit SNI| E[Client GatewayReverse Proxy/LB]
    E -->|Internes Routing| F[Dienst 1]
    E -->|Internes Routing| G[Dienst 2]
    E -->|Internes Routing| H[Dienst N]

    style C fill:#e1f5fe,color:#222
    style D fill:#f3e5f5,color:#222
    style E fill:#fff3e0,color:#222
    style F fill:#e8f5e8,color:#222
    style G fill:#e8f5e8,color:#222
    style H fill:#e8f5e8,color:#222
```

### Erstkonfiguration

#### 1. Zugang zur Verwaltungsoberfläche

Nach dem Abonnement von BunkerWeb Cloud erhalten Sie:

- **URL für BunkerWeb-UI-Zugriff**: Schnittstelle zur Konfiguration Ihrer Dienste
- **Load Balancer-Endpunkt**: Eindeutige URL im Format `http://[ID].bunkerweb.cloud`
- **Grafana-Zugang**: Überwachungsschnittstelle und Visualisierung von Metriken
- **Zugewiesene Ressourcen**: 2 Instanzen mit je 8 GB RAM und 2 CPUs

#### 2. Erste Verbindung

1. Verbinden Sie sich mit der BunkerWeb Cloud-Schnittstelle
2. Konfigurieren Sie Ihre zu schützenden Dienste
3. Greifen Sie auf Grafana zu, um Ihre BunkerWeb-Protokolle und Metriken zu visualisieren

### DNS-Konfiguration

#### Verkehrsumleitung zu BunkerWeb Cloud

Damit der Datenverkehr Ihrer Domain von BunkerWeb Cloud verarbeitet wird, müssen Sie Ihre DNS-Einträge konfigurieren:

**Erforderliche Konfiguration:**

```dns
beispiel.de.        IN  CNAME  54984654.bunkerweb.cloud.
www.beispiel.de.    IN  CNAME  54984654.bunkerweb.cloud.
```

**Wichtig:** Ersetzen Sie `54984654` durch Ihre Load Balancer-Kennung, die Sie beim Abonnement erhalten haben.

#### Konfigurationsüberprüfung

Überprüfen Sie die DNS-Auflösung:

```bash
dig beispiel.de
nslookup beispiel.de
```

Das Ergebnis sollte auf Ihren BunkerWeb Cloud-Endpunkt verweisen.

### Dienstkonfiguration

#### Einzelner Dienst

Für einen einfachen Dienst, der auf Ihrer Infrastruktur gehostet wird:

**Konfiguration in der BunkerWeb-UI:**

1. **Server Name**: `beispiel.de`
2. **Use Reverse Proxy**: `yes`
3. **Reverse Proxy Host**: `185.87.1.100:443` (Ihre Server-IP)

Sie finden alle Konfigurationsoptionen in der [Reverse-Proxy-Dokumentation](https://docs.bunkerweb.io/1.6/settings/#reverse-proxy)

#### Multi-Dienste mit SNI

##### Warum SNI aktivieren?

Server Name Indication (SNI) ist **essenziell**, wenn:

- Mehrere Domains auf dieselbe Backend-Infrastruktur zeigen
- Ihre Infrastruktur mehrere Dienste mit unterschiedlichen SSL-Zertifikaten hostet
- Sie einen Reverse Proxy/Gateway auf Client-Seite verwenden

##### SNI-Konfiguration

**In der BunkerWeb-UI, für jeden Dienst:**

```yaml
# Dienst 1
SERVICE_NAME: beispiel-de
SERVER_NAME: beispiel.de
REVERSE_PROXY_HOST: https://gateway.intern.domain.com
REVERSE_PROXY_PORT: 443
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: beispiel.de

# Dienst 2
SERVICE_NAME: anderes-beispiel-de
SERVER_NAME: anderes-beispiel.de
REVERSE_PROXY_HOST: https://gateway.intern.domain.com
REVERSE_PROXY_PORT: 443
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: anderes-beispiel.de
```

Sie finden alle Konfigurationsoptionen in der [Reverse-Proxy-Dokumentation](https://docs.bunkerweb.io/1.6/settings/#reverse-proxy)

##### Technische Details zu SNI

SNI ermöglicht BunkerWeb Cloud:

1. **Den Zieldienst zu identifizieren** während der TLS-Verbindung
2. **Den korrekten Domainnamen** an das Backend zu übermitteln
3. **Dem Client-Gateway zu ermöglichen**, das richtige Zertifikat auszuwählen
4. **Korrekt** zum entsprechenden Dienst zu routen

**Ohne aktiviertes SNI:**

```mermaid
graph LR
    A[Client] --> B[BunkerWeb]
    B --> C["Gateway (Standardzertifikat)"]
    C --> D[SSL-Fehler]

    style B fill:#f3e5f5,color:#222
    style C fill:#fff3e0,color:#222
    style D fill:#ff4d4d,color:#fff,stroke:#b30000,stroke-width:2px
```

**Mit aktiviertem SNI:**

```mermaid
graph LR
    A[Client] --> B[BunkerWeb]
    B --> C["Gateway (beispiel.de spezifisches Zertifikat)"]
    C --> D[Korrekter Dienst]

    style B fill:#f3e5f5,color:#222
    style C fill:#e8f5e8,color:#222
    style D fill:#e8f5e8,color:#222
```

### SSL/TLS- und SNI-Management

#### SSL-Zertifikate

##### Auf Seite von BunkerWeb Cloud

BunkerWeb Cloud verwaltet automatisch:

- Let's Encrypt-Zertifikate für Ihre Domains
- Automatische Erneuerung
- Optimierte TLS-Konfiguration

##### Auf Seite der Client-Infrastruktur

**Wichtige Empfehlungen:**

1. **Verwenden Sie HTTPS** für die Kommunikation zwischen BunkerWeb und Ihren Diensten
2. **Verwalten Sie Ihre eigenen Zertifikate** auf Ihrer Infrastruktur
3. **Konfigurieren Sie SNI ordnungsgemäß** auf Ihrem Gateway/Reverse Proxy

#### Detaillierte SNI-Konfiguration

##### Anwendungsfall: Infrastruktur mit Gateway

Wenn Ihre Architektur so aussieht:

```mermaid
graph LR
    A[BunkerWeb Cloud] --> B[Client Gateway]
    B --> C[Dienst 1]
    B --> D[Dienst 2]
    B --> E[Dienst 3]

    style A fill:#f3e5f5,color:#222
    style B fill:#fff3e0,color:#222
    style C fill:#e8f5e8,color:#222
    style D fill:#e8f5e8,color:#222
    style E fill:#e8f5e8,color:#222
```

**Erforderliche Konfiguration auf BunkerWeb-Seite:**

```yaml
# Konfiguration für beispiel.de
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: beispiel.de
REVERSE_PROXY_SSL_VERIFY: no  # Bei selbstsigniertem Zertifikat auf Client-Seite
REVERSE_PROXY_HEADERS: Host $host

# Konfiguration für api.beispiel.de
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: api.beispiel.de
REVERSE_PROXY_SSL_VERIFY: no
REVERSE_PROXY_HEADERS: Host $host
```

### Client-Gateway-Konfiguration

#### Übersicht

Wenn Ihre Architektur ein Gateway/Reverse Proxy auf der Client-Seite verwendet, um den Verkehr zu mehreren Diensten zu leiten, ist eine spezifische Konfiguration erforderlich, um SNI zu unterstützen und eine sichere Kommunikation mit BunkerWeb Cloud zu gewährleisten.

#### Konfigurationen nach Technologie

##### Nginx

<details>
<summary>Nginx-Konfiguration</summary>

```nginx
# Konfiguration zur Unterstützung von SNI mit mehreren Diensten
server {
    listen 443 ssl http2;
    server_name beispiel.de;

    ssl_certificate /path/to/beispiel.de.crt;
    ssl_certificate_key /path/to/beispiel.de.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256;
    ssl_prefer_server_ciphers off;

    # Sicherheits-Header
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
    server_name api.beispiel.de;

    ssl_certificate /path/to/api.beispiel.de.crt;
    ssl_certificate_key /path/to/api.beispiel.de.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256;
    ssl_prefer_server_ciphers off;

    location / {
        proxy_pass http://api-service:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # API-spezifische Konfiguration
        proxy_buffering off;
        proxy_request_buffering off;
    }
}
```

</details>

##### Traefik

<details>
<summary>Traefik-Konfiguration</summary>

**Mit Docker Compose:**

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
      - --certificatesresolvers.myresolver.acme.email=admin@beispiel.de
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
      - "traefik.http.routers.dashboard.rule=Host(`traefik.beispiel.de`)"
      - "traefik.http.routers.dashboard.tls.certresolver=myresolver"

  service1:
    image: your-app:latest
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.service1.rule=Host(`beispiel.de`)"
      - "traefik.http.routers.service1.entrypoints=websecure"
      - "traefik.http.routers.service1.tls.certresolver=myresolver"
      - "traefik.http.services.service1.loadbalancer.server.port=8080"
      - "traefik.http.routers.service1.middlewares=security-headers@file,compress@file"

  api-service:
    image: your-api:latest
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.api.rule=Host(`api.beispiel.de`)"
      - "traefik.http.routers.api.entrypoints=websecure"
      - "traefik.http.routers.api.tls.certresolver=myresolver"
      - "traefik.http.services.api.loadbalancer.server.port=3000"
      - "traefik.http.routers.api.middlewares=security-headers@file,rate-limit@file,compress@file"
```

**Dynamische Konfiguration (dynamic.yml):**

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
      rule: "Host(`beispiel.de`)"
      service: "service1"
      tls:
        certResolver: "myresolver"
      middlewares:
        - "security-headers"
        - "compress"

    api:
      rule: "Host(`api.beispiel.de`)"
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

Wenn Sie die Middleware in `dynamic.yml` definieren, genügt es in der Regel, die Datei zu aktualisieren. Traefik lädt Änderungen des Dateianbieters automatisch. Wenn Sie die Middleware über Docker-Labels definieren, müssen Sie den betroffenen Container neu erstellen, damit Traefik die geänderten Labels erhält.

</details>

##### Apache

<details>
<summary>Apache-Konfiguration</summary>

```apache
# Apache-Konfiguration mit SNI
<VirtualHost *:443>
    ServerName beispiel.de
    DocumentRoot /var/www/html

    # SSL-Konfiguration
    SSLEngine on
    SSLProtocol all -SSLv3 -TLSv1 -TLSv1.1
    SSLCipherSuite ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256
    SSLHonorCipherOrder off
    SSLCertificateFile /path/to/beispiel.de.crt
    SSLCertificateKeyFile /path/to/beispiel.de.key

    # Sicherheits-Header
    Header always set X-Frame-Options DENY
    Header always set X-Content-Type-Options nosniff
    Header always set X-XSS-Protection "1; mode=block"
    Header always set Strict-Transport-Security "max-age=31536000; includeSubDomains"

    # Reverse-Proxy-Konfiguration
    ProxyPass / http://service1:8080/
    ProxyPassReverse / http://service1:8080/
    ProxyPreserveHost On

    # Benutzerdefinierte Header
    ProxyPassReverse / http://service1:8080/
    ProxyPassReverseInterpolateEnv On

    <Proxy *>
        Require all granted
    </Proxy>

    # Protokolle
    ErrorLog ${APACHE_LOG_DIR}/beispiel.de_error.log
    CustomLog ${APACHE_LOG_DIR}/beispiel.de_access.log combined
</VirtualHost>

<VirtualHost *:443>
    ServerName api.beispiel.de

    SSLEngine on
    SSLProtocol all -SSLv3 -TLSv1 -TLSv1.1
    SSLCipherSuite ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256
    SSLCertificateFile /path/to/api.beispiel.de.crt
    SSLCertificateKeyFile /path/to/api.beispiel.de.key

    ProxyPass / http://api-service:3000/
    ProxyPassReverse / http://api-service:3000/
    ProxyPreserveHost On

    # API-spezifische Konfiguration
    ProxyTimeout 300
    ProxyBadHeader Ignore

    ErrorLog ${APACHE_LOG_DIR}/api.beispiel.de_error.log
    CustomLog ${APACHE_LOG_DIR}/api.beispiel.de_access.log combined
</VirtualHost>

# Erforderliche Modulkonfiguration
LoadModule ssl_module modules/mod_ssl.so
LoadModule proxy_module modules/mod_proxy.so
LoadModule proxy_http_module modules/mod_proxy_http.so
LoadModule headers_module modules/mod_headers.so
```

</details>

##### HAProxy

<details>
<summary>HAProxy-Konfiguration</summary>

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

    # SSL-Konfiguration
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
    bind *:443 ssl crt /etc/ssl/certs/beispiel.de.pem crt /etc/ssl/certs/api.beispiel.de.pem

    # Sicherheits-Header
    http-response set-header X-Frame-Options DENY
    http-response set-header X-Content-Type-Options nosniff
    http-response set-header X-XSS-Protection "1; mode=block"
    http-response set-header Strict-Transport-Security "max-age=31536000; includeSubDomains"

    # SNI-basiertes Routing
    acl is_beispiel hdr(host) -i beispiel.de
    acl is_api hdr(host) -i api.beispiel.de

    use_backend service1_backend if is_beispiel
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

# Statistik-Schnittstelle (optional)
listen stats
    bind *:8404
    stats enable
    stats uri /stats
    stats refresh 30s
    stats admin if TRUE
```

</details>

#### Validierung der SSL-Konfiguration

SSL-Konfiguration testen:

```bash
# SSL-Konnektivitätstest
openssl s_client -connect ihre-domain.de:443 -servername ihre-domain.de

# Header-Überprüfung
curl -I https://ihre-domain.de

# SNI-Test
curl -H "Host: beispiel.de" https://54984654.bunkerweb.cloud
```

#### Best Practices für Gateways

1. **Health Checks**: Konfigurieren Sie Integritätsprüfungen für Ihre Dienste
2. **Lastenausgleich**: Verwenden Sie mehrere Instanzen für Hochverfügbarkeit
3. **Überwachung**: Überwachen Sie Ihre Gateway-Metriken
4. **Sicherheits-Header**: Fügen Sie geeignete Sicherheits-Header hinzu
5. **Timeouts**: Konfigurieren Sie angemessene Timeouts, um Blockierungen zu vermeiden

### BunkerWeb Cloud IP-Whitelist

#### Warum eine Whitelist konfigurieren?

Um Ihre Infrastruktur weiter zu sichern, wird empfohlen, eine Whitelist von BunkerWeb Cloud-IP-Adressen auf der Seite der Client-Infrastruktur zu konfigurieren. Dadurch wird sichergestellt, dass nur Datenverkehr von BunkerWeb Cloud Ihre Backend-Dienste erreichen kann.

Wir empfehlen das Whitelisting auf Firewall-Ebene (iptables usw.).

#### BunkerWeb Cloud IP-Adressen zur Whitelist hinzufügen

**Liste der zuzulassenden IP-Adressen:**

Aktualisierte Liste ist hier verfügbar: https://repo.bunkerweb.io/cloud/ips

```
# BunkerWeb Cloud IP-Adressen
4.233.128.18
20.19.161.132
```

#### Whitelist-Konfiguration nach Technologie

##### Nginx

<details>
<summary>Nginx-Konfiguration</summary>

```nginx
# In Ihrer Serverkonfiguration
server {
    listen 443 ssl;
    server_name beispiel.de;

    # BunkerWeb Cloud IP-Whitelist
    allow 192.168.1.0/24;
    allow 10.0.0.0/16;
    allow 172.16.0.0/12;
    deny all;

    ssl_certificate /path/to/beispiel.de.crt;
    ssl_certificate_key /path/to/beispiel.de.key;

    location / {
        proxy_pass http://service1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}

# Konfiguration mit Geo-Modul für mehr Flexibilität
geo $bunkerweb_ip {
    default 0;
    192.168.1.0/24 1;
    10.0.0.0/16 1;
    172.16.0.0/12 1;
}

server {
    listen 443 ssl;
    server_name beispiel.de;

    if ($bunkerweb_ip = 0) {
        return 403;
    }

    # ... Rest der Konfiguration
}
```

</details>

##### Traefik

<details>
<summary>Traefik-Konfiguration</summary>

```yaml
# Konfiguration in dynamic.yml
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
    beispiel-router:
      rule: "Host(`beispiel.de`)"
      service: "beispiel-service"
      middlewares:
        - "bunkerweb-whitelist"
        - "security-headers"
      tls:
        certResolver: "myresolver"

    api-router:
      rule: "Host(`api.beispiel.de`)"
      service: "api-service"
      middlewares:
        - "bunkerweb-whitelist"
        - "security-headers"
      tls:
        certResolver: "myresolver"
```

**Mit Docker Compose-Labels:**

```yaml
services:
  service1:
    image: your-app:latest
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.service1.rule=Host(`beispiel.de`)"
      - "traefik.http.routers.service1.middlewares=bunkerweb-whitelist"
      - "traefik.http.middlewares.bunkerweb-whitelist.ipwhitelist.sourcerange=192.168.1.0/24,10.0.0.0/16,172.16.0.0/12"
```

</details>

##### Apache

<details>
<summary>Apache-Konfiguration</summary>

```apache
<VirtualHost *:443>
    ServerName beispiel.de

    # BunkerWeb Cloud IP-Whitelist
    <RequireAll>
        Require ip 192.168.1.0/24
        Require ip 10.0.0.0/16
        Require ip 172.16.0.0/12
    </RequireAll>

    SSLEngine on
    SSLCertificateFile /path/to/beispiel.de.crt
    SSLCertificateKeyFile /path/to/beispiel.de.key

    ProxyPass / http://service1:8080/
    ProxyPassReverse / http://service1:8080/
    ProxyPreserveHost On

    # Konfiguration für verweigerte Zugriffsprotokolle
    LogFormat "%h %l %u %t \"%r\" %>s %O \"%{Referer}i\" \"%{User-Agent}i\"" combined
    CustomLog logs/access.log combined
    ErrorLog logs/error.log
</VirtualHost>

# Alternative Konfiguration mit mod_authz_core
<VirtualHost *:443>
    ServerName api.beispiel.de

    <Directory />
        <RequireAny>
            Require ip 192.168.1.0/24
            Require ip 10.0.0.0/16
            Require ip 172.16.0.0/12
        </RequireAny>
    </Directory>

    # ... Rest der Konfiguration
</VirtualHost>
```

</details>

##### HAProxy

<details>
<summary>HAProxy-Konfiguration</summary>

```haproxy
# Konfiguration in haproxy.cfg
frontend bunkerweb_frontend
    bind *:443 ssl crt /path/to/certificates/

    # ACL für BunkerWeb Cloud Whitelist
    acl bunkerweb_ips src 192.168.1.0/24 10.0.0.0/16 172.16.0.0/12

    # Alles blockieren außer BunkerWeb Cloud
    http-request deny unless bunkerweb_ips

    # Sicherheits-Header
    http-response set-header X-Frame-Options DENY
    http-response set-header X-Content-Type-Options nosniff

    # Routing
    acl is_beispiel hdr(host) -i beispiel.de
    acl is_api hdr(host) -i api.beispiel.de

    use_backend app_servers if is_beispiel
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

##### System-Firewall (iptables)

<details>
<summary>iptables-Konfiguration</summary>

```bash
#!/bin/bash
# iptables-Konfigurationsskript für BunkerWeb Cloud Whitelist

# Vorhandene Regeln löschen
iptables -F
iptables -X

# Standardrichtlinien
iptables -P INPUT DROP
iptables -P FORWARD DROP
iptables -P OUTPUT ACCEPT

# Loopback zulassen
iptables -A INPUT -i lo -j ACCEPT

# Etablierte Verbindungen zulassen
iptables -A INPUT -m state --state ESTABLISHED,RELATED -j ACCEPT

# BunkerWeb Cloud-IPs für HTTPS zulassen
iptables -A INPUT -p tcp --dport 443 -s 192.168.1.0/24 -j ACCEPT
iptables -A INPUT -p tcp --dport 443 -s 10.0.0.0/16 -j ACCEPT
iptables -A INPUT -p tcp --dport 443 -s 172.16.0.0/12 -j ACCEPT

# HTTP für Let's Encrypt zulassen (optional)
iptables -A INPUT -p tcp --dport 80 -j ACCEPT

# SSH zulassen (an Ihre Bedürfnisse anpassen)
iptables -A INPUT -p tcp --dport 22 -j ACCEPT

# Protokolle für Debugging
iptables -A INPUT -j LOG --log-prefix "DROPPED: "

# Regeln speichern
iptables-save > /etc/iptables/rules.v4

echo "iptables-Konfiguration erfolgreich angewendet"
```

</details>

#### Whitelist Best Practices

1. **Ablehnungen überwachen**: Überwachen Sie blockierte Zugriffsversuche
2. **Regelmäßige Updates**: Halten Sie die IP-Liste aktuell
3. **Regelmäßige Tests**: Validieren Sie, dass die Whitelist korrekt funktioniert
4. **Dokumentation**: Dokumentieren Sie IP-Änderungen
5. **Alarmierung**: Konfigurieren Sie Alarme für BunkerWeb-IP-Änderungen
6. **Backup**: Bewahren Sie eine Backup-Konfiguration für den Fall von Problemen auf

### REAL_IP-Konfiguration und Client-Adresswiederherstellung

#### Warum REAL_IP konfigurieren?

Wenn Sie BunkerWeb Cloud als Reverse Proxy verwenden, sind die IP-Adressen, die Ihre Backend-Anwendungen sehen, die von BunkerWeb Cloud und nicht die der echten Clients. Um die echten Client-IP-Adressen abzurufen, ist eine spezifische Konfiguration erforderlich.

#### Konfiguration auf Seite von BunkerWeb Cloud

In der BunkerWeb-UI konfigurieren Sie Real IP:

```yaml
USE_REAL_IP: yes # Standard ist no
REAL_IP_FROM: 192.168.0.0/16 172.16.0.0/12 10.0.0.0/8 # Standard
REAL_IP_HEADER: X-Forwarded-For # Standard
REAL_IP_RECURSIVE: yes # Standard
# Beispiel, wenn Sie auch Cloudflare Proxy vor BunkerWeb verwenden
REAL_IP_FROM_URLS: https://www.cloudflare.com/ips-v4/ https://www.cloudflare.com/ips-v6/
```

Sie finden alle Konfigurationsoptionen in der [Dokumentation Real Ip](https://docs.bunkerweb.io/1.6/settings/#real-ip)

#### Konfiguration auf Seite der Client-Infrastruktur

##### Nginx

<details>
<summary>Nginx-Konfiguration für REAL_IP</summary>

```nginx
# Vertrauenswürdige IP-Adressen konfigurieren (BunkerWeb Cloud)
set_real_ip_from 4.233.128.18/32
set_real_ip_from 20.19.161.132/32

# Header zur Ermittlung der echten IP verwenden
real_ip_header X-Real-IP;

# Alternative mit X-Forwarded-For
# real_ip_header X-Forwarded-For;

server {
    listen 443 ssl http2;
    server_name beispiel.de;

    # SSL-Konfiguration
    ssl_certificate /path/to/beispiel.de.crt;
    ssl_certificate_key /path/to/beispiel.de.key;

    location / {
        proxy_pass http://service1:8080;

        # Echte IP-Header an das Backend weiterleiten
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # Protokoll mit echter Client-IP
        access_log /var/log/nginx/access.log combined;
    }
}

# Benutzerdefiniertes Protokollformat mit echter IP
log_format real_ip '$remote_addr - $remote_user [$time_local] '
                   '"$request" $status $body_bytes_sent '
                   '"$http_referer" "$http_user_agent" '
                   'real_ip="$realip_remote_addr"';
```

</details>

##### Apache

<details>
<summary>Apache-Konfiguration für REAL_IP</summary>

```apache
# Modul mod_remoteip laden
LoadModule remoteip_module modules/mod_remoteip.so

<VirtualHost *:443>
    ServerName beispiel.de

    # SSL-Konfiguration
    SSLEngine on
    SSLCertificateFile /path/to/beispiel.de.crt
    SSLCertificateKeyFile /path/to/beispiel.de.key

    # Vertrauenswürdige IP-Adressen konfigurieren
    RemoteIPHeader X-Real-IP
    RemoteIPTrustedProxy 4.233.128.18/32
    RemoteIPTrustedProxy 20.19.161.132/32

    # Alternative mit X-Forwarded-For
    # RemoteIPHeader X-Forwarded-For

    # Reverse-Proxy-Konfiguration
    ProxyPass / http://service1:8080/
    ProxyPassReverse / http://service1:8080/
    ProxyPreserveHost On

    # IP-Header weiterleiten
    ProxyPassReverse / http://service1:8080/
    ProxyPassReverseInterpolateEnv On

    # Protokolle mit echter IP
    LogFormat "%a %l %u %t \"%r\" %>s %O \"%{Referer}i\" \"%{User-Agent}i\"" combined_real_ip
    CustomLog logs/access.log combined_real_ip
    ErrorLog logs/error.log
</VirtualHost>
```

</details>

##### HAProxy

<details>
<summary>HAProxy-Konfiguration für REAL_IP</summary>

```haproxy
global
    maxconn 4096
    log stdout local0

defaults
    mode http
    option httplog
    option dontlognull
    option forwardfor

    # Protokollformat mit echter IP
    log-format "%ci:%cp [%t] %ft %b/%s %Tq/%Tw/%Tc/%Tr/%Ta %ST %B %CC %CS %tsc %ac/%fc/%bc/%sc/%rc %sq/%bq %hr %hs %{+Q}r"

frontend https_frontend
    bind *:443 ssl crt /etc/ssl/certs/

    # BunkerWeb Cloud IP-Whitelist
    acl bunkerweb_ips src 4.233.128.18/32 20.19.161.132/32
    http-request deny unless bunkerweb_ips

    # Echte IP aus Headern erfassen
    capture request header X-Real-IP len 15
    capture request header X-Forwarded-For len 50

    # Routing
    acl is_beispiel hdr(host) -i beispiel.de
    use_backend app_servers if is_beispiel

    default_backend app_servers

backend app_servers
    balance roundrobin

    # Echte IP-Header hinzufügen/erhalten
    http-request set-header X-Original-Forwarded-For %[req.hdr(X-Forwarded-For)]
    http-request set-header X-Client-IP %[req.hdr(X-Real-IP)]

    server app1 service1:8080 check
    server app2 service2:8080 check backup
```

</details>

##### Traefik

<details>
<summary>Traefik-Konfiguration für REAL_IP</summary>

```yaml
# Konfiguration in dynamic.yml
http:
  middlewares:
    real-ip:
      ipWhiteList:
        sourceRange:
          - "4.233.128.18/32"
          - "20.19.161.132/32"
        ipStrategy:
          depth: 2  # Anzahl der vertrauenswürdigen Proxies
          excludedIPs:
            - "127.0.0.1/32"

  routers:
    beispiel-router:
      rule: "Host(`beispiel.de`)"
      service: "beispiel-service"
      middlewares:
        - "real-ip"
      tls:
        certResolver: "myresolver"

  services:
    beispiel-service:
      loadBalancer:
        servers:
          - url: "http://service1:8080"
        passHostHeader: true
```

**Konfiguration in traefik.yml (statisch):**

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

#### Tests und Validierung

##### Konfigurationsüberprüfung

```bash
# Test 1: Empfangene Header prüfen
curl -H "X-Real-IP: 203.0.113.1" \
     -H "X-Forwarded-For: 203.0.113.1, 192.168.1.100" \
     https://beispiel.de/test-ip

# Test 2: Protokolle analysieren
tail -f /var/log/nginx/access.log | grep "203.0.113.1"

# Test 3: Test von verschiedenen Quellen
curl -v https://beispiel.de/whatismyip
```

#### REAL_IP Best Practices

1. **Sicherheit**: Vertrauen Sie nur IP-Headern von bekannten Quellen (BunkerWeb Cloud)
2. **Validierung**: Validieren Sie immer die in Headern empfangenen IP-Adressen
3. **Protokollierung**: Protokollieren Sie sowohl Proxy-IP als auch echte IP für das Debugging
4. **Fallback**: Haben Sie immer einen Standardwert, wenn Header fehlen
5. **Tests**: Testen Sie regelmäßig, ob die IP-Erkennung korrekt funktioniert
6. **Überwachung**: Überwachen Sie IP-Muster, um Anomalien zu erkennen

#### REAL_IP-Fehlerbehebung

##### Häufige Probleme

1. **IP zeigt immer die von BunkerWeb**: Überprüfen Sie die Konfiguration der vertrauenswürdigen Proxies
2. **Fehlende Header**: Überprüfen Sie die Konfiguration auf Seite von BunkerWeb Cloud
3. **Ungültige IPs**: Implementieren Sie eine strikte IP-Validierung
4. **Falsche Protokolle**: Überprüfen Sie das Protokollformat und die real_ip-Modulkonfiguration

##### Diagnosebefehle

__IP-Erkennung testen__

```bash
curl -H "X-Real-IP: 1.2.3.4" https://ihre-domain.de/debug-headers
```

### Überwachung und Observabilität

#### Grafana-Zugang

Ihre verwaltete Grafana-Instanz gibt Ihnen Zugriff auf:

##### Verfügbare Metriken

1. **Verkehrsübersicht**

  - Anfragen pro Sekunde
  - HTTP-Statuscodes
  - Anfragen-Geolokalisierung
2. **Sicherheit**

  - Blockierte Angriffsversuche
  - Erkannte Bedrohungstypen
  - Ausgelöste WAF-Regeln
3. **Leistungsmetriken**

  - Anfragelatenz
  - Backend-Antwortzeit
  - Ressourcennutzung

##### Verfügbare Protokolle

1. **Access Logs**: Alle HTTP/HTTPS-Anfragen
2. **Security Logs**: Sicherheitsereignisse und Blockierungen
3. **Error Logs**: Anwendungs- und Systemfehler

##### Alarmkonfiguration

Konfigurieren Sie Grafana-Alarme für:

- Abnormale Verkehrsspitzen
- Anstieg von 5xx-Fehlern
- Erkennung von DDoS-Angriffen
- Backend-Gesundheitsfehler

### Best Practices

#### Sicherheit

1. **Verwenden Sie HTTPS** für die gesamte Backend-Kommunikation
2. **Implementieren Sie eine IP-Whitelist**, wenn möglich
3. **Konfigurieren Sie angemessene Timeouts**
4. **Aktivieren Sie Komprimierung**, um die Leistung zu optimieren

#### Leistung

1. **Optimieren Sie die Cache-Konfiguration**
2. **Verwenden Sie HTTP/2** auf Client-Seite
3. **Konfigurieren Sie Health Checks** für Ihre Backends
4. **Überwachen Sie Metriken** regelmäßig

### Fehlerbehebung

#### Häufige Probleme

##### 1. SSL/TLS-Fehler

**Symptom:** SSL-Zertifikatsfehler

**Lösungen:**

```bash
# SNI-Konfiguration prüfen
openssl s_client -connect backend.com:443 -servername beispiel.de

# Backend-Zertifikate prüfen
openssl x509 -in certificate.crt -text -noout
```

##### 2. Backend-Timeout

**Symptom:** 504 Gateway Timeout-Fehler

**Lösungen:**

- Erhöhen Sie `REVERSE_PROXY_CONNECT_TIMEOUT` & `REVERSE_PROXY_SEND_TIMEOUT`
- Überprüfen Sie die Backend-Gesundheit
- Optimieren Sie die Anwendungsleistung

##### 3. Routing-Probleme

**Symptom:** Falscher Dienst wird bereitgestellt

**Lösungen:**

- Überprüfen Sie die `SERVER_NAME`-Konfiguration
- Validieren Sie die SNI-Konfiguration
- Überprüfen Sie die `Host`-Header

#### Diagnosebefehle

```bash
# Konnektivitätstest
curl -v https://ihre-domain.de

# Test mit benutzerdefinierten Headern
curl -H "Host: beispiel.de" -v https://54984654.bunkerweb.cloud

# DNS-Überprüfung
dig +trace beispiel.de

# SSL-Test
openssl s_client -connect beispiel.de:443 -servername beispiel.de
```

#### Technischer Support

Für technische Unterstützung:

1. **Überprüfen Sie die Protokolle** in Grafana
2. **Überprüfen Sie die Konfiguration** in der BunkerWeb-UI
3. **Kontaktieren Sie den Support** mit Konfigurationsdetails und Fehlerprotokollen

## All-In-One (AIO) Image {#all-in-one-aio-image}

<figure markdown>
  ![AIO Architekturdiagramm Platzhalter](assets/img/aio-graph-placeholder.png){ align=center, width="600" }
  <figcaption>BunkerWeb All-In-One Architektur (AIO)</figcaption>
</figure>

### Bereitstellung {#deployment}

Um den All-in-One-Container bereitzustellen, müssen Sie nur den folgenden Befehl ausführen:

```shell
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

Standardmäßig stellt der Container Folgendes bereit:

- 8080/tcp für HTTP
- 8443/tcp für HTTPS
- 8443/udp für QUIC
- 7000/tcp für den Zugriff auf die Web-UI ohne BunkerWeb davor (nicht für die Produktion empfohlen)
- 8888/tcp für die API, wenn `SERVICE_API=yes` (interne Verwendung; vorzugsweise über BunkerWeb als Reverse-Proxy bereitstellen, anstatt direkt zu veröffentlichen)

Ein benanntes Volume (oder Bind-Mount) ist erforderlich, um die unter `/data` gespeicherten SQLite-Datenbanken, Caches und Backups zu persistieren:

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

!!! warning "Verwendung eines lokalen Ordners für persistente Daten"
    Der All-In-One-Container führt seine Dienste als **unprivilegierter Benutzer mit der UID 101 und GID 101** aus. Das erhöht die Sicherheit: Selbst wenn eine Komponente kompromittiert wird, erhält sie keine Root-Rechte (UID/GID 0) auf dem Host.

    Wenn Sie einen **lokalen Ordner** einbinden, stellen Sie sicher, dass die Verzeichnisberechtigungen es diesem unprivilegierten Benutzer erlauben, darin zu schreiben:

    ```shell
    mkdir bw-data && \
    chown root:101 bw-data && \
    chmod 770 bw-data
    ```

    Oder, falls der Ordner bereits existiert:

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    Bei Verwendung von [Docker im rootless-Modus](https://docs.docker.com/engine/security/rootless) oder [Podman](https://podman.io/) werden Container-UIDs/GIDs auf andere Werte des Hosts abgebildet. Prüfen Sie daher zuerst Ihre subuid-/subgid-Bereiche:

    ```shell
    grep ^$(whoami): /etc/subuid && \
    grep ^$(whoami): /etc/subgid
    ```

    Beginnt der Bereich beispielsweise bei **100000**, lautet die zugeordnete UID/GID **100100** (100000 + 100):

    ```shell
    mkdir bw-data && \
    sudo chgrp 100100 bw-data && \
    chmod 770 bw-data
    ```

    Oder, wenn der Ordner bereits existiert:

    ```shell
    sudo chgrp -R 100100 bw-data && \
    sudo chmod -R 770 bw-data
    ```

Das All-In-One-Image enthält mehrere integrierte Dienste, die über Umgebungsvariablen gesteuert werden können:

- `SERVICE_UI=yes` (Standard) - Aktiviert den Web-UI-Dienst
- `SERVICE_SCHEDULER=yes` (Standard) - Aktiviert den Scheduler-Dienst
- `SERVICE_API=no` (Standard) - Aktiviert den API-Dienst (FastAPI-Steuerungsebene)
- `AUTOCONF_MODE=no` (Standard) - Aktiviert den Autoconf-Dienst
- `USE_REDIS=yes` (Standard) - Aktiviert die integrierte [Redis-Instanz](#redis-integration)
- `USE_CROWDSEC=no` (Standard) - Die [CrowdSec-Integration](#crowdsec-integration) ist standardmäßig deaktiviert
- `HIDE_SERVICE_LOGS=` (optional) - Kommagetrennte Liste von Diensten, deren Ausgaben in den Container-Logs unterdrückt werden. Unterstützte Werte: `api`, `autoconf`, `bunkerweb`, `crowdsec`, `redis`, `scheduler`, `ui`, `nginx.access`, `nginx.error`, `modsec`.
- **Protokollierung**: Das All-In-One-Image leitet stdout und stderr aller Dienste an die Container-Ausgabe weiter. Verwenden Sie `docker logs bunkerweb-aio` (oder Ihren bevorzugten Container-Logging-Treiber), um Protokolle anzuzeigen und zu rotieren. Das Image schreibt für seine Python-Dienste keine Logdateien auf die Festplatte.

### API-Integration

Das All-In-One-Image enthält die BunkerWeb-API. Sie ist standardmäßig deaktiviert und kann durch Setzen von `SERVICE_API=yes` aktiviert werden.

!!! warning "Sicherheit"
    Die API ist eine privilegierte Steuerungsebene. Setzen Sie sie nicht direkt dem Internet aus. Halten Sie sie in einem internen Netzwerk, beschränken Sie die Quell-IPs mit `API_WHITELIST_IPS`, erfordern Sie eine Authentifizierung (`API_TOKEN` oder API-Benutzer + Biscuit) und greifen Sie vorzugsweise über BunkerWeb als Reverse-Proxy auf einem nicht erratbaren Pfad darauf zu.

Schnelle Aktivierung (eigenständig) — veröffentlicht den API-Port; nur zu Testzwecken:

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

Empfohlen (hinter BunkerWeb) — veröffentlichen Sie `8888` nicht; verwenden Sie stattdessen einen Reverse-Proxy:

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
      api.example.com_REVERSE_PROXY_HOST: "http://127.0.0.1:8888" # Interner API-Endpunkt

      # API-Einstellungen
      SERVICE_API: "yes"
      # Verwenden Sie starke Zugangsdaten und erlauben Sie nur vertrauenswürdige IPs/Netze (Details unten)
      API_USERNAME: "changeme"
      API_PASSWORD: "StrongP@ssw0rd"
      API_ROOT_PATH: "/api-<unguessable>" # Muss mit REVERSE_PROXY_URL übereinstimmen

      # Wir deaktivieren die UI – zum Aktivieren auf "yes" setzen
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

Details zu Authentifizierung, Berechtigungen (ACL), Ratenbegrenzung, TLS und Konfigurationsoptionen finden Sie in der [API-Dokumentation](api.md).

### Zugriff auf den Einrichtungsassistenten

Solange kein Administrator existiert, kann jeder, der `/setup` erreicht, dieses Konto anlegen: siehe [Einrichtungsassistenten absichern](quickstart-guide.md#protect-the-setup-wizard).

Standardmäßig wird der Einrichtungsassistent automatisch gestartet, wenn Sie den AIO-Container zum ersten Mal ausführen. Um darauf zuzugreifen, führen Sie die folgenden Schritte aus:

1. **Starten Sie den AIO-Container** wie [oben](#deployment) beschrieben und stellen Sie sicher, dass `SERVICE_UI=yes` (Standard) ist.
2. **Greifen Sie auf die UI** über Ihren Haupt-BunkerWeb-Endpunkt zu, z. B. `https://ihre-domain`.

> Folgen Sie den nächsten Schritten im [Schnellstart-Leitfaden](quickstart-guide.md#complete-the-setup-wizard), um die Web-UI einzurichten.

### Redis-Integration {#redis-integration}

Das BunkerWeb **All-In-One**-Image enthält standardmäßig Redis für die [Persistenz von Sperren und Berichten](advanced.md#persistence-of-bans-and-reports). Beachten Sie dabei:

- Der eingebettete Redis-Dienst startet nur, wenn `USE_REDIS=yes` **und** `REDIS_HOST` auf dem Standardwert (`127.0.0.1`/`localhost`) bleibt.
- Er lauscht auf dem Loopback-Interface des Containers und ist daher nur aus dem Container heraus erreichbar – nicht von anderen Containern oder vom Host.
- Überschreiben Sie `REDIS_HOST` nur, wenn ein externer Redis-/Valkey-Endpunkt verfügbar ist; andernfalls wird die eingebettete Instanz nicht gestartet.
- Um Redis vollständig zu deaktivieren, setzen Sie `USE_REDIS=no`.
- **Konfigurationsvorrang (wichtig):** Das eingebettete Redis wird aus `/var/lib/bunkerweb/redis-runtime.conf` gestartet. Diese Datei wird beim Boot erzeugt, indem `/etc/redis.conf` kopiert und um env-getriebene Defaults **nur für Direktiven ergänzt wird, zu denen die Konfigurationsdatei schweigt**. Eine eingehängte eigene `/etc/redis.conf` hat daher immer Vorrang; die unten genannten Umgebungsvariablen füllen lediglich Lücken.
- **Speicher-Tuning:** Die Standardwerte folgen den [Redis Best Practices](features.md#redis-best-practices) – `maxmemory 256mb` und `maxmemory-policy volatile-lru`. Überschreiben Sie diese über `REDIS_MAXMEMORY` und `REDIS_MAXMEMORY_POLICY`, sofern die Konfigurationsdatei sie nicht festschreibt.
- **Persistenz-Overrides:** `REDIS_APPENDONLY=yes|no` schaltet AOF um (Standard `yes`); RDB-Snapshots werden mit `REDIS_SAVE` sowie optional `REDIS_SAVE_0`, `REDIS_SAVE_1`, … konfiguriert, die jeweils ein `save <Sekunden> <Änderungen>`-Paar liefern (z. B. `REDIS_SAVE_0="900 1"`, `REDIS_SAVE_1="300 10"`). Sobald eine dieser Variablen gesetzt ist, ersetzen sie die eingebauten Defaults `900 1 / 300 10 / 60 10000`; ein leerer Wert erzeugt `save ""` und deaktiviert RDB. Wird ignoriert, sobald die Konfigurationsdatei selbst `save` setzt.
- **Authentifizierung:** Wird `REDIS_PASSWORD` gesetzt und die Konfigurationsdatei deklariert noch kein `requirepass`, startet das eingebettete Redis mit `requirepass`, sodass BunkerWeb-Client und -Server konsistent bleiben. Der eingebettete Server unterstützt nur den Default-Benutzer – setzen Sie `REDIS_USERNAME` ausschließlich beim Anbinden eines externen Redis mit ACLs.
- Redis-Protokolle erscheinen mit dem Präfix `[REDIS]` in den Docker-Protokollen sowie in `/var/log/bunkerweb/redis.log`.

### Protokollaufbewahrung {#aio-log-retention}

Anders als die übrigen Docker-Images bewahrt das All-In-One `access.log`, `error.log` und `modsec_audit.log` als reale Dateien unter `/var/log/bunkerweb/` auf. Der Log-Stream liest sie, um jeder Zeile ein Präfix voranzustellen und `HIDE_SERVICE_LOGS` anzuwenden, und sowohl der mitgelieferte CrowdSec-Parser als auch der Protokollanzeiger der Web-UI lesen sie von der Festplatte.

- Das Image liefert `logrotate` mit und führt es stündlich unter supervisor aus. Ein Rotationsfehler wird mit dem Präfix `[LOGROTATE]` in den Container-Logs gemeldet.
- Es gilt dieselbe Richtlinie, die auch die Linux-Pakete installieren, unter `/etc/logrotate.d/bunkerweb`: Jede Datei, die auf `/var/log/bunkerweb/*.log` passt, wird täglich rotiert, oder früher, sobald sie 100 MB überschreitet, vierzehn nummerierte Generationen werden aufbewahrt, und die Rotation verwendet `copytruncate`.
- `copytruncate` leert die Datei an Ort und Stelle, statt sie umzubenennen, sodass sie ihren Inode behält. Der Log-Stream, der CrowdSec-Parser und der Protokollanzeiger folgen ihr daher über eine Rotation hinweg, ohne neu starten zu müssen, und ModSecurity schreibt weiterhin in die richtige Datei, obwohl es sein Audit-Log nie erneut öffnet.
- Um den Schwellenwert oder die Anzahl der Generationen zu ändern, mounten Sie Ihre eigene Datei über `/etc/logrotate.d/bunkerweb`. Um die Rotation vollständig zu deaktivieren und die Aufbewahrung selbst zu verwalten, mounten Sie eine leere Datei über denselben Pfad. Ein unter `/var/log/bunkerweb` gemountetes Volume ändert nur, wo die Daten liegen — es hindert das im Container laufende `logrotate` nicht daran, sie dort weiterhin zu rotieren.

Siehe [Aufbewahrung der Protokolldateien](advanced.md#log-file-retention) dazu, wie die anderen Integrationen damit umgehen.

### CrowdSec-Integration {#crowdsec-integration}

Das BunkerWeb **All-In-One**-Docker-Image wird mit vollständig integriertem CrowdSec geliefert – keine zusätzlichen Container oder manuelle Einrichtung erforderlich. Befolgen Sie die nachstehenden Schritte, um CrowdSec in Ihrer Bereitstellung zu aktivieren, zu konfigurieren und zu erweitern.

Standardmäßig ist CrowdSec **deaktiviert**. Um es zu aktivieren, fügen Sie einfach die Umgebungsvariable `USE_CROWDSEC` hinzu:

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

* Der **eingebettete CrowdSec-Agent startet nur**, wenn der Container die Umgebungsvariable `USE_CROWDSEC=yes` ohne Präfix und eine lokale `CROWDSEC_API` hat. CrowdSec nur für einen einzelnen Dienst zu aktivieren (`www.example.com_USE_CROWDSEC=yes`) startet ihn nicht.
* Wenn `USE_CROWDSEC=yes`, wird das Einstiegsskript:

    1. Den lokalen CrowdSec-Agenten **registrieren** und **starten** (über `cscli`).
    2. Standard-Sammlungen und -Parser **installieren oder aktualisieren**.
    3. Den Bouncer `crowdsec-bunkerweb-bouncer/v1.6` **konfigurieren**.

!!! warning "Die Registrierung meldet Ihre Instanz bei der CrowdSec Central API an"

    Schritt 1 registriert den Agenten bei der Central API (CAPI) von CrowdSec, und das ist ein Austausch in beide Richtungen. Ihre Instanz **erhält** die Community-Blocklist und **sendet** ein Signal für jede Alarmmeldung, die von einem unveränderten Hub-Szenario ausgelöst wird: Name, Hash und Version des Szenarios, Zeitstempel der Entscheidung, eine Maschinenkennung sowie die auffällige IP-Adresse samt Geolokalisierungsdaten, sofern verfügbar. Eigene Szenarien, geänderte Szenarien und manuelle Entscheidungen werden nicht übertragen. Siehe [Central API deaktivieren](#central-api-deaktivieren) für einen rein lokalen Betrieb.

---

#### Standard-Sammlungen & Parser

Beim ersten Start (oder nach einem Upgrade) werden diese Assets automatisch installiert und auf dem neuesten Stand gehalten:

| Typ          | Name                                    | Zweck                                                                                                                                                                                                                                              |
| ------------ | --------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Sammlung** | `bunkerity/bunkerweb`                   | Verteidigt Nginx-Server gegen eine breite Palette von HTTP-basierten Angriffen, von Brute-Force- bis zu Injektionsversuchen.                                                                                                                       |
| **Sammlung** | `crowdsecurity/appsec-virtual-patching` | Liefert einen dynamisch aktualisierten WAF-artigen Regelsatz, der auf bekannte CVEs abzielt und täglich automatisch gepatcht wird, um Webanwendungen vor neu entdeckten Schwachstellen zu schützen.                                                |
| **Sammlung** | `crowdsecurity/appsec-generic-rules`    | Ergänzt `crowdsecurity/appsec-virtual-patching` mit Heuristiken für generische Angriffsmuster auf Anwendungsebene – wie Enumeration, Pfad-Traversal und automatisierte Sonden – und füllt Lücken, wo CVE-spezifische Regeln noch nicht existieren. |
| **Parser**   | `crowdsecurity/geoip-enrich`            | Bereichert Ereignisse mit GeoIP-Kontext                                                                                                                                                                                                            |

<details>
<summary><strong>Wie es intern funktioniert</strong></summary>

Das Einstiegsskript ruft auf:

```bash
cscli hub update
cscli install collection bunkerity/bunkerweb
cscli install collection crowdsecurity/appsec-virtual-patching
cscli install collection crowdsecurity/appsec-generic-rules
cscli install parser     crowdsecurity/geoip-enrich
```

</details>

!!! info "Sammlung fehlt in Docker?"
    Wenn `cscli collections list` im Container `bunkerity/bunkerweb` weiterhin nicht anzeigt, führen Sie `docker exec -it bunkerweb-aio cscli hub update` aus und starten Sie anschließend den Container neu (`docker restart bunkerweb-aio`), um den lokalen Hub-Cache zu aktualisieren.

---

#### Hinzufügen zusätzlicher Sammlungen

Benötigen Sie mehr Abdeckung? Definieren Sie `CROWDSEC_EXTRA_COLLECTIONS` mit einer durch Leerzeichen getrennten Liste von Hub-Sammlungen:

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

!!! info "Wie es intern funktioniert"

    Das Skript durchläuft jeden Namen und installiert oder aktualisiert ihn nach Bedarf – keine manuellen Schritte erforderlich.

---

#### Deaktivieren bestimmter Parser

Wenn Sie die Standardeinrichtung beibehalten, aber einen oder mehrere Parser explizit deaktivieren möchten, geben Sie eine durch Leerzeichen getrennte Liste über `CROWDSEC_DISABLE_PARSERS` an:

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

Hinweise:
- Die Liste wird angewendet, nachdem die erforderlichen Elemente installiert/aktualisiert wurden; nur die von Ihnen aufgelisteten Parser werden entfernt.
- Verwenden Sie Hub-Slugs, wie sie von `cscli parsers list` angezeigt werden (z. B. `crowdsecurity/geoip-enrich`).

---

#### Central API deaktivieren

Um die Registrierung bei der Central API und der Console zu deaktivieren, ohne dass Signale gesendet oder die Community-Blocklist abgerufen werden, setzen Sie `DISABLE_ONLINE_API` auf `true`. Dies stoppt keine Hub-Updates: Der Katalog für Collections und Parser wird unabhängig von dieser Einstellung weiterhin aus dem CrowdSec-Hub abgerufen.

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

Es ist derselbe Variablenname wie in den offiziellen CrowdSec-Images, eine bestehende Konfiguration lässt sich also übernehmen.

Hinweise:
- Ihre Instanz **sendet** keine Angriffssignale mehr und **erhält** keine Community-Blocklist mehr. Lokale Erkennung und Abwehr bleiben unverändert: Die installierten Szenarien laufen weiter und sperren weiterhin.
- Die Einstellung wird bei jedem Start gelesen, Sie können sie also später wieder aktivieren. War die Instanz bereits registriert, werden die gespeicherten Zugangsdaten beim Deaktivieren entfernt, und beim erneuten Aktivieren wird neu registriert.
- Gilt nur, wenn CrowdSec im Container läuft. Zeigt `CROWDSEC_API` auf eine entfernte Instanz, zählt deren Central-API-Einstellung.

---

#### Regelmäßige Hub-Updates

Standardmäßig werden `cscli hub update` und Collection-Upgrades nur beim Start des All-in-one-Containers ausgeführt. Um AppSec-Virtual-Patches, Szenarien und Parser auch zwischen Neustarts aktuell zu halten, aktivieren Sie die Option mit `CROWDSEC_HUB_AUTO_UPDATE=yes`:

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

Hinweise:
- `CROWDSEC_HUB_AUTO_UPDATE` ist standardmäßig `no` (akzeptiert `yes` oder `true` zum Aktivieren).
- `CROWDSEC_HUB_UPDATE_INTERVAL` legt das Intervall in Sekunden fest (Standard: `86400`, also 24 Stunden; Minimum: `3600`, also 1 Stunde – kleinere Werte werden auf `3600` begrenzt, um den CrowdSec-Hub nicht zu überlasten). Der Zeitstempel des letzten erfolgreichen Durchlaufs wird unter `/var/lib/crowdsec` gespeichert, sodass Container-Neustarts und Reloads geplante Updates nicht verzögern.
- Führt `cscli hub update` und `cscli hub upgrade` als `nginx` aus, wendet `CROWDSEC_DISABLE_PARSERS` erneut an (Hinweis: CrowdSec markiert Collections mit entfernten Abhängigkeiten als „tainted“ und überspringt deren Upgrade ohne `--force`), prüft die Konfiguration auf der Festplatte (`crowdsec -t -no-api`) vor dem Stoppen von CrowdSec, startet nur den überwachten `crowdsec`-Prozess neu, wenn sich Hub-Elemente oder Datendateien geändert haben (NGINX wird nicht neu gestartet), und prüft danach die Bereitschaft von LAPI (und lokalem AppSec, falls aktiv).
- **Neustart-Zeitfenster:** Während `crowdsec` neu startet (üblicherweise einige Sekunden, auf langsamerer Hardware länger), sind Local API (`127.0.0.1:8000`) und AppSec (`127.0.0.1:7422`) kurzzeitig nicht erreichbar und die Log-Erfassung pausiert. Im `stream`-Modus bleiben zwischengespeicherte IP-Entscheidungen aktiv; im `live`-Modus greifen nicht zwischengespeicherte IP-Abfragen auf wiederhergestellte Entscheidungen zurück und lassen Anfragen grundsätzlich durch, geben jedoch einen Ban zurück, wenn der Enforcement-Checkpoint nicht aktualisiert werden kann. Für Dienste mit aktivem AppSec gilt in diesem Zeitfenster `CROWDSEC_APPSEC_FAILURE_ACTION` (`passthrough` überspringt die AppSec-Prüfung; `deny` blockiert Anfragen mit der Fallback-Aktion).
- Gilt nur, wenn CrowdSec im Container läuft (`USE_CROWDSEC=yes` mit lokaler `CROWDSEC_API`). Updater-Logs tragen das Präfix `[CROWDSEC-HUB]` und richten sich nach dem Schlüssel `crowdsec` in `HIDE_SERVICE_LOGS`.

---

#### AppSec-Umschalter

CrowdSec [AppSec](https://docs.crowdsec.net/docs/appsec/intro/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs)-Funktionen – angetrieben durch die Sammlungen `appsec-virtual-patching` und `appsec-generic-rules` – sind **standardmäßig aktiviert**.

Um alle AppSec-Funktionen (WAF/virtuelles Patchen) zu **deaktivieren**, setzen Sie:

```bash
-e CROWDSEC_APPSEC_URL=""
```

Dies schaltet den AppSec-Endpunkt effektiv aus, sodass keine Regeln angewendet werden.

---

#### Externe CrowdSec-API

Wenn Sie eine entfernte CrowdSec-Instanz betreiben, verweisen Sie den Container auf Ihre API:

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

* Die **lokale Registrierung** wird übersprungen, wenn `CROWDSEC_API` nicht `127.0.0.1` oder `localhost` ist.
* **AppSec** ist standardmäßig deaktiviert, wenn eine externe API verwendet wird. Um es zu aktivieren, setzen Sie `CROWDSEC_APPSEC_URL` auf Ihren gewünschten Endpunkt.
* Die Bouncer-Registrierung erfolgt weiterhin gegen die entfernte API.
* Um einen vorhandenen Bouncer-Schlüssel wiederzuverwenden, geben Sie `CROWDSEC_API_KEY` mit Ihrem vorab generierten Token an.

---

!!! tip "Weitere Optionen"
    Eine vollständige Übersicht über alle CrowdSec-Optionen (benutzerdefinierte Szenarien, Protokolle, Fehlerbehebung und mehr) finden Sie in der [BunkerWeb CrowdSec-Plugin-Dokumentation](features.md#crowdsec) oder besuchen Sie die [offizielle CrowdSec-Website](https://www.crowdsec.net/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs).

## Docker

<figure markdown>
  ![Übersicht](assets/img/integration-docker.svg){ align=center, width="600" }
  <figcaption>Docker-Integration</figcaption>
</figure>

Die Verwendung von BunkerWeb als [Docker](https://www.docker.com/)-Container bietet einen bequemen und unkomplizierten Ansatz zum Testen und Nutzen der Lösung, insbesondere wenn Sie bereits mit der Docker-Technologie vertraut sind.

Um Ihre Docker-Bereitstellung zu erleichtern, stellen wir auf [Docker Hub](https://hub.docker.com/r/bunkerity/bunkerweb) vorgefertigte Images zur Verfügung, die mehrere Architekturen unterstützen. Diese vorgefertigten Images sind für die Verwendung auf den folgenden Architekturen optimiert und vorbereitet:

- x64 (64-Bit)
- x86
- armv8 (ARM 64-Bit)
- armv7 (ARM 32-Bit)

Durch den Zugriff auf diese vorgefertigten Images von Docker Hub können Sie BunkerWeb schnell in Ihrer Docker-Umgebung ziehen und ausführen, wodurch umfangreiche Konfigurations- oder Einrichtungsprozesse entfallen. Dieser optimierte Ansatz ermöglicht es Ihnen, sich auf die Nutzung der Funktionen von BunkerWeb zu konzentrieren, ohne unnötige Komplexität.

```shell
docker pull bunkerity/bunkerweb:1.6.21-rc1
```

Docker-Images sind auch auf [GitHub-Paketen](https://github.com/orgs/bunkerity/packages?repo_name=bunkerweb) verfügbar und können über die Repository-Adresse `ghcr.io` heruntergeladen werden:

```shell
docker pull ghcr.io/bunkerity/bunkerweb:1.6.21-rc1
```

Schlüsselkonzepte für die Docker-Integration sind:

- **Umgebungsvariablen**: Konfigurieren Sie BunkerWeb einfach über Umgebungsvariablen. Mit diesen Variablen können Sie verschiedene Aspekte des Verhaltens von BunkerWeb anpassen, z. B. Netzwerkeinstellungen, Sicherheitsoptionen und andere Parameter.
- **Scheduler-Container**: Verwalten Sie die Konfiguration und führen Sie Jobs mit einem dedizierten Container namens [Scheduler](concepts.md#scheduler) aus.
- **Netzwerke**: Docker-Netzwerke spielen eine wichtige Rolle bei der Integration von BunkerWeb. Diese Netzwerke dienen zwei Hauptzwecken: dem Bereitstellen von Ports für Clients und dem Verbinden mit Upstream-Webdiensten. Durch das Bereitstellen von Ports kann BunkerWeb eingehende Anfragen von Clients annehmen und ihnen den Zugriff auf die geschützten Webdienste ermöglichen. Darüber hinaus kann BunkerWeb durch die Verbindung mit Upstream-Webdiensten den Datenverkehr effizient weiterleiten und verwalten und so eine verbesserte Sicherheit und Leistung bieten.

!!! info "Datenbank-Backend"
    Bitte beachten Sie, dass unsere Anweisungen davon ausgehen, dass Sie SQLite als Standard-Datenbank-Backend verwenden, wie durch die Einstellung `DATABASE_URI` konfiguriert. Es werden jedoch auch andere Datenbank-Backends unterstützt. Weitere Informationen finden Sie in den docker-compose-Dateien im Ordner [misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) des Repositorys.

### Docker-Image-Tags {#docker-image-tags}

Jedes Image wird unter denselben Tags auf Docker Hub (`bunkerity/`), GHCR (`ghcr.io/bunkerity/`) und in der GitLab-Registry (`registry.gitlab.com/bunkerity/bunkerweb/`) veröffentlicht. `X.Y` steht für eine Minor-Version wie `1.6`, `X.Y.Z` für eine vollständige Version wie `1.6.18`.

| Tag                               | Zeigt auf                                                                             | Verwendung                                                                  |
| --------------------------------- | ------------------------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| `X.Y.Z`, `X.Y.Z-rcN`              | Genau ein Release oder Release Candidate, ändert sich nie                             | Produktion: diese Tags festlegen                                            |
| `latest`                          | Das neueste stabile Release jeder Minor-Version                                       | Schnelle Tests: springt auf die nächste Minor-Version, sobald sie erscheint |
| `X.Y`                             | Das neueste stabile Release dieser Minor-Version                                      | Einer Minor-Version folgen und ihre Patch-Releases erhalten                 |
| `X.Y-edge`                        | Der neueste Release Candidate oder das neueste stabile Release dieser Minor-Version   | Das nächste Release früh testen und ihm nach der Veröffentlichung folgen    |
| `X.Y-rc`, `X.Y-beta`, `X.Y-alpha` | Der neueste Release Candidate, die neueste Beta oder Alpha dieser Minor-Version       | Vorabversionen einer bestimmten Minor-Version testen                        |
| `rc`, `beta`                      | Der zuletzt veröffentlichte Release Candidate bzw. die zuletzt veröffentlichte Beta, unabhängig von der Version; erneutes Veröffentlichen einer älteren Version setzt den Tag zurück | Alte Namen: besser die Tags pro Minor-Version oben verwenden                |
| `testing`                         | Der neueste Build der Staging-Pipeline (Branches `staging` und `fix-cve` oder ein manueller Lauf) | Unveröffentlichte Änderungen testen, nie in Produktion                      |
| `dev`                             | Der neueste Build der Dev-Pipeline (Branch `dev` oder ein manueller Lauf) | Mitwirkende, nie in Produktion                                              |

Nur die erste Zeile ist unveränderlich. Jeder andere Tag verschiebt sich, sobald ein neuer Build veröffentlicht wird. Verwenden Sie in der Produktion daher einen Tag mit vollständiger Version und aktualisieren Sie ihn bewusst.

### Umgebungsvariablen

Einstellungen werden dem Scheduler über Docker-Umgebungsvariablen übergeben:

```yaml
...
services:
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    environment:
      - MY_SETTING=value
      - ANOTHER_SETTING=another value
    volumes:
      - bw-storage:/data # Wird verwendet, um den Cache und andere Daten wie Backups zu persistieren
...
```

!!! info "Vollständige Liste"
    Die vollständige Liste der Umgebungsvariablen finden Sie im [Einstellungsbereich](features.md) der Dokumentation.

!!! tip "Beschriftete Container überspringen"
    Wenn ein Container von autoconf ignoriert werden soll, setzen Sie `DOCKER_IGNORE_LABELS` auf dem Controller. Geben Sie eine durch Leerzeichen oder Kommas getrennte Liste von Label-Schlüsseln an (zum Beispiel `bunkerweb.SERVER_NAME`) oder nur das Suffix (`SERVER_NAME`). Jeder Container oder jede benutzerdefinierte Konfigurationsquelle mit einem übereinstimmenden Label wird bei der Erkennung übersprungen, und das Label wird bei der Übersetzung der Einstellungen ignoriert.

!!! info "KEEP_CONFIG_ON_RESTART"
    Anders als die obigen Einstellungen wird `KEEP_CONFIG_ON_RESTART` direkt vom Entrypoint des `bunkerweb`-Containers aus dessen Prozessumgebung gelesen, nicht vom Scheduler oder der Datenbank, und muss daher am `bunkerweb`-Container selbst gesetzt werden. Auf `yes` setzen, um die zuvor generierte Konfiguration bei einem Container-Neustart beizubehalten, anstatt die Lade-Konfiguration zu rendern. Startet die beibehaltene Konfiguration nicht, greift die Instanz auf die Lade-Konfiguration zurück, bis der Scheduler die neueste Konfiguration überträgt. Eine abgebrochene Installation der Konfiguration (Container beendet, Speichermangel) wird nie beibehalten: Der nächste Start rendert stattdessen die Lade-Konfiguration. Standard `no`.

### Verwendung von Docker-Secrets

Anstatt sensible Einstellungen über Umgebungsvariablen zu übergeben, können Sie sie als Docker-Secrets speichern. Erstellen Sie für jede Einstellung, die Sie sichern möchten, ein Docker-Secret mit dem Namen, der dem Einstellungsschlüssel entspricht (in Großbuchstaben). Die Einstiegsskripte von BunkerWeb laden Secrets automatisch aus `/run/secrets` und exportieren sie als Umgebungsvariablen.

Beispiel:
```bash
# Ein Docker-Secret für ADMIN_PASSWORD erstellen
echo "S3cr3tP@ssw0rd" | docker secret create ADMIN_PASSWORD -
```

Mounten Sie die Secrets bei der Bereitstellung:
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

Dadurch wird sichergestellt, dass sensible Einstellungen aus der Umgebung und den Protokollen herausgehalten werden.

### Scheduler

Der [Scheduler](concepts.md#scheduler) läuft in seinem eigenen Container, der auch auf Docker Hub verfügbar ist:

```shell
docker pull bunkerity/bunkerweb-scheduler:1.6.21-rc1
```

!!! info "BunkerWeb-Einstellungen"

    Seit Version `1.6.0` ist der Scheduler-Container der Ort, an dem Sie die Einstellungen für BunkerWeb definieren. Der Scheduler pusht die Konfiguration dann an den BunkerWeb-Container.

    ⚠ **Wichtig**: Alle API-bezogenen Einstellungen (wie `API_HTTP_PORT`, `API_LISTEN_IP`, `API_SERVER_NAME`, `API_WHITELIST_IP` und `API_TOKEN`, wenn Sie es verwenden) **müssen auch im BunkerWeb-Container definiert werden**. Die Einstellungen müssen in beiden Containern gespiegelt werden; andernfalls akzeptiert der BunkerWeb-Container keine API-Anfragen vom Scheduler.

    ```yaml
    x-bw-api-env: &bw-api-env
      # Wir verwenden einen Anker, um die Wiederholung derselben Einstellungen für beide Container zu vermeiden
      API_HTTP_PORT: "5000" # Standardwert
      API_LISTEN_IP: "0.0.0.0" # Standardwert
      API_SERVER_NAME: "bwapi" # Standardwert
      API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24" # Setzen Sie dies entsprechend Ihren Netzwerkeinstellungen
      # Optionaler Token; wenn gesetzt, sendet der Scheduler Authorization: Bearer <token>
      API_TOKEN: ""

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        environment:
          # Dies setzt die API-Einstellungen für den BunkerWeb-Container
          <<: *bw-api-env
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          # Dies setzt die API-Einstellungen für den Scheduler-Container
          <<: *bw-api-env
        volumes:
          - bw-storage:/data # Wird verwendet, um den Cache und andere Daten wie Backups zu persistieren
        restart: "unless-stopped"
        networks:
          - bw-universe
    ...
    ```

Ein Volume wird benötigt, um die vom Scheduler verwendete SQLite-Datenbank und Backups zu speichern:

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

!!! warning "Verwendung eines lokalen Ordners für persistente Daten"
    Der Scheduler läuft als **unprivilegierter Benutzer mit UID 101 und GID 101** im Container. Dies erhöht die Sicherheit: Im Falle einer ausgenutzten Schwachstelle hat der Angreifer keine vollen Root-Rechte (UID/GID 0).

    Wenn Sie jedoch einen **lokalen Ordner für persistente Daten** verwenden, müssen Sie **die richtigen Berechtigungen festlegen**, damit der unprivilegierte Benutzer Daten darin schreiben kann. Zum Beispiel:

    ```shell
    mkdir bw-data && \
    chown root:101 bw-data && \
    chmod 770 bw-data
    ```

    Alternativ, wenn der Ordner bereits existiert:

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    Wenn Sie [Docker im rootless-Modus](https://docs.docker.com/engine/security/rootless) oder [Podman](https://podman.io/) verwenden, werden UIDs und GIDs im Container auf andere auf dem Host abgebildet. Sie müssen zuerst Ihre anfängliche subuid und subgid überprüfen:

    ```shell
    grep ^$(whoami): /etc/subuid && \
    grep ^$(whoami): /etc/subgid
    ```

    Wenn Sie beispielsweise einen Wert von **100000** haben, ist die abgebildete UID/GID **100100** (100000 + 100):

    ```shell
    mkdir bw-data && \
    sudo chgrp 100100 bw-data && \
    chmod 770 bw-data
    ```

    Oder wenn der Ordner bereits existiert:

    ```shell
    sudo chgrp -R 100100 bw-data && \
    sudo chmod -R 770 bw-data
    ```

### Scheduler-Container-Einstellungen

Der Scheduler ist der Control-Plane-Worker, der Einstellungen liest, Konfigurationen rendert und sie an BunkerWeb-Instanzen pusht. Die Einstellungen sind hier zentralisiert, inklusive Defaults und akzeptierter Werte.

#### Konfigurationsquellen und Priorität

1. Umgebungsvariablen (inkl. Docker/Compose `environment:`)
2. Secrets in `/run/secrets/<VAR>` (vom Entrypoint automatisch geladen)
3. Eingebaute Defaults

#### Konfigurationsreferenz (Power User)

##### Laufzeit & Sicherheit

| Setting                         | Beschreibung                                                                                                                                                                                                                                                                                                                                                                      | Akzeptierte Werte                               | Standard                              |
| ------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------- | ------------------------------------- |
| `HEALTHCHECK_INTERVAL`          | Sekunden zwischen Scheduler-Healthchecks                                                                                                                                                                                                                                                                                                                                          | Ganze Sekunden                                  | `30`                                  |
| `RELOAD_MIN_TIMEOUT`            | Mindestsekunden zwischen aufeinanderfolgenden Reloads                                                                                                                                                                                                                                                                                                                             | Ganze Sekunden                                  | `5`                                   |
| `SEND_FILES_MIN_TIMEOUT`        | Mindest-Lesezeitlimit für das Senden von Konfigurations- und Cache-Ordnern; ein expliziter Wert wird nie verringert, und nur der aus der Anzahl der Dienste abgeleitete Wert wird auf 120 Sekunden begrenzt, sodass der tatsächliche Wert der jeweils höhere ist. Das Verbindungs-Timeout bleibt fest bei 5 Sekunden, und das Senden des Bodys hat ein eigenes separates Timeout. | Ganze Sekunden                                  | `30`                                  |
| `DISABLE_CONFIGURATION_TESTING` | Konfigtests vor dem Anwenden überspringen                                                                                                                                                                                                                                                                                                                                         | `yes` oder `no`                                 | `no`                                  |
| `IGNORE_FAIL_SENDING_CONFIG`    | Fortfahren, auch wenn einige Instanzen keine Konfig erhalten                                                                                                                                                                                                                                                                                                                      | `yes` oder `no`                                 | `no`                                  |
| `IGNORE_REGEX_CHECK`            | Regex-Validierung für Einstellungen überspringen (geteilt mit Autoconf)                                                                                                                                                                                                                                                                                                           | `yes` oder `no`                                 | `no`                                  |
| `SCHEDULER_MAX_WORKERS`         | Maximale Anzahl an Worker-Threads im Job-Executor des Schedulers. Jeder laufende Thread kann eine DB-Verbindung halten, was die DB-Pool-Belastung auf Scheduler-Seite begrenzt. Beim Start wird eine Warnung ausgegeben, wenn der ermittelte Wert `DATABASE_POOL_SIZE` + `DATABASE_POOL_MAX_OVERFLOW` überschreitet.                                                              | Positive Ganzzahl                               | `min(8, max(2, cpu_count*2))`         |
| `TZ`                            | Zeitzone für Scheduler-Logs, Cron-ähnliche Jobs, Backups und Zeitstempel                                                                                                                                                                                                                                                                                                          | TZ-Datenbank-Name (z. B. `UTC`, `Europe/Paris`) | unset (Container-Standard, meist UTC) |

##### Datenbank

| Setting                 | Beschreibung                                                                               | Akzeptierte Werte        | Standard                                  |
| ----------------------- | ------------------------------------------------------------------------------------------ | ------------------------ | ----------------------------------------- |
| `DATABASE_URI`          | Primärer Datenbank-DSN (geteilt mit Autoconf und Instanzen)                                | SQLAlchemy-DSN           | `sqlite:////var/lib/bunkerweb/db.sqlite3` |
| `DATABASE_URI_READONLY` | Optionaler Readonly-DSN; Scheduler fällt auf Readonly zurück, wenn nur dieser funktioniert | SQLAlchemy-DSN oder leer | unset                                     |

##### Logging

| Setting                         | Beschreibung                                                                                                                                                                                                                         | Akzeptierte Werte                               | Standard                                                                         |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------- | -------------------------------------------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Basis/Override Log-Level                                                                                                                                                                                                             | `debug`, `info`, `warning`, `error`, `critical` | `info`                                                                           |
| `LOG_TYPES`                     | Ziele                                                                                                                                                                                                                                | Leerzeichen-getrennt `stderr`/`file`/`syslog`   | `stderr`                                                                         |
| `SCHEDULER_LOG_TO_FILE`         | Kompatibilitätsoption aus älteren Versionen: Wenn gesetzt, wird `LOG_FILE_PATH` standardmäßig auf `/var/log/bunkerweb/scheduler.log` gesetzt, falls `LOG_TYPES` `file` enthält und Sie `LOG_FILE_PATH` nicht explizit gesetzt haben. | `yes` oder `no`                                 | `no`                                                                             |
| `LOG_FILE_PATH`                 | Benutzerdefinierter Log-Pfad (genutzt wenn `LOG_TYPES` `file` enthält)                                                                                                                                                               | Dateipfad                                       | `/var/log/bunkerweb/scheduler.log`, wenn `LOG_TYPES` `file` enthält, sonst unset |
| `LOG_SYSLOG_ADDRESS`            | Syslog-Ziel (`udp://host:514`, `tcp://host:514` oder Socket-Pfad)                                                                                                                                                                    | Host:Port, Protokoll-präfixter Host oder Socket | unset                                                                            |
| `LOG_SYSLOG_TAG`                | Syslog-Ident/Tag                                                                                                                                                                                                                     | String                                          | `bw-scheduler`                                                                   |

### UI-Container-Einstellungen

Der UI-Container respektiert ebenfalls `TZ`, um Logs und geplante Wartungsaufgaben (z. B. Cleanup-Jobs der UI) zu lokalisieren.

| Setting | Beschreibung                               | Akzeptierte Werte                               | Standard                              |
| ------- | ------------------------------------------ | ----------------------------------------------- | ------------------------------------- |
| `TZ`    | Zeitzone für UI-Logs und geplante Aktionen | TZ-Datenbank-Name (z. B. `UTC`, `Europe/Paris`) | unset (Container-Standard, meist UTC) |

#### Logging

| Setting                         | Beschreibung                                                                 | Akzeptierte Werte                               | Standard                                                  |
| ------------------------------- | ---------------------------------------------------------------------------- | ----------------------------------------------- | --------------------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Basis-Log-Level / Override                                                   | `debug`, `info`, `warning`, `error`, `critical` | `info`                                                    |
| `LOG_TYPES`                     | Ziele                                                                        | Leerzeichen-getrennt `stderr`/`file`/`syslog`   | `stderr`                                                  |
| `LOG_FILE_PATH`                 | Pfad für File-Logging (bei `LOG_TYPES` mit `file` oder `CAPTURE_OUTPUT=yes`) | Dateipfad                                       | `/var/log/bunkerweb/ui.log` bei file/capture, sonst unset |
| `LOG_SYSLOG_ADDRESS`            | Syslog-Ziel (`udp://host:514`, `tcp://host:514`, Socket)                     | Host:Port, Protokoll-präfixter Host oder Pfad   | unset                                                     |
| `LOG_SYSLOG_TAG`                | Syslog-Ident/Tag                                                             | String                                          | `bw-ui`                                                   |
| `CAPTURE_OUTPUT`                | Gunicorn stdout/stderr an die konfigurierten Log-Ausgaben senden             | `yes` oder `no`                                 | `no`                                                      |

### Netzwerke

Standardmäßig lauscht der BunkerWeb-Container (innerhalb des Containers) auf **8080/tcp** für **HTTP**, **8443/tcp** für **HTTPS** und **8443/udp** für **QUIC**.

!!! warning "Privilegierte Ports im rootless-Modus oder bei Verwendung von Podman"
    Wenn Sie [Docker im rootless-Modus](https://docs.docker.com/engine/security/rootless) verwenden und privilegierte Ports (< 1024) wie 80 und 443 an BunkerWeb weiterleiten möchten, beachten Sie bitte die Voraussetzungen [hier](https://docs.docker.com/engine/security/rootless/#exposing-privileged-ports).

    Wenn Sie [Podman](https://podman.io/) verwenden, können Sie die Mindestanzahl für unprivilegierte Ports senken:
    ```shell
    sudo sysctl net.ipv4.ip_unprivileged_port_start=1
    ```

Der typische BunkerWeb-Stack bei Verwendung der Docker-Integration enthält die folgenden Container:

- BunkerWeb
- Scheduler
- Ihre Dienste

Aus Gründen der Tiefenverteidigung empfehlen wir dringend, mindestens drei verschiedene Docker-Netzwerke zu erstellen:

- `bw-services`: für BunkerWeb und Ihre Webdienste
- `bw-universe`: für BunkerWeb und den Scheduler
- `bw-db`: für die Datenbank (wenn Sie eine verwenden)

Um die Kommunikation zwischen dem Scheduler und der BunkerWeb-API zu sichern, **autorisieren Sie API-Aufrufe**. Verwenden Sie die Einstellung `API_WHITELIST_IP`, um zulässige IP-Adressen und Subnetze anzugeben. Für einen stärkeren Schutz setzen Sie `API_TOKEN` in beiden Containern; der Scheduler wird automatisch `Authorization: Bearer <token>` einschließen.

**Es wird dringend empfohlen, ein statisches Subnetz für das `bw-universe`-Netzwerk zu verwenden**, um die Sicherheit zu erhöhen. Durch die Umsetzung dieser Maßnahmen können Sie sicherstellen, dass nur autorisierte Quellen auf die BunkerWeb-API zugreifen können, was das Risiko von unbefugtem Zugriff oder böswilligen Aktivitäten verringert:

```yaml
x-bw-api-env: &bw-api-env
  # Wir verwenden einen Anker, um die Wiederholung derselben Einstellungen für beide Container zu vermeiden
  API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
  API_TOKEN: "" # Optionaler API-Token
  # Optionaler API-Token für authentifizierten API-Zugriff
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
      BUNKERWEB_INSTANCES: "bunkerweb" # Diese Einstellung ist obligatorisch, um die BunkerWeb-Instanz anzugeben
    volumes:
      - bw-storage:/data # Wird verwendet, um den Cache und andere Daten wie Backups zu persistieren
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
        - subnet: 10.20.30.0/24 # Statisches Subnetz, damit nur autorisierte Quellen auf die BunkerWeb-API zugreifen können
  bw-services:
    name: bw-services
```

### Vollständige Compose-Datei

```yaml
x-bw-api-env: &bw-api-env
  # Wir verwenden einen Anker, um die Wiederholung derselben Einstellungen für beide Container zu vermeiden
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
      BUNKERWEB_INSTANCES: "bunkerweb" # Diese Einstellung ist obligatorisch, um die BunkerWeb-Instanz anzugeben
      SERVER_NAME: "www.example.com"
    volumes:
      - bw-storage:/data # Wird verwendet, um den Cache und andere Daten wie Backups zu persistieren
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
        - subnet: 10.20.30.0/24 # Statisches Subnetz, damit nur autorisierte Quellen auf die BunkerWeb-API zugreifen können
  bw-services:
    name: bw-services
```

### Aus dem Quellcode erstellen

Alternativ, wenn Sie einen praxisorientierteren Ansatz bevorzugen, haben Sie die Möglichkeit, das Docker-Image direkt aus dem [Quellcode](https://github.com/bunkerity/bunkerweb) zu erstellen. Das Erstellen des Images aus dem Quellcode gibt Ihnen mehr Kontrolle und Anpassungsmöglichkeiten über den Bereitstellungsprozess. Bitte beachten Sie jedoch, dass diese Methode je nach Ihrer Hardwarekonfiguration einige Zeit in Anspruch nehmen kann (Sie können bei Bedarf einen Kaffee ☕ trinken).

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
  ![Übersicht](assets/img/integration-linux.svg){ align=center, width="600" }
  <figcaption>Linux-Integration</figcaption>
</figure>

Unterstützte Linux-Distributionen für BunkerWeb (amd64/x86_64 und arm64/aarch64 Architekturen) sind:

- Debian 12 "Bookworm"
- Debian 13 "Trixie"
- Ubuntu 22.04 "Jammy"
- Ubuntu 24.04 "Noble"
- Ubuntu 26.04 "Resolute Raccoon"
- Fedora 44 und 45
- Red Hat Enterprise Linux (RHEL), CentOS, Rocky Linux und AlmaLinux 8, 9 und 10

### Einfaches Installationsskript

Für eine vereinfachte Installation bietet BunkerWeb ein einfaches Installationsskript, das den gesamten Einrichtungsprozess automatisch abwickelt, einschließlich NGINX-Installation, Repository-Konfiguration und Service-Setup.

#### Schnellstart

Um zu beginnen, laden Sie das Installationsskript und seine Prüfsumme herunter und überprüfen Sie dann die Integrität des Skripts, bevor Sie es ausführen.

```bash
# Skript und Prüfsumme herunterladen
curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

# Prüfsumme überprüfen
sha256sum -c install-bunkerweb.sh.sha256

# Wenn die Überprüfung erfolgreich ist, Skript ausführen
chmod +x install-bunkerweb.sh
sudo ./install-bunkerweb.sh
```

!!! danger "Sicherheitshinweis"
    **Überprüfen Sie immer die Integrität des Installationsskripts, bevor Sie es ausführen.**

    Laden Sie die Prüfsummendatei herunter und verwenden Sie ein Werkzeug wie `sha256sum`, um zu bestätigen, dass das Skript nicht verändert oder manipuliert wurde.

    Wenn die Überprüfung der Prüfsumme fehlschlägt, **führen Sie das Skript nicht aus** – es könnte unsicher sein.

#### Hinter einem Proxy

Exportieren Sie `HTTP_PROXY` und `HTTPS_PROXY` (oder `http_proxy` und `https_proxy`), bevor Sie das Installationsskript ausführen, um Downloads, die Repository-Einrichtung, das Abrufen von Signaturschlüsseln und Anfragen des Paketmanagers über Ihren Forward-Proxy zu leiten. Optional gibt `NO_PROXY` (oder `no_proxy`) Hosts an, die den Proxy umgehen. Sind beide Schreibweisen gesetzt, haben die kleingeschriebenen Werte Vorrang. Behalten Sie diese Variablen beim Erhöhen der Berechtigungen bei, zum Beispiel:

```bash
export HTTP_PROXY=http://proxy.example.com:3128
export HTTPS_PROXY=http://proxy.example.com:3128
sudo --preserve-env=HTTP_PROXY,HTTPS_PROXY,NO_PROXY,http_proxy,https_proxy,no_proxy ./install-bunkerweb.sh
```

Ihre sudo-Richtlinie muss das Beibehalten dieser Variablen erlauben. Diese Einstellungen gelten für das Installationsskript; konfigurieren Sie die Proxy-Einstellungen für den laufenden Betrieb separat in `/etc/bunkerweb/variables.env`.

Für Docker-Image-Pulls muss außerdem ein Proxy für den Docker-Daemon konfiguriert sein, zum Beispiel über das systemd-Drop-in `/etc/systemd/system/docker.service.d/http-proxy.conf`.

#### Wie es funktioniert

Das einfache Installationsskript ist ein leistungsstarkes Werkzeug, das entwickelt wurde, um die Einrichtung von BunkerWeb auf einem frischen Linux-System zu optimieren. Es automatisiert die folgenden wichtigen Schritte:

1.  **Systemanalyse**: Erkennt Ihr Betriebssystem und überprüft es anhand der Liste der unterstützten Distributionen.
2.  **Anpassung der Installation**: Im interaktiven Modus werden Sie aufgefordert, einen Installationstyp (Full Stack, Manager, Worker usw.) auszuwählen und zu entscheiden, ob der webbasierte Einrichtungsassistent aktiviert werden soll, sofern der gewählte Modus ihn unterstützt.
3.  **Optionale Integrationen**: Bietet an, die [CrowdSec Security Engine](#crowdsec-integration-with-the-script) und Redis/Valkey automatisch zu installieren und zu konfigurieren, wenn sie mit dem gewählten Installationstyp kompatibel sind.
4.  **Abhängigkeitsmanagement**: Installiert die korrekte Version von NGINX, die von BunkerWeb benötigt wird, aus offiziellen Quellen und sperrt die Version, um unbeabsichtigte Upgrades zu verhindern.
5.  **BunkerWeb-Installation**: Fügt das BunkerWeb-Paket-Repository hinzu, installiert die erforderlichen Pakete und sperrt die Version.
6.  **Dienstkonfiguration**: Richtet die `systemd`-Dienste entsprechend dem von Ihnen gewählten Installationstyp ein und aktiviert sie.
7.  **Anleitung nach der Installation**: Bietet klare nächste Schritte, um Ihnen den Einstieg in Ihre neue BunkerWeb-Instanz zu erleichtern.

#### Interaktive Installation

Wenn das Skript ohne Optionen ausgeführt wird, wechselt es in einen interaktiven Modus, der Sie durch den Einrichtungsprozess führt. Die Terminaloberfläche von [gum](https://github.com/charmbracelet/gum) (Charmbracelet, MIT, statische Binärdatei von etwa 5 MB) bietet Menüs mit Pfeiltasten und `❯`-Cursor sowie verdeckte Passworteingabe.

!!! info "Der Installer lädt gum beim ersten interaktiven Start vorübergehend herunter"
    Der Installer lädt gum beim ersten Bedarf einer interaktiven Eingabeaufforderung herunter und führt es für die Dauer des Skripts aus einem Temp-Verzeichnis aus — **es wird nichts systemweit installiert**:

    - Lädt das offizielle `gum_${VERSION}_${ARCH}.tar.gz` aus der [GitHub-Release](https://github.com/charmbracelet/gum/releases) per HTTPS (TLS 1.2+, lehnt HTTP-Weiterleitungen ab, Verbindungs-Timeout 10 s / Gesamt-Timeout 30 s).
    - Verifiziert das Archiv gegen einen **in diesem Skript gepinnten SHA256** (lokaler Vertrauensanker — sowohl die Skript-Checksumme als auch das gum-Binary müssen passen).
    - Ist `cosign` installiert, prüft der Installer zusätzlich die Signatur der von Charm veröffentlichten `checksums.txt` mit dem Sigstore-Bundle (`checksums.txt.sigstore.json`). Er prüft die Identität des Release-Workflows von Charm (`https://github.com/charmbracelet/meta/.github/workflows/goreleaser.yml@refs/heads/main`, ausgestellt für `charmbracelet/gum`) und vergleicht den hinterlegten Hash mit dem von Charm für dieses Archiv veröffentlichten Wert.
    - Entpackt das Binary in ein ausführungsfähiges Temp-Verzeichnis (`/var/tmp/bw-gum.XXXXXX` standardmäßig; `/tmp`, `$XDG_RUNTIME_DIR` oder `$HOME/.cache`, wenn `/var/tmp` als `noexec` gemountet ist).
    - Fügt das Temp-Verzeichnis dem `PATH` für die Dauer des Skripts hinzu und entfernt es beim Beenden (über einen `EXIT`-Trap, auch bei `set -e`-Fehlern oder Signalen).

    **Was nach dem Beenden des Installers auf der Festplatte bleibt:** nichts. Kein `/etc/apt/sources.list.d/charm.list`, kein GPG-Schlüssel in `apt`/`rpm`, kein `gum`-Binary in `/usr/bin`/`/usr/local/bin`, kein Paket-DB-Eintrag. Der Installer registriert nie eine Drittanbieter-apt- oder dnf-Quelle.

    Ist gum nicht verfügbar (isolierter Host, Netzwerkfehler, abweichender SHA256-Wert, fehlgeschlagene cosign-Prüfung, etwa bei cosign 2.2.x ohne Unterstützung für das Sigstore-Bundle, oder ein Terminal, das nicht auf Steuersequenzabfragen antwortet), nutzt der Installer ein vorhandenes `whiptail`. Auf Debian-/Ubuntu-Cloud-Images ist es häufig über das Paket `newt` vorinstalliert. Ohne gum und whiptail verwendet der Installer **Texteingaben**.

Mit `--no-tui` oder `BW_INSTALL_TUI=no` überspringen Sie alle TUI-Stufen. Mit `--tui` bricht der Installer ab, falls keine TUI funktioniert. **Installation ohne Internetzugang:** Kombinieren Sie `--no-tui`, `--yes` und die passenden `--*`-Optionen. Zugangsdaten können aus den Umgebungsvariablen `BW_DB_PASSWORD`, `BW_UI_ADMIN_PASSWORD`, `BW_REDIS_PASSWORD`, `BW_API_TOKEN` und `BW_DATABASE_URI` stammen (siehe unten). Für die TUI erfolgt kein Netzwerkzugriff.

Wird der Installer über eine Pipe gestartet (`curl … | bash`) oder ist die Standardeingabe kein TTY, bricht er mit einer Fehlermeldung ab. Verwenden Sie für die unbeaufsichtigte Installation `--yes` mit den passenden `--*`-Optionen.

Sie werden gebeten, die folgenden Entscheidungen zu treffen:

1.  **Installationstyp**: Wählen Sie die Komponenten aus, die Sie installieren möchten.
    *   **Full Stack (Standard)**: Eine All-in-One-Installation mit BunkerWeb, dem Scheduler und der Web-UI.
    *   **Manager**: Installiert den Scheduler und die Web-UI, um einen oder mehrere entfernte BunkerWeb-Worker zu verwalten. (Linux) Der API-Dienst ist optional.
    *   **Worker**: Installiert nur die BunkerWeb-Instanz, die von einem entfernten Manager verwaltet werden kann.
    *   **Nur Scheduler**: Installiert nur die Scheduler-Komponente.
    *   **Nur Web-UI**: Installiert nur die Web-UI-Komponente.
    *   **Nur API**: Installiert nur den API-Dienst für programmgesteuerten Zugriff.
2.  **Worker-Instanzen**: Geben Sie bei Manager oder Nur Scheduler die IP-Adressen oder Hostnamen der Worker an. Ohne Einträge warnt der Installer. Sie können Worker später hinzufügen.
3.  **API-Zugriff des Managers**: Übernehmen Sie beim Manager die erkannte lokale IPv4-Adresse für den internen API-Zugriff oder geben Sie eine einzelne lokale IPv4-Adresse ein. Subnetze sind unzulässig. Geben Sie beim Worker die IP-Adressen der zuständigen Manager oder Scheduler an.
4.  **DNS-Resolver**: Bei Full Stack, Manager und Worker sind **DNS4EU** und **Cloudflare** vorgewählt. **Quad9**, **Google** und **Custom** (eigene Resolver-IP-Adressen) stehen ebenfalls zur Auswahl. Die Auswahl wird in `DNS_RESOLVERS` gespeichert.
5.  **HTTPS für die interne API**: Bei Full Stack, Manager und Worker können Sie HTTPS zwischen Scheduler bzw. Manager und den BunkerWeb-Workern aktivieren. Standardmäßig wird HTTP verwendet.
6.  (Linux) **Zugriff auf die Web-UI**: Bei Full Stack läuft die Web-UI standardmäßig hinter BunkerWeb auf Port 80/443. Alternativ ist sie direkt über eine eigene IP-Adresse und einen Port (Standard: `7000`) erreichbar. Bei direktem Zugriff entfällt der Assistent. Der Installer bietet an, einen Administrator zu erstellen (Standardantwort: Ja), fragt Adresse und Port ab und bietet HTTPS mit selbstsigniertem Zertifikat an (standardmäßig aktiviert).
7.  **Einrichtungsassistent**: Aktivieren Sie den webbasierten Assistenten, wenn der gewählte Modus die Web-UI und den Assistenten unterstützt. Im Manager-Modus und bei direktem UI-Zugriff ist er deaktiviert.
8.  **Web-UI des Managers**: Wählen Sie, ob der Manager die Web-UI nach der Installation starten soll.
9.  **Administrator der Web-UI**: Bei Installationen mit Web-UI können Sie den ersten Administrator vorab erstellen. Bei deaktiviertem Assistenten ist dies die Vorgabe.
10. (Linux) **HTTPS für die Manager-Web-UI**: Wenn der Manager die Web-UI startet, können Sie für deren lokalen Listener HTTPS mit einem selbstsignierten Zertifikat aktivieren.
11. **CrowdSec**: Der Installer bietet CrowdSec bei Full Stack an. Unter Linux können Sie CrowdSec auch auf einem Manager per Befehlszeile aktivieren.
12. (Linux) **API-Dienst**: Bei Full Stack und Manager können Sie die externe API aktivieren. Unter Linux ist sie standardmäßig deaktiviert.
13. (Linux) **Adresse und Port der API**: Bei Full Stack mit aktivierter API und bei Nur API wählen Sie die IPv4-Adresse und den TCP-Port des API-Dienstes (Standard: `127.0.0.1:8888`).
14. **CrowdSec AppSec**: Bei Installation von CrowdSec können Sie die AppSec-Komponente mit WAF-Funktionen hinzufügen.
15. **Redis/Valkey**: Bei Full Stack und Manager können Sie Sitzungen, Metriken und Sicherheitsdaten für Clusterbetrieb und Lastverteilung gemeinsam nutzen. Wählen Sie einen vorhandenen Server oder installieren Sie Redis oder Valkey lokal. Bei lokaler Installation wählen Sie Passwort und Speichergrenze sowie beim Manager die Bind-Adresse.
16. **Datenbank**: Wählen Sie bei Full Stack oder Manager eine lokale MariaDB- oder PostgreSQL-Installation, eine vorhandene externe Datenbank oder unter Linux `none` (SQLite). Mit Docker stehen MariaDB, MySQL, PostgreSQL oder eine vorhandene externe Datenbank zur Wahl.

#### Lokale Web-UI-Protokolle mit Docker Compose

Bei **vollständigen Docker-Installationen** (Standard oder `--autoconf`) kann der Installer Protokolle lokal für die Web-UI sammeln. Bei neuen interaktiven Installationen ist **Ja** voreingestellt; bei unbeaufsichtigten Installationen wählen Sie ausdrücklich `--syslog` oder `--no-syslog`:

```bash
sudo ./install-bunkerweb.sh --docker --full --yes --syslog
sudo ./install-bunkerweb.sh --docker --full --yes --no-syslog
```

Wenn aktiviert, ergänzt der erzeugte Stack einen `bw-syslog`-Collector im internen Netzwerk `bw-universe`, ohne dessen Syslog-Port auf dem Host zu veröffentlichen. Die Protokolle werden im persistenten Volume `bw-logs` gespeichert und in `bw-ui` eingebunden; `syslog-ng.conf` wird neben `docker-compose.yml` erzeugt. Die BunkerWeb-Komponenten protokollieren weiterhin auch nach Standardfehler, sodass `docker compose logs` verfügbar bleibt. Die erzeugte Konfiguration verwendet feste Dateinamen und eine begrenzte Rotation (etwa 100 MB pro Datei mit 7 Rotationen).

Die Auswahl wird als `BW_INSTALL_SYSLOG=yes|no` in `.env` gespeichert und bei Upgrades und erneuten Ausführungen beibehalten, sofern sie nicht ausdrücklich überschrieben wird. Beim Deaktivieren wird nur der vom Installer verwaltete Collector entfernt, nachdem der aktualisierte Stack bereit ist; der Verlauf in `bw-logs` und die Konfigurationsdatei bleiben erhalten. Vom Betreiber bearbeitete Compose- und syslog-ng-Dateien werden nicht stillschweigend ersetzt.

#### CrowdSec mit Docker Compose {#crowdsec-with-docker-compose}

Bei **vollständigen Docker-Installationen** (Standard oder `--autoconf`) aktiviert `--crowdsec` nur die Engine und `--crowdsec-appsec` zusätzlich AppSec. Beide Optionen setzen Docker Compose ab Version 2.23.1 voraus. Bei einer neuen interaktiven Installation ist für beide Fragen **Ja** voreingestellt. Mit `--yes` bleiben beide Funktionen ohne ausdrückliche Auswahl deaktiviert.

Standardmäßig registriert sich CrowdSec bei seiner Central API, empfängt die Community-Blockliste und sendet für jeden Alarm eines unveränderten Hub-Szenarios ein Signal. Um keine Signale mehr zu senden, setzen Sie in `/etc/crowdsec/config.yaml.local` auf dem persistenten Volume `crowdsec-config` die Einstellung `api.server.online_client.sharing` auf `false` und starten Sie CrowdSec neu.

Wenn Sie Ihre eigene Compose-Datei schreiben, verwenden Sie für `CROWDSEC_API` und `CROWDSEC_APPSEC_URL` einen Namen mit Punkt wie den Netzwerkalias `crowdsec.bunkerweb.internal`, denn bei gestopptem Container leitet Docker einen Namen ohne Punkt an die DNS-Server des Hosts weiter und jede Anfrage wartet auf die Antwort.

CrowdSec aktiviert automatisch `bw-syslog` und liest die Zugriffs- und Fehlerprotokolle aus `bw-logs` mit schreibgeschütztem Zugriff. BunkerWeb setzt die Entscheidungen von CrowdSec über das interne Netzwerk um. Keine CrowdSec-Ports werden veröffentlicht.

Bei erneutem Aufruf bleiben die Auswahl und der Bouncer-Schlüssel in `.env` (0600) erhalten. Auf älteren Stacks bleibt CrowdSec bis zur Aktivierung ausgeschaltet. `--no-crowdsec` entfernt den verwalteten Container, sobald der aktualisierte Stack bereit ist. Volumes und Schlüssel bleiben erhalten. Mit `--no-syslog` können Sie zusätzlich die Protokollerfassung abschalten.

#### Redis und Netzwerk mit Docker Compose {#redis-and-networking-with-docker-compose}

Vollständige Installationen enthalten standardmäßig Redis. Mit `--redis-flavor valkey` wählen Sie Valkey, mit `--redis-maxmemory` ändern Sie das Limit von 256 MB und mit `--redis-maxmemory-policy` die Richtlinie `volatile-lru`. Redis und Valkey verwenden getrennte Volumes. Beim Wechsel bleibt das bisherige Volume erhalten. Die Daten werden nicht migriert.

Für einen externen Server verwenden Sie `--redis-host HOST` und die folgenden Verbindungsoptionen. Geben Sie das Passwort vorzugsweise über `BW_REDIS_PASSWORD` an. Geben Sie beim Hostwechsel die Zugangsdaten und TLS-Optionen erneut an. Mit `--no-redis` deaktivieren Sie Redis, mit `--redis` kehren Sie zum integrierten Dienst zurück. Das Installationsprogramm speichert die Auswahl in `.env` (0600).

Neue Manager veröffentlichen TCP-Port 6379 standardmäßig nur, wenn die primäre IPv4-Adresse privat ist. Andernfalls überspringt die unbeaufsichtigte Installation Redis standardmäßig und lehnt die Anforderung des integrierten Dienstes ohne `--redis-bind IP` ab. Für den integrierten Dienst geben Sie mit `--redis-bind IP` oder bei der Abfrage eine für Worker erreichbare Adresse an. Das Installationsprogramm erzeugt ein obligatorisches Passwort. **Beschränken Sie den Zugriff auf vertrauenswürdige Worker in einem privaten Netzwerk. Der Redis-Datenverkehr ist unverschlüsselt.** Bestehende Manager behalten den privaten Dienst, bis Sie eine Redis-Option angeben. Bei `--scheduler-only` bleibt Redis privat und entfernte Worker erreichen ihn nicht über den Dienstnamen.

Bei Vollinstallationen und Workern legt `--dns-resolvers "IP1 IP2"` die IPv4-Adressen der vorgelagerten DNS-Server für den BunkerWeb-Container fest. Docker behält `127.0.0.11` für die Auflösung von Dienstnamen bei. Mit `--dns-resolvers default` setzen Sie die Auswahl zurück.

Verwenden Sie `--api-https` bei einer Vollinstallation oder sowohl beim Manager als auch bei den Workern. Worker veröffentlichen TCP-Port 5443 statt 5000. Geben Sie einen abweichenden `--api-port` beim Manager in `--instances` an, etwa `worker.example.org:6500`. Lassen Sie nur den Manager zugreifen. Während der Zertifikatseinrichtung kann die interne API HTTP verwenden. Mit `--no-api-https` wechseln Sie zurück zu HTTP.

#### Web-UI und API mit Docker Compose {#web-ui-and-api-with-docker-compose}

Bei einer Vollinstallation, auch mit `--autoconf`, ergänzt `--api` den Dienst `bw-api` auf `127.0.0.1:8888` mit der gemeinsamen Datenbank. Die Hostadresse und den Port ändern Sie mit `--api-listen-ip` und `--api-listen-port` (Alias `--fastapi-port`). `--no-api` entfernt den verwalteten Container, sobald der Stack bereit ist. Volume und Zugangsdaten bleiben erhalten. Prüfen Sie nach einer Zeitüberschreitung den Port und wiederholen Sie den Vorgang. Ein Docker-Manager unterstützt diesen Zusatzdienst nicht.

Bei einer Vollinstallation leitet BunkerWeb Anfragen standardmäßig über internes HTTP an die Web-UI weiter. `--no-wizard` leert `UI_HOST` und deaktiviert den Standardproxy für die Einrichtung. Ohne vorhandenen UI-Dienst erhalten Sie mit `--enable-wizard` oder `--ui-direct` wieder Zugriff. Der direkte Modus veröffentlicht HTTP auf `127.0.0.1:7000` und ändert den Containerport auf 7001, damit alte Proxys zu `bw-ui:7000` die UI nicht mehr erreichen. Prüfen Sie eigene Routen. Mit `--ui-reverse-proxy` wechseln Sie zurück. Verwenden Sie `--ui-listen-ip` und `--ui-listen-port` (Alias `--ui-port`) für die Hostadresse und den Port.

Manager und reine UI-Installationen akzeptieren die UI-Optionen für Adresse und Port, reine API-Installationen die entsprechenden API-Optionen. Alle drei veröffentlichen standardmäßig auf allen Schnittstellen. Beschränken Sie HTTP auf vertrauenswürdige Clients. Docker lehnt `--ui-https-selfsigned` ab, weil der temporäre Startserver HTTP verwendet. Nutzen Sie für Fernzugriffe einen TLS-Proxy.

Docker speichert die Auswahl in `.env` (0600) und legt standardmäßig ein Administratorkonto an. `--no-ui-admin` lässt die Zugangsdaten weg und behält bestehende Konten bei. Mit `--ui-admin-user` und vorzugsweise `BW_UI_ADMIN_PASSWORD` aktivieren Sie die Einrichtung wieder. **Ohne Administrator in der Datenbank kann jeder mit Zugriff auf die UI das erste Administratorkonto anlegen.** Beschränken Sie den Zugriff vor dem Start. Auch ohne Einrichtungsproxy bleibt die Route `/setup` in der Anwendung verfügbar.

#### Datenbank mit Docker Compose {#database-with-docker-compose}

Bei **vollständigen Docker-Installationen** (`--docker --full`, mit oder ohne `--autoconf`, und `--docker --manager`) wählen Sie die Datenbank mit `--database`. Der interaktive Installer stellt dieselbe Frage und wählt `mariadb` vor.

| Wert                  | Datenbank                                                                                                         |
| --------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `mariadb` (Standard)  | MariaDB in einem mitgelieferten `bw-db`-Container.                                                                |
| `mysql`               | MySQL in einem mitgelieferten `bw-db`-Container.                                                                  |
| `postgresql`          | PostgreSQL in einem mitgelieferten `bw-db`-Container.                                                             |
| `external`            | Kein Datenbank-Container. BunkerWeb verbindet sich mit einem Server, den Sie bereits betreiben, siehe das Beispiel unten. |

```bash
# Mitgelieferter PostgreSQL-Container
sudo ./install-bunkerweb.sh --docker --yes --database postgresql

# Vorhandener externer Server
sudo ./install-bunkerweb.sh --docker --yes --database external \
    --db-engine mariadb --db-host db.example.com --db-password 'YourStrongDbPassword'
```

Bei einer mitgelieferten Engine legt `--db-password` das Passwort des Benutzers `bunkerweb` fest (mindestens 8 Zeichen aus Buchstaben, Ziffern und `. _ ~ -`); ohne Angabe wird ein zufälliges Passwort erzeugt. Die Verbindungsoptionen `--db-*` und `--database-uri` gelten nur für `--database external`. `--database-uri` allein wählt ebenfalls `external`. Der Installer prüft den externen Server nie vom Host aus, daher hat `--db-skip-probe` keine Wirkung.

`--database none` (SQLite) wird mit `--docker` abgelehnt: Scheduler, Web-UI und Autoconf laufen in getrennten Containern und brauchen einen gemeinsamen Datenbankserver, den alle erreichen.

Wird das Skript erneut auf einem vorhandenen Stack ausgeführt, behält es dessen Datenbank-Engine; ein Stack, der vor dieser Auswahl erstellt wurde, gilt als MariaDB. Die Anforderung einer anderen Engine beendet das Skript, bevor es etwas ändert, weil die Daten nicht migriert werden. Ein erneuter Lauf mit einem anderen `--database-uri` oder mit vollständigem `--db-engine`, `--db-host` und `--db-password` ersetzt die gespeicherte `DATABASE_URI` und erstellt die Dienste, die sie verwenden, neu, ohne ein Image zu laden. Ein unvollständiger Satz von Verbindungsoptionen wird abgelehnt.

Eine Neuinstallation mit gebündelter Datenbank wird abgelehnt, wenn bereits ein Volume namens `<project>_bw-data` existiert. `<project>` ist der Compose-Projektname, abgeleitet vom kleingeschriebenen Namen des Compose-Verzeichnisses: Ein früherer Stack dieses Namens hat es hinterlassen, und die neue Datenbank würde dessen Daten einbinden. Installieren Sie aus einem Verzeichnis mit anderem Namen oder entfernen Sie das Volume selbst mit `docker volume rm <project>_bw-data`, sobald die alten Daten nicht mehr gebraucht werden. Die Prüfung gilt auch, wenn das Verzeichnis eine `.env` enthält, die dieses Skript nicht geschrieben hat. Das Skript übergibt jedem Compose-Aufruf den Projektnamen des Stacks (das `COMPOSE_PROJECT_NAME` seiner `.env`, sonst den Verzeichnisnamen); ein in Ihrer Shell exportiertes `COMPOSE_PROJECT_NAME` wird daher ignoriert und gemeldet, außer es nennt das Projekt, unter dem der vorhandene Stack läuft: Das Skript bricht dann ab, ohne etwas zu ändern, und Sie tragen diesen Namen in die Zeile `COMPOSE_PROJECT_NAME=` der `.env` ein. Jede Variable, die die `.env` definiert, gewinnt außerdem gegen dieselbe in Ihrer Shell exportierte Variable, mit Ausnahme der sechs Docker-Client-Einstellungen (`DOCKER_HOST`, `DOCKER_CONTEXT`, `DOCKER_CONFIG`, `DOCKER_TLS`, `DOCKER_TLS_VERIFY`, `DOCKER_CERT_PATH`), die das Skript und Compose beide aus Ihrer Shell lesen. Entfernen Sie die übrigen mit `unset`, bevor Sie in diesem Verzeichnis `docker compose` von Hand ausführen.

Der Scheduler wartet auf die gebündelte Datenbank: `bw-db` hat einen Healthcheck, und `bw-scheduler` startet erst, wenn sie gesund ist (`depends_on` mit `condition: service_healthy`); der erste Start schreibt daher keine Warnungen `Can't connect to database ... retrying` mehr. Ein von einer früheren Version erzeugter Stack erhält beides beim nächsten Lauf, und `bw-db` wird auf seinem Datenvolume neu erstellt, es sei denn, Sie haben `docker-compose.yml` bearbeitet (eine bearbeitete Datei bleibt unverändert). Bevor jeder Lauf sie neu schreibt, kopiert er `.env` und `docker-compose.yml` nach `.env.bak.<timestamp>` und `docker-compose.yml.bak.<timestamp>` (Modus `0600`). `.env.bak.<timestamp>` enthält noch die bisherige `DATABASE_URI` und die bisherigen Passwörter; entfernen Sie sie mit `shred -u`, sobald die neue Konfiguration funktioniert.

#### Befehlszeilenoptionen

Für nicht-interaktive oder automatisierte Setups kann das Skript mit Befehlszeilen-Flags gesteuert werden:

**Allgemeine Optionen:**

| Option                  | Beschreibung                                                                                                                                                                                     |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `-v, --version VERSION` | Gibt die zu installierende BunkerWeb-Version an (z. B. `1.6.20`).                                                                                                                            |
| `-w, --enable-wizard`   | Aktiviert den Einrichtungsassistenten.                                                                                                                                                           |
| `-n, --no-wizard`       | Deaktiviert den Einrichtungsassistenten.                                                                                                                                                         |
| `-y, --yes`             | Führt im nicht-interaktiven Modus mit Standardantworten für alle Eingabeaufforderungen aus.                                                                                                      |
| `--tui`                 | Erzwingt eine TUI (heruntergeladenes gum oder vorhandenes whiptail). Bricht ab, wenn keine TUI angezeigt werden kann.                                                                            |
| `--no-tui`              | Deaktiviert alle TUI-Ebenen und verwendet Klartext-Eingaben. Entspricht `BW_INSTALL_TUI=no`.                                                                                                     |
| `-f, --force`           | Erzwingt die Installation, auch auf einer nicht unterstützten Betriebssystemversion.                                                                                                             |
| `--force-type-change`   | Erlaubt bei einem Upgrade einen anderen Installationstyp (`--<type>`) als den erkannten. Nur für geplante HA-Migrationen.                                                                        |
| `-q, --quiet`           | Unterdrückt die Ausgabe und impliziert `--yes`.                                                                                                                                                  |
| `--api`, `--enable-api` | (`--docker --full` → `bw-api`) Aktiviert den API (FastAPI) systemd-Dienst (standardmäßig deaktiviert).                                                                                                                          |
| `--no-api`              | Deaktiviert den API-Dienst explizit.                                                                                                                                                             |
| `--server-ip IP\|FQDN`  | Host für die URLs nach der Installation: IPv4-Adresse oder Hostname (1 bis 253 Zeichen aus `A-Z a-z 0-9 . -`). Bei ungültiger Eingabe warnt der Installer und ermittelt die Adresse automatisch. |
| `--epel`                | Installiert auf RHEL-basierten Distributionen bei Bedarf `epel-release`.                                                                                                                         |
| `--no-epel`             | Überspringt die Installation von `epel-release` auf RHEL-basierten Distributionen.                                                                                                               |
| `--restart-install`     | Verwirft den gespeicherten Zustand eines unterbrochenen Laufs und beginnt von vorn.                                                                                                              |
| `-h, --help`            | Zeigt die Hilfenachricht mit allen verfügbaren Optionen an.                                                                                                                                      |
| `--dry-run`             | Zeigt an, was installiert würde, ohne es zu tun.                                                                                                                                                 |

Existiert ein gespeicherter Zustand einer unterbrochenen Neuinstallation, setzt das Skript damit fort und behält die gespeicherten Einstellungen bei. Optionen, die Sie erneut mit einem anderen Wert übergeben, werden zuerst aufgelistet: Ein interaktiver Lauf zeigt sie vor dem Menü Resume / Start over / Cancel (Resume behält die gespeicherten Werte, Start over verwendet die neuen), ein unbeaufsichtigter Lauf (`--yes`, `--quiet`) bricht mit Exit-Code 1 ab, bevor etwas installiert wird, und behält den gespeicherten Zustand. Führen Sie das Skript ohne diese Optionen erneut aus, um mit den gespeicherten Werten fortzusetzen, oder fügen Sie `--restart-install` hinzu, um mit den neuen Werten von vorn zu beginnen. Passwörter, Schlüssel und Tokens sind in dieser Liste verborgen: angezeigt wird nur der Optionsname (die generierten Zugangsdaten gibt das Installationsskript weiterhin in der abschließenden Zusammenfassung aus). Wenn eine `BW_*`-Passwortvariable (`BW_DB_PASSWORD`, `BW_UI_ADMIN_PASSWORD`, `BW_REDIS_PASSWORD`) einen Konflikt auslöst und Sie mit den gespeicherten Einstellungen fortsetzen möchten, entfernen Sie die Variable (`unset`), bevor Sie das Skript erneut ausführen.

**Installationstypen:**

| Option             | Beschreibung                                                                       |
| ------------------ | ---------------------------------------------------------------------------------- |
| `--full`           | Vollständige Stack-Installation (BunkerWeb, Scheduler, UI). Dies ist der Standard. |
| `--manager`        | Installiert den Scheduler und die UI zur Verwaltung von Remote-Workern.            |
| `--worker`         | Installiert nur die BunkerWeb-Instanz.                                             |
| `--scheduler-only` | Installiert nur die Scheduler-Komponente.                                          |
| `--ui-only`        | Installiert nur die Web-UI-Komponente.                                             |
| `--api-only`       | Installiert nur den API-Dienst (Port 8888).                                        |

**Sicherheitsintegrationen:**

| Option                  | Beschreibung                                                                    |
| ----------------------- | ------------------------------------------------------------------------------- |
| `--crowdsec`            | Installiert und konfiguriert die CrowdSec-Sicherheits-Engine.                   |
| `--no-crowdsec`         | Überspringt die CrowdSec-Installation.                                          |
| `--crowdsec-appsec`     | Installiert CrowdSec mit der AppSec-Komponente (einschließlich WAF-Funktionen). |
| `--redis`               | Installiert und konfiguriert Redis lokal.                                       |
| `--no-redis`            | Überspringt die Redis-Integration.                                              |
| `--redis-flavor FLAVOR` | Lokale Installation: `redis` (Standard) oder `valkey`.                          |

**Erweiterte Optionen:**

| Option                            | Beschreibung                                                                                                                                        |
| --------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--instances "IP1 IP2"`           | Durch Leerzeichen getrennte BunkerWeb-Instanzen. Bei Manager und Scheduler optional, Worker können später hinzugefügt werden.                       |
| `--manager-ip IPs`                | (Linux) Zugelassene IP-Adressen der Manager/Scheduler (beim Worker im unbeaufsichtigten Modus erforderlich). Beim Manager zählt nur die erste IPv4-Adresse. |
| `--dns-resolvers "IP1 IP2"`       | (Linux) Benutzerdefinierte DNS-Resolver-IPs (für Full-, Manager- oder Worker-Installationen).                                                               |
| `--api-https`                     | HTTPS für interne API-Kommunikation aktivieren (Standard: nur HTTP).                                                                                |
| `--backup-dir PATH`               | Verzeichnis zum Speichern der automatischen Sicherung vor dem Upgrade.                                                                              |
| `--no-auto-backup`                | Automatische Sicherung überspringen (Sie MÜSSEN es manuell getan haben).                                                                            |
| `--redis-host HOST`               | Redis-Host für einen bestehenden Redis/Valkey-Server.                                                                                               |
| `--redis-port PORT`               | Redis-Port für einen bestehenden Redis/Valkey-Server.                                                                                               |
| `--redis-database DB`             | Redis-Datenbanknummer.                                                                                                                              |
| `--redis-username USER`           | Redis-Benutzername (Redis 6+).                                                                                                                      |
| `--redis-password PASS`           | Redis-Passwort.                                                                                                                                     |
| `--redis-bind IP`                 | (Linux) Bind-Adresse für lokales Redis/Valkey beim Manager (Vorgabe bei der Abfrage: `0.0.0.0`).                                                            |
| `--redis-no-password`             | (Linux) Erzeugt kein `requirepass`, wenn Redis/Valkey außerhalb der Loopback-Schnittstelle lauscht.                                                         |
| `--redis-maxmemory MB`            | Speichergrenze in MB. `0` oder `unlimited` behält die Vorgabe der Distribution bei.                                                                 |
| `--redis-maxmemory-policy POLICY` | Verdrängungsstrategie für lokales Redis/Valkey (Standard: `volatile-lru`).                                                                          |
| `--redis-ssl`                     | SSL/TLS für die Redis-Verbindung aktivieren.                                                                                                        |
| `--redis-no-ssl`                  | SSL/TLS für die Redis-Verbindung deaktivieren.                                                                                                      |
| `--redis-ssl-verify`              | Redis-SSL-Zertifikat prüfen.                                                                                                                        |
| `--redis-no-ssl-verify`           | Redis-SSL-Zertifikat nicht prüfen.                                                                                                                  |

**Datenbankoptionen (nur `--full` / `--manager`):**

Diese Tabelle beschreibt Installationen auf dem Host. Mit `--docker` siehe [Datenbank mit Docker Compose](#database-with-docker-compose).

| Option               | Beschreibung                                                                                                                                                    |
| -------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--database ENGINE`  | Datenbankwahl: `mariadb` oder `postgresql` lokal installieren, mit `external` eine vorhandene entfernte Datenbank nutzen oder mit `none` SQLite verwenden.      |
| `--db-engine ENGINE` | Externe Datenbank: `mariadb`, `mysql` oder `postgresql`. Allein angegeben impliziert diese Option `--database external`.                                        |
| `--db-host HOST`     | Host der externen Datenbank (FQDN oder IP-Adresse).                                                                                                             |
| `--db-port PORT`     | TCP-Port der externen Datenbank (Standard: 3306 für `mariadb`/`mysql`, 5432 für `postgresql`).                                                                  |
| `--db-name NAME`     | Datenbankname (Standard: `bw_db`).                                                                                                                              |
| `--db-user USER`     | Datenbankbenutzer (Standard: `bunkerweb`).                                                                                                                      |
| `--db-password PASS` | Datenbankpasswort, für `--database external` erforderlich. Mindestens 8 Zeichen, keine Anführungszeichen, Backslashes oder Backticks.                           |
| `--db-ssl`           | Verwendet SSL/TLS für die externe Datenbankverbindung.                                                                                                          |
| `--db-no-ssl`        | Verwendet kein SSL/TLS für die externe Datenbankverbindung.                                                                                                     |
| `--db-ssl-verify`    | Prüft das Zertifikat des externen Datenbankservers.                                                                                                             |
| `--db-no-ssl-verify` | Nutzt SSL ohne Zertifikatsprüfung.                                                                                                                              |
| `--db-skip-probe`    | Überspringt den Verbindungstest von diesem Host. Sinnvoll, wenn der Datenbankclient lokal fehlt oder nur das Netzsegment des Schedulers die Datenbank erreicht. |

**Linux · Administrator der Web-UI (nur `--full` / `--manager` / `--ui-only`):**

Ohne Administratoroption fragt der interaktive Installer bei Installationen mit Web-UI, ob er das erste Administratorkonto anlegen soll. Bei deaktiviertem Assistenten (immer im Manager-Modus, sonst mit `--no-wizard`) ist **Ja** voreingestellt, da sonst der erste Zugang fehlt. Bei aktiviertem Assistenten ist **Nein** voreingestellt, da der Assistent das Konto beim ersten Start anlegt. Wählen Sie trotzdem Ja, überspringt der Assistent diesen Schritt.

| Option                     | Beschreibung                                                                                                                                                                                             |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--ui-admin-user NAME`     | Legt den ersten Administrator der Web-UI unter diesem Namen an. Der entsprechende Schritt im Assistenten entfällt.                                                                                       |
| `--ui-admin-password PASS` | Passwort des Administrators. Aktiviert die Kontoerstellung (Standardname: `admin`). Ohne Angabe wird ein Passwort erzeugt. Mindestens 8 Zeichen mit Klein- und Großbuchstaben, Ziffer und Sonderzeichen. |
| `--no-ui-admin`            | Überspringt die Abfrage zur Administratorerstellung. Bei deaktiviertem Assistenten ist keine Anmeldung möglich, bis Sie anderweitig Zugangsdaten einrichten.                                             |
| `--ui-https-selfsigned`    | Bei `--manager` oder `--full` mit `--ui-direct`: Erzeugt ein selbstsigniertes Zertifikat und aktiviert HTTPS für die Web-UI. Interaktiv bei `--full --ui-direct` standardmäßig aktiv.                    |
| `--no-ui-https-selfsigned` | Bei `--manager` oder `--full` mit `--ui-direct`: Deaktiviert HTTPS mit selbstsigniertem Zertifikat für die Web-UI.                                                                                       |

**Linux · Listener für Web-UI und API:**

| Option                | Beschreibung                                                                                                                                     |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| `--ui-direct`         | Nur `--full`: Stellt die Web-UI direkt auf einem eigenen Port bereit und deaktiviert den Assistenten. Alias: `--no-ui-reverse-proxy`.            |
| `--ui-reverse-proxy`  | Nur `--full`: Belässt die Web-UI hinter BunkerWeb (Standard).                                                                                    |
| `--ui-listen-ip IP`   | Bei `--full` mit `--ui-direct`: IPv4-Adresse der Web-UI (Standard: primäre IP-Adresse).                                                          |
| `--ui-listen-port N`  | Bei `--full` mit `--ui-direct`: TCP-Port der Web-UI (Standard: `7000`).                                                                          |
| `--api-listen-ip IP`  | Bei `--full` oder `--api-only`: IPv4-Adresse des API-Dienstes (Standard: `127.0.0.1`). Für externen Zugriff eine erreichbare IP-Adresse angeben. |
| `--api-listen-port N` | Bei `--full` oder `--api-only`: TCP-Port des API-Dienstes (Standard: `8888`).                                                                    |

**Docker-Optionen (mit `--docker`):**

Kombinieren Sie `--docker` mit einem Installationstyp, etwa `--docker --manager`. Führen Sie das Skript im Verzeichnis eines von ihm erzeugten Stacks erneut aus, um diesen vor Ort zu aktualisieren.

| Option                    | Beschreibung                                                                                                                |
| ------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| `--docker`                | Stellt einen Docker-Compose-Stack bereit, statt Pakete auf dem Host zu installieren.                                        |
| `--autoconf`              | Fügt die Autoconf-Integration hinzu (nur `--full`).                                                                         |
| `--no-autoconf`           | Überspringt die Autoconf-Integration (Standard).                                                                            |
| `--image-tag TAG`         | Docker-Image-Tag (standardmäßig aus `--version` abgeleitet).                                                                |
| `--compose-dir PATH`      | Verzeichnis für `docker-compose.yml` und `.env` (Standard: aktuelles Verzeichnis).                                          |
| `--syslog`, `--no-syslog` | Nur `--full`: Lokale Protokolle für die Web-UI sammeln oder die Erfassung überspringen (siehe oben).                        |
| `--overwrite-compose`     | Sichert und überschreibt vorhandene Compose-Dateien ohne Rückfrage.                                                         |
| `--install-docker`        | Installiert Docker bei Bedarf mit dem offiziellen Installationsskript.                                                      |
| `--no-pull`               | Überspringt `docker compose pull` vor dem Start des Stacks.                                                                 |
| `--docker-wait-timeout N` | Wartezeit in Sekunden, bis der Stack bereit ist (Standard: `600`).                                                          |
| `--http-port N`           | HTTP-Port auf dem Host (Standard: `80`).                                                                                    |
| `--https-port N`          | HTTPS-/QUIC-Port auf dem Host (Standard: `443`).                                                                            |
| `--api-port N`            | Host-Port der internen Worker-API (standardmäßig `5000`, mit `--api-https` `5443`). |
| `--ui-port N`             | Host-Port der Web-UI (Standard: `7000`).                                                                                    |
| `--fastapi-port N`        | Host-Port des API-Dienstes (Standard: `8888`).                                                                              |
| `--api-token TOKEN`       | Gemeinsames API-Token, auf allen Hosts identisch. Für unbeaufsichtigte Manager-, Worker- und Scheduler-Stacks erforderlich. |
| `--database ENGINE`       | (`--full` und `--manager`) `mariadb` (Standard), `mysql`, `postgresql` oder `external`, siehe oben. `none` wird abgelehnt. |
| `--database-uri URI`      | Externe `DATABASE_URI`. Für unbeaufsichtigte Scheduler-, Web-UI- und API-Stacks erforderlich. Mit `--full` oder `--manager` bedeutet sie `--database external`. |
| `--db-*`                  | (`--full` und `--manager`) Verbindungsoptionen von `--database external`, siehe die Tabelle der Datenbankoptionen. Bei einer mitgelieferten Engine gilt nur `--db-password`. |

Mit den Portoptionen können mehrere Stacks auf einem Host laufen.

**Zugangsdaten über Umgebungsvariablen:**

Exportieren Sie Zugangsdaten vor dem Start, damit sie weder in der Befehlszeile von `ps` noch in Protokollen von `set -x` erscheinen. Wenn beides angegeben ist, hat die Befehlszeilenoption Vorrang.

| Variable               | Entspricht            |
| ---------------------- | --------------------- |
| `BW_DB_PASSWORD`       | `--db-password`       |
| `BW_UI_ADMIN_PASSWORD` | `--ui-admin-password` |
| `BW_REDIS_PASSWORD`    | `--redis-password`    |
| `BW_API_TOKEN`         | `--api-token`         |
| `BW_DATABASE_URI`      | `--database-uri`      |

!!! warning "Hinweise zu externen Datenbanken"

    - Bei `--database external` sind im unbeaufsichtigten Modus `--db-engine`, `--db-host` und `--db-password` erforderlich. Für `--db-name` und `--db-user` gibt es Standardwerte.
    - Kombinieren Sie im Produktivbetrieb `--db-ssl` immer mit `--db-ssl-verify`. Mit `--db-no-ssl-verify` werden nicht authentifizierte Zertifikate akzeptiert, sodass aktive Man-in-the-Middle-Angriffe möglich sind.
    - Nach Erstellung des DSN prüft der Installer die Verbindung. Fehlt der lokale Client (`mariadb`, `mysql` oder `psql`), warnt er und überspringt die Prüfung. Schlägt die Prüfung fehl, fragt er interaktiv, ob der DSN trotzdem geschrieben werden soll. Im unbeaufsichtigten Modus bricht er ohne `--db-skip-probe` ab.
    - Ersetzen Sie vor dem Ausführen der Beispiele `YourStrongDbPassword` und `YourStrongUiPassw0rd!` durch Werte aus einem Passwortmanager.

**Anwendungsbeispiele:**

```bash
# Interaktive Installation (für die meisten Benutzer empfohlen)
sudo ./install-bunkerweb.sh

# Unbeaufsichtigte Standardinstallation (Full Stack mit Assistent)
sudo ./install-bunkerweb.sh --yes

# Worker interaktiv ohne Assistenten installieren
sudo ./install-bunkerweb.sh --worker --no-wizard

# Bestimmte Version installieren
sudo ./install-bunkerweb.sh --version 1.6.21~rc1

# Manager mit entfernten Workern (bei der Installation optional)
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11"

# Manager mit HTTPS für die interne API
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11" --api-https

# Worker mit eigenen DNS-Resolvern und HTTPS für die interne API
sudo ./install-bunkerweb.sh --worker --dns-resolvers "1.1.1.1 1.0.0.1" --api-https

# Full Stack mit CrowdSec und AppSec
sudo ./install-bunkerweb.sh --crowdsec-appsec

# CrowdSec beim Manager über die Befehlszeile aktivieren
sudo ./install-bunkerweb.sh --manager --crowdsec

# Full Stack mit vorhandenem Redis-Server
sudo ./install-bunkerweb.sh --redis-host redis.example.com --redis-password "your-strong-password"

# Full Stack mit externer MariaDB
sudo ./install-bunkerweb.sh --yes --no-wizard \
    --database external --db-engine mariadb \
    --db-host mariadb.example.com --db-port 3306 \
    --db-name bw_db --db-user bunkerweb --db-password 'YourStrongDbPassword' \
    --db-ssl --db-ssl-verify \
    --ui-admin-user admin --ui-admin-password 'YourStrongUiPassw0rd!'

# Full Stack mit externem PostgreSQL
sudo ./install-bunkerweb.sh --yes --no-wizard \
    --database external --db-engine postgresql \
    --db-host pg.example.com --db-port 5432 \
    --db-name bw_db --db-user bunkerweb --db-password 'YourStrongDbPassword' \
    --ui-admin-user admin --ui-admin-password 'YourStrongUiPassw0rd!'

# Administrator bei Full Stack vorab anlegen (Zufallspasswort wird am Ende angezeigt)
sudo ./install-bunkerweb.sh --no-wizard --ui-admin-user admin

# Stille unbeaufsichtigte Installation
sudo ./install-bunkerweb.sh --quiet --yes

# Installation ohne Änderungen simulieren
sudo ./install-bunkerweb.sh --dry-run

# API bei unbeaufsichtigter Installation aktivieren
sudo ./install-bunkerweb.sh --yes --api

# Fehler: CrowdSec ist bei Worker, Nur Scheduler, Nur Web-UI und Nur API nicht verfügbar
# sudo ./install-bunkerweb.sh --worker --crowdsec  # Dieser Aufruf schlägt fehl

# Fehler: Der API-Dienst ist bei einem Worker nicht verfügbar
# sudo ./install-bunkerweb.sh --worker --api  # Dieser Aufruf schlägt fehl

# Manager unbeaufsichtigt ohne Worker installieren (Warnung, Worker später hinzufügen)
sudo ./install-bunkerweb.sh --manager --yes

# Nur API installieren
sudo ./install-bunkerweb.sh --api-only

# Manager mit aktiviertem API-Dienst
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11" --api
```

!!! warning "Wichtige Hinweise zur Optionskompatibilität"

    **CrowdSec-Einschränkungen:**

    - Mit Docker erfordern `--crowdsec`, `--crowdsec-appsec` und `--no-crowdsec` die Option `--full` (Standard).
    - Unter Linux verwenden Sie `--full` oder aktivieren CrowdSec mit CLI-Optionen für `--manager`.
    - Sie sind nicht mit `--worker`, `--scheduler-only`, `--ui-only` oder `--api-only` kompatibel.

    **Redis-Einschränkungen:**

    - Redis-Optionen (`--redis`, `--redis-*`) sind nur mit `--full` (Standard) und `--manager` kompatibel
    - Sie können nicht mit `--worker`, `--scheduler-only`, `--ui-only` oder `--api-only` Installationen verwendet werden

    **Verfügbarkeit des API-Dienstes:**

    - Der externe API-Dienst (Port 8888) ist für die Installationstypen `--full` und `--manager` (Linux) verfügbar
    - Er ist nicht verfügbar für `--worker`, `--scheduler-only` oder `--ui-only` Installationen
    - Verwenden Sie `--api-only` für eine dedizierte API-Dienst-Installation

    **Anforderungen für Instanzen:**

    - Die Option `--instances` ist nur mit den Installationstypen `--manager` und `--scheduler-only` gültig
    - Die Liste ist bei der Installation optional; ohne Einträge warnt der Installer und Worker können später hinzugefügt werden.
    - Format: `--instances "192.168.1.10 192.168.1.11 192.168.1.12"`

    **Interaktiv vs. Nicht-interaktiv:**

    - Der interaktive Modus (Standard) fordert zur Eingabe fehlender erforderlicher Werte auf
    - Der unbeaufsichtigte Modus (`--yes`) benötigt Werte ohne sicheren Standard: `--manager-ip` für Worker sowie `--db-engine`, `--db-host` und `--db-password` für externe Datenbanken.

#### CrowdSec-Integration mit dem Skript {#crowdsec-integration-with-the-script}

Wenn Sie CrowdSec bei der interaktiven Einrichtung oder per Befehlszeilenoption auswählen, automatisiert das Skript die Integration mit BunkerWeb vollständig:

- Es fügt das offizielle CrowdSec-Repository hinzu und installiert den Agenten.
- Es erstellt eine neue Erfassungsdatei, damit CrowdSec die Protokolle von BunkerWeb (`access.log`, `error.log` und `modsec_audit.log`) parsen kann.
- Es installiert wesentliche Sammlungen (`bunkerity/bunkerweb`) und Parser (`crowdsecurity/geoip-enrich`).
- Es registriert einen Bouncer für BunkerWeb und konfiguriert den API-Schlüssel automatisch in `/etc/bunkerweb/variables.env`.
- Wenn Sie auch die **AppSec-Komponente** auswählen, installiert es die Sammlungen `appsec-virtual-patching` und `appsec-generic-rules` und konfiguriert den AppSec-Endpunkt für BunkerWeb.

Dies bietet eine nahtlose, sofort einsatzbereite Integration für einen leistungsstarken Einbruchschutz.

#### RHEL-Überlegungen

!!! warning "Unterstützung externer Datenbanken auf RHEL-basierten Systemen"
    Wenn Sie eine externe Datenbank verwenden möchten (empfohlen für die Produktion), müssen Sie das entsprechende Datenbank-Client-Paket installieren:

    ```bash
    # Für MariaDB
    sudo dnf install mariadb

    # Für MySQL
    sudo dnf install mysql

    # Für PostgreSQL
    sudo dnf install postgresql
    ```

    Dies ist erforderlich, damit der BunkerWeb-Scheduler eine Verbindung zu Ihrer externen Datenbank herstellen kann.

#### PostgreSQL-Sicherungen unter Debian/Ubuntu {#debian-ubuntu-postgresql-backups}

!!! warning "Hauptversion des PostgreSQL-Clients"
    Debian 12 (Bookworm) liefert PostgreSQL-Client 15; Debian 13 (Trixie), 17; Ubuntu 22.04 (Jammy), 14; Ubuntu 24.04 (Noble), 16; Ubuntu 26.04 (Resolute), 18. Ist die Hauptversion des externen PostgreSQL-Servers neuer, schlagen geplante Sicherungen und `bwcli plugin backup save` mit `server version mismatch` von `pg_dump` fehl. Installieren Sie den passenden `postgresql-client-<N>` manuell aus dem [offiziellen PGDG-Repository für Debian](https://www.postgresql.org/download/linux/debian/) oder [Ubuntu](https://www.postgresql.org/download/linux/ubuntu/) auf dem Host, der den Scheduler oder den Sicherungsbefehl ausführt. Setzen Sie `PG_MAJOR` unten auf die Hauptversion Ihres Servers (`18` ist ein Beispiel); diese Befehle installieren nur den Client, keinen Datenbankserver.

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

    Prüfen Sie vor Sicherungen, ob `pg_dump --version` den passenden Client meldet. Das Installationsskript zeigt nur diesen Hinweis an; es richtet weder PGDG ein noch installiert es einen neueren Client.

#### Nach der Installation

Nach Abschluss zeigt der Installer die nächsten Schritte für den gewählten Modus an.

**Übersicht der Installationsmodi:**

| Modus         | Komponenten                | Ports                                                                                                                | Konfigurationsdateien                                                                                                       |
| ------------- | -------------------------- | -------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Full Stack    | BunkerWeb + Scheduler + UI | HTTP/HTTPS (80/443), UI (7000, ohne `--ui-direct` hinter BunkerWeb), interne API (5000), optional externe API (8888) | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/scheduler.env`, `/etc/bunkerweb/ui.env`, Optional: `/etc/bunkerweb/api.env` |
| Manager       | Scheduler + UI             | UI (7000, standardmäßig nur lokal), optional externe API (8888). Erreicht die interne Worker-API auf Port 5000       | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/scheduler.env`, `/etc/bunkerweb/ui.env`, Optional: `/etc/bunkerweb/api.env` |
| Worker        | Nur BunkerWeb              | HTTP/HTTPS (80/443), interne API (5000, nur für Manager-IP-Adressen)                                                 | `/etc/bunkerweb/variables.env`                                                                                              |
| Nur Scheduler | Scheduler                  | Keine. Erreicht die interne Worker-API auf Port 5000                                                                 | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/scheduler.env`                                                              |
| Nur Web-UI    | Web-UI                     | UI (7000)                                                                                                            | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/ui.env`                                                                     |
| Nur API       | Externe API                | API (8888, standardmäßig nur lokal)                                                                                  | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/api.env`                                                                    |

**Mit aktiviertem Einrichtungsassistenten (nur Full Stack):**

Solange kein Administrator existiert, kann jeder, der `/setup` erreicht, dieses Konto anlegen: siehe [Einrichtungsassistenten absichern](quickstart-guide.md#protect-the-setup-wizard).

1. Greifen Sie auf den Einrichtungsassistenten unter `https://your-server-ip/setup` zu
2. Befolgen Sie die geführte Konfiguration, um Ihren ersten geschützten Dienst einzurichten
3. Konfigurieren Sie SSL/TLS-Zertifikate und andere Sicherheitseinstellungen

**Ohne Einrichtungsassistenten:**

Je nach Installationsmodus:

- **Full Stack**: Bearbeiten Sie die BunkerWeb-Einstellungen in `/etc/bunkerweb/variables.env`. Laden Sie dann den Scheduler mit `sudo systemctl reload bunkerweb-scheduler` neu. Er erzeugt die Konfiguration und lädt BunkerWeb neu. Nach Änderungen an `DATABASE_URI` oder Scheduler-Optionen wie `HEALTHCHECK_INTERVAL`, `RELOAD_MIN_TIMEOUT` oder den Scheduler-Protokolleinstellungen ist ein Neustart mit `sudo systemctl restart bunkerweb bunkerweb-scheduler` erforderlich, da der Scheduler sie nur beim Start liest.
- **Manager**: Falls bei der Installation keine Datenbank eingerichtet wurde, konfigurieren Sie die gemeinsame Verbindung (`DATABASE_URI`) für Scheduler und Web-UI. Die Web-UI lauscht standardmäßig auf `127.0.0.1:7000`. Richten Sie externen Zugriff gezielt über einen Reverse Proxy, einen SSH-Tunnel oder durch Ändern von `LISTEN_ADDR` ein.
- **Worker**: Bearbeiten Sie die BunkerWeb-Einstellungen in `/etc/bunkerweb/variables.env` und starten Sie den Dienst neu: `sudo systemctl restart bunkerweb`.
- **Nur Scheduler**: Konfigurieren Sie `DATABASE_URI` in `/etc/bunkerweb/scheduler.env` und starten Sie den Dienst neu: `sudo systemctl restart bunkerweb-scheduler`.
- **Nur Web-UI**: Konfigurieren Sie `DATABASE_URI` in `/etc/bunkerweb/ui.env` und starten Sie den Dienst neu: `sudo systemctl restart bunkerweb-ui`.
- **Nur API**: Konfigurieren Sie `DATABASE_URI` in `/etc/bunkerweb/api.env` und starten Sie den Dienst neu: `sudo systemctl restart bunkerweb-api`.

!!! info "Datenbankkonfiguration"
    Separate Manager-, Scheduler-, UI- und API-Installationen benötigen eine gemeinsame Datenbank über `DATABASE_URI`. Richtet der Installer für Full Stack oder Manager eine Datenbank ein oder bindet er sie an, schreibt er `DATABASE_URI` nach `/etc/bunkerweb/variables.env`. Andernfalls setzen Sie den Wert in den Umgebungsdateien der Dienste. Format: `mariadb+pymysql://user:password@host:port/database` (oder `postgresql://`, `mysql+pymysql://`, `sqlite:////path/to/db.sqlite`).

### Installation mit dem Paketmanager

Installieren Sie unter Debian, Ubuntu und RHEL **NGINX 1.30.9 vor BunkerWeb**. Verwenden Sie die vorgefertigten Pakete aus dem [offiziellen NGINX-Repository](https://nginx.org/en/linux_packages.html). Das Kompilieren von NGINX aus dem Quellcode oder die Verwendung von Paketen aus verschiedenen Repositories funktioniert nicht mit den offiziellen vorgefertigten Paketen von BunkerWeb. Sie haben jedoch die Möglichkeit, BunkerWeb aus dem Quellcode zu erstellen.

=== "Debian Bookworm/Trixie"

    Der erste Schritt ist das Hinzufügen des offiziellen NGINX-Repositorys:

    ```shell
    sudo apt install -y curl gnupg2 ca-certificates lsb-release debian-archive-keyring && \
    curl https://nginx.org/keys/nginx_signing.key | gpg --dearmor \
    | sudo tee /usr/share/keyrings/nginx-archive-keyring.gpg >/dev/null && \
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] \
    http://nginx.org/packages/debian `lsb_release -cs` nginx" \
    | sudo tee /etc/apt/sources.list.d/nginx.list
    ```

    Sie sollten jetzt NGINX 1.30.9 installieren können:

    ```shell
    sudo apt update && \
    sudo apt install -y --allow-downgrades nginx=1.30.9-1~$(lsb_release -cs)
    ```

    !!! example "Einrichtungsassistenten deaktivieren"
        Wenn Sie den Einrichtungsassistenten der Web-UI bei der Installation von BunkerWeb nicht verwenden möchten, exportieren Sie die folgende Variable:

        ```shell
        export UI_WIZARD=no
        ```

    Und installieren Sie schließlich BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.deb.sh | sudo bash && \
    sudo apt update && \
    sudo -E apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
    ```

    Um ein Upgrade der NGINX- und/oder BunkerWeb-Pakete bei der Ausführung von `apt upgrade` zu verhindern, können Sie den folgenden Befehl verwenden:

    ```shell
    sudo apt-mark hold nginx bunkerweb
    ```

=== "Ubuntu"

    Der erste Schritt ist das Hinzufügen des offiziellen NGINX-Repositorys:

    ```shell
    sudo apt install -y curl gnupg2 ca-certificates lsb-release ubuntu-keyring && \
    curl https://nginx.org/keys/nginx_signing.key | gpg --dearmor \
    | sudo tee /usr/share/keyrings/nginx-archive-keyring.gpg >/dev/null && \
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] \
    http://nginx.org/packages/ubuntu `lsb_release -cs` nginx" \
    | sudo tee /etc/apt/sources.list.d/nginx.list
    ```

    Sie sollten jetzt NGINX 1.30.9 installieren können:

    ```shell
    sudo apt update && \
    sudo apt install -y --allow-downgrades nginx=1.30.9-1~$(lsb_release -cs)
    ```

    !!! example "Einrichtungsassistenten deaktivieren"
        Wenn Sie den Einrichtungsassistenten der Web-UI bei der Installation von BunkerWeb nicht verwenden möchten, exportieren Sie die folgende Variable:

        ```shell
        export UI_WIZARD=no
        ```

    Und installieren Sie schließlich BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.deb.sh | sudo bash && \
    sudo apt update && \
    sudo -E apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
    ```

    Um ein Upgrade der NGINX- und/oder BunkerWeb-Pakete bei der Ausführung von `apt upgrade` zu verhindern, können Sie den folgenden Befehl verwenden:

    ```shell
    sudo apt-mark hold nginx bunkerweb
    ```

=== "Fedora"

    !!! info "Fedora Update Testing"
        Wenn Sie die NGINX-Version nicht im stabilen Repository finden können, können Sie das `updates-testing`-Repository aktivieren:

        ```shell
        sudo dnf config-manager setopt updates-testing.enabled=1
        ```

    Die BunkerWeb-Pakete für Fedora 44 und 45 benötigen NGINX 1.30.9 aus den Fedora-Repositories.

    ```shell
    sudo dnf install -y --allowerasing nginx-1.30.9
    ```

    !!! example "Einrichtungsassistenten deaktivieren"
        Wenn Sie den Einrichtungsassistenten der Web-UI bei der Installation von BunkerWeb nicht verwenden möchten, exportieren Sie die folgende Variable:

        ```shell
        export UI_WIZARD=no
        ```

    Und installieren Sie schließlich BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.rpm.sh | sudo bash && \
	sudo dnf makecache && \
	sudo -E dnf install -y --allowerasing bunkerweb-1.6.21~rc1
    ```

    Um ein Upgrade der NGINX- und/oder BunkerWeb-Pakete bei der Ausführung von `dnf upgrade` zu verhindern, können Sie den folgenden Befehl verwenden:

    ```shell
    sudo dnf versionlock add nginx && \
    sudo dnf versionlock add bunkerweb
    ```

=== "RedHat"

    Der erste Schritt ist das Hinzufügen des offiziellen NGINX-Repositorys. Erstellen Sie die folgende Datei unter `/etc/yum.repos.d/nginx.repo`:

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

    Sie sollten jetzt NGINX 1.30.9 installieren können:

    ```shell
    sudo dnf install --allowerasing nginx-1.30.9
    ```

    Das Paket `bunkerweb` benötigt `ssdeep-libs`, das nur im EPEL-Repository verfügbar ist. Aktivieren Sie es daher zuerst:

    ```shell
    sudo dnf install -y epel-release
    ```

    Unter Red Hat Enterprise Linux selbst ist `epel-release` nicht in den Standard-Repositories enthalten: Installieren Sie das EPEL-Release-Paket wie in der [EPEL-Dokumentation](https://docs.fedoraproject.org/en-US/epel/getting-started/) beschrieben.

    !!! example "Einrichtungsassistenten deaktivieren"
        Wenn Sie den Einrichtungsassistenten der Web-UI bei der Installation von BunkerWeb nicht verwenden möchten, exportieren Sie die folgende Variable:

        ```shell
        export UI_WIZARD=no
        ```

    Und installieren Sie schließlich BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.rpm.sh | sudo bash && \
    sudo dnf makecache && \
    sudo -E dnf install -y --allowerasing bunkerweb-1.6.21~rc1
    ```

    Um ein Upgrade der NGINX- und/oder BunkerWeb-Pakete bei der Ausführung von `dnf upgrade` zu verhindern, können Sie den folgenden Befehl verwenden, der zuerst das `versionlock`-Plugin von `dnf` installiert:

    ```shell
    sudo dnf install -y python3-dnf-plugin-versionlock && \
    sudo dnf versionlock add nginx && \
    sudo dnf versionlock add bunkerweb
    ```

### Konfiguration und Dienst

Die manuelle Konfiguration von BunkerWeb erfolgt durch Bearbeiten der Datei `/etc/bunkerweb/variables.env`:

```conf
MY_SETTING_1=value1
MY_SETTING_2=value2
...
```

Bei der Installation wird BunkerWeb mit drei Diensten `bunkerweb`, `bunkerweb-scheduler` und `bunkerweb-ui` geliefert, die Sie mit `systemctl` verwalten können.

Wenn Sie die BunkerWeb-Konfiguration manuell über `/etc/bunkerweb/variables.env` bearbeiten, reicht ein Reload des `bunkerweb-scheduler`-Dienstes (`sudo systemctl reload bunkerweb-scheduler`) aus, um die Konfiguration ohne Ausfallzeit zu generieren und neu zu laden; ein Neustart funktioniert ebenfalls. In bestimmten Fällen (z. B. bei Änderung der lauschenden Ports) müssen Sie jedoch möglicherweise den `bunkerweb`-Dienst neu starten.

Der Entrypoint des `bunkerweb`-Dienstes liest außerdem direkt die folgende Variable, außerhalb des normalen Einstellungsflusses:

| Einstellung              | Beschreibung                                                                                                                                                                                                              | Zulässige Werte | Standard |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------- | -------- |
| `KEEP_CONFIG_ON_RESTART` | Behält beim Neustart des `bunkerweb`-Dienstes die zuvor generierte Konfiguration anstatt die Lade-Konfiguration zu rendern. Startet die beibehaltene Konfiguration nicht, greift die Instanz auf die Lade-Konfiguration zurück, bis der Scheduler die neueste Konfiguration überträgt. Wird aus der Umgebung oder `/etc/bunkerweb/variables.env` gelesen, niemals aus der Datenbank. | `yes` oder `no` | `no`     |

### Konfigurationsmanagement (Ansible, Puppet)

Es gibt weder eine offizielle Ansible-Rolle noch ein offizielles Puppet-Modul für BunkerWeb, und die frühere Rolle `bunkerity/bunkerweb-ansible` ist archiviert und wird nicht mehr gepflegt. Die folgenden Beispiele wurden mit ansible-core 2.16 und 2.14 sowie OpenVox (Puppet) 8 unter Ubuntu 24.04 und Rocky Linux 9 mit der standardmäßigen SQLite-Datenbank getestet. Verstehen Sie sie als Ausgangspunkt, den Sie an Ihre Umgebung anpassen.

Sie setzen voraus, dass die Paket-Repositories von NGINX und BunkerWeb bereits wie unter [Installation mit dem Paketmanager](#installation-mit-dem-paketmanager) eingerichtet sind, auf der RHEL-Familie samt EPEL. Das Ansible-Modul `apt` benötigt außerdem `python3-apt` auf Debian- und Ubuntu-Zielsystemen.

Unabhängig vom Werkzeug muss die Automatisierung:

- **NGINX und BunkerWeb in einer einzigen Transaktion installieren.** Das Paket `bunkerweb` verlangt eine exakte NGINX-Version, daher schlagen zwei getrennte Installationen bei einem Upgrade fehl, solange die Pakete gesperrt sind.
- **Beide Pakete sperren und nach jedem Upgrade erneut sperren.** apt hebt die Sperre eines gesperrten Pakets auf, das es aktualisiert. Auf der RHEL-Familie verwalten die Beispiele jeden Sperreintrag mit genau dem Namen `nginx` oder `bunkerweb`, in jeder Form (zum Beispiel `nginx-1.*` oder `nginx-[12].*`), schreiben ihn bei jedem Lauf auf die installierten Versionen um und lassen Sperren auf andere Pakete unberührt. Die Beispiele bearbeiten die Listendatei, die das Plugin verwendet (`locklist` in `/etc/dnf/plugins/versionlock.conf`). Setzen Sie die Sperre bei jedem Lauf nach dem Installationsschritt.
- **`UI_WIZARD=no` in der Umgebung der Installation setzen**, um den Einrichtungsassistenten zu überspringen.
- **`/etc/bunkerweb/variables.env` nach dem Paket schreiben**, als vollständige Datei, mit Besitzer `root:nginx` und Modus `0660`. Das Installationsskript des Pakets setzt den Besitzer von `/etc/bunkerweb` zurück und legt eine Platzhalterdatei an, die Ihre Datei ersetzt.
- **Änderungen nur durch einen Neustart von `bunkerweb-scheduler` anwenden, wie es die Beispiele tun.** Der Scheduler liest `variables.env` beim Start, daher übernimmt dies die Einstellungen, die der Scheduler verarbeitet, auch solche, die er nur beim Start liest, etwa `DATABASE_URI`, was ein Reload nicht leistet. NGINX liefert während des Neustarts weiter aus, und der Scheduler lädt es neu. Die unter [Konfiguration und Dienst](#konfiguration-und-dienst) beschriebenen Ausnahmen, die Änderung der Listen-Ports und `KEEP_CONFIG_ON_RESTART`, erfordern weiterhin einen Neustart von `bunkerweb`, den die Beispiele nicht ausführen. Ein Neustart direkt nach einer Neuinstallation kann etwa 40 Sekunden dauern (das Protokoll zeigt `Timeout while waiting scheduler to stop`); das ist zu erwarten.

Nach einem erfolgreichen Neustart speichern die Beispiele den SHA-256 der angewendeten Datei in `/var/lib/bunkerweb-cm/variables.env.sha256` (die Beispiele legen `/var/lib/bunkerweb-cm` als `root:root 0700` an und erzwingen das bei jedem Lauf) und starten neu, sobald `variables.env` nicht mehr dazu passt oder die Datei fehlt; ein Lauf, der auf halbem Weg abgebrochen wurde, wird so vom nächsten Lauf abgeschlossen. Wenn Sie diese Datei löschen, erzwingt das beim nächsten Lauf einen Neustart. Der Neustart erfolgt auch, wenn diese Datei keine reguläre Datei ist, die root gehört. Die Beispiele starten `bunkerweb` nie neu, eine Änderung der Listen-Ports erfordert diesen Neustart daher weiterhin von Hand. Bei einem erneuten Lauf ohne Änderungen meldet Ansible `changed=0` und Puppet beendet sich mit 0 (mit `--detailed-exitcodes` bedeutet 2, dass es etwas geändert hat).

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

    Speichern Sie es als `bunkerweb.yml` und führen Sie es aus:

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

    Speichern Sie es als `bunkerweb.pp` und führen Sie es aus:

    ```shell
    sudo puppet apply bunkerweb.pp
    ```

Für ein Upgrade ändern Sie die beiden Versionsvariablen (`nginx_version` und `bunkerweb_version` in Ansible, `$nginx_version` und `$bunkerweb_version` in Puppet) und führen die Automatisierung erneut aus. Sie aktualisiert beide Pakete in einer Transaktion und setzt die Sperren wieder.

Die Beispiele sind auf Fedora nicht getestet; Fedora verwendet DNF 5 und handhabt Versionssperren anders.

### Transparente Huge Pages {#linux-transparent-huge-pages}

Sind transparente Huge Pages (THP) auf `always` gesetzt, dem Standard bei einigen Distributionen, kann der Kernel Speicher, den die NGINX-Worker mit dem Master-Prozess teilen, in private 2-MB-Seiten umwandeln. Nach einem Reload können die neuen Worker dann mit Hunderten MB mehr privatem Speicher starten (ein Bericht maß unter Debian 12 rund 800 MB mehr pro Reload), und der Scheduler kann Speicher behalten, den seine Jobs nicht mehr nutzen, denn eine 2-MB-Seite bleibt belegt, solange irgendetwas darin noch verwendet wird. Die Einstellung gehört zum Kernel des Hosts und gilt für alle Container auf dem Host, betrifft also auch Docker-Hosts.

Setzen Sie sie auf `madvise`, damit nur Programme Huge Pages erhalten, die sie anfordern. Prüfen Sie den aktuellen Wert (der aktive steht in eckigen Klammern):

```shell
cat /sys/kernel/mm/transparent_hugepage/enabled
```

Ändern Sie ihn bis zum nächsten Neustart:

```shell
echo madvise | sudo tee /sys/kernel/mm/transparent_hugepage/enabled
```

Behalten Sie ihn über Neustarts hinweg mit einem systemd-`tmpfiles.d`-Eintrag:

```shell
echo 'w /sys/kernel/mm/transparent_hugepage/enabled - - - - madvise' | sudo tee /etc/tmpfiles.d/thp.conf
```

oder fügen Sie `transparent_hugepage=madvise` zur Kernel-Kommandozeile hinzu (zum Beispiel in `GRUB_CMDLINE_LINUX` in `/etc/default/grub`, danach die GRUB-Konfiguration neu erzeugen).

### Hochverfügbarkeit

Der Scheduler kann von der BunkerWeb-Instanz getrennt werden, um eine hohe Verfügbarkeit zu gewährleisten. In diesem Fall wird der Scheduler auf einem separaten Server installiert und kann mehrere BunkerWeb-Instanzen verwalten.

#### Manager

Um nur den Scheduler auf einem Server zu installieren, können Sie die folgenden Variablen exportieren, bevor Sie die BunkerWeb-Installation ausführen:

```shell
export MANAGER_MODE=yes
export UI_WIZARD=no
```

Alternativ können Sie auch die folgenden Variablen exportieren, um nur den Scheduler zu aktivieren:

```shell
export SERVICE_SCHEDULER=yes
export SERVICE_BUNKERWEB=no
export SERVICE_UI=no
```

#### Worker

Um nur BunkerWeb auf einem anderen Server zu installieren, können Sie die folgenden Variablen exportieren, bevor Sie die BunkerWeb-Installation ausführen:

```shell
export WORKER_MODE=yes
```

Alternativ können Sie auch die folgenden Variablen exportieren, um nur BunkerWeb zu aktivieren:

```shell
export SERVICE_BUNKERWEB=yes
export SERVICE_SCHEDULER=no
export SERVICE_UI=no
```

#### Web-UI

Die Web-UI kann auf einem separaten Server installiert werden, um eine dedizierte Schnittstelle zur Verwaltung von BunkerWeb-Instanzen bereitzustellen. Um nur die Web-UI zu installieren, können Sie die folgenden Variablen exportieren, bevor Sie die BunkerWeb-Installation ausführen:

```shell
export SERVICE_BUNKERWEB=no
export SERVICE_SCHEDULER=no
export SERVICE_UI=yes
```

## Docker Autoconf

<figure markdown>
  ![Übersicht](assets/img/integration-autoconf.svg){ align=center, width="600" }
  <figcaption>Docker Autoconf-Integration</figcaption>
</figure>

!!! info "Docker-Integration"
    Die Docker Autoconf-Integration ist eine "Weiterentwicklung" der Docker-Integration. Bitte lesen Sie bei Bedarf zuerst den [Docker-Integrationsabschnitt](#docker).

Ein alternativer Ansatz ist verfügbar, um die Unannehmlichkeit zu beheben, den Container bei jedem Update neu erstellen zu müssen. Durch die Verwendung eines anderen Images namens **autoconf** können Sie die Echtzeit-Rekonfiguration von BunkerWeb automatisieren, ohne dass eine Neuerstellung des Containers erforderlich ist.

Um diese Funktionalität zu nutzen, können Sie anstelle von Umgebungsvariablen für den BunkerWeb-Container **Labels** zu Ihren Webanwendungs-Containern hinzufügen. Das **autoconf**-Image lauscht dann auf Docker-Ereignisse und übernimmt nahtlos die Konfigurationsupdates für BunkerWeb.

Dieser "*automagische*" Prozess vereinfacht die Verwaltung von BunkerWeb-Konfigurationen. Durch das Hinzufügen von Labels zu Ihren Webanwendungs-Containern können Sie die Rekonfigurationsaufgaben an **autoconf** delegieren, ohne den manuellen Eingriff der Neuerstellung des Containers. Dies optimiert den Aktualisierungsprozess und erhöht den Komfort.

Durch die Übernahme dieses Ansatzes können Sie eine Echtzeit-Rekonfiguration von BunkerWeb ohne den Aufwand der Neuerstellung von Containern genießen, was es effizienter und benutzerfreundlicher macht.

!!! info "Multisite-Modus"
    Die Docker Autoconf-Integration impliziert die Verwendung des **Multisite-Modus**. Weitere Informationen finden Sie im [Multisite-Abschnitt](concepts.md#multisite-mode) der Dokumentation.

!!! info "Datenbank-Backend"
    Bitte beachten Sie, dass unsere Anweisungen davon ausgehen, dass Sie MariaDB als Standard-Datenbank-Backend verwenden, wie durch die Einstellung `DATABASE_URI` konfiguriert. Wir verstehen jedoch, dass Sie möglicherweise alternative Backends für Ihre Docker-Integration bevorzugen. In diesem Fall können Sie sicher sein, dass auch andere Datenbank-Backends möglich sind. Weitere Informationen finden Sie in den docker-compose-Dateien im Ordner [misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) des Repositorys.

Um automatisierte Konfigurationsupdates zu ermöglichen, fügen Sie einen zusätzlichen Container namens `bw-autoconf` zum Stack hinzu. Dieser Container hostet den Autoconf-Dienst, der dynamische Konfigurationsänderungen für BunkerWeb verwaltet.

Um diese Funktionalität zu unterstützen, verwenden Sie ein dediziertes "echtes" Datenbank-Backend (z. B. MariaDB, MySQL oder PostgreSQL) zur synchronisierten Konfigurationsspeicherung. Durch die Integration von `bw-autoconf` und einem geeigneten Datenbank-Backend schaffen Sie die Infrastruktur für eine nahtlose automatisierte Konfigurationsverwaltung in BunkerWeb.

```yaml
x-bw-env: &bw-env
  # Wir verwenden einen Anker, um die Wiederholung derselben Einstellungen für beide Container zu vermeiden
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
      - "bunkerweb.INSTANCE=yes" # Obligatorisches Label für den Autoconf-Dienst, um die BunkerWeb-Instanz zu identifizieren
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
      BUNKERWEB_INSTANCES: "" # Wir müssen die BunkerWeb-Instanz hier nicht angeben, da sie automatisch vom Autoconf-Dienst erkannt werden
      SERVER_NAME: "" # Der Servername wird mit Dienst-Labels gefüllt
      MULTISITE: "yes" # Obligatorische Einstellung für Autoconf
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Denken Sie daran, ein stärkeres Passwort für die Datenbank festzulegen
    volumes:
      - bw-storage:/data # Wird verwendet, um den Cache und andere Daten wie Backups zu persistieren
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
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Denken Sie daran, ein stärkeres Passwort für die Datenbank festzulegen
      DOCKER_HOST: "tcp://bw-docker:2375" # Der Docker-Socket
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
    # Wir setzen die maximal zulässige Paketgröße, um Probleme mit großen Abfragen zu vermeiden
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "changeme" # Denken Sie daran, ein stärkeres Passwort für die Datenbank festzulegen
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

!!! info "Datenbank im `bw-db`-Netzwerk"
    Der Datenbankcontainer ist absichtlich nicht im `bw-universe`-Netzwerk enthalten. Er wird von den Containern `bw-autoconf` und `bw-scheduler` und nicht direkt von BunkerWeb verwendet. Daher ist der Datenbankcontainer Teil des `bw-db`-Netzwerks, was die Sicherheit erhöht, indem der externe Zugriff auf die Datenbank erschwert wird. **Diese bewusste Designentscheidung hilft, die Datenbank zu schützen und die allgemeine Sicherheitsperspektive des Systems zu stärken**.

!!! warning "Verwendung von Docker im rootless-Modus"
    Wenn Sie [Docker im rootless-Modus](https://docs.docker.com/engine/security/rootless) verwenden, müssen Sie den Mount des Docker-Sockets durch den folgenden Wert ersetzen: `$XDG_RUNTIME_DIR/docker.sock:/var/run/docker.sock:ro`.

### Autoconf-Container-Einstellungen

Der `bw-autoconf`-Controller überwacht Ihren Orchestrator und schreibt Änderungen in die gemeinsame Datenbank.

#### Konfigurationsquellen und Priorität

1. Umgebungsvariablen (inkl. Docker/Compose `environment:`)
2. Secrets in `/run/secrets/<VAR>` (vom Entrypoint automatisch geladen)
3. Eingebaute Defaults

#### Konfigurationsreferenz (Power User)

##### Modus & Laufzeit

| Setting                    | Beschreibung                                                                                                                                                                                                                                                  | Akzeptierte Werte                        | Standard                              |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------- | ------------------------------------- |
| `AUTOCONF_MODE`            | Autoconf-Controller aktivieren                                                                                                                                                                                                                                | `yes` oder `no`                          | `no`                                  |
| `SWARM_MODE`               | Swarm-Services statt Docker-Containern beobachten                                                                                                                                                                                                             | `yes` oder `no`                          | `no`                                  |
| `KUBERNETES_MODE`          | Kubernetes Ingresses/Pods statt Docker beobachten                                                                                                                                                                                                             | `yes` oder `no`                          | `no`                                  |
| `KUBERNETES_GATEWAY_MODE`  | Gateway-API-Controller für Kubernetes verwenden                                                                                                                                                                                                               | `yes` oder `no`                          | `no`                                  |
| `DOCKER_HOST`              | Docker-Socket / Remote-API-URL                                                                                                                                                                                                                                | z. B. `unix:///var/run/docker.sock`      | `unix:///var/run/docker.sock`         |
| `WAIT_RETRY_INTERVAL`      | Sekunden zwischen Readiness-Checks für Instanzen                                                                                                                                                                                                              | Ganze Sekunden                           | `5`                                   |
| `AUTOCONF_DISABLE_CLEANUP` | Wenn `yes`, werden aus dem Orchestrator entfernte Dienste und benutzerdefinierte Konfigurationen als Entwurf (Draft) beibehalten, statt hart gelöscht zu werden. So bleiben sie bei transienten Ausfällen erhalten und können aus der Web-UI gelöscht werden. | `yes` oder `no`                          | `no`                                  |
| `LOG_SYSLOG_TAG`           | Syslog-Tag für Autoconf-Logs                                                                                                                                                                                                                                  | String                                   | `bw-autoconf`                         |
| `TZ`                       | Zeitzone für Autoconf-Logs und Zeitstempel                                                                                                                                                                                                                    | TZ-Datenbank-Name (z. B. `Europe/Paris`) | unset (Container-Standard, meist UTC) |

##### Datenbank & Validierung

| Setting                 | Beschreibung                                                                          | Akzeptierte Werte        | Standard                                  |
| ----------------------- | ------------------------------------------------------------------------------------- | ------------------------ | ----------------------------------------- |
| `DATABASE_URI`          | Primärer Datenbank-DSN (muss mit der Scheduler-DB übereinstimmen)                     | SQLAlchemy-DSN           | `sqlite:////var/lib/bunkerweb/db.sqlite3` |
| `DATABASE_URI_READONLY` | Optionaler Readonly-DSN; Autoconf wechselt auf Readonly, wenn nur dieser funktioniert | SQLAlchemy-DSN oder leer | unset                                     |
| `IGNORE_REGEX_CHECK`    | Regex-Validierung für Einstellungen aus Labels/Annotationen überspringen              | `yes` oder `no`          | `no`                                      |

##### Logging

| Setting                         | Beschreibung                                             | Akzeptierte Werte                               | Standard                                 |
| ------------------------------- | -------------------------------------------------------- | ----------------------------------------------- | ---------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Basis-Log-Level / Override                               | `debug`, `info`, `warning`, `error`, `critical` | `info`                                   |
| `LOG_TYPES`                     | Ziele                                                    | Leerzeichen-getrennt `stderr`/`file`/`syslog`   | `stderr`                                 |
| `LOG_FILE_PATH`                 | Pfad für File-Logging (wenn `LOG_TYPES` `file` enthält)  | Dateipfad                                       | unset (eigenen Pfad setzen, wenn `file`) |
| `LOG_SYSLOG_ADDRESS`            | Syslog-Ziel (`udp://host:514`, `tcp://host:514`, Socket) | Host:Port, Protokoll-präfixter Host oder Pfad   | unset                                    |
| `LOG_SYSLOG_TAG`                | Syslog-Ident/Tag                                         | String                                          | `bw-autoconf`                            |

##### Umfang & Discovery-Filter

| Setting                         | Beschreibung                                                                    | Akzeptierte Werte                            | Standard |
| ------------------------------- | ------------------------------------------------------------------------------- | -------------------------------------------- | -------- |
| `NAMESPACES`                    | Durch Leerzeichen getrennte Liste verwalteter Namespaces/Projekte; unset = alle | Leerzeichen-getrennte Strings                | unset    |
| `DOCKER_IGNORE_LABELS`          | Container/Labels beim Sammeln von Instanzen/Services/Configs überspringen       | Leer-/kommagetrennte volle Keys oder Suffixe | unset    |
| `SWARM_IGNORE_LABELS`           | Swarm-Services/Configs mit passenden Labels ignorieren                          | Leer-/kommagetrennte volle Keys oder Suffixe | unset    |
| `KUBERNETES_IGNORE_ANNOTATIONS` | Ingress/Pod-Annotationen bei der Discovery ignorieren                           | Leer-/kommagetrennte volle Keys oder Suffixe | unset    |

##### Nur Kubernetes

| Setting                                 | Beschreibung                                                                                                                                                                                                                     | Akzeptierte Werte                                  | Standard                          |
| --------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------- | --------------------------------- |
| `KUBERNETES_VERIFY_SSL`                 | TLS der Kubernetes-API verifizieren                                                                                                                                                                                              | `yes` oder `no`                                    | `yes`                             |
| `KUBERNETES_SSL_CA_CERT`                | Pfad zu einem benutzerdefinierten CA-Bundle für die Kubernetes-API                                                                                                                                                               | Dateipfad                                          | unset                             |
| `USE_KUBERNETES_FQDN`                   | `<pod>.<ns>.pod.<domain>` statt Pod-IP als Instanz-Hostname verwenden                                                                                                                                                            | `yes` oder `no`                                    | `yes`                             |
| `KUBERNETES_INGRESS_CLASS`              | Nur Ingresses mit dieser Klasse verarbeiten                                                                                                                                                                                      | String                                             | unset (alle)                      |
| `KUBERNETES_GATEWAY_MODE`               | Gateway-API-Controller statt Ingresses verwenden                                                                                                                                                                                 | `yes` oder `no`                                    | `no`                              |
| `KUBERNETES_GATEWAY_CLASS`              | Nur Gateways mit dieser Klasse verarbeiten                                                                                                                                                                                       | String                                             | unset (alle)                      |
| `KUBERNETES_SKIP_FOREIGN_CLASSES`       | Wenn `yes` und kein Klassenfilter gesetzt ist, werden Ingresses und Gateways übersprungen, deren IngressClass oder GatewayClass einem anderen Controller gehört. Benötigt get/list/watch auf `ingressclasses` / `gatewayclasses` | `yes` oder `no`                                    | `no`                              |
| `KUBERNETES_INGRESS_CONTROLLER`         | Controller-ID, die eine IngressClass als zu BunkerWeb gehörig markiert (`spec.controller`)                                                                                                                                       | String                                             | `bunkerweb.io/ingress-controller` |
| `KUBERNETES_GATEWAY_CONTROLLER`         | Controller-ID, die eine GatewayClass als zu BunkerWeb gehörig markiert (`spec.controllerName`)                                                                                                                                   | String                                             | `bunkerweb.io/gateway-controller` |
| `KUBERNETES_GATEWAY_API_VERSION`        | Zu verwendende Gateway-API-Version (automatischer Fallback bei fehlender Version)                                                                                                                                                | `v1`, `v1beta1`, `v1beta2`, `v1alpha2`, `v1alpha1` | `v1`                              |
| `KUBERNETES_DOMAIN_NAME`                | Cluster-Domain-Suffix beim Bauen von Upstream-Hosts                                                                                                                                                                              | String                                             | `cluster.local`                   |
| `KUBERNETES_SERVICE_PROTOCOL`           | Schema für generierte Reverse-Proxy-Hosts                                                                                                                                                                                        | `http` oder `https`                                | `http`                            |
| `BUNKERWEB_SERVICE_NAME`                | Service-Name, der beim Patchen des Ingress-/Gateway-Status gelesen wird                                                                                                                                                          | String                                             | `bunkerweb`                       |
| `BUNKERWEB_NAMESPACE`                   | Namespace dieses Services                                                                                                                                                                                                        | String                                             | `bunkerweb`                       |
| `KUBERNETES_REVERSE_PROXY_SUFFIX_START` | Startindex für generierte `REVERSE_PROXY_HOST_n`/`REVERSE_PROXY_URL_n` bei Multi-Path-Ingresses                                                                                                                                  | Integer (>=0)                                      | `1`                               |

### Autoconf-Dienste

Sobald der Stack eingerichtet ist, können Sie den Webanwendungs-Container erstellen und die Einstellungen als Labels mit dem Präfix "bunkerweb" hinzufügen, um BunkerWeb automatisch einzurichten:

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

#### Dienste bei Entfernung als Entwürfe beibehalten {#autoconf-disable-cleanup}

Standardmäßig wird ein von Autoconf verwalteter Dienst (Container, Swarm-Service oder Ingress) sofort aus der gemeinsamen Datenbank gelöscht, sobald das zugehörige Orchestrator-Objekt verschwindet — zusammen mit allen zugehörigen `services_settings`-Einträgen und benutzerdefinierten Konfigurationen. Dieses Verhalten ist destruktiv: ein transienter Ausfall ist vom absichtlichen Abbau nicht zu unterscheiden, und eine Wiederherstellung erfordert das vollständige Neuerstellen der Dienstdefinition.

Wenn `AUTOCONF_DISABLE_CLEANUP=yes` am `bw-autoconf`-Container gesetzt ist:

- Aus dem Orchestrator entfernte Dienste werden auf `is_draft = true` umgestellt statt gelöscht. Ihre `services_settings`-Zeilen, benutzerdefinierten Konfigurationen und Job-Caches bleiben erhalten.
- Draft-Dienste werden nicht in die gerenderte NGINX-Konfiguration übernommen (sie werden nicht ausgeliefert), die Seite geht also offline, nur die Konfiguration bleibt gespeichert.
- Wird derselbe Dienst später erneut vom Orchestrator erkannt (gleicher Server-Name / Ingress-Host), wird er automatisch wieder online gestellt und republiziert; bestehende benutzerdefinierte Konfigurationen werden wiederverwendet.
- Während sich ein Dienst in diesem "von Autoconf als Entwurf markierten" Zustand befindet, kann er über die Seite **Dienste** der Web-UI gelöscht werden — normalerweise sind Autoconf-eigene Dienste aus der UI heraus nicht löschbar, aber die Schaltfläche **Löschen** wird für Draft-Autoconf-Dienste aktiviert, damit Betreiber veraltete Einträge entfernen können. Online-Autoconf-Dienste bleiben aus der UI heraus nicht löschbar.

```yaml
services:
  bw-autoconf:
    image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
    environment:
      AUTOCONF_MODE: "yes"
      AUTOCONF_DISABLE_CLEANUP: "yes" # entfernte Dienste als Entwürfe beibehalten
      DATABASE_URI: "mariadb+pymysql://bunkerweb:secret@bw-db:3306/db"
```

### Namespaces {#namespaces}

Ab Version `1.6.0` unterstützen die Autoconf-Stacks von BunkerWeb Namespaces. Mit dieser Funktion können Sie mehrere "*Cluster*" von BunkerWeb-Instanzen und -Diensten auf demselben Docker-Host verwalten. Um Namespaces zu nutzen, setzen Sie einfach das `NAMESPACE`-Label auf Ihre Dienste. Hier ist ein Beispiel:

```yaml
services:
  myapp:
    image: mywebapp:4.2
    networks:
      - bw-services
    labels:
      - "bunkerweb.NAMESPACE=my-namespace" # Setzen Sie den Namespace für den Dienst
      - "bunkerweb.MY_SETTING_1=value1"
      - "bunkerweb.MY_SETTING_2=value2"

networks:
  bw-services:
    external: true
    name: bw-services
```

!!! info "Namespace-Verhalten"

    Standardmäßig lauschen alle Autoconf-Stacks auf alle Namespaces. Wenn Sie einen Stack auf bestimmte Namespaces beschränken möchten, können Sie die Umgebungsvariable `NAMESPACES` im `bw-autoconf`-Dienst setzen:

    ```yaml
    ...
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        labels:
          - "bunkerweb.INSTANCE=yes"
          - "bunkerweb.NAMESPACE=my-namespace" # Setzen Sie den Namespace für die BunkerWeb-Instanz, damit der Autoconf-Dienst sie erkennen kann
      ...
      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
        environment:
          ...
          NAMESPACES: "my-namespace my-other-namespace" # Lauschen Sie nur auf diese Namespaces
    ...
    ```

    Beachten Sie, dass die Umgebungsvariable `NAMESPACES` eine durch Leerzeichen getrennte Liste von Namespaces ist.

!!! warning "Namespace-Spezifikationen"

    Es kann nur **eine Datenbank** und **ein Scheduler** pro Namespace geben. Wenn Sie versuchen, mehrere Datenbanken oder Scheduler im selben Namespace zu erstellen, kommt es zu Konfigurationskonflikten.

    Der Scheduler benötigt das `NAMESPACE`-Label nicht, um ordnungsgemäß zu funktionieren. Er benötigt nur die korrekt konfigurierte Einstellung `DATABASE_URI`, damit er auf dieselbe Datenbank wie der Autoconf-Dienst zugreifen kann.

## Kubernetes

<figure markdown>
  ![Übersicht](assets/img/integration-kubernetes.svg){ align=center, width="600" }
  <figcaption>Kubernetes-Integration</figcaption>
</figure>

Um die Konfiguration von BunkerWeb-Instanzen in einer Kubernetes-Umgebung zu automatisieren,
dient der Autoconf-Dienst als [Ingress-Controller](https://kubernetes.io/docs/concepts/services-networking/ingress-controllers/) oder als [Gateway-API-Controller](https://kubernetes.io/docs/concepts/services-networking/gateway/).
Er konfiguriert die BunkerWeb-Instanzen basierend auf [Ingress-Ressourcen](https://kubernetes.io/docs/concepts/services-networking/ingress/)
und überwacht auch andere Kubernetes-Objekte wie [ConfigMap](https://kubernetes.io/docs/concepts/configuration/configmap/)
für benutzerdefinierte Konfigurationen.

!!! example "Gateway API-Modus"
    Der Gateway-API-Modus ist derzeit **beta**.

    Stellen Sie sicher, dass die Gateway-API-CRDs im Cluster installiert sind (siehe die [Gateway-API-Installationsanleitung](https://gateway-api.sigs.k8s.io/guides/getting-started/#installing-gateway-api)).

    Wenn Sie die Kubernetes Gateway API verwenden, setzen Sie `KUBERNETES_MODE=yes` und `KUBERNETES_GATEWAY_MODE=yes`.

    Der Controller überwacht `Gateway`, `HTTPRoute`, `GRPCRoute`, `TLSRoute`, `TCPRoute` und `UDPRoute` statt `Ingress`-Objekten. Optional können Sie die Auswahl mit `KUBERNETES_GATEWAY_CLASS` einschränken und die API-Version mit `KUBERNETES_GATEWAY_API_VERSION` (`v1`, `v1beta1`, `v1beta2`, `v1alpha2` oder `v1alpha1`) festlegen.

    Die Unterstützung für `GRPCRoute` ist in BunkerWeb derzeit **experimentell**.

    Wenn Ihr Service nicht `bunkerweb` heißt, setzen Sie `BUNKERWEB_SERVICE_NAME`, damit das Status-Patching den richtigen Service verwendet.

!!! info "ConfigMap-Abgleich"
    - Der Ingress-Controller verwaltet nur ConfigMaps, die die Annotation `bunkerweb.io/CONFIG_TYPE` enthalten.
    - Ergänzen Sie `bunkerweb.io/CONFIG_SITE`, wenn die Konfiguration auf einen einzelnen Dienst eingeschränkt werden soll
      (der Servername muss bereits existieren); lassen Sie die Annotation weg, um sie global anzuwenden.
    - Wird die Annotation entfernt oder die ConfigMap gelöscht, verschwindet die zugehörige benutzerdefinierte Konfiguration in BunkerWeb.

Für eine optimale Einrichtung wird empfohlen, BunkerWeb als **[DaemonSet](https://kubernetes.io/docs/concepts/workloads/controllers/daemonset/)** zu definieren, was sicherstellt, dass auf allen Knoten ein Pod erstellt wird, während **Autoconf und Scheduler** als **einzeln repliziertes [Deployment](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)** definiert werden.

Angesichts des Vorhandenseins mehrerer BunkerWeb-Instanzen ist es erforderlich, einen gemeinsamen Datenspeicher zu implementieren, der als [Redis](https://redis.io/)- oder [Valkey](https://valkey.io/)-Dienst realisiert wird. Dieser Dienst wird von den Instanzen genutzt, um Daten zwischen ihnen zu cachen und zu teilen. Weitere Informationen zu den Redis/Valkey-Einstellungen finden Sie [hier](features.md#redis).

!!! info "Wohin mit den Redis-Einstellungen (vom Scheduler gesteuerte Konfiguration)"
    Auf Kubernetes liest der **Scheduler** die Einstellungen und erzeugt die Konfiguration, die er an
    die BunkerWeb-Instanzen überträgt; die Instanzen lesen die Redis-Einstellungen nicht aus ihrer
    eigenen Pod-Umgebung. Konfigurieren Sie Redis mit dem Helm-Chart unter `settings.redis` —
    einschließlich Redis Sentinel über `settings.redis.redisSentinelHosts` und
    `settings.redis.redisSentinelMaster` (Chart ≥ v1.0.21) — oder über `scheduler.extraEnvs` für jede
    Einstellung ohne dedizierten Schlüssel. Mit Sentinel ist `REDIS_HOST` **nicht** erforderlich (der
    Master wird über die Sentinels aufgelöst). Werden sie nur auf `bunkerweb.extraEnvs` gesetzt, hat
    dies keine Wirkung.

    ```yaml
    redis:
      enabled: false        # externer Redis-/Sentinel-Cluster
    settings:
      redis:
        useRedis: "yes"
        redisSentinelHosts: "redis-node-01.redis:26379 redis-node-02.redis:26379 redis-node-03.redis:26379"
        redisSentinelMaster: "mymaster"
        # redisPassword / redisSentinelPassword, falls Master/Sentinels eine Auth erfordern
    ```

!!! info "Datenbank-Backend"
    Bitte beachten Sie, dass unsere Anweisungen davon ausgehen, dass Sie MariaDB als Standard-Datenbank-Backend verwenden, wie durch die Einstellung `DATABASE_URI` konfiguriert. Wir verstehen jedoch, dass Sie möglicherweise alternative Backends für Ihre Docker-Integration bevorzugen. In diesem Fall können Sie sicher sein, dass auch andere Datenbank-Backends möglich sind. Weitere Informationen finden Sie in den docker-compose-Dateien im Ordner [misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) des Repositorys.

    Die Einrichtung von geclusterten Datenbank-Backends liegt außerhalb des Geltungsbereichs dieser Dokumentation.

Bitte stellen Sie sicher, dass die Autoconf-Dienste Zugriff auf die Kubernetes-API haben. Es wird empfohlen, hierfür die [RBAC-Autorisierung](https://kubernetes.io/docs/reference/access-authn-authz/rbac/) zu verwenden.

!!! warning "Benutzerdefinierte CA für die Kubernetes-API"
    Wenn Sie eine benutzerdefinierte CA für Ihre Kubernetes-API verwenden, können Sie eine Bundle-Datei mit Ihren Zwischen- und Stammzertifikaten auf dem Ingress-Controller mounten und den Umgebungswert `KUBERNETES_SSL_CA_CERT` auf den Pfad des Bundles im Container setzen. Alternativ können Sie, auch wenn es nicht empfohlen wird, die Zertifikatsüberprüfung deaktivieren, indem Sie die Umgebungsvariable `KUBERNETES_SSL_VERIFY` des Ingress-Controllers auf `no` setzen (Standard ist `yes`).

Darüber hinaus **ist es entscheidend, die Umgebungsvariable `KUBERNETES_MODE` auf `yes` zu setzen, wenn die Kubernetes-Integration verwendet wird**. Diese Variable ist für die ordnungsgemäße Funktionalität obligatorisch. Wenn Sie die Gateway API verwenden, setzen Sie zusätzlich `KUBERNETES_GATEWAY_MODE=yes`.

### Installationsmethoden {#kubernetes-installation}

#### Verwendung des Helm-Charts (empfohlen)

Die empfohlene Methode zur Installation von Kubernetes ist die Verwendung des Helm-Charts, das unter `https://repo.bunkerweb.io/charts` verfügbar ist:

```shell
helm repo add bunkerweb https://repo.bunkerweb.io/charts
```

Sie können dann das BunkerWeb-Helm-Chart aus diesem Repository verwenden:

```shell
helm install -f myvalues.yaml mybunkerweb bunkerweb/bunkerweb
```

Die vollständige Liste der Werte ist in der Datei [charts/bunkerweb/values.yaml](https://github.com/bunkerity/bunkerweb-helm/blob/main/charts/bunkerweb/values.yaml) des [bunkerity/bunkerweb-helm-Repositorys](https://github.com/bunkerity/bunkerweb-helm) aufgeführt.

#### Sidecar Container + Helm

This documentation explains how to deploy BunkerWeb as a sidecar to protect your Kubernetes applications. In this architecture, each application has its own BunkerWeb container acting as a security reverse proxy.

##### Architecture

```mermaid
flowchart TB

  %% ---------- Stil ----------
  classDef scheduler     fill:#eef2ff,stroke:#4c1d95,stroke-width:1px,rx:6px,ry:6px;
  classDef podContainer  fill:none,stroke:#9ca3af,stroke-width:1px,stroke-dasharray:6 3,rx:6px,ry:6px;
  classDef component     fill:#f9fafb,stroke:#6b7280,stroke-width:1px,rx:4px,ry:4px;
  classDef lb            fill:#e0f2fe,stroke:#0369a1,stroke-width:1px,rx:6px,ry:6px;

  %% ---------- Oben: Scheduler ----------
  SCHED["BunkerWeb Scheduler (zentralisiert)<br/>+ UI + MariaDB + Redis"]:::scheduler

  %% ---------- Pods-Gruppe ----------
  subgraph PODS["Pods"]
    %% Anwendungs-Pod 1 ----------
    subgraph POD1["Anwendungs-Pod"]
      BW1["BunkerWeb"]:::component
      APP1["Anwendung<br/>(Port 80)"]:::component
      BW1 -->|legitime Anfragen| APP1
    end
    class POD1 podContainer

    %% Anwendungs-Pod 2 ----------
    subgraph POD2["Anwendungs-Pod"]
      BW2["BunkerWeb"]:::component
      APP2["Anwendung<br/>(Port XX)"]:::component
      BW2 -->|legitime Anfragen| APP2
    end
    class POD2 podContainer
  end

  %% ---------- Lastenausgleich (unten) ----------
  LB["Lastenausgleich"]:::lb

  %% ---------- Verbindungen (sichtbar, semantisch) ----------
  %% Der Scheduler steuert die BunkerWeb-Instanzen (API)
  SCHED -->|API 5000| BW1
  SCHED -->|API 5000| BW2

  %% Der Load Balancer leitet den Datenverkehr an BunkerWeb weiter
  LB -->|HTTP/HTTPS| BW1
  LB -->|HTTP/HTTPS| BW2

  %% ---------- Layout-Hilfe (versteckt) ----------
  %% Platziere den Load Balancer unter der gesamten PODS-Gruppe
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

    Die Whitelist und das Token sind die Schutzschichten, die jeder Cluster erhält. Wenn Ihre CNI `NetworkPolicy` durchsetzt, schließen Sie zusätzlich Port 5000 für alle außer den aufrufenden Pods und lassen die bereitgestellten Ports offen. Der untenstehende Sidecar-Pod wird über das `app: nginx-bw`-Label seines Deployments ausgewählt, nicht über die Annotation `bunkerweb.io/INSTANCE`; passen Sie den Selektor an das Label Ihres eigenen Deployments an. Erlauben Sie nur dem Scheduler und der Web-UI, die API aufzurufen; wenn Sie zusätzlich den API-Dienst betreiben, ergänzen Sie das `app`-Label seiner eigenen Pods, da dieses Beispiel keines definiert. Port 9113 bleibt offen, weil der Sidecar oben dort Metriken bereitstellt. Die Regel deckt die gesamte interne API ab, einschließlich der Plugin-Routen, da sie denselben `bwapi`-Server nutzen, dessen Access-Phase zuerst das Token prüft. Port 5443 ist für `API_LISTEN_HTTPS` vorgesehen, und 5000 bleibt dabei offen: das API-Zertifikat erreicht den Worker über den Cache-Push per HTTP-API, und NGINX aktiviert den TLS-Listener erst, wenn diese Datei angekommen ist.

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

#### Vollständige YAML-Dateien

Anstatt das Helm-Chart zu verwenden, können Sie auch die YAML-Vorlagen im Ordner [misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) des GitHub-Repositorys verwenden. Bitte beachten Sie, dass wir dringend empfehlen, stattdessen das Helm-Chart zu verwenden.

!!! warning "DNS_RESOLVERS muss den DNS-Service des Clusters benennen"

    Geben Sie `DNS_RESOLVERS` den DNS-Service des Clusters an, dessen ClusterIP für die Lebensdauer des Service stabil bleibt, und niemals eine Pod-IP. nginx löst diesen Wert genau einmal auf, beim Parsen seiner Konfiguration, und verwendet die erhaltene Adresse bis zum nächsten Reload weiter: Etwas Pod-Bezogenes funktioniert also nur so lange, bis diese Pods umziehen, und ein rollierender Neustart von CoreDNS lässt danach jede Auflösung in einen Timeout laufen. Auf einem Standard-Cluster ist dieser Service `kube-dns.kube-system.svc.cluster.local`, auch wenn CoreDNS die Implementierung dahinter ist.

### Ingress-Ressourcen

Sobald der BunkerWeb-Kubernetes-Stack erfolgreich eingerichtet und betriebsbereit ist (weitere Informationen finden Sie in den Autoconf-Protokollen), können Sie mit der Bereitstellung von Webanwendungen im Cluster fortfahren und Ihre Ingress-Ressource deklarieren.

Es ist wichtig zu beachten, dass die BunkerWeb-Einstellungen als Annotationen für die Ingress-Ressource angegeben werden müssen. Für den Domain-Teil verwenden Sie bitte den speziellen Wert **`bunkerweb.io`**. Durch das Einfügen der entsprechenden Annotationen können Sie BunkerWeb entsprechend für die Ingress-Ressource konfigurieren.

!!! tip "Störende Annotationen ignorieren"
    Wenn einige Annotationen autoconf nicht beeinflussen sollen, setzen Sie `KUBERNETES_IGNORE_ANNOTATIONS` auf dem Controller-Deployment. Geben Sie eine durch Leerzeichen oder Kommas getrennte Liste von Annotationsschlüsseln an (zum Beispiel `bunkerweb.io/EXTRA_FOO`) oder nur das Suffix (`EXTRA_FOO`). Übereinstimmende Annotationen werden aus den vom Ingress abgeleiteten Einstellungen entfernt, und Pods, die sie tragen, werden bei der Instanzerkennung vollständig übersprungen.

!!! info "TLS-Unterstützung"
    Der BunkerWeb-Ingress-Controller unterstützt vollständig benutzerdefinierte HTTPS-Zertifikate unter Verwendung der TLS-Spezifikation, wie im Beispiel gezeigt. Die Konfiguration von Lösungen wie `cert-manager` zur automatischen Generierung von TLS-Secrets liegt außerhalb des Geltungsbereichs dieser Dokumentation.

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: my-ingress
  annotations:
    # Wird auf alle Hosts in diesem Ingress angewendet
    bunkerweb.io/MY_SETTING: "value"
    # Wird nur auf den Host www.example.com angewendet
    bunkerweb.io/www.example.com_MY_SETTING: "value"
spec:
  # TLS ist optional, Sie können beispielsweise auch das integrierte Let's Encrypt verwenden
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

### Gateway-Ressourcen

Wenn der Gateway-API-Modus aktiviert ist, können Sie `Gateway`-, `HTTPRoute`-, `GRPCRoute`-, `TLSRoute`-, `TCPRoute`- und `UDPRoute`-Ressourcen deklarieren.
BunkerWeb-Einstellungen werden als `bunkerweb.io/<SETTING>`-Annotationen an der `HTTPRoute`/`GRPCRoute` angegeben; um eine Einstellung
auf einen Host zu begrenzen, verwenden Sie `bunkerweb.io/<hostname>_<SETTING>`. Das Feld `hostnames` steuert die Servernamen. Für `TCPRoute`/`UDPRoute` (und `TLSRoute` ohne `hostnames`) erzeugt BunkerWeb einen Servernamen wie `<route>.<namespace>.<protocol>`. Siehe [Gateway-Klasse](#gateway-class).
Annotationen auf dem `Gateway` gelten für alle daran angehängten Routen, während Annotationen auf einer `HTTPRoute`/`GRPCRoute` nur für diese Route gelten.
Sie können Gateway-Annotationen weiterhin auf einen bestimmten Servernamen einschränken, indem Sie `bunkerweb.io/<hostname>_<SETTING>` verwenden; sie werden nur angewendet, wenn diese Route bzw. dieser Servername existiert.

#### Unterstützte Ressourcen

- Ressourcen: `HTTPRoute`, `GRPCRoute` (experimentell), `TLSRoute`, `TCPRoute` und `UDPRoute`.
- Regeln: Für `TLSRoute`, `TCPRoute` und `UDPRoute` wird nur die erste Regel verwendet.
- Backends: nur `Service`, erste `backendRef` pro Regel.

#### Protokolle und TLS

- Listener-Protokolle: `HTTP`/`HTTPS` für `HTTPRoute` und `GRPCRoute`, `TLS` für `TLSRoute`, `TCP` für `TCPRoute` und `UDP` für `UDPRoute`.
- TLS: Zertifikate über Listener-`certificateRefs` mit `HTTPS` oder `TLS` + `mode: Terminate` (Passthrough wird für die Terminierung nicht unterstützt). `TLSRoute` läuft im Stream-Modus.

!!! tip "Servername für Stream-Routen"
    Für `TLSRoute`, `TCPRoute` und `UDPRoute` können Sie den generierten Servernamen überschreiben, indem Sie `bunkerweb.io/SERVER_NAME` an der Route setzen.

!!! note "Experimental Channel für erweiterte Routen"
    Wenn Sie `GRPCRoute`, `TLSRoute`, `TCPRoute` oder `UDPRoute` verwenden möchten, installieren Sie die Experimental-Channel-CRDs: https://gateway-api.sigs.k8s.io/guides/getting-started/#install-experimental-channel

!!! info "TLS-Unterstützung"
    Die TLS-Terminierung erfolgt über die `Gateway`-Listener und deren `certificateRefs` (TLS-Secrets) für `HTTPRoute` mit `HTTPS` oder `TLS` + `mode: Terminate`. `TLSRoute` läuft im Stream-Modus.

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
    # Wird auf alle Hostnames in dieser Route angewendet
    bunkerweb.io/MY_SETTING: "value"
    # Wird nur auf den Host www.example.com angewendet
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

Ab Version `1.6.0` unterstützen die Autoconf-Stacks von BunkerWeb Namespaces. Mit dieser Funktion können Sie mehrere Cluster von BunkerWeb-Instanzen und -Diensten auf demselben Kubernetes-Cluster verwalten. Um Namespaces zu nutzen, setzen Sie einfach das Metadatenfeld `namespace` auf Ihre BunkerWeb-Instanzen und -Dienste. Hier ist ein Beispiel:

```yaml
apiVersion: apps/v1
kind: DaemonSet
metadata:
  name: bunkerweb
  namespace: my-namespace # Setzen Sie den Namespace für die BunkerWeb-Instanz
...
```

!!! info "Namespace-Verhalten"

    Standardmäßig lauschen alle Autoconf-Stacks auf alle Namespaces. Wenn Sie einen Stack auf bestimmte Namespaces beschränken möchten, können Sie die Umgebungsvariable `NAMESPACES` im `bunkerweb-controller`-Deployment setzen:

    ```yaml
    ...
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: bunkerweb-controller
      namespace: my-namespace # Setzen Sie den Namespace für den Controller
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
                  value: "my-namespace my-other-namespace" # Lauschen Sie nur auf diese Namespaces
                ...
    ...
    ```

    Beachten Sie, dass die Umgebungsvariable `NAMESPACES` eine durch Leerzeichen getrennte Liste von Namespaces ist.

!!! warning "Namespace-Spezifikationen"

    Es kann nur **eine Datenbank** und **ein Scheduler** pro Namespace geben. Wenn Sie versuchen, mehrere Datenbanken oder Scheduler im selben Namespace zu erstellen, kommt es zu Konfigurationskonflikten.

    Der Scheduler benötigt die `NAMESPACE`-Annotation nicht, um ordnungsgemäß zu funktionieren. Er benötigt nur die korrekt konfigurierte Einstellung `DATABASE_URI`, damit er auf dieselbe Datenbank wie der Autoconf-Dienst zugreifen kann.

### Ingress-Klasse

Bei der Installation mit den offiziellen Methoden in der Dokumentation wird BunkerWeb mit der folgenden `IngressClass`-Definition geliefert:

```yaml
apiVersion: networking.k8s.io/v1
kind: IngressClass
metadata:
  name: bunkerweb
spec:
  controller: bunkerweb.io/ingress-controller
```

Um die vom Ingress-Controller überwachten `Ingress`-Ressourcen einzuschränken, können Sie die Umgebungsvariable `KUBERNETES_INGRESS_CLASS` auf den Wert `bunkerweb` setzen. Dann können Sie die Direktive `ingressClassName` in Ihren `Ingress`-Definitionen nutzen:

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

Wenn `KUBERNETES_INGRESS_CLASS` nicht gesetzt ist, setzen Sie `KUBERNETES_SKIP_FOREIGN_CLASSES=yes`, um Ingresses, die einem anderen Controller gehören, in Ruhe zu lassen, statt alle zu bedienen. Ein Ingress wird verarbeitet, wenn er keine Klasse hat, wenn seine Klasse ein nicht existierendes `IngressClass`-Objekt benennt, oder wenn der `spec.controller` dieses Objekts mit `KUBERNETES_INGRESS_CONTROLLER` übereinstimmt; er wird übersprungen, wenn das Objekt existiert und auf einen anderen Controller zeigt. Die veraltete Annotation `kubernetes.io/ingress.class` wird genauso gelesen, wenn `ingressClassName` nicht gesetzt ist. Dies erfordert `get`/`list`/`watch` auf `ingressclasses`; ohne dieses RBAC protokolliert der Controller eine einzige Warnung und verarbeitet jeden Ingress, als wäre die Einstellung `no`. Das Aktivieren kann dazu führen, dass ein Ingress mit veralteter Klasse (zum Beispiel eine verbliebene `IngressClass` `nginx` nach dem Entfernen von ingress-nginx) nicht mehr bedient wird: setzen Sie `ingressClassName: bunkerweb` darauf, oder löschen Sie die veraltete `IngressClass`.

### Gateway-Klasse {#gateway-class}

Bei Verwendung der Gateway API erwartet BunkerWeb eine `GatewayClass`, die auf den Controller verweist:

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: GatewayClass
metadata:
  name: bunkerweb
spec:
  controllerName: bunkerweb.io/gateway-controller
```

Um einzuschränken, welche `Gateway`-Ressourcen überwacht werden, setzen Sie `KUBERNETES_GATEWAY_CLASS` (z. B. `bunkerweb`)
und verwenden den passenden `gatewayClassName` in Ihren `Gateway`-Ressourcen:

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

Die gleichen `KUBERNETES_SKIP_FOREIGN_CLASSES`-Regeln gelten für Gateways: Wenn `KUBERNETES_GATEWAY_CLASS` nicht gesetzt ist, wird ein Gateway übersprungen, wenn sein `gatewayClassName` eine `GatewayClass` benennt, deren `spec.controllerName` nicht `KUBERNETES_GATEWAY_CONTROLLER` ist. Ohne `get`/`list`/`watch` auf `gatewayclasses` protokolliert der Controller eine einzige Warnung und verarbeitet jedes Gateway.

BunkerWeb schreibt außerdem den Status der `GatewayClass`-, `Gateway`- und Route-Ressourcen, die es verwaltet (`Accepted`, `Programmed`, Listener und Route-Parents), sodass Werkzeuge wie `kubectl wait` und Argo CD sie als bereit erkennen. Installationen ohne das Helm-Chart müssen `get`, `list` und `watch` auf `gatewayclasses` sowie `patch` auf die `status`-Subressource von `gateways`, `gatewayclasses` und den Route-Arten (`httproutes`, `grpcroutes`, `tlsroutes`, `tcproutes`, `udproutes`) gewähren. Ohne diese Rechte wendet der Controller die Konfiguration weiterhin an, protokolliert eine Warnung und schreibt keinen Status.

### Benutzerdefinierter Domainname

Wenn Sie für Ihren Kubernetes-Cluster einen benutzerdefinierten Domainnamen anstelle des standardmäßigen `kubernetes.local` verwenden, können Sie den Wert über die Umgebungsvariable `KUBERNETES_DOMAIN_NAME` auf dem Scheduler-Container festlegen.

### Verwendung mit einem vorhandenen Ingress-Controller

!!! info "Beibehaltung des vorhandenen Ingress-Controllers und von BunkerWeb"

    Dies ist ein Anwendungsfall, bei dem Sie einen vorhandenen Ingress-Controller wie den Nginx-Controller beibehalten möchten. Der typische Datenfluss wird sein: Load Balancer => Ingress Controller => BunkerWeb => Anwendung.

#### Nginx-Ingress-Controller-Installation

Installieren Sie das Nginx-Ingress-Helm-Repo:

```bash
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update
```

Installieren Sie den Nginx-Ingress-Controller mit Standardwerten (funktioniert möglicherweise nicht auf Ihrem eigenen Cluster sofort, bitte überprüfen Sie die [Dokumentation](https://kubernetes.github.io/ingress-nginx/)):

```bash
helm install --namespace nginx --create-namespace nginx ingress-nginx/ingress-nginx
```

Extrahieren Sie die IP-Adresse des LB:

```bash
kubectl get svc nginx-ingress-nginx-controller -n nginx -o jsonpath='{.status.loadBalancer.ingress[0].ip}'
```

Richten Sie DNS-Einträge auf die IP-Adresse des LB ein (z. B. `bunkerweb`-Subdomain für die BW-UI und `myapp` für die Anwendung):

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

**BunkerWeb-Installation**

Installieren Sie das BunkerWeb-Helm-Repo:

```bash
helm repo add bunkerweb https://repo.bunkerweb.io/charts
helm repo update
```

Erstellen Sie die Datei `values.yaml`:

```yaml
# Hier richten wir die Werte ein, die für die Einrichtung von BunkerWeb hinter einem vorhandenen Ingress-Controller erforderlich sind
# Datenfluss mit BW: LB => vorhandener Ingress Controller => BunkerWeb => Dienst
# Datenfluss ohne BW: LB => vorhandener Ingress Controller => Dienst

# Globale Einstellungen
settings:
  misc:
    # Ersetzen Sie dies durch Ihren DNS-Resolver
    # um ihn zu erhalten: kubectl exec in einem zufälligen Pod, dann cat /etc/resolv.conf
    # wenn Sie eine IP als Nameserver haben, führen Sie eine umgekehrte DNS-Suche durch: nslookup <IP>
    # meistens ist es kube-dns.kube-system.svc.cluster.local, der Service, hinter dem
    # CoreDNS auf einem Standard-Cluster steht
    dnsResolvers: "kube-dns.kube-system.svc.cluster.local"
  kubernetes:
    # Wir berücksichtigen nur Ingress-Ressourcen mit ingressClass bunkerweb, um Konflikte mit dem vorhandenen Ingress-Controller zu vermeiden
    ingressClass: "bunkerweb"
    # Optional: Sie können Namespace(s) auswählen, in denen BunkerWeb auf Ingress/ConfigMap-Änderungen lauschen wird
    # Standard (leerer Wert) sind alle Namespaces
    namespaces: ""

# Überschreiben Sie den Diensttyp bunkerweb-external auf ClusterIP
# Da wir ihn nicht nach außen verfügbar machen müssen
# Wir werden den vorhandenen Ingress-Controller verwenden, um den Datenverkehr an BunkerWeb weiterzuleiten
service:
  type: ClusterIP

# BunkerWeb-Einstellungen
bunkerweb:
  tag: 1.6.21~rc1

# Scheduler-Einstellungen
scheduler:
  tag: 1.6.21~rc1
  extraEnvs:
    # Aktivieren Sie das Real-IP-Modul, um die echte IP der Clients zu erhalten
    - name: USE_REAL_IP
      value: "yes"

# Controller-Einstellungen
controller:
  tag: 1.6.21~rc1

# UI-Einstellungen
ui:
  tag: 1.6.21~rc1
```

Installieren Sie BunkerWeb mit benutzerdefinierten Werten:

```bash
helm install --namespace bunkerweb --create-namespace -f values.yaml bunkerweb bunkerweb/bunkerweb
```

Überprüfen Sie die Protokolle und warten Sie, bis alles bereit ist.

**Web-UI-Installation**

Richten Sie den folgenden Ingress ein (vorausgesetzt, der Nginx-Controller ist installiert):

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: ui-bunkerweb
  # Ersetzen Sie dies bei Bedarf durch Ihren Namespace von BW
  namespace: bunkerweb
  annotations:
    # HTTPS ist für die Web-UI obligatorisch, auch wenn der Datenverkehr intern ist
    nginx.ingress.kubernetes.io/backend-protocol: "HTTPS"
    # Wir müssen SNI setzen, damit BW den richtigen vhost bedienen kann
    # Ersetzen Sie dies durch Ihre Domain
    nginx.ingress.kubernetes.io/proxy-ssl-name: "bunkerweb.example.com"
    nginx.ingress.kubernetes.io/proxy-ssl-server-name: "on"
spec:
  # Wird nur vom Nginx-Controller und nicht von BW bedient
  ingressClassName: nginx
  # Entkommentieren und bearbeiten, wenn Sie Ihr eigenes Zertifikat verwenden möchten
  # tls:
  # - hosts:
  #   - bunkerweb.example.com
  #   secretName: tls-secret
  rules:
  # Ersetzen Sie dies durch Ihre Domain
  - host: bunkerweb.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            # Erstellt vom Helm-Chart
            name: bunkerweb-ui
            port:
              # Die Verwendung des HTTPS-Ports ist für die UI obligatorisch
              number: 443
```

Und Sie können nun zum Einrichtungsassistenten gehen, indem Sie zu `https://bunkerweb.example.com/setup` navigieren. Solange kein Administrator existiert, kann jeder, der `/setup` erreicht, dieses Konto anlegen: siehe [Einrichtungsassistenten absichern](quickstart-guide.md#protect-the-setup-wizard).

**Schutz einer bestehenden Anwendung**

**Zuerst müssen Sie zu den Globalen Einstellungen gehen, das SSL-Plugin auswählen und dann die automatische Weiterleitung von HTTP zu HTTPS deaktivieren. Bitte beachten Sie, dass Sie dies nur einmal tun müssen.**

Nehmen wir an, Sie haben eine Anwendung im Namespace `myapp`, die über den Dienst `myapp-service` auf Port `5000` zugänglich ist.

Sie müssen einen neuen Dienst in der Web-UI hinzufügen und die erforderlichen Informationen ausfüllen:

- Servername: die öffentlich zugängliche Domain Ihrer Anwendung (z. B. `myapp.example.com`)
- SSL/TLS: Ihr Ingress-Controller kümmert sich um diesen Teil, also aktivieren Sie es nicht auf BunkerWeb, da der Datenverkehr innerhalb des Clusters intern ist
- Reverse-Proxy-Host: die vollständige URL Ihrer Anwendung innerhalb des Clusters (z. B. `http://myapp-service.myapp.svc.cluster.local:5000`)

Sobald der neue Dienst hinzugefügt wurde, können Sie nun eine Ingress-Ressource für diesen Dienst deklarieren und ihn an den BunkerWeb-Dienst auf dem HTTP-Port weiterleiten:

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: myapp
  # Ersetzen Sie dies bei Bedarf durch Ihren Namespace von BW
  namespace: bunkerweb
spec:
  # Wird nur vom Nginx-Controller und nicht von BW bedient
  ingressClassName: nginx
  # Entkommentieren und bearbeiten, wenn Sie Ihr eigenes Zertifikat verwenden möchten
  # tls:
  # - hosts:
  #   - myapp.example.com
  #   secretName: tls-secret
  rules:
  # Ersetzen Sie dies durch Ihre Domain
  - host: myapp.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            # Erstellt vom Helm-Chart
            name: bunkerweb-external
            port:
              number: 80
```

Sie können `http(s)://myapp.example.com` besuchen, das jetzt mit BunkerWeb geschützt ist 🛡️


### Migration vom nginx Ingress Controller {#migrate-from-nginx-ingress-controller}

#### Einführung

Dieser praktische Leitfaden führt Sie durch die Migration Ihrer **NGINX Ingress**-Ressourcen zu **BunkerWeb**. Er konzentriert sich auf die Konvertierung Ihrer vorhandenen Kubernetes-Manifeste mit Anwendungsbeispielen.

**Voraussetzungen**: BunkerWeb muss in Ihrem Cluster installiert sein (siehe [Installationsmethoden](#kubernetes-installation)).

#### Migrationsstrategie

Empfohlener Ansatz: _Koexistenz_

1. **Installieren Sie BunkerWeb parallel** zu NGINX Ingress
2. **Duplizieren Sie Ihren Ingress** mit der `bunkerweb`-Klasse
3. **Testen** Sie mit der BunkerWeb-LoadBalancer-IP
4. **Wechseln Sie das DNS** nach erfolgreicher Validierung
5. **Löschen** Sie die alten NGINX-Ingress-Ressourcen

#### Migrations-Workflow

```bash
# 1. Sichern Sie Ihren aktuellen Ingress
kubectl get ingress --all-namespaces -o yaml > nginx-ingress-backup.yaml

# 2. Konvertieren und erstellen Sie den neuen BunkerWeb-Ingress
kubectl apply -f bunkerweb-ingress.yaml

# 3. Testen Sie mit der BunkerWeb-IP
BUNKERWEB_IP=$(kubectl get svc -n bunkerweb bunkerweb-external -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
curl -H "Host: ihre-domain.com" http://$BUNKERWEB_IP

# 4. Nach der Validierung DNS umstellen und alten löschen
kubectl delete ingress <alter-ingress> -n <namespace>
```

---

#### Beispiel 1: Standard Ingress

##### Szenario

Eine einfache Webanwendung mit automatischem HTTPS über cert-manager.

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
        # BunkerWeb automatisches Let's Encrypt (Alternative zu cert-manager)
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # ODER cert-manager beibehalten (AUTO_LETS_ENCRYPT oben auskommentieren)
        # cert-manager.io/cluster-issuer: "letsencrypt-prod"
    spec:
      ingressClassName: bunkerweb  # Hauptänderung: Ingress-Klasse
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

##### Hauptunterschiede

| Aspekt          | NGINX                                    | BunkerWeb                                    |
| --------------- | ---------------------------------------- | -------------------------------------------- |
| Ingress-Klasse  | `kubernetes.io/ingress.class` Annotation | `ingressClassName` Feld                      |
| SSL-Zertifikate | cert-manager erforderlich                | cert-manager ODER integriertes Let's Encrypt |
| Sicherheit      | Standardmäßig keine                      | WAF standardmäßig aktiviert                  |

---

#### Beispiel 2: Ingress mit Annotationen

##### Szenario

REST-API mit Rate Limiting, CORS, HTTPS-Weiterleitung und Timeout-Konfiguration.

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

        # HTTPS-Weiterleitung
        nginx.ingress.kubernetes.io/ssl-redirect: "true"
        nginx.ingress.kubernetes.io/force-ssl-redirect: "true"

        # CORS
        nginx.ingress.kubernetes.io/enable-cors: "true"
        nginx.ingress.kubernetes.io/cors-allow-origin: "https://app.example.com,https://admin.example.com"
        nginx.ingress.kubernetes.io/cors-allow-methods: "GET, POST, PUT, DELETE, OPTIONS"
        nginx.ingress.kubernetes.io/cors-allow-credentials: "true"

        # Rate Limiting
        nginx.ingress.kubernetes.io/limit-rps: "20"
        nginx.ingress.kubernetes.io/limit-burst-multiplier: "5"

        # Timeouts und Größe
        nginx.ingress.kubernetes.io/proxy-connect-timeout: "10"
        nginx.ingress.kubernetes.io/proxy-send-timeout: "60"
        nginx.ingress.kubernetes.io/proxy-read-timeout: "60"
        nginx.ingress.kubernetes.io/proxy-body-size: "20m"

        # Header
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
        # Automatisches SSL
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # HTTPS-Weiterleitung
        bunkerweb.io/REDIRECT_HTTP_TO_HTTPS: "yes"

        # CORS
        bunkerweb.io/USE_CORS: "yes"
        bunkerweb.io/CORS_ALLOW_ORIGIN: "^https://(app|admin).example.com$"
        bunkerweb.io/CORS_ALLOW_METHODS: "GET, POST, PUT, DELETE, OPTIONS"
        bunkerweb.io/CORS_ALLOW_CREDENTIALS: "yes"

        # Rate Limiting
        bunkerweb.io/USE_LIMIT_REQ: "yes"
        bunkerweb.io/LIMIT_REQ_URL: "/"
        bunkerweb.io/LIMIT_REQ_RATE: "20r/s"

        # Timeouts
        bunkerweb.io/REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
        bunkerweb.io/REVERSE_PROXY_SEND_TIMEOUT: "60s"
        bunkerweb.io/REVERSE_PROXY_READ_TIMEOUT: "60s"

        # Maximale Body-Größe
        bunkerweb.io/MAX_CLIENT_SIZE: "20m"

        # Benutzerdefinierte Header
        bunkerweb.io/CUSTOM_HEADER: "X-API-Version: v1"

        # Zusätzliche Sicherheit (BunkerWeb-Bonus)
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

##### Annotation-Konvertierung

| Funktion                  | NGINX Ingress                         | BunkerWeb Ingress                                                               |
| ------------------------- | ------------------------------------- | ------------------------------------------------------------------------------- |
| HTTPS-Weiterleitung       | `ssl-redirect: "true"`                | `REDIRECT_HTTP_TO_HTTPS: "yes"`                                                 |
| CORS aktivieren           | `enable-cors: "true"`                 | `USE_CORS: "yes"`                                                               |
| CORS-Origins              | `cors-allow-origin: "https://..."`    | `CORS_ALLOW_ORIGIN: "^https://..."` (PCRE-RegEx oder `*` oder `self`)           |
| CORS-Methoden             | `cors-allow-methods: "GET, POST"`     | `CORS_ALLOW_METHODS: "GET, POST"`                                               |
| Rate Limiting             | `limit-rps: "20"`                     | `USE_LIMIT_REQ: "yes"` + `LIMIT_REQ_URL: "/"` + `LIMIT_REQ_RATE: "20r/s"`       |
| Timeouts                  | `proxy-*-timeout: "60"`               | `REVERSE_PROXY_*_TIMEOUT: "60s"`                                                |
| Body-Größe                | `proxy-body-size: "20m"`              | `MAX_CLIENT_SIZE: "20m"`                                                        |
| Benutzerdefinierte Header | `proxy-set-headers: "custom-headers"` | `CUSTOM_HEADER: "Header-Name: value"` (mehrere Annotationen für mehrere Header) |
| Sicherheit                | N/A                                   | `USE_MODSECURITY: "yes"` + `USE_BAD_BEHAVIOR: "yes"`                            |

---

#### Beispiel 3: Ingress mit benutzerdefinierter NGINX-Konfiguration

##### Szenario

Anwendung mit benutzerdefinierten NGINX-Regeln über `configuration-snippet`: komplexe Rewrite-Regeln, Authentifizierung, spezielle Header.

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

        # Basisauthentifizierung
        nginx.ingress.kubernetes.io/auth-type: basic
        nginx.ingress.kubernetes.io/auth-secret: basic-auth
        nginx.ingress.kubernetes.io/auth-realm: "Authentication Required"

        # IP-Whitelist
        nginx.ingress.kubernetes.io/whitelist-source-range: "10.0.0.0/8,172.16.0.0/12"

        # Benutzerdefinierte Konfiguration via Snippet
        nginx.ingress.kubernetes.io/configuration-snippet: |
          # Benutzerdefiniertes Rewrite
          rewrite ^/old-path/(.*)$ /new-path/$1 permanent;

          # Bedingte Header
          if ($request_uri ~* ^/api/) {
            add_header X-API-Gateway "true";
          }

          # Blockiere bestimmte User Agents
          if ($http_user_agent ~* (bot|crawler|spider)) {
            return 403;
          }

          # Cache für Assets
          location ~* \.(jpg|jpeg|png|gif|ico|css|js)$ {
            expires 7d;
            add_header Cache-Control "public, immutable";
          }

          # Gleichzeitige Verbindungslimits
          limit_conn addr 10;

          # Proxy zu externem Dienst für einen Pfad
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
    # ConfigMap für Authentifizierung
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

    <!-- ###### Option A: Verwendung nativer BunkerWeb-Funktionen -->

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

        # Basisauthentifizierung (nativ BunkerWeb)
        bunkerweb.io/USE_AUTH_BASIC: "yes"
        bunkerweb.io/AUTH_BASIC_LOCATION: "sitewide" # Oder "/secure" oder "^~ /admin/"
        bunkerweb.io/AUTH_BASIC_USER: "user"
        bunkerweb.io/AUTH_BASIC_PASSWORD: "password"  # Oder ein Secret verwenden
        bunkerweb.io/AUTH_BASIC_USER_1: "user1"
        bunkerweb.io/AUTH_BASIC_PASSWORD_1: "otherpassword"  # Oder ein Secret verwenden
        bunkerweb.io/AUTH_BASIC_TEXT: "Authentication Required"

        # IP-Whitelist (nativ BunkerWeb)
        bunkerweb.io/WHITELIST_IP: "10.0.0.0/8 172.16.0.0/12"

        # User-Agent-Blockierung (nativ BunkerWeb)
        bunkerweb.io/USE_BAD_BEHAVIOR: "yes"
        bunkerweb.io/BLACKLIST_USER_AGENT: "bot crawler spider" # Oder PCRE-RegEx

        # Cache (nativ BunkerWeb)
        bunkerweb.io/USE_CLIENT_CACHE: "yes"
        bunkerweb.io/CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|css|js|otf|ttf|eot|woff|woff2"
        bunkerweb.io/CLIENT_CACHE_CONTROL: "public, max-age=15552000" # Wert für den Cache-Control-HTTP-Header
        bunkerweb.io/CLIENT_CACHE_ETAG: "yes" # ETag-Header aktivieren

        # Verbindungslimit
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

=== "BunkerWeb Ingress mit ConfigMap"

    <!-- ###### Option B: Verwendung von ConfigMaps für benutzerdefinierte Konfiguration -->

    Für Regeln ohne direkte Entsprechung (komplexe Rewrites, externer Proxy) verwenden Sie eine ConfigMap:

    ```yaml title="bunkerweb-ingress-configmap.yaml"
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: custom-app-ingress
      namespace: production
      annotations:
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # Native Funktionen
        bunkerweb.io/USE_AUTH_BASIC: "yes"
        bunkerweb.io/AUTH_BASIC_LOCATION: "sitewide" # Oder "/secure" oder "^~ /admin/"
        bunkerweb.io/AUTH_BASIC_USER: "user"
        bunkerweb.io/AUTH_BASIC_PASSWORD: "password"  # Oder ein Secret verwenden
        bunkerweb.io/AUTH_BASIC_USER_1: "user1"
        bunkerweb.io/AUTH_BASIC_PASSWORD_1: "otherpassword"  # Oder ein Secret verwenden
        bunkerweb.io/AUTH_BASIC_TEXT: "Authentication Required"

        bunkerweb.io/WHITELIST_IP: "10.0.0.0/8 172.16.0.0/12"

        bunkerweb.io/USE_BAD_BEHAVIOR: "yes"

        bunkerweb.io/BLACKLIST_USER_AGENT: "bot crawler spider" # Oder PCRE-RegEx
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
    # ConfigMap für benutzerdefinierte NGINX-Konfiguration
    apiVersion: v1
    kind: ConfigMap
    metadata:
      name: custom-app-nginx-config
      namespace: production
      annotations:
        # Kennzeichnen, dass dies eine HTTP-Konfiguration für diese Site ist
        bunkerweb.io/CONFIG_TYPE: "http"
        bunkerweb.io/CONFIG_SITE: "custom-app.example.com"
    data:
      custom-rules.conf: |
        # Benutzerdefiniertes Rewrite
        rewrite ^/old-path/(.*)$ /new-path/$1 permanent;

        # Bedingte Header für APIs
        location ^~ /api/ {
          add_header X-API-Gateway "true";
          proxy_pass http://custom-app-service.production.svc.cluster.local;
        }

        # Cache für statische Assets
        location ~* \.(jpg|jpeg|png|gif|ico|css|js)$ {
          expires 7d;
          add_header Cache-Control "public, immutable";
          proxy_pass http://custom-app-service.production.svc.cluster.local;
        }

        # Proxy zu externem Dienst
        location /external-api {
          proxy_pass https://external-service.com;
          proxy_set_header Host external-service.com;
          proxy_ssl_server_name on;
        }
    ```

##### Vergleich: Native Funktionen vs. ConfigMap

| NGINX-Regel                    | BunkerWeb-Ansatz                            |
| ------------------------------ | ------------------------------------------- |
| `auth-type: basic`             | ✅ Native Annotation: `USE_AUTH_BASIC`       |
| `whitelist-source-range`       | ✅ Native Annotation: `WHITELIST_IP`         |
| `if ($http_user_agent ~*)`     | ✅ Native Annotation: `BLACKLIST_USER_AGENT` |
| `expires 7d` für Cache         | ✅ Native Annotation: `USE_CLIENT_CACHE`     |
| `limit_conn addr 10`           | ✅ Native Annotation: `USE_LIMIT_CONN`       |
| Komplexes `rewrite`            | ⚠️ ConfigMap: `CONFIG_TYPE: http`            |
| Benutzerdefiniertes `location` | ⚠️ ConfigMap: `CONFIG_TYPE: http`            |
| Externes `proxy_pass`          | ⚠️ ConfigMap: `CONFIG_TYPE: http`            |

## Swarm

<figure markdown>
  ![Übersicht](assets/img/integration-swarm.svg){ align=center, width="600" }
  <figcaption>Docker Swarm-Integration</figcaption>
</figure>

!!! warning "Veraltet"
    Die Swarm-Integration ist veraltet und wird in einer zukünftigen Version entfernt. Bitte erwägen Sie stattdessen die Verwendung der [Kubernetes-Integration](#kubernetes).

!!! tip "PRO-Unterstützung"
    **Wenn Sie Swarm-Unterstützung benötigen**, kontaktieren Sie uns bitte unter [contact@bunkerity.com](mailto:contact@bunkerity.com) oder über das [Kontaktformular](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc).

!!! info "Docker Autoconf"
    Die Swarm-Integration ähnelt der Docker Autoconf-Integration (jedoch mit Diensten anstelle von Containern). Bitte lesen Sie bei Bedarf zuerst den [Docker Autoconf-Integrationsabschnitt](#docker-autoconf).

Um die automatische Konfiguration von BunkerWeb-Instanzen zu ermöglichen, benötigt der **autoconf**-Dienst Zugriff auf die Docker-API. Dieser Dienst lauscht auf Docker Swarm-Ereignisse wie die Erstellung oder Löschung von Diensten und konfiguriert die **BunkerWeb-Instanzen** nahtlos in Echtzeit ohne Ausfallzeiten. Er überwacht auch andere Swarm-Objekte wie [Konfigurationen](https://docs.docker.com/engine/swarm/configs/) für benutzerdefinierte Konfigurationen.

Ähnlich wie bei der [Docker Autoconf-Integration](#docker-autoconf) wird die Konfiguration für Webdienste über Labels definiert, die mit dem Präfix **bunkerweb** beginnen.

Für eine optimale Einrichtung wird empfohlen, den **BunkerWeb-Dienst** als ***globalen Dienst*** auf allen Knoten zu planen, während die **autoconf-, Scheduler- und Docker-API-Proxy-Dienste** als ***einzeln replizierte Dienste*** geplant werden sollten. Bitte beachten Sie, dass der Docker-API-Proxy-Dienst auf einem Manager-Knoten geplant werden muss, es sei denn, Sie konfigurieren ihn für die Verwendung einer Remote-API (was in der Dokumentation nicht behandelt wird).

Da mehrere Instanzen von BunkerWeb ausgeführt werden, muss ein gemeinsamer Datenspeicher implementiert als [Redis](https://redis.io/)- oder [Valkey](https://valkey.io/)-Dienst erstellt werden. Diese Instanzen nutzen den Redis/Valkey-Dienst, um Daten zu cachen und zu teilen. Weitere Details zu den Redis/Valkey-Einstellungen finden Sie [hier](features.md#redis).

Was das Datenbank-Volume betrifft, so gibt die Dokumentation keinen spezifischen Ansatz vor. Die Wahl eines freigegebenen Ordners oder eines bestimmten Treibers für das Datenbank-Volume hängt von Ihrem einzigartigen Anwendungsfall ab und bleibt dem Leser als Übung überlassen.

!!! info "Datenbank-Backend"
    Bitte beachten Sie, dass unsere Anweisungen davon ausgehen, dass Sie MariaDB als Standard-Datenbank-Backend verwenden, wie durch die Einstellung `DATABASE_URI` konfiguriert. Wir verstehen jedoch, dass Sie möglicherweise alternative Backends für Ihre Docker-Integration bevorzugen. In diesem Fall können Sie sicher sein, dass auch andere Datenbank-Backends möglich sind. Weitere Informationen finden Sie in den docker-compose-Dateien im Ordner [misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) des Repositorys.

    Die Einrichtung von geclusterten Datenbank-Backends liegt außerhalb des Geltungsbereichs dieser Dokumentation.

Hier ist die Stack-Vorlage, die Sie mit `docker stack deploy` bereitstellen können:

```yaml
x-bw-env: &bw-env
  # Wir verwenden einen Anker, um die Wiederholung derselben Einstellungen für beide Dienste zu vermeiden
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
        - "bunkerweb.INSTANCE=yes" # Obligatorisches Label für den Autoconf-Dienst, um die BunkerWeb-Instanz zu identifizieren

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    environment:
      <<: *bw-env
      BUNKERWEB_INSTANCES: "" # Wir müssen die BunkerWeb-Instanz hier nicht angeben, da sie automatisch vom Autoconf-Dienst erkannt werden
      SERVER_NAME: "" # Der Servername wird mit Dienst-Labels gefüllt
      MULTISITE: "yes" # Obligatorische Einstellung für Autoconf
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Denken Sie daran, ein stärkeres Passwort für die Datenbank festzulegen
      USE_REDIS: "yes"
      REDIS_HOST: "bw-redis"
    volumes:
      - bw-storage:/data # Wird verwendet, um den Cache und andere Daten wie Backups zu persistieren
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
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Denken Sie daran, ein stärkeres Passwort für die Datenbank festzulegen
      DOCKER_HOST: "tcp://bw-docker:2375" # Der Docker-Socket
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
    # Wir setzen die maximal zulässige Paketgröße, um Probleme mit großen Abfragen zu vermeiden
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "changeme" # Denken Sie daran, ein stärkeres Passwort für die Datenbank festzulegen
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

!!! info "Obligatorische Swarm-Einstellung"
    Bitte beachten Sie, dass die Umgebungsvariable `SWARM_MODE: "yes"` bei Verwendung der Swarm-Integration obligatorisch ist.

!!! tip "Beschriftete Dienste überspringen"
    Müssen Sie einen Swarm-Dienst von autoconf ausschließen? Setzen Sie `SWARM_IGNORE_LABELS` auf dem Controller. Geben Sie eine durch Leerzeichen oder Kommas getrennte Liste von Label-Schlüsseln an (z.B. `bunkerweb.SERVER_NAME`) oder Suffixen (`SERVER_NAME`), und jeder Dienst mit diesen Labels wird bei der Erkennung ignoriert.

### Swarm-Dienste

Sobald der BunkerWeb-Swarm-Stack eingerichtet ist und läuft (weitere Informationen finden Sie in den Autoconf- und Scheduler-Protokollen), können Sie Webanwendungen im Cluster bereitstellen und Labels verwenden, um BunkerWeb dynamisch zu konfigurieren:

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

Ab Version `1.6.0` unterstützen die Autoconf-Stacks von BunkerWeb Namespaces. Mit dieser Funktion können Sie mehrere "*Cluster*" von BunkerWeb-Instanzen und -Diensten auf demselben Docker-Host verwalten. Um Namespaces zu nutzen, setzen Sie einfach das `NAMESPACE`-Label auf Ihre Dienste. Hier ist ein Beispiel:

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
        - "bunkerweb.NAMESPACE=my-namespace" # Setzen Sie den Namespace für den Dienst
        - "bunkerweb.MY_SETTING_1=value1"
        - "bunkerweb.MY_SETTING_2=value2"

networks:
  bw-services:
    external: true
    name: bw-services
```

!!! info "Namespace-Verhalten"

    Standardmäßig lauschen alle Autoconf-Stacks auf alle Namespaces. Wenn Sie einen Stack auf bestimmte Namespaces beschränken möchten, können Sie die Umgebungsvariable `NAMESPACES` im `bw-autoconf`-Dienst setzen:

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
            - "bunkerweb.NAMESPACE=my-namespace" # Setzen Sie den Namespace für die BunkerWeb-Instanz
      ...
      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
        environment:
          NAMESPACES: "my-namespace my-other-namespace" # Lauschen Sie nur auf diese Namespaces
          ...
        deploy:
          placement:
            constraints:
              - "node.role == worker"
    ...
    ```

    Beachten Sie, dass die Umgebungsvariable `NAMESPACES` eine durch Leerzeichen getrennte Liste von Namespaces ist.

!!! warning "Namespace-Spezifikationen"

    Es kann nur **eine Datenbank** und **ein Scheduler** pro Namespace geben. Wenn Sie versuchen, mehrere Datenbanken oder Scheduler im selben Namespace zu erstellen, kommt es zu Konfigurationskonflikten.

    Der Scheduler benötigt das `NAMESPACE`-Label nicht, um ordnungsgemäß zu funktionieren. Er benötigt nur die korrekt konfigurierte Einstellung `DATABASE_URI`, damit er auf dieselbe Datenbank wie der Autoconf-Dienst zugreifen kann.

## Terraform

### Einführung

Der Terraform-Provider für BunkerWeb ermöglicht es Ihnen, Ihre BunkerWeb-Instanzen, -Dienste und -Konfigurationen über Infrastructure as Code (IaC) zu verwalten. Dieser Provider interagiert mit der BunkerWeb-API, um die Bereitstellung und Verwaltung Ihrer Sicherheitskonfigurationen zu automatisieren.

### Voraussetzungen

- [Terraform](https://developer.hashicorp.com/terraform/downloads) >= 1.12
- Eine BunkerWeb-Instanz mit aktivierter API
- Ein API-Token oder Basic-Authentication-Anmeldedaten

### Installation

Der Provider ist im [Terraform Registry](https://registry.terraform.io/providers/bunkerity/bunkerweb/latest) verfügbar. Fügen Sie ihn zu Ihrer Terraform-Konfiguration hinzu:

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

### Konfiguration

#### Bearer-Token-Authentifizierung (empfohlen)

```terraform
provider "bunkerweb" {
  api_endpoint = "https://bunkerweb.example.com:8888"
  api_token    = var.bunkerweb_token
}
```

#### Basis-Authentifizierung

```terraform
provider "bunkerweb" {
  api_endpoint = "https://bunkerweb.example.com:8888"
  api_username = var.bunkerweb_username
  api_password = var.bunkerweb_password
}
```

### Verwendungsbeispiele

#### Einen Webdienst erstellen

```terraform
resource "bunkerweb_service" "app" {
  server_name = "app.example.com"

  variables = {
    upstream = "10.0.0.12:8080"
    mode     = "production"
  }
}
```

#### Eine Instanz registrieren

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

#### Eine globale Einstellung konfigurieren

```terraform
resource "bunkerweb_global_config_setting" "retry" {
  key   = "retry_limit"
  value = "10"
}
```

#### Eine IP-Adresse sperren

```terraform
resource "bunkerweb_ban" "suspicious_ip" {
  ip       = "192.0.2.100"
  reason   = "Multiple failed login attempts"
  duration = 3600  # 1 Stunde in Sekunden
}
```

#### Benutzerdefinierte Konfiguration

```terraform
resource "bunkerweb_config" "custom_rules" {
  service_id = "app.example.com"
  type       = "http"
  name       = "custom-rules.conf"
  content    = file("${path.module}/configs/custom-rules.conf")
}
```

### Verfügbare Ressourcen

Der Provider stellt die folgenden Ressourcen bereit:

- **bunkerweb_service**: Webdienst-Verwaltung
- **bunkerweb_instance**: Instanz-Registrierung und -Verwaltung
- **bunkerweb_global_config_setting**: Globale Konfiguration
- **bunkerweb_config**: Benutzerdefinierte Konfigurationen
- **bunkerweb_ban**: IP-Sperrverwaltung
- **bunkerweb_plugin**: Plugin-Installation und -Verwaltung

### Datenquellen

Datenquellen ermöglichen das Lesen vorhandener Informationen:

- **bunkerweb_service**: Einen vorhandenen Dienst lesen
- **bunkerweb_global_config**: Globale Konfiguration lesen
- **bunkerweb_plugins**: Verfügbare Plugins auflisten
- **bunkerweb_cache**: Cache-Informationen
- **bunkerweb_jobs**: Status geplanter Jobs

### Ephemere Ressourcen

Für einmalige Operationen:

- **bunkerweb_run_jobs**: Jobs bei Bedarf auslösen
- **bunkerweb_instance_action**: Aktionen auf Instanzen ausführen (reload, stop, etc.)
- **bunkerweb_service_snapshot**: Dienstzustand erfassen
- **bunkerweb_config_upload**: Massen-Konfiguration hochladen

### Vollständiges Beispiel

Hier ist ein Beispiel einer vollständigen Infrastruktur mit BunkerWeb:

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

# Globale Konfiguration
resource "bunkerweb_global_config_setting" "rate_limit" {
  key   = "rate_limit"
  value = "10r/s"
}

# Hauptdienst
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

# API-Dienst mit unterschiedlicher Konfiguration
resource "bunkerweb_service" "api" {
  server_name = "api.example.com"

  variables = {
    upstream        = "10.0.1.20:3000"
    mode            = "production"
    use_cors        = "yes"
    cors_allow_origin = "*"
  }
}

# Worker-Instanz
resource "bunkerweb_instance" "worker1" {
  hostname     = "bw-worker-1.internal"
  name         = "Production Worker 1"
  port         = 8080
  listen_https = true
  https_port   = 8443
  server_name  = "bw-worker-1.internal"
  method       = "api"
}

# Benutzerdefinierte Konfiguration für webapp-Dienst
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

# Eine verdächtige IP sperren
resource "bunkerweb_ban" "blocked_ip" {
  ip       = "203.0.113.50"
  reason   = "Detected malicious activity"
  duration = 86400  # 24 Stunden
}

output "webapp_service_id" {
  value = bunkerweb_service.webapp.id
}

output "api_service_id" {
  value = bunkerweb_service.api.id
}
```

### Zusätzliche Ressourcen

- [Vollständige Provider-Dokumentation](https://registry.terraform.io/providers/bunkerity/bunkerweb/latest/docs)
- [GitHub-Repository](https://github.com/bunkerity/terraform-provider-bunkerweb)
- [Verwendungsbeispiele](https://github.com/bunkerity/terraform-provider-bunkerweb/tree/main/examples)
- [BunkerWeb-API-Dokumentation](https://docs.bunkerweb.io/1.6/api/)

### Support und Beiträge

Um Fehler zu melden oder Verbesserungen vorzuschlagen, besuchen Sie das [GitHub-Repository des Providers](https://github.com/bunkerity/terraform-provider-bunkerweb/issues).


## Microsoft Azure

<figure markdown>
  ![Übersicht](assets/img/integration-azure.webp){ align=center, width="600" }
  <figcaption>Azure-Integration</figcaption>
</figure>

!!! info "Empfohlene VM-Größe"
    Bitte beachten Sie bei der Wahl der VM-SKU. Sie müssen eine SKU auswählen, die mit Gen2-VMs kompatibel ist, und wir empfehlen, mit der B2s- oder Ds2-Serie für eine optimale Nutzung zu beginnen.

Sie können BunkerWeb auf verschiedene Weisen einfach in Ihrem Azure-Abonnement bereitstellen:

- Azure CLI in der Cloud Shell
- Azure ARM-Vorlage
- Azure-Portal über den Marketplace

=== "Cloud Shell"

    Erstellen Sie eine Ressourcengruppe. Ersetzen Sie den Wert `RG_NAME`

    ```bash
    az group create --name "RG_NAME" --location "LOCATION"
    ```

    Erstellen Sie eine VM mit der SKU `Standard_B2s` am Standort der Ressourcengruppe. Ersetzen Sie die Werte `RG_NAME`, `VM_NAME`, `VNET_NAME`, `SUBNET_NAME`

    ```bash

    az vm create --resource-group "RG_NAME" --name "VM_NAME" --image bunkerity:bunkerweb:bunkerweb:latest --accept-term --generate-ssh-keys --vnet-name "VNET_NAME" --size Standard_B2s --subnet "SUBNET_NAME"
    ```

    Vollständiger Befehl. Ersetzen Sie die Werte `RG_NAME`, `VM_NAME`, `LOCATION`, `HOSTNAME`, `USERNAME`, `PUBLIC_IP`, `VNET_NAME`, `SUBNET_NAME`, `NSG_NAME`

    ```bash
    az vm create --resource-group "RG_NAME" --name "VM_NAME" --location "LOCATION" --image bunkerity:bunkerweb:bunkerweb:latest --accept-term --generate-ssh-keys --computer-name "HOSTNAME" --admin-username "USERNAME" --public-ip-address "PUBLIC_IP" --public-ip-address-allocation Static --size Standard_B2s --public-ip-sku Standard --os-disk-delete-option Delete --nic-delete-option Delete --vnet-name "VNET_NAME" --subnet "SUBNET_NAME" --nsg "NSG_NAME"
    ```

=== "ARM-Vorlage"

    !!! info "Berechtigungsanforderung"
        Um eine ARM-Vorlage bereitzustellen, benötigen Sie Schreibzugriff auf die Ressourcen, die Sie bereitstellen, und Zugriff auf alle Operationen auf dem Ressourcentyp Microsoft.Resources/deployments.
        Um eine virtuelle Maschine bereitzustellen, benötigen Sie die Berechtigungen Microsoft.Compute/virtualMachines/write und Microsoft.Resources/deployments/*. Die What-if-Operation hat dieselben Berechtigungsanforderungen.

    Stellen Sie die ARM-Vorlage bereit:

    [![Bereitstellen in Azure](assets/img/integration-azure-deploy.svg)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2Fbunkerity%2Fbunkerweb%2Fmaster%2Fmisc%2Fintegrations%2Fazure-arm-template.json){:target="_blank"}

=== "Marketplace"

    Melden Sie sich im [Azure-Portal](https://portal.azure.com){:target="_blank"} an.

    Holen Sie sich BunkerWeb über das Menü [Ressource erstellen](https://portal.azure.com/#view/Microsoft_Azure_Marketplace/GalleryItemDetailsBladeNopdl/id/bunkerity.bunkerweb){:target="_blank"}.

    Sie können auch über den [Marketplace](https://azuremarketplace.microsoft.com/fr-fr/marketplace/apps/bunkerity.bunkerweb?tab=Overview){:target="_blank"} gehen.

Sie können auf den Einrichtungsassistenten zugreifen, indem Sie die URI `https://ihre-ip-adresse/setup` Ihrer virtuellen Maschine aufrufen. Solange kein Administrator existiert, kann jeder, der `/setup` erreicht, dieses Konto anlegen: siehe [Einrichtungsassistenten absichern](quickstart-guide.md#protect-the-setup-wizard).

## Aus dem Quellcode bauen

Diese Anleitung erklärt, wie BunkerWeb-Artefakte aus dem Quellcode gebaut werden.

### Umfang

Dieser Abschnitt behandelt:

- Community-Container-Images (`bunkerweb`, `scheduler`, `autoconf`, `ui`, `api`, `all-in-one`)
- Linux-Pakete (`.deb`, `.rpm`)

Alle Befehle müssen im Stammverzeichnis des Repositorys ausgeführt werden.

FreeBSD-Benutzer: BunkerWeb ist als offizieller Port verfügbar, siehe <https://www.freshports.org/www/bunkerweb/>.

### Build-Standards

- Bauen Sie aus einem sauberen, aktuellen Working Tree.
- Verwenden Sie die Version aus `src/VERSION` (die Packaging-Skripte lesen sie automatisch).
- Halten Sie Artefakte reproduzierbar, indem Sie die bereitgestellten Skripte und Dockerfiles verwenden.

### Voraussetzungen

- Für Container und Linux-Pakete:
- Docker (Buildx empfohlen)

### Artefaktmatrix

| Artefakt                   | Build-Pfad                                        | Hauptbefehl                               |
| -------------------------- | ------------------------------------------------- | ----------------------------------------- |
| Community-Container-Images | `src/*/Dockerfile`                                | `docker build -f <Dockerfile> -t <tag> .` |
| Linux-Pakete (`deb`/`rpm`) | `src/linux/Dockerfile-*` + `src/linux/package.sh` | `./src/linux/package.sh <linux> <arch>`   |

### Community-Container-Images bauen

#### Image-Ziele

| Image        | Dockerfile                  |
| ------------ | --------------------------- |
| `bunkerweb`  | `src/bw/Dockerfile`         |
| `scheduler`  | `src/scheduler/Dockerfile`  |
| `autoconf`   | `src/autoconf/Dockerfile`   |
| `ui`         | `src/ui/Dockerfile`         |
| `api`        | `src/api/Dockerfile`        |
| `all-in-one` | `src/all-in-one/Dockerfile` |

#### Ein Image bauen

```sh
docker build -f src/bw/Dockerfile -t local/bunkerweb:dev .
```

#### Alle Community-Images bauen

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

#### Build-Argument nur für die Entwicklung (nicht für die Produktion)

Verwenden Sie dies nur für lokale Iterationen bei Images, die Minifizierungsargumente unterstützen (`bw`, `ui`, `all-in-one`).
Dadurch wird die Build-Zeit verkürzt, weil die Minifizierung von Assets übersprungen wird; es entstehen jedoch keine produktionsreifen Artefakte.

```sh
docker build -f src/all-in-one/Dockerfile \
  --build-arg SKIP_MINIFY=yes \
  -t local/all-in-one:dev .
```

### Linux-Pakete bauen (`.deb` / `.rpm`)

Linux-Pakete können direkt mit Docker in zwei Schritten erzeugt werden:

1. Bauen Sie das Package-Builder-Image für Ihre Distribution.
2. Führen Sie dieses Image mit einem Host-Ausgabeverzeichnis aus, das unter `/data` eingehängt ist.

#### Unterstützte Distributionsbezeichner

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

=== "Schnelle lokale Methode (empfohlen)"

    Dies ist der einfachste Community-Workflow für lokale Paket-Builds.
    Bei `-v <host-dir>:/data` können Sie ein beliebiges Host-Verzeichnis auswählen.
    Die erzeugten Paketdateien werden vom Container in dasselbe Host-Verzeichnis exportiert.

    === "Ein `.deb` bauen (Ubuntu-Beispiel)"

        ```sh
        docker build \
          -t bunkerweb_ubuntu \
          -f src/linux/Dockerfile-ubuntu . && \
        docker run --rm \
          -v "$(pwd)/out/deb:/data" \
          bunkerweb_ubuntu
        ```

        Ausgabe:

        - `<your-chosen-host-dir>/bunkerweb.deb` (für das obige Beispiel: `$(pwd)/out/deb/bunkerweb.deb`)

    === "Ein `.rpm` bauen (Fedora-Beispiel)"

        ```sh
        docker build \
          -t bunkerweb_fedora44 \
          -f src/linux/Dockerfile-fedora-44 . && \
        docker run --rm \
          -v "$(pwd)/out/rpm:/data" \
          bunkerweb_fedora44
        ```

        Ausgabe:

        - `<your-chosen-host-dir>/bunkerweb.rpm` (für das obige Beispiel: `$(pwd)/out/rpm/bunkerweb.rpm`)

    ##### Entwicklungs-Flags (nicht für die Produktion)

    Verwenden Sie diese nur für lokale Entwicklung und Fehlerbehebung:

    - `SKIP_MINIFY=yes` (`docker build --build-arg`): überspringt die Minifizierung statischer Assets, um Builds zu beschleunigen; die Ausgabe ist weniger optimiert.
    - `FPM_DEBUG=yes` (`docker run -e`): aktiviert ausführliche FPM-/Debug-Logs während der Paketerstellung.
    - `FPM_SKIP_COMPRESSION=yes` (`docker run -e`): deaktiviert die Paketkomprimierung, um das Packaging zu beschleunigen und die Prüfung zu vereinfachen; die Ausgabepakete sind größer.

    Verwenden Sie diese Flags nicht für Release-Artefakte, die für Benutzer bestimmt sind.
    !!! example "Beispiel für Entwicklung / Fehlerbehebung"

        Verwenden Sie dies nur beim Debuggen der Paketerzeugung (ausführliche FPM-Logs, keine Komprimierung). Sie können weiterhin ein beliebiges Host-Verzeichnis auswählen, das unter `/data` eingehängt ist; die Artefakte werden dort geschrieben.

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

=== "Skriptbasierte Methode (`package.sh`)"

    Verwenden Sie diese Methode, wenn Sie die Namenskonvention des Repositorys in `package-<linux>/` verwenden möchten.

    #### Schritt 1: Builder-Image bauen

    Beispiel (`ubuntu`):

    ```sh
    docker build -f src/linux/Dockerfile-ubuntu -t local/bunkerweb-ubuntu:latest .
    ```

    #### Schritt 2: Paket bauen

    ```sh
    chmod +x src/linux/package.sh
    ./src/linux/package.sh ubuntu amd64
    ```

    Artefakte werden nach `package-<linux>/` geschrieben.

    Beispiele:

    ```sh
    # Debian/Ubuntu package
    docker build -f src/linux/Dockerfile-debian-bookworm -t local/bunkerweb-debian-bookworm:latest .
    ./src/linux/package.sh debian-bookworm amd64

    # RPM package
    docker build -f src/linux/Dockerfile-fedora-44 -t local/bunkerweb-fedora-44:latest .
    ./src/linux/package.sh fedora-44 x86_64
    ```

    !!! abstract "Hinweise"

        - Verwenden Sie für RPM die Linux-Architekturbezeichnungen (`x86_64`, `aarch64`, ...).
        - Verwenden Sie für DEB die Debian-Architekturbezeichnungen (`amd64`, `arm64`, ...).
        - `curl` ist eine Laufzeitanforderung für ACME-Integrationen des Schedulers (insbesondere ZeroSSL-/EAB-Abläufe).
        - Dockerfiles für Linux-Paket-Builder sind mit ihrem Pakettyp vorkonfiguriert:
          - Debian-/Ubuntu-Dockerfiles führen `fpm.sh deb` aus
          - Fedora-/RHEL-Dockerfiles führen `fpm.sh rpm` aus

### CI-Parität (Referenz)

Wenn lokale Builds dem CI-Verhalten entsprechen sollen, verwenden Sie diese Workflow-Referenzen:

- Container-Builds: `.github/workflows/container-build.yml`
- Linux-Paket-Builds: `.github/workflows/linux-build.yml`

### Artefakte veröffentlichen

Sicherheitsgrundlage:

- Fügen Sie echte Tokens/Passwörter niemals direkt in Befehlszeilen oder den Shell-Verlauf ein.
- Bevorzugen Sie interaktive Anmeldeaufforderungen für lokale/manuelle Veröffentlichungen.
- Verwenden Sie kurzlebige Tokens mit den minimal erforderlichen Berechtigungsumfängen.
- Verwenden Sie CI-Secret-Stores für die Automatisierung.
- Entfernen Sie sensible Umgebungsvariablen nach der Veröffentlichung.

#### Docker-Images veröffentlichen (`docker.io` und `ghcr.io`)

Legen Sie die Image-Metadaten fest:

```sh
export VERSION="$(cat src/VERSION)"
export DOCKERHUB_ORG="<dockerhub-org-or-user>"
export GHCR_ORG="<github-org-or-user>"
```

Authentifizieren Sie sich bei den Registries:

```sh
docker login docker.io
docker login ghcr.io -u "<github-user>"
```

!!! abstract "Hinweise"

    - Die obigen `docker login`-Befehle fragen Anmeldedaten sicher ab (verdeckte Eingabe).
    - Lesen Sie bei automatisierten Pipelines Anmeldedaten aus CI-Secrets und vermeiden Sie hartcodierte Werte.

Taggen und pushen Sie ein Image (Beispiel: `all-in-one`):

```sh
docker tag local/all-in-one:dev docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:$VERSION
docker tag local/all-in-one:dev ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:$VERSION

docker push docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:$VERSION
docker push ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:$VERSION
```

Optionales fortlaufendes Tag (`latest`) nur für stabile Releases:

```sh
docker tag local/all-in-one:dev docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:latest
docker tag local/all-in-one:dev ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:latest

docker push docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:latest
docker push ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:latest
```

#### Linux-Pakete auf Packagecloud veröffentlichen

Installieren und authentifizieren Sie die `package_cloud`-CLI und laden Sie anschließend die erzeugten Pakete hoch.

Installieren Sie zunächst die CLI:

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

Beispiele:

```sh
# Ubuntu/Debian
package_cloud push "$PACKAGECLOUD_REPO/ubuntu/jammy" package-ubuntu/*.deb
package_cloud push "$PACKAGECLOUD_REPO/debian/bookworm" package-debian-bookworm/*.deb

# Fedora/RHEL
package_cloud push "$PACKAGECLOUD_REPO/fedora/44" package-fedora-44/*.rpm
package_cloud push "$PACKAGECLOUD_REPO/el/9" package-rhel-9/*.rpm
```

!!! abstract "Hinweise"

    - Verwenden Sie den korrekten Distributionspfad, den Ihr Packagecloud-Repository erwartet.
    - Laden Sie nur Release-Artefakte hoch; vermeiden Sie bei Veröffentlichungs-Builds Entwicklungs-Flags (`SKIP_MINIFY`, `FPM_DEBUG`, `FPM_SKIP_COMPRESSION`).
    - Prüfen Sie vor der Veröffentlichung Aufbewahrung, Metadaten und Signaturrichtlinie des Repositorys.
    - Führen Sie nach Abschluss der Uploads `unset PACKAGECLOUD_TOKEN` aus.

!!! tip "Schnelle Validierung"

    ```sh
    # Check generated package files
    ls -lh package-*/*.{deb,rpm} 2>/dev/null || true
    ls -lh bunkerweb-*.pkg 2>/dev/null || true

    # Check local images
    docker image ls | grep -E 'local/(bunkerweb|scheduler|autoconf|ui|api|all-in-one)'
    ```
