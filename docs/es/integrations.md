# Integraciones

## BunkerWeb Cloud

<figure markdown>
  ![Descripción general](assets/img/bunkerweb-cloud.png){ align=center, width="600" }
  <figcaption>BunkerWeb Cloud</figcaption>
</figure>

BunkerWeb Cloud es una solución gestionada de Web Application Firewall (WAF) y proxy inverso que te permite asegurar tus aplicaciones web sin instalar BunkerWeb en tu infraestructura. Al suscribirte a BunkerWeb Cloud, te beneficias de una pila completa de BunkerWeb alojada en la nube con recursos dedicados (8 GB de RAM, 2 CPU **por** instancia, replicada en 2 instancias para alta disponibilidad, oferta Estándar).

### Beneficios clave

Pide tu [instancia de BunkerWeb Cloud](https://panel.bunkerweb.io/store/bunkerweb-cloud?utm_campaign=self&utm_source=doc) y obtén acceso a:

- **Despliegue instantáneo**: No requiere instalación en tu infraestructura
- **Alta disponibilidad**: Instancias replicadas con balanceo de carga automático
- **Monitorización integrada**: Acceso a Grafana para visualización de registros y métricas
- **Escalabilidad**: Recursos dedicados adaptados a grandes cargas de trabajo
- **Seguridad mejorada**: Protección WAF en tiempo real contra amenazas web

Si estás interesado en la oferta de BunkerWeb Cloud, no dudes en [contactarnos](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc) para que podamos discutir tus necesidades.

### Visión general de la arquitectura

#### Arquitectura simple - Servicio único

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

#### Arquitectura compleja - Múltiples servicios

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

### Configuración inicial

#### 1. Acceso a la interfaz de gestión

Después de suscribirte a BunkerWeb Cloud, recibirás:

- **URL de acceso a la IU de BunkerWeb**: Interfaz para configurar tus servicios
- **Punto final del Load Balancer**: URL única en el formato `http://[ID].bunkerweb.cloud`
- **Acceso a Grafana**: Interfaz de monitorización y visualización de métricas
- **Recursos asignados**: 2 instancias con 8 GB de RAM y 2 CPU cada una

#### 2. Primera conexión

1. Conéctate a la interfaz de BunkerWeb Cloud
2. Configura tus servicios a proteger
3. Accede a Grafana para visualizar tus registros y métricas de BunkerWeb

### Configuración DNS

#### Redirección de tráfico a BunkerWeb Cloud

Para que el tráfico de tu dominio sea procesado por BunkerWeb Cloud, debes configurar tus registros DNS:

**Configuración requerida:**

```dns
example.com.        IN  CNAME  54984654.bunkerweb.cloud.
www.example.com.    IN  CNAME  54984654.bunkerweb.cloud.
```

**Importante:** Reemplaza `54984654` con tu identificador de load balancer proporcionado durante la suscripción.

#### Validación de la configuración

Verifica la resolución DNS:

```bash
dig example.com
nslookup example.com
```

El resultado debería apuntar a tu punto final de BunkerWeb Cloud.

### Configuración del servicio

#### Servicio único

Para un servicio simple alojado en tu infraestructura:

**Configuración en la IU de BunkerWeb:**

1. **Server Name**: `example.com`
2. **Use Reverse Proxy**: `yes`
3. **Reverse Proxy Host**: `185.87.1.100:443` (IP de tu servidor)

Puedes encontrar todas las opciones de configuración en la [Documentación de Reverse Proxy](https://docs.bunkerweb.io/latest/settings/#reverse-proxy)

#### Múltiples servicios con SNI

##### ¿Por qué habilitar SNI?

Server Name Indication (SNI) es **esencial** cuando:

- Múltiples dominios apuntan a la misma infraestructura backend
- Tu infraestructura aloja múltiples servicios con certificados SSL distintos
- Usas un proxy inverso/gateway en el lado del cliente

##### Configuración SNI

**En la IU de BunkerWeb, para cada servicio:**

```yaml
# Servicio 1
SERVICE_NAME: example-com
SERVER_NAME: example.com
REVERSE_PROXY_HOST: https://gateway.internal.domain.com
REVERSE_PROXY_PORT: 443
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: example.com

# Servicio 2
SERVICE_NAME: other-example-com
SERVER_NAME: other-example.com
REVERSE_PROXY_HOST: https://gateway.internal.domain.com
REVERSE_PROXY_PORT: 443
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: other-example.com
```

Puedes encontrar todas las opciones de configuración en la [Documentación de Reverse Proxy](https://docs.bunkerweb.io/latest/settings/#reverse-proxy)

##### Detalles técnicos de SNI

SNI permite a BunkerWeb Cloud:

1. **Identificar el servicio objetivo** durante la conexión TLS
2. **Transmitir el nombre de dominio correcto** al backend
3. **Permitir al gateway cliente** seleccionar el certificado correcto
4. **Enrutar correctamente** al servicio apropiado

**Sin SNI habilitado:**

```mermaid
graph LR
    A[Client] --> B[BunkerWeb]
    B --> C["Gateway (default certificate)"]
    C --> D[SSL Error]

    style B fill:#f3e5f5,color:#222
    style C fill:#fff3e0,color:#222
    style D fill:#ff4d4d,color:#fff,stroke:#b30000,stroke-width:2px
```

**Con SNI habilitado:**

```mermaid
graph LR
    A[Client] --> B[BunkerWeb]
    B --> C["Gateway (example.com specific certificate)"]
    C --> D[Correct Service]

    style B fill:#f3e5f5,color:#222
    style C fill:#e8f5e8,color:#222
    style D fill:#e8f5e8,color:#222
```

### Gestión SSL/TLS y SNI

#### Certificados SSL

##### Lado de BunkerWeb Cloud

BunkerWeb Cloud gestiona automáticamente:

- Certificados Let's Encrypt para tus dominios
- Renovación automática
- Configuración TLS optimizada

##### Lado de la Infraestructura Cliente

**Recomendaciones importantes:**

1. **Usa HTTPS** para la comunicación entre BunkerWeb y tus servicios
2. **Gestiona tus propios certificados** en tu infraestructura
3. **Configura correctamente SNI** en tu gateway/proxy inverso

#### Configuración SNI detallada

##### Caso de uso: Infraestructura con Gateway

Si tu arquitectura se ve así:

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

**Configuración requerida en el lado de BunkerWeb:**

```yaml
# Configuración para ejemplo.com
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: example.com
REVERSE_PROXY_SSL_VERIFY: no  # Si el certificado es autofirmado en el lado del cliente
REVERSE_PROXY_HEADERS: Host $host

# Configuración para api.ejemplo.com
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: api.example.com
REVERSE_PROXY_SSL_VERIFY: no
REVERSE_PROXY_HEADERS: Host $host
```

### Configuración Gateway Cliente

#### Visión general

Cuando tu arquitectura utiliza un gateway/proxy inverso en el lado del cliente para enrutar el tráfico a múltiples servicios, se necesita una configuración específica para soportar SNI y asegurar una comunicación segura con BunkerWeb Cloud.

#### Configuraciones por tecnología

##### Nginx

<details>
<summary>Configuración Nginx</summary>

```nginx
# Configuración para soportar SNI con múltiples servicios
server {
    listen 443 ssl http2;
    server_name example.com;

    ssl_certificate /path/to/example.com.crt;
    ssl_certificate_key /path/to/example.com.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256;
    ssl_prefer_server_ciphers off;

    # Cabeceras de seguridad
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

        # Configuración específica de API
        proxy_buffering off;
        proxy_request_buffering off;
    }
}
```

</details>

##### Traefik

<details>
<summary>Configuración Traefik</summary>

**Con Docker Compose:**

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
      - "traefik.http.routers.service1.middlewares=security-headers,compress"

  api-service:
    image: your-api:latest
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.api.rule=Host(`api.example.com`)"
      - "traefik.http.routers.api.entrypoints=websecure"
      - "traefik.http.routers.api.tls.certresolver=myresolver"
      - "traefik.http.services.api.loadbalancer.server.port=3000"
      - "traefik.http.routers.api.middlewares=security-headers,rate-limit,compress"
```

**Configuración dinámica (dynamic.yml):**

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

Si defines el middleware en `dynamic.yml`, normalmente basta con actualizar el archivo, porque Traefik recarga automáticamente los cambios del proveedor de archivos. Si defines el middleware mediante etiquetas de Docker, debes recrear el contenedor afectado para que Docker exponga a Traefik las etiquetas actualizadas.

</details>

##### Apache

<details>
<summary>Configuración Apache</summary>

```apache
# Configuración Apache con SNI
<VirtualHost *:443>
    ServerName example.com
    DocumentRoot /var/www/html

    # Configuración SSL
    SSLEngine on
    SSLProtocol all -SSLv3 -TLSv1 -TLSv1.1
    SSLCipherSuite ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256
    SSLHonorCipherOrder off
    SSLCertificateFile /path/to/example.com.crt
    SSLCertificateKeyFile /path/to/example.com.key

    # Cabeceras de seguridad
    Header always set X-Frame-Options DENY
    Header always set X-Content-Type-Options nosniff
    Header always set X-XSS-Protection "1; mode=block"
    Header always set Strict-Transport-Security "max-age=31536000; includeSubDomains"

    # Configuración reverse proxy
    ProxyPass / http://service1:8080/
    ProxyPassReverse / http://service1:8080/
    ProxyPreserveHost On

    # Cabeceras personalizadas
    ProxyPassReverse / http://service1:8080/
    ProxyPassReverseInterpolateEnv On

    <Proxy *>
        Require all granted
    </Proxy>

    # Registros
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

    # Configuración específica de API
    ProxyTimeout 300
    ProxyBadHeader Ignore

    ErrorLog ${APACHE_LOG_DIR}/api.example.com_error.log
    CustomLog ${APACHE_LOG_DIR}/api.example.com_access.log combined
</VirtualHost>

# Configuración de módulos requeridos
LoadModule ssl_module modules/mod_ssl.so
LoadModule proxy_module modules/mod_proxy.so
LoadModule proxy_http_module modules/mod_proxy_http.so
LoadModule headers_module modules/mod_headers.so
```

</details>

##### HAProxy

<details>
<summary>Configuración HAProxy</summary>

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

    # Configuración SSL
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

    # Cabeceras de seguridad
    http-response set-header X-Frame-Options DENY
    http-response set-header X-Content-Type-Options nosniff
    http-response set-header X-XSS-Protection "1; mode=block"
    http-response set-header Strict-Transport-Security "max-age=31536000; includeSubDomains"

    # Enrutamiento basado en SNI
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

# Interfaz de estadísticas (opcional)
listen stats
    bind *:8404
    stats enable
    stats uri /stats
    stats refresh 30s
    stats admin if TRUE
```

</details>

#### Validación de la configuración SSL

Probar la configuración SSL:

```bash
# Prueba de conectividad SSL
openssl s_client -connect your-domain.com:443 -servername your-domain.com

# Verificación de cabeceras
curl -I https://your-domain.com

# Prueba SNI
curl -H "Host: example.com" https://54984654.bunkerweb.cloud
```

#### Mejores prácticas para Gateways

1. **Health Checks**: Configura comprobaciones de salud para tus servicios
2. **Load Balancing**: Usa múltiples instancias para alta disponibilidad
3. **Monitorización**: Monitoriza las métricas de tu gateway
4. **Cabeceras de seguridad**: Añade cabeceras de seguridad apropiadas
5. **Timeouts**: Configura timeouts apropiados para evitar bloqueos

### Lista blanca de IP de BunkerWeb Cloud

#### ¿Por qué configurar una lista blanca?

Para asegurar aún más tu infraestructura, se recomienda configurar una lista blanca de direcciones IP de BunkerWeb Cloud en el lado de la infraestructura del cliente. Esto asegura que solo el tráfico de BunkerWeb Cloud pueda llegar a tus servicios backend.

Recomendamos el uso de listas blancas a nivel de firewall (iptables, etc.).

#### Direcciones IP de BunkerWeb Cloud para poner en lista blanca

**Lista de direcciones IP a permitir:**

La lista actualizada está disponible aquí: https://repo.bunkerweb.io/cloud/ips

```
# Direcciones IP de BunkerWeb Cloud
4.233.128.18
20.19.161.132
```

#### Configuración de lista blanca por tecnología

##### Nginx

<details>
<summary>Configuración Nginx</summary>

```nginx
# En tu configuración de servidor
server {
    listen 443 ssl;
    server_name example.com;

    # Lista blanca de IP de BunkerWeb Cloud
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

# Configuración con módulo geo para más flexibilidad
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

    # ... resto de la configuración
}
```

</details>

##### Traefik

<details>
<summary>Configuración Traefik</summary>

```yaml
# Configuración en dynamic.yml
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

**Con etiquetas de Docker Compose:**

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
<summary>Configuración Apache</summary>

```apache
<VirtualHost *:443>
    ServerName example.com

    # Lista blanca de IP de BunkerWeb Cloud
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

    # Configuración para registros de acceso denegado
    LogFormat "%h %l %u %t \"%r\" %>s %O \"%{Referer}i\" \"%{User-Agent}i\"" combined
    CustomLog logs/access.log combined
    ErrorLog logs/error.log
</VirtualHost>

# Configuración alternativa con mod_authz_core
<VirtualHost *:443>
    ServerName api.example.com

    <Directory />
        <RequireAny>
            Require ip 192.168.1.0/24
            Require ip 10.0.0.0/16
            Require ip 172.16.0.0/12
        </RequireAny>
    </Directory>

    # ... resto de la configuración
</VirtualHost>
```

</details>

##### HAProxy

<details>
<summary>Configuración HAProxy</summary>

```haproxy
# Configuración en haproxy.cfg
frontend bunkerweb_frontend
    bind *:443 ssl crt /path/to/certificates/

    # ACL para la lista blanca de BunkerWeb Cloud
    acl bunkerweb_ips src 192.168.1.0/24 10.0.0.0/16 172.16.0.0/12

    # Bloquear todo excepto BunkerWeb Cloud
    http-request deny unless bunkerweb_ips

    # Cabeceras de seguridad
    http-response set-header X-Frame-Options DENY
    http-response set-header X-Content-Type-Options nosniff

    # Enrutamiento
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

##### Firewall del sistema (iptables)

<details>
<summary>Configuración iptables</summary>

```bash
#!/bin/bash
# Script de configuración de iptables para la lista blanca de BunkerWeb Cloud

# Limpiar reglas existentes
iptables -F
iptables -X

# Políticas por defecto
iptables -P INPUT DROP
iptables -P FORWARD DROP
iptables -P OUTPUT ACCEPT

# Permitir loopback
iptables -A INPUT -i lo -j ACCEPT

# Permitir conexiones establecidas
iptables -A INPUT -m state --state ESTABLISHED,RELATED -j ACCEPT

# Lista blanca de IPs de BunkerWeb Cloud para HTTPS
iptables -A INPUT -p tcp --dport 443 -s 192.168.1.0/24 -j ACCEPT
iptables -A INPUT -p tcp --dport 443 -s 10.0.0.0/16 -j ACCEPT
iptables -A INPUT -p tcp --dport 443 -s 172.16.0.0/12 -j ACCEPT

# Permitir HTTP para Let's Encrypt (opcional)
iptables -A INPUT -p tcp --dport 80 -j ACCEPT

# Permitir SSH (adaptar a tus necesidades)
iptables -A INPUT -p tcp --dport 22 -j ACCEPT

# Registros para depuración
iptables -A INPUT -j LOG --log-prefix "DROPPED: "

# Guardar reglas
iptables-save > /etc/iptables/rules.v4

echo "iptables configuration applied successfully"
```

</details>

#### Mejores prácticas de lista blanca

1. **Monitorizar rechazos**: Monitoriza los intentos de acceso bloqueados
2. **Actualizaciones regulares**: Mantén la lista de IP actualizada
3. **Pruebas regulares**: Valida que la lista blanca funciona correctamente
4. **Documentación**: Documenta los cambios de IP
5. **Alertas**: Configura alertas para cambios de IP de BunkerWeb
6. **Copia de seguridad**: Mantén una configuración de respaldo en caso de problemas

### Configuración REAL_IP y recuperación de dirección del cliente

#### ¿Por qué configurar REAL_IP?

Cuando se utiliza BunkerWeb Cloud como proxy inverso, las direcciones IP que ven tus aplicaciones backend son las de BunkerWeb Cloud, no las de los clientes reales. Para recuperar las direcciones IP reales de los clientes, se requiere una configuración específica.

#### Configuración del lado de BunkerWeb Cloud

En la IU de BunkerWeb, configura Real IP:

```yaml
USE_REAL_IP: yes # Por defecto es no
REAL_IP_FROM: 192.168.0.0/16 172.16.0.0/12 10.0.0.0/8 # Por defecto
REAL_IP_HEADER: X-Forwarded-For # Por defecto
REAL_IP_RECURSIVE: yes # Por defecto
# Ejemplo si también usas Cloudflare Proxy frente a BunkerWeb
REAL_IP_FROM_URLS: https://www.cloudflare.com/ips-v4/ https://www.cloudflare.com/ips-v6/
```

Puedes encontrar todas las opciones de configuración en la [Documentación de Real Ip](https://docs.bunkerweb.io/latest/settings/#real-ip)

#### Configuración del lado de la infraestructura del cliente

##### Nginx

<details>
<summary>Configuración Nginx para REAL_IP</summary>

```nginx
# Configurar direcciones IP de confianza (BunkerWeb Cloud)
set_real_ip_from 4.233.128.18/32
set_real_ip_from 20.19.161.132/32

# Cabecera a usar para recuperar la IP real
real_ip_header X-Real-IP;

# Alternativa con X-Forwarded-For
# real_ip_header X-Forwarded-For;

server {
    listen 443 ssl http2;
    server_name example.com;

    # Configuración SSL
    ssl_certificate /path/to/example.com.crt;
    ssl_certificate_key /path/to/example.com.key;

    location / {
        proxy_pass http://service1:8080;

        # Reenviar cabeceras de IP real al backend
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # Registro con IP real del cliente
        access_log /var/log/nginx/access.log combined;
    }
}

# Formato de registro personalizado con IP real
log_format real_ip '$remote_addr - $remote_user [$time_local] '
                   '"$request" $status $body_bytes_sent '
                   '"$http_referer" "$http_user_agent" '
                   'real_ip="$realip_remote_addr"';
```

</details>

##### Apache

<details>
<summary>Configuración Apache para REAL_IP</summary>

```apache
# Cargar módulo mod_remoteip
LoadModule remoteip_module modules/mod_remoteip.so

<VirtualHost *:443>
    ServerName example.com

    # Configuración SSL
    SSLEngine on
    SSLCertificateFile /path/to/example.com.crt
    SSLCertificateKeyFile /path/to/example.com.key

    # Configurar direcciones IP de confianza
    RemoteIPHeader X-Real-IP
    RemoteIPTrustedProxy 4.233.128.18/32
    RemoteIPTrustedProxy 20.19.161.132/32

    # Alternativa con X-Forwarded-For
    # RemoteIPHeader X-Forwarded-For

    # Configuración reverse proxy
    ProxyPass / http://service1:8080/
    ProxyPassReverse / http://service1:8080/
    ProxyPreserveHost On

    # Reenviar cabeceras IP
    ProxyPassReverse / http://service1:8080/
    ProxyPassReverseInterpolateEnv On

    # Registros con IP real
    LogFormat "%a %l %u %t \"%r\" %>s %O \"%{Referer}i\" \"%{User-Agent}i\"" combined_real_ip
    CustomLog logs/access.log combined_real_ip
    ErrorLog logs/error.log
</VirtualHost>
```

</details>

##### HAProxy

<details>
<summary>Configuración HAProxy para REAL_IP</summary>

```haproxy
global
    maxconn 4096
    log stdout local0

defaults
    mode http
    option httplog
    option dontlognull
    option forwardfor

    # Formato de registro con IP real
    log-format "%ci:%cp [%t] %ft %b/%s %Tq/%Tw/%Tc/%Tr/%Ta %ST %B %CC %CS %tsc %ac/%fc/%bc/%sc/%rc %sq/%bq %hr %hs %{+Q}r"

frontend https_frontend
    bind *:443 ssl crt /etc/ssl/certs/

    # Lista blanca de IP de BunkerWeb Cloud
    acl bunkerweb_ips src 4.233.128.18/32 20.19.161.132/32
    http-request deny unless bunkerweb_ips

    # Capturar IP real de cabeceras
    capture request header X-Real-IP len 15
    capture request header X-Forwarded-For len 50

    # Enrutamiento
    acl is_example hdr(host) -i example.com
    use_backend app_servers if is_example

    default_backend app_servers

backend app_servers
    balance roundrobin

    # Añadir/preservar cabeceras de IP real
    http-request set-header X-Original-Forwarded-For %[req.hdr(X-Forwarded-For)]
    http-request set-header X-Client-IP %[req.hdr(X-Real-IP)]

    server app1 service1:8080 check
    server app2 service2:8080 check backup
```

</details>

##### Traefik

<details>
<summary>Configuración Traefik para REAL_IP</summary>

```yaml
# Configuración en dynamic.yml
http:
  middlewares:
    real-ip:
      ipWhiteList:
        sourceRange:
          - "4.233.128.18/32"
          - "20.19.161.132/32"
        ipStrategy:
          depth: 2  # Número de proxies de confianza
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

**Configuración en traefik.yml (estática):**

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

#### Pruebas y Validación

##### Verificación de la configuración

```bash
# Test 1: Verificar cabeceras recibidas
curl -H "X-Real-IP: 203.0.113.1" \
     -H "X-Forwarded-For: 203.0.113.1, 192.168.1.100" \
     https://example.com/test-ip

# Test 2: Analizar registros
tail -f /var/log/nginx/access.log | grep "203.0.113.1"

# Test 3: Prueba desde diferentes fuentes
curl -v https://example.com/whatismyip
```

#### Mejores prácticas de REAL_IP

1. **Seguridad**: Confía solo en cabeceras IP de fuentes conocidas (BunkerWeb Cloud)
2. **Validación**: Valida siempre las direcciones IP recibidas en las cabeceras
3. **Registro**: Registra tanto la IP del proxy como la IP real para depuración
4. **Respaldo**: Ten siempre un valor por defecto si faltan cabeceras
5. **Pruebas**: Prueba regularmente que la detección de IP funciona correctamente
6. **Monitorización**: Monitoriza los patrones de IP para detectar anomalías

#### Solución de problemas de REAL_IP

##### Problemas comunes

1. **La IP siempre muestra la de BunkerWeb**: Comprueba la configuración de proxies de confianza
2. **Faltan cabeceras**: Comprueba la configuración del lado de BunkerWeb Cloud
3. **IPs inválidas**: Implementa una validación estricta de IP
4. **Registros incorrectos**: Comprueba el formato de registro y la configuración del módulo real_ip

##### Comandos de diagnóstico

__Probar detección de IP__

```bash
curl -H "X-Real-IP: 1.2.3.4" https://your-domain.com/debug-headers
```

### Monitorización y Observabilidad

#### Acceso a Grafana

Tu instancia de Grafana gestionada te da acceso a:

##### Métricas disponibles

1. **Visión general del tráfico**

  - Solicitudes por segundo
  - Códigos de estado HTTP
  - Geolocalización de solicitudes
2. **Seguridad**

  - Intentos de ataque bloqueados
  - Tipos de amenazas detectados
  - Reglas WAF activadas
3. **Métricas de rendimiento**

  - Latencia de solicitud
  - Tiempo de respuesta del backend
  - Utilización de recursos

##### Registros disponibles

1. **Registros de acceso**: Todas las solicitudes HTTP/HTTPS
2. **Registros de seguridad**: Eventos de seguridad y bloqueos
3. **Registros de error**: Errores de aplicación y sistema

##### Configuración de alertas

Configura alertas de Grafana para:

- Picos de tráfico anormales
- Aumento de errores 5xx
- Detección de ataques DDoS
- Fallos de salud del backend

### Mejores prácticas

#### Seguridad

1. **Usa HTTPS** para toda la comunicación con el backend
2. **Implementa una lista blanca de IP** si es posible
3. **Configura timeouts apropiados**
4. **Habilita la compresión** para optimizar el rendimiento

#### Rendimiento

1. **Optimiza la configuración de caché**
2. **Usa HTTP/2** en el lado del cliente
3. **Configura comprobaciones de salud** para tus backends
4. **Monitoriza las métricas** regularmente

### Solución de problemas

#### Problemas comunes

##### 1. Error SSL/TLS

**Síntoma:** Errores de certificado SSL

**Soluciones:**

```bash
# Comprobar configuración SNI
openssl s_client -connect backend.com:443 -servername example.com

# Comprobar certificados de backend
openssl x509 -in certificate.crt -text -noout
```

##### 2. Timeout de Backend

**Síntoma:** Errores 504 Gateway Timeout

**Soluciones:**

- Aumentar `REVERSE_PROXY_CONNECT_TIMEOUT` & `REVERSE_PROXY_SEND_TIMEOUT`
- Comprobar salud del backend
- Optimizar rendimiento de la aplicación

##### 3. Problemas de enrutamiento

**Síntoma:** Se sirve el servicio incorrecto

**Soluciones:**

- Comprobar configuración `SERVER_NAME`
- Validar configuración SNI
- Comprobar cabeceras `Host`

#### Comandos de diagnóstico

```bash
# Prueba de conectividad
curl -v https://your-domain.com

# Prueba con cabeceras personalizadas
curl -H "Host: example.com" -v https://54984654.bunkerweb.cloud

# Verificación DNS
dig +trace example.com

# Prueba SSL
openssl s_client -connect example.com:443 -servername example.com
```

#### Soporte Técnico

Para cualquier asistencia técnica:

1. **Comprueba los registros** en Grafana
2. **Verifica la configuración** en la IU de BunkerWeb
3. **Contacta con soporte** con detalles de configuración y registros de error

## Imagen Todo en Uno (AIO) {#all-in-one-aio-image}

<figure markdown>
  ![Marcador de posición del gráfico de arquitectura AIO](assets/img/aio-graph-placeholder.png){ align=center, width="600" }
  <figcaption>Arquitectura Todo en Uno de BunkerWeb (AIO)</figcaption>
</figure>

### Despliegue {#deployment}

Para desplegar el contenedor todo en uno, todo lo que tienes que hacer es ejecutar el siguiente comando:

```shell
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

Por defecto, el contenedor expone:

- 8080/tcp para HTTP
- 8443/tcp para HTTPS
- 8443/udp para QUIC
- 7000/tcp para el acceso a la interfaz de usuario web sin BunkerWeb delante (no recomendado para producción)
- 8888/tcp para la API cuando `SERVICE_API=yes` (uso interno; prefiere exponerla a través de BunkerWeb como un proxy inverso en lugar de publicarla directamente)

La imagen Todo en Uno viene con varios servicios integrados, que se pueden controlar mediante variables de entorno:

- `SERVICE_UI=yes` (predeterminado) - Habilita el servicio de la interfaz de usuario web
- `SERVICE_SCHEDULER=yes` (predeterminado) - Habilita el servicio del Programador
- `SERVICE_WORKER` - Por defecto `yes` cuando el Scheduler está habilitado; configúralo explícitamente para desactivar el worker local o ejecutarlo sin Scheduler.
- `SERVICE_API=no` (predeterminado) - Deshabilita el servicio de la API (plano de control de FastAPI)
- `AUTOCONF_MODE=no` (predeterminado) - Habilita el servicio de autoconfiguración
- `USE_REDIS=yes` (predeterminado) - Habilita la instancia de [Redis](#redis-integration) integrada
- `USE_CROWDSEC=no` (predeterminado) - La integración con [CrowdSec](#crowdsec-integration) está deshabilitada por defecto
- `DATABASE_URI=sqlite:////var/lib/bunkerweb/db.sqlite3` (predeterminado) - `/var/lib/bunkerweb` es un enlace simbólico a `/data/lib` dentro del contenedor, por lo que el archivo SQLite persiste en `/data/lib/db.sqlite3`; establécelo en un DSN externo para usar otra base de datos
- `HIDE_SERVICE_LOGS=` (opcional) - Lista separada por comas de servicios cuyos registros se silencian en los logs del contenedor. Valores admitidos: `api`, `autoconf`, `bunkerweb`, `crowdsec`, `broker`, `redis`, `scheduler`, `worker`, `ui`, `nginx.access`, `nginx.error`, `modsec`.
- **Registros**: La imagen todo en uno envía el stdout y el stderr de cada servicio a la salida del contenedor. Usa `docker logs bunkerweb-aio` (o tu controlador de logs de contenedores preferido) para ver y rotar los logs. La imagen no escribe archivos de log en disco para sus servicios Python.

Se requiere un volumen nombrado (o un bind mount) para persistir la base de datos SQLite, la caché y las copias de seguridad almacenadas en `/data` dentro del contenedor:

```yaml
services:
  bunkerweb-aio:
    image: bunkerity/bunkerweb-all-in-one:1.7.0-alpha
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

!!! warning "Uso de una carpeta local para datos persistentes"
    El contenedor Todo en Uno ejecuta sus servicios como un **usuario no privilegiado con UID 101 y GID 101**. Esto mejora la seguridad: incluso si algún componente se ve comprometido, no obtiene privilegios de root (UID/GID 0) en el host.

    Si montas una **carpeta local**, asegúrate de que los permisos del directorio permitan que ese usuario no privilegiado pueda escribir datos:

    ```shell
    mkdir bw-data && \
    chown root:101 bw-data && \
    chmod 770 bw-data
    ```

    O, si la carpeta ya existe:

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    Cuando utilices [Docker en modo rootless](https://docs.docker.com/engine/security/rootless) o [Podman](https://podman.io/), los UID/GID del contenedor se remapean. Verifica primero tus rangos `subuid` y `subgid`:

    ```shell
    grep ^$(whoami): /etc/subuid && \
    grep ^$(whoami): /etc/subgid
    ```

    Por ejemplo, si el rango comienza en **100000**, el UID/GID efectivo será **100100** (100000 + 100):

    ```shell
    mkdir bw-data && \
    sudo chgrp 100100 bw-data && \
    chmod 770 bw-data
    ```

    O, si la carpeta ya existe:

    ```shell
    sudo chgrp -R 100100 bw-data && \
    sudo chmod -R 770 bw-data
    ```


### Integración de la API

La imagen Todo en Uno incorpora la API de BunkerWeb. Está deshabilitada por defecto y se puede habilitar estableciendo `SERVICE_API=yes`.

!!! warning "Seguridad"
    La API es un plano de control privilegiado. No la expongas directamente a Internet. Mantenla en una red interna, restringe las IP de origen con `API_WHITELIST_IPS`, requiere autenticación (`API_TOKEN` o usuarios de API + Biscuit), y preferiblemente accede a ella a través de BunkerWeb como un proxy inverso en una ruta difícil de adivinar.

Habilitación rápida (independiente) — publica el puerto de la API; solo para pruebas:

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
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

Recomendado (detrás de BunkerWeb) — no publiques el `8888`; en su lugar, haz un proxy inverso:

```yaml
services:
  bunkerweb-aio:
    image: bunkerity/bunkerweb-all-in-one:1.7.0-alpha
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
      api.example.com_REVERSE_PROXY_HOST: "http://127.0.0.1:8888" # Punto interno de la API

      # Configuración de la API
      SERVICE_API: "yes"
      # Usa credenciales robustas y limita el acceso a IP/redes de confianza (más detalles abajo)
      API_USERNAME: "changeme"
      API_PASSWORD: "StrongP@ssw0rd"
      API_ROOT_PATH: "/api-<unguessable>" # Debe coincidir con REVERSE_PROXY_URL

      # Desactivamos la IU; cámbialo a "yes" para habilitarla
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

Los detalles sobre la autenticación, los permisos (ACL), la limitación de velocidad, TLS y las opciones de configuración están disponibles en la [documentación de la API](api.md).

### Accediendo al asistente de configuración

Mientras no exista un administrador, cualquiera que llegue a `/setup` puede crear esa cuenta: consulta [cómo proteger el asistente de configuración](quickstart-guide.md#protect-the-setup-wizard).

Por defecto, el asistente de configuración se inicia automáticamente cuando ejecutas el contenedor AIO por primera vez. Para acceder a él, sigue estos pasos:

1.  **Inicia el contenedor AIO** como se indicó [anteriormente](#deployment), asegurándote de que `SERVICE_UI=yes` (predeterminado).
2.  **Accede a la UI** a través de tu punto de acceso principal de BunkerWeb, p. ej., `https://tu-dominio`.

> Sigue los siguientes pasos en la [Guía de inicio rápido](quickstart-guide.md#complete-the-setup-wizard) para configurar la Interfaz de Usuario Web.

### Broker de jobs {#aio-job-broker}

La imagen establece `CELERY_BROKER_URL=redis://127.0.0.1:6380/0`. Con el Worker local habilitado,
este valor inicia un Redis dedicado dentro del contenedor. Solo escucha en loopback, limita su
memoria a `256mb` con `noeviction` y persiste la cola mediante AOF en `/data/broker`. Conserva el
volumen `/data` al actualizar. Si alcanza el límite, las nuevas escrituras fallan en lugar de
expulsar jobs en cola o bloqueos temporales de envío de configuración.

La API, el Scheduler, el Worker, la comprobación de salud y los comandos de `docker exec` usan la
misma URL definida en la imagen. Para usar un broker externo, establece `CELERY_BROKER_URL` con
su autenticación y parámetros TLS; el broker integrado queda desactivado. Un valor vacío se
rechaza con el Worker habilitado. `SERVICE_WORKER=no` también desactiva el broker integrado.

`USE_REDIS` y todos los ajustes `REDIS_*` solo configuran el almacén WAF. No redirigen ni desactivan
el broker dedicado, aunque `REDIS_HOST` apunte fuera o `REDIS_SSL=yes`.

### Integración con Redis {#redis-integration}

La imagen **Todo en Uno** de BunkerWeb incluye Redis listo para usar para la [persistencia de baneos e informes](advanced.md#persistence-of-bans-and-reports). Ten en cuenta:

- El servicio Redis integrado solo se inicia cuando `USE_REDIS=yes` **y** `REDIS_HOST` se mantiene en su valor predeterminado (`127.0.0.1`/`localhost`).
- Escucha en la interfaz de loopback del contenedor, por lo que solo está disponible para los procesos del contenedor, no para otros contenedores ni para el host.
- Sobrescribe `REDIS_HOST` únicamente cuando tengas un extremo Redis/Valkey externo disponible; de lo contrario, la instancia integrada no se iniciará.
- Para deshabilitar el almacén WAF, establece `USE_REDIS=no`. El broker dedicado sigue habilitado mientras lo necesite el Worker local.
- **Precedencia de configuración (importante):** el Redis integrado se lanza desde `/var/lib/bunkerweb/redis-runtime.conf`, generado en el arranque copiando `/etc/redis.conf` y añadiendo valores por defecto basados en variables de entorno **solo para las directivas que la configuración no especifica**. Un `/etc/redis.conf` montado siempre gana; las variables de entorno de abajo solo rellenan los huecos.
- **Ajuste de memoria:** los valores por defecto siguen las [buenas prácticas de Redis](features.md#redis-best-practices) — `maxmemory 256mb` y `maxmemory-policy volatile-lru`. Sobrescribe con `REDIS_MAXMEMORY` y `REDIS_MAXMEMORY_POLICY` cuando la configuración no los fije.
- **Sobrescrituras de persistencia:** `REDIS_APPENDONLY=yes|no` alterna AOF (por defecto `yes`); los snapshots RDB se configuran con `REDIS_SAVE` y, opcionalmente, `REDIS_SAVE_0`, `REDIS_SAVE_1`, … aportando cada uno un par `save <segundos> <cambios>` (p. ej. `REDIS_SAVE_0="900 1"`, `REDIS_SAVE_1="300 10"`). Definir cualquiera de ellas reemplaza el conjunto por defecto `900 1 / 300 10 / 60 10000`; un valor vacío emite `save ""`, deshabilitando RDB. Se ignora si la configuración ya declara `save` por su cuenta.
- **Autenticación:** cuando se define `REDIS_PASSWORD` y la configuración no contiene ya `requirepass`, el Redis integrado se lanza con `requirepass` para mantener la coherencia entre el cliente y el servidor de BunkerWeb. El servidor integrado solo admite el usuario predeterminado: define `REDIS_USERNAME` únicamente cuando apuntes a un Redis externo con ACLs.
- Los registros de Redis aparecen con el prefijo `[REDIS]` en los registros de Docker y en `/var/log/bunkerweb/redis.log`.

### Retención de registros {#aio-log-retention}

A diferencia de las demás imágenes Docker, el Todo en Uno mantiene `access.log`, `error.log` y `modsec_audit.log` como archivos reales bajo `/var/log/bunkerweb/`. El flujo de registro los lee para anteponer un prefijo a cada línea y aplicar `HIDE_SERVICE_LOGS`, y tanto el analizador de CrowdSec incluido como el visor de registros de la interfaz web los leen desde el disco.

- La imagen incluye `logrotate` y lo ejecuta cada hora bajo supervisor. Un fallo de rotación se reporta con el prefijo `[LOGROTATE]` en los registros del contenedor.
- La política es la misma que instalan los paquetes de Linux, en `/etc/logrotate.d/bunkerweb`: cada archivo que coincide con `/var/log/bunkerweb/*.log` se rota a diario, o antes si supera los 100 MB, se conservan catorce generaciones numeradas, y la rotación usa `copytruncate`.
- `copytruncate` vacía el archivo en el mismo sitio en lugar de renombrarlo, por lo que conserva su inodo. El flujo de registro, el analizador de CrowdSec y el visor de registros lo siguen a través de una rotación sin necesidad de reiniciar, y ModSecurity sigue escribiendo en el archivo correcto aunque nunca reabre su registro de auditoría.
- Para cambiar el umbral o el número de generaciones, monta tu propio archivo sobre `/etc/logrotate.d/bunkerweb`. Para desactivar la rotación por completo y gestionar tú mismo la retención, monta un archivo vacío sobre esa misma ruta; un volumen montado en `/var/log/bunkerweb` solo cambia dónde viven los datos, no impide que el `logrotate` del contenedor los siga rotando ahí.

Consulta [Retención de los archivos de registro](advanced.md#log-file-retention) para ver cómo lo gestionan las demás integraciones.

### Integración con CrowdSec {#crowdsec-integration}

La imagen Docker **Todo en Uno** de BunkerWeb viene con CrowdSec totalmente integrado, sin necesidad de contenedores adicionales ni configuración manual. Sigue los pasos a continuación para habilitar, configurar y ampliar CrowdSec en tu despliegue.

Por defecto, CrowdSec está **deshabilitado**. Para activarlo, simplemente añade la variable de entorno `USE_CROWDSEC`:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

*   Cuando `USE_CROWDSEC=yes`, el punto de entrada hará lo siguiente:

    1.  **Registrará** e **iniciará** el agente local de CrowdSec (a través de `cscli`).
    2.  **Instalará o actualizará** las colecciones y analizadores predeterminados.
    3.  **Configurará** el bouncer `crowdsec-bunkerweb-bouncer/v1.6`.

!!! warning "El registro inscribe su instancia en la API central de CrowdSec"

    El paso 1 registra el agente en la API central (CAPI) de CrowdSec, y es un intercambio en ambos sentidos. Su instancia **recibe** la lista de bloqueo comunitaria y **envía** una señal por cada alerta generada por un escenario del hub sin modificar: el nombre del escenario, su hash y versión, la marca de tiempo de la decisión, un identificador de máquina y la dirección IP infractora con datos de geolocalización cuando están disponibles. Los escenarios personalizados, los escenarios modificados y las decisiones manuales no se envían. Consulte [Desactivar la API central](#desactivar-la-api-central) si desea una instalación puramente local.

---

#### Colecciones y Analizadores Predeterminados

En el primer inicio (o después de una actualización), estos activos se instalan y mantienen actualizados automáticamente:

| Tipo           | Nombre                                  | Propósito                                                                                                                                                                                                                                                          |
| :------------- | :-------------------------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Colección**  | `bunkerity/bunkerweb`                   | Defiende los servidores Nginx contra una amplia gama de ataques basados en HTTP, desde fuerza bruta hasta intentos de inyección.                                                                                                                                   |
| **Colección**  | `crowdsecurity/appsec-virtual-patching` | Ofrece un conjunto de reglas de estilo WAF actualizado dinámicamente que apunta a CVEs conocidos, parcheado automáticamente a diario para proteger las aplicaciones web de vulnerabilidades recién descubiertas.                                                   |
| **Colección**  | `crowdsecurity/appsec-generic-rules`    | Complementa `crowdsecurity/appsec-virtual-patching` con heurísticas para patrones de ataque genéricos a nivel de aplicación, como enumeración, recorrido de rutas y sondeos automatizados, llenando los vacíos donde las reglas específicas de CVE aún no existen. |
| **Analizador** | `crowdsecurity/geoip-enrich`            | Enriquece los eventos con contexto de GeoIP.                                                                                                                                                                                                                       |

<details>
<summary><strong>Cómo funciona internamente</strong></summary>

El script de punto de entrada invoca:

```bash
cscli hub update
cscli install collection bunkerity/bunkerweb
cscli install collection crowdsecurity/appsec-virtual-patching
cscli install collection crowdsecurity/appsec-generic-rules
cscli install parser     crowdsecurity/geoip-enrich
```

</details>

!!! info "¿No aparece la colección en Docker?"
    Si dentro del contenedor `cscli collections list` sigue sin mostrar `bunkerity/bunkerweb`, ejecuta `docker exec -it bunkerweb-aio cscli hub update` y reinicia después el contenedor (`docker restart bunkerweb-aio`) para actualizar la caché local del hub.

---

#### Añadir Colecciones Adicionales

¿Necesitas más cobertura? Define `CROWDSEC_EXTRA_COLLECTIONS` con una lista de colecciones del Hub separadas por espacios:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_EXTRA_COLLECTIONS="crowdsecurity/apache2 crowdsecurity/mysql" \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

!!! info "Cómo funciona internamente"

    El script recorre cada nombre e instala o actualiza según sea necesario, sin necesidad de pasos manuales.

---

#### Detección de bots (CrowdSec 1.8+)

CrowdSec 1.8 puede responder a una petición sospechosa con un **desafío** en lugar de un baneo: una página que toma la huella del navegador y le hace resolver una prueba de trabajo. BunkerWeb sirve esa página exactamente como CrowdSec la produjo, sobre la URI original y sin llegar a tu aplicación. Está desactivada por defecto; actívala con la colección que lleve el umbral que quieras:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_EXTRA_COLLECTIONS="crowdsecurity/appsec-bot-challenge" \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

`crowdsecurity/appsec-bot-challenge` rechaza a partir de una puntuación de 75; `…-strict` a partir de 45 y `…-permissive` a partir de 100 son alternativas, no capas. El entrypoint instala la colección y añade las configuraciones AppSec que trae a `/etc/crowdsec/acquis.d/appsec.yaml`, de modo que no hace falta nada más. Confirma los rechazos con `docker exec -it bunkerweb-aio cscli alerts list --kind bot-detection`.

!!! warning "Dos requisitos antes de activarla"
    - **Los clientes desafiados necesitan JavaScript y cookies.** Los consumidores de API, las sondas de monitorización y las herramientas de línea de comandos no pueden resolver el desafío y seguirán siendo desafiados; exclúyelos del lado de CrowdSec usando las configuraciones de exclusión que trae el paquete.
    - **El host necesita memoria ejecutable.** El desafío se ofusca mediante un runtime WebAssembly que CrowdSec solo ejecuta en modo compilador, así que el *host* necesita SSE4.1 en amd64 y un núcleo que permita convertir en ejecutable una zona de memoria escribible. En un host endurecido con W^X, o bajo una política restrictiva de seccomp o SELinux, CrowdSec registra `failed to create wasm runtime in compiler mode` al arrancar y la detección de bots queda desactivada.

    Consulta la [documentación de la función CrowdSec](features.md#crowdsec) para la descripción completa.

---

#### Deshabilitar Analizadores Específicos

Si quieres mantener la configuración predeterminada pero deshabilitar explícitamente uno o más analizadores, proporciona una lista separada por espacios a través de `CROWDSEC_DISABLE_PARSERS`:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_DISABLE_PARSERS="crowdsecurity/geoip-enrich foo/bar-parser" \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

Notas:
- La lista se aplica después de que se instalen/actualicen los elementos requeridos; solo se eliminan los analizadores que listas.
- Usa los slugs del hub como se muestra en `cscli parsers list` (p. ej., `crowdsecurity/geoip-enrich`).

---

#### Desactivar la API central

Para ejecutar CrowdSec de forma totalmente local, sin registro y sin tráfico hacia los servidores de CrowdSec, establezca `DISABLE_ONLINE_API` en `true`:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -e DISABLE_ONLINE_API=true \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

Es el mismo nombre de variable que usan las imágenes oficiales de CrowdSec, por lo que una configuración existente sigue siendo válida.

Notas:
- Su instancia deja de **enviar** señales de ataque y de **recibir** la lista de bloqueo comunitaria. La detección y la remediación locales no cambian: los escenarios instalados siguen ejecutándose y baneando.
- El ajuste se lee en cada arranque, así que puede volver a activarlo más adelante. Si la instancia ya estaba registrada, las credenciales almacenadas se eliminan al desactivarlo, y se realiza un nuevo registro si lo vuelve a activar.
- Solo se aplica cuando CrowdSec se ejecuta dentro del contenedor. Si `CROWDSEC_API` apunta a una instancia remota, lo que cuenta es el ajuste de esa instancia.

---

#### Conmutador de AppSec

Las características de [AppSec](https://docs.crowdsec.net/docs/appsec/intro/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) de CrowdSec —impulsadas por las colecciones `appsec-virtual-patching` y `appsec-generic-rules`— están **habilitadas por defecto**.

Para **deshabilitar** toda la funcionalidad de AppSec (WAF/parches virtuales), establece:

```bash
-e CROWDSEC_APPSEC_URL=""
```

Esto desactiva efectivamente el punto final de AppSec para que no se apliquen reglas.

Solo una URL simple `http://127.0.0.1…` o `http://localhost…` (host exacto, puerto y ruta opcionales) cuenta como el AppSec local que sirve la imagen. Cualquier otro valor, incluido uno vacío, desactiva la adquisición de AppSec y sus colecciones: el `/etc/crowdsec/acquis.d/appsec.yaml` empaquetado se aparca como `appsec.yaml.bw-disabled` para que CrowdSec siga arrancando, y se restaura cuando se vuelve a definir una URL local. Si el entrypoint no puede cambiar la adquisición (sistema de archivos de solo lectura o lleno), registra el error y detiene el arranque en lugar de iniciar CrowdSec en un estado roto.

---

#### API Externa de CrowdSec

Si operas una instancia remota de CrowdSec, apunta el contenedor a tu API:

```bash
docker run -d \
  --name bunkerweb-aio \
  -v bw-storage:/data \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_API="https://crowdsec.example.com:8000" \
  -p 80:8080/tcp \
  -p 443:8443/tcp \
  -p 443:8443/udp \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

*   El **registro local** se omite cuando `CROWDSEC_API` no es `127.0.0.1` o `localhost`.
*   **AppSec** se deshabilita por defecto cuando se usa una API externa. Para habilitarlo, establece `CROWDSEC_APPSEC_URL` en tu punto final deseado.
*   El registro del bouncer todavía se realiza contra la API remota.
*   Para reutilizar una clave de bouncer existente, proporciona `CROWDSEC_API_KEY` con tu token pregenerado.

---

!!! tip "Más opciones"
    Para una cobertura completa de todas las opciones de CrowdSec (escenarios personalizados, registros, solución de problemas y más), consulta la [documentación del plugin de BunkerWeb CrowdSec](features.md#crowdsec) o visita el [sitio web oficial de CrowdSec](https://www.crowdsec.net/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs).

## Docker {#docker}

<figure markdown>
  ![Descripción general](assets/img/integration-docker.svg){ align=center, width="600" }
  <figcaption>Integración con Docker</figcaption>
</figure>

Usar BunkerWeb como un contenedor de [Docker](https://www.docker.com/) ofrece un enfoque conveniente y sencillo para probar y utilizar la solución, especialmente si ya estás familiarizado con la tecnología Docker.

Para facilitar tu despliegue en Docker, proporcionamos imágenes preconstruidas listas para usar en [Docker Hub](https://hub.docker.com/r/bunkerity/bunkerweb), compatibles con múltiples arquitecturas. Estas imágenes preconstruidas están optimizadas y preparadas para su uso en las siguientes arquitecturas:

- x64 (64 bits)
- x86
- armv8 (ARM 64 bits)
- armv7 (ARM 32 bits)

Al acceder a estas imágenes preconstruidas desde Docker Hub, puedes obtener y ejecutar rápidamente BunkerWeb dentro de tu entorno Docker, eliminando la necesidad de extensos procesos de configuración. Este enfoque simplificado te permite concentrarte en aprovechar las capacidades de BunkerWeb sin complejidades innecesarias.

Ya sea que estés realizando pruebas, desarrollando aplicaciones o desplegando BunkerWeb en producción, la opción de contenedorización de Docker proporciona flexibilidad y facilidad de uso. Adoptar este método te permite aprovechar al máximo las características de BunkerWeb mientras te beneficias de las ventajas de la tecnología Docker.

```shell
docker pull bunkerity/bunkerweb:1.7.0-alpha
```

Las imágenes de Docker también están disponibles en [GitHub packages](https://github.com/orgs/bunkerity/packages?repo_name=bunkerweb) y se pueden descargar usando la dirección del repositorio `ghcr.io`:

```shell
docker pull ghcr.io/bunkerity/bunkerweb:1.7.0-alpha
```

Los conceptos clave para la integración con Docker incluyen:

- **Variables de entorno**: Configura BunkerWeb fácilmente usando variables de entorno. Estas variables te permiten personalizar varios aspectos del comportamiento de BunkerWeb, como la configuración de red, las opciones de seguridad y otros parámetros.
- **Contenedor del programador**: Gestiona la configuración y ejecuta trabajos usando un contenedor dedicado llamado el [programador](concepts.md#scheduler).
- **Redes**: Las redes de Docker desempeñan un papel vital en la integración de BunkerWeb. Estas redes tienen dos propósitos principales: exponer puertos a los clientes y conectarse a los servicios web ascendentes. Al exponer los puertos, BunkerWeb puede aceptar solicitudes entrantes de los clientes, permitiéndoles acceder a los servicios web protegidos. Además, al conectarse a los servicios web ascendentes, BunkerWeb puede enrutar y gestionar el tráfico de manera eficiente, proporcionando una mayor seguridad y rendimiento.

!!! info "Backend de la base de datos"
    Ten en cuenta que nuestras instrucciones asumen que estás utilizando SQLite como el backend de base de datos predeterminado, según lo configurado por el ajuste `DATABASE_URI`. Sin embargo, también se admiten otros backends de bases de datos. Consulta los archivos docker-compose en la [carpeta misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations) del repositorio para obtener más información.

### Variables de entorno

Las configuraciones se pasan al Programador usando las variables de entorno de Docker:

```yaml
...
services:
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
    environment:
      - MY_SETTING=value
      - ANOTHER_SETTING=another value
    volumes:
      - bw-storage:/data # Esto se usa para persistir la caché y otros datos como las copias de seguridad
...
```

!!! info "Lista completa"
    Para la lista completa de variables de entorno, consulta la [sección de configuraciones](features.md) de la documentación.

!!! tip "Omitir contenedores etiquetados"
    Cuando un contenedor debe ser ignorado por autoconf, establece `DOCKER_IGNORE_LABELS` en el controlador. Proporciona una lista de claves de etiquetas separadas por espacios o comas (por ejemplo `bunkerweb.SERVER_NAME`) o solo el sufijo (`SERVER_NAME`). Cualquier contenedor o fuente de configuración personalizada que lleve una etiqueta coincidente se omite durante el descubrimiento, y la etiqueta se ignora al traducir las configuraciones.

!!! info "KEEP_CONFIG_ON_RESTART"
    A diferencia de los ajustes anteriores, `KEEP_CONFIG_ON_RESTART` es leído directamente por el propio entrypoint del contenedor `bunkerweb` desde su entorno de proceso, no desde el scheduler ni la base de datos, por lo que debe establecerse en el propio contenedor `bunkerweb`. Con `yes` (predeterminado), un reinicio del contenedor conserva la configuración generada previamente, de modo que la instancia sigue aplicando sus controles de acceso mientras pide al scheduler la más reciente. Si la configuración conservada no arranca, la instancia recurre una sola vez a la configuración de carga hasta que el scheduler envíe la más reciente. Una instalación de la configuración interrumpida (contenedor detenido a la fuerza, falta de memoria) nunca se conserva: el siguiente arranque renderiza en su lugar la configuración de carga. Con `no` se renderiza la configuración de carga en cada reinicio.

### Usando secretos de Docker

En lugar de pasar configuraciones sensibles a través de variables de entorno, puedes almacenarlas como secretos de Docker. Para cada configuración que quieras asegurar, crea un secreto de Docker con el nombre que coincida con la clave de la configuración (en mayúsculas). Los scripts de punto de entrada de BunkerWeb cargan automáticamente los secretos desde `/run/secrets` y los exportan como variables de entorno.

Ejemplo:
```bash
# Crear un secreto de Docker para ADMIN_PASSWORD
echo "S3cr3tP@ssw0rd" | docker secret create ADMIN_PASSWORD -
```

Monta los secretos al desplegar:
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

Esto asegura que las configuraciones sensibles se mantengan fuera del entorno y de los registros.

### Programador

El [programador](concepts.md#scheduler) se ejecuta en su propio contenedor, que también está disponible en Docker Hub:

```shell
docker pull bunkerity/bunkerweb-scheduler:1.7.0-alpha
```

!!! info "Configuraciones de BunkerWeb"

    Desde la versión `1.6.0`, el contenedor del Programador es donde defines las configuraciones para BunkerWeb. El Programador luego envía la configuración al contenedor de BunkerWeb.

    ⚠ **Importante**: Todas las configuraciones relacionadas con la API (como `API_HTTP_PORT`, `API_LISTEN_IP`, `API_SERVER_NAME`, `API_WHITELIST_IP`, y `API_TOKEN` si lo usas) **también deben definirse en el contenedor de BunkerWeb**. Las configuraciones deben ser idénticas en ambos contenedores; de lo contrario, el contenedor de BunkerWeb no aceptará las solicitudes de la API del Programador.

    ```yaml
    x-bw-api-env: &bw-api-env
      # Usamos un ancla para evitar repetir las mismas configuraciones en ambos contenedores
      API_HTTP_PORT: "5000" # Valor predeterminado
      API_LISTEN_IP: "0.0.0.0" # Valor predeterminado
      API_SERVER_NAME: "bwapi" # Valor predeterminado
      API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24" # Configura esto según tu red
      # Token opcional; si se establece, el Programador envía Authorization: Bearer <token>
      API_TOKEN: ""

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.7.0-alpha
        environment:
          # Esto establecerá las configuraciones de la API para el contenedor de BunkerWeb
          <<: *bw-api-env
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          # Esto establecerá las configuraciones de la API para el contenedor del Programador
          <<: *bw-api-env
        volumes:
          - bw-storage:/data # Esto se usa para persistir la caché y otros datos como las copias de seguridad
        restart: "unless-stopped"
        networks:
          - bw-universe
    ...
    ```

Se necesita un volumen para almacenar la base de datos SQLite y las copias de seguridad utilizadas por el programador:

```yaml
...
services:
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
    volumes:
      - bw-storage:/data
...
volumes:
  bw-storage:
```

!!! warning "Usar una carpeta local para datos persistentes"
    El programador se ejecuta como un **usuario sin privilegios con UID 101 y GID 101** dentro del contenedor. Esto mejora la seguridad: en caso de que se explote una vulnerabilidad, el atacante no tendrá privilegios completos de root (UID/GID 0).

    Sin embargo, si usas una **carpeta local para datos persistentes**, debes **establecer los permisos correctos** para que el usuario sin privilegios pueda escribir datos en ella. Por ejemplo:

    ```shell
    mkdir bw-data && \
    chown root:101 bw-data && \
    chmod 770 bw-data
    ```

    Alternativamente, si la carpeta ya existe:

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    Si estás utilizando [Docker en modo sin raíz](https://docs.docker.com/engine/security/rootless) o [Podman](https://podman.io/), los UID y GID en el contenedor se mapearán a diferentes en el host. Primero necesitarás verificar tu subuid y subgid iniciales:

    ```shell
    grep ^$(whoami): /etc/subuid && \
    grep ^$(whoami): /etc/subgid
    ```

    Por ejemplo, si tienes un valor de **100000**, el UID/GID mapeado será **100100** (100000 + 100):

    ```shell
    mkdir bw-data && \
    sudo chgrp 100100 bw-data && \
    chmod 770 bw-data
    ```

    O si la carpeta ya existe:

    ```shell
    sudo chgrp -R 100100 bw-data && \
    sudo chmod -R 770 bw-data
    ```

### Imagen bwcli {#bwcli-image}

La imagen dedicada se publica como `bunkerity/bunkerweb-bwcli`:

```shell
docker pull bunkerity/bunkerweb-bwcli:1.7
docker pull bunkerity/bunkerweb-bwcli:latest
docker run --rm bunkerity/bunkerweb-bwcli:1.7 capabilities
```

Para compilarla desde el código, usa el ejemplo con perfil de `misc/dev`:

```shell
cd misc/dev
docker compose -f docker-compose.bwcli.yml --profile tools build bwcli
docker compose -f docker-compose.bwcli.yml --profile tools run --rm bwcli capabilities
```

`bwcli capabilities` comprueba el acceso a la API, la presencia de controladores Python y clientes
de volcado/restauración para SQLite, MySQL, MariaDB y PostgreSQL, y que la ruta de backups sea un
montaje explícito con escritura. La imagen también conserva el volcado de seguridad previo a una
restauración dentro del montaje obligatorio de backups.

| Variable | Función | Predeterminado |
| -------- | ------- | -------------- |
| `BWCLI_API_URL` | Hostname o endpoint HTTP(S) explícito, solo por entorno para evitar que un valor antiguo en la base anule el descubrimiento | sin definir |
| `BWCLI_TIMEOUT` | Tiempo límite de la prueba TCP de capacidades, en segundos | `2` |
| `BWCLI_OUTPUT` | Formato de salida de capacidades | `table` (también `json`) |
| `BWCLI_RESTORE_SAFETY_DIRECTORY` | Directorio del volcado de seguridad previo a restaurar | `/var/lib/bunkerweb/backups/restore-safety` en la imagen dedicada |

La imagen exige montar `/var/lib/bunkerweb/backups` con escritura antes de que cualquier comando
de backup abra la base. `bwcli plugin backup save` acepta `--directory PATH`; `-d` sigue siendo
la opción de depuración del comando del plugin.

Esta imagen dedicada siempre incluye un módulo de base de datos, por lo que la nota de credenciales que sigue no se aplica a ella: en cambio, cuando `bwcli` se ejecuta
**dentro del contenedor de una instancia BunkerWeb** (`docker exec <bw container> bwcli …`, sin
módulo local de base), se autentica con su credencial en `/var/lib/bunkerweb/instance-credential.json`
si existe (una instancia enrolada), o con el `API_TOKEN` global en caso contrario.

### Configuraciones del contenedor del programador

El programador es el worker del plano de control que lee configuraciones, genera configs y las envía a las instancias de BunkerWeb. Las opciones están centralizadas aquí con defaults y valores aceptados.

#### Fuentes de configuración y prioridad

1. Variables de entorno (incluyendo `environment:` de Docker/Compose)
2. Secrets en `/run/secrets/<VAR>` (cargados automáticamente por el entrypoint)
3. Valores predeterminados integrados

#### Referencia de configuración (usuarios avanzados)

##### Runtime y seguridad

| Setting                         | Descripción                                                                                                                                                                                                                                                                                    | Valores aceptados                             | Predeterminado                               |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------- | -------------------------------------------- |
| `HEALTHCHECK_INTERVAL`          | Segundos entre healthchecks del programador                                                                                                                                                                                                                                                    | Segundos enteros                              | `30`                                         |
| `RELOAD_MIN_TIMEOUT`            | Límite inferior, en segundos, del tiempo que el Worker espera a que una instancia responda a una solicitud de recarga: la espera es el mayor valor entre 30 segundos, este valor y 3 segundos por servicio, nunca más de 120 segundos                                                          | Segundos enteros                              | `5`                                          |
| `DISABLE_CONFIGURATION_TESTING` | Saltar pruebas de configuración antes de aplicar                                                                                                                                                                                                                                               | `yes` o `no`                                  | `no`                                         |
| `IGNORE_FAIL_SENDING_CONFIG`    | Recargar las demás instancias aunque una que estaba activa no reciba la configuración                                                                                                                                                                                                                            | `yes` o `no`                                  | `no`                                         |
| `IGNORE_REGEX_CHECK`            | Omitir validación regex de configuraciones                                                                                                                                                                                                                                                     | `yes` o `no`                                  | `no`                                         |
| `TZ`                            | Zona horaria para logs del programador, jobs tipo cron, backups, marcas de tiempo y la programación `JOBS_DAILY_TIME` / `JOBS_WEEKLY_DAY`                                                                                                                                                    | Nombre en base TZ (ej. `UTC`, `Europe/Paris`) | unset (default de contenedor, suele ser UTC) |

`RELOAD_MIN_TIMEOUT`, `DISABLE_CONFIGURATION_TESTING` e `IGNORE_FAIL_SENDING_CONFIG` los leen `push-configs` y la recarga que sigue a un trabajo, y ambos se ejecutan en el Worker, un contenedor aparte. El Scheduler reenvía al Worker, con cada despacho de trabajos, los valores que tiene para estos tres ajustes; por eso conviene configurarlos en el Scheduler: un valor definido solo en el Worker se aplica únicamente cuando el Scheduler no tiene ninguno. Un valor no válido (`yes` o `no`; en `RELOAD_MIN_TIMEOUT`, una duración en segundos) se ignora con una advertencia en el log. Antes de cada despacho, el Scheduler hace ping a todas las instancias y marca como `down` la que no responde, y `push-configs` deja fuera del envío las instancias `down`, con o sin `IGNORE_FAIL_SENDING_CONFIG`: una instancia que ya no responde cuando se despacha un cambio no forma parte de él, y el cambio se da por aplicado para las demás. El ajuste cubre a una instancia que sigue `up` y que luego no acepta el envío: con `yes`, las demás instancias se recargan y el cambio no se marca como aplicado, de modo que el siguiente envío llega a la instancia omitida cuando vuelva. Una instancia que vuelve se resincroniza con el siguiente envío; el Scheduler despacha uno cuando una instancia pasa de `down` a `up`.

El Worker también declara esta espera a la instancia con la solicitud de reload, y la instancia dimensiona su comprobación de configuración (`nginx -t`) a partir de ella: responde dentro de esa espera menos 5 segundos, mientras que una llamada sin ese valor conserva un presupuesto de 25 segundos, de los que la comprobación recibe como máximo 15. Un reload solicitado desde la interfaz web o a través de la API se dimensiona de la misma forma, a partir del número de servicios.

Si un cambio no se puede aplicar, el scheduler vuelve a intentarlo a los 5 minutos y después cada 10 minutos. Guarde un cambio o envíe `SIGHUP` al scheduler para intentarlo de inmediato.

`JOBS_DAILY_TIME` ejecuta los trabajos diarios a la hora local `HH:MM` (predeterminada `03:00`). `JOBS_WEEKLY_DAY` ejecuta los trabajos semanales a esa hora en un día de la semana (predeterminado `sunday`).

##### Base de datos

| Setting                 | Descripción                                                                              | Valores aceptados         | Predeterminado                            |
| ----------------------- | ---------------------------------------------------------------------------------------- | ------------------------- | ----------------------------------------- |
| `DATABASE_URI`          | DSN principal de base de datos (compartido con autoconf e instancias)                    | DSN de SQLAlchemy         | `sqlite:////var/lib/bunkerweb/db.sqlite3` |
| `DATABASE_URI_READONLY` | DSN opcional solo-lectura; el programador cae a solo-lectura si es lo único que funciona | DSN de SQLAlchemy o vacío | unset                                     |

##### Logging

| Setting                         | Descripción                                                                                                                                                                                           | Valores aceptados                                   | Predeterminado                                                                     |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- | ---------------------------------------------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Nivel base / override                                                                                                                                                                                 | `debug`, `info`, `warning`, `error`, `critical`     | `info`                                                                             |
| `LOG_TYPES`                     | Destinos                                                                                                                                                                                              | `stderr`/`file`/`syslog` separados por espacios     | `stderr`                                                                           |
| `SCHEDULER_LOG_TO_FILE`         | Opción heredada de compatibilidad: cuando se define, `LOG_FILE_PATH` toma por defecto `/var/log/bunkerweb/scheduler.log` si `LOG_TYPES` incluye `file` y no definiste `LOG_FILE_PATH` explícitamente. | `yes` o `no`                                        | `no`                                                                               |
| `LOG_FILE_PATH`                 | Ruta de log personalizada (usada cuando `LOG_TYPES` incluye `file`)                                                                                                                                   | Ruta de archivo                                     | `/var/log/bunkerweb/scheduler.log` cuando `LOG_TYPES` contiene `file`, si no unset |
| `LOG_SYSLOG_ADDRESS`            | Destino syslog (`udp://host:514`, `tcp://host:514` o ruta de socket)                                                                                                                                  | Host:puerto, host con prefijo de protocolo o socket | unset                                                                              |
| `LOG_SYSLOG_TAG`                | Ident/tag de syslog                                                                                                                                                                                   | Cadena                                              | `bw-scheduler`                                                                     |

### Configuraciones del contenedor de UI

El contenedor de UI también respeta `TZ` para localizar los logs y las tareas programadas (p. ej. tareas de limpieza iniciadas por la UI).

| Setting | Descripción                                         | Valores aceptados                             | Predeterminado                               |
| ------- | --------------------------------------------------- | --------------------------------------------- | -------------------------------------------- |
| `TZ`    | Zona horaria para logs de UI y acciones programadas | Nombre en base TZ (ej. `UTC`, `Europe/Paris`) | unset (default de contenedor, suele ser UTC) |

#### Logging

| Setting                         | Descripción                                                                              | Valores aceptados                                 | Predeterminado                                           |
| ------------------------------- | ---------------------------------------------------------------------------------------- | ------------------------------------------------- | -------------------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Nivel base / override                                                                    | `debug`, `info`, `warning`, `error`, `critical`   | `info`                                                   |
| `LOG_TYPES`                     | Destinos                                                                                 | `stderr`/`file`/`syslog` separados por espacios   | `stderr`                                                 |
| `LOG_FILE_PATH`                 | Ruta para logging a archivo (usada si `LOG_TYPES` incluye `file` o `CAPTURE_OUTPUT=yes`) | Ruta de archivo                                   | `/var/log/bunkerweb/ui.log` si file/capture, si no unset |
| `LOG_SYSLOG_ADDRESS`            | Destino syslog (`udp://host:514`, `tcp://host:514`, socket)                              | Host:puerto, host con prefijo de protocolo o ruta | unset                                                    |
| `LOG_SYSLOG_TAG`                | Ident/tag de syslog                                                                      | Cadena                                            | `bw-ui`                                                  |
| `CAPTURE_OUTPUT`                | Enviar stdout/stderr de Gunicorn a las salidas de log configuradas                       | `yes` o `no`                                      | `no`                                                     |

### Redes

Por defecto, el contenedor de BunkerWeb escucha (dentro del contenedor) en **8080/tcp** para **HTTP**, **8443/tcp** para **HTTPS**, y **8443/udp** para **QUIC**.

!!! warning "Puertos privilegiados en modo sin raíz o al usar Podman"
    Si estás usando [Docker en modo sin raíz](https://docs.docker.com/engine/security/rootless) y quieres redirigir puertos privilegiados (< 1024) como el 80 y 443 a BunkerWeb, por favor consulta los prerrequisitos [aquí](https://docs.docker.com/engine/security/rootless/#exposing-privileged-ports).

    Si estás usando [Podman](https://podman.io/), puedes reducir el número mínimo para puertos no privilegiados:
    ```shell
    sudo sysctl net.ipv4.ip_unprivileged_port_start=1
    ```

La pila típica de BunkerWeb cuando se usa la integración con Docker contiene los siguientes contenedores:

- BunkerWeb
- Programador
- API
- Worker
- Broker de jobs
- Tus servicios

El stack 1.7 también necesita **API**, **Worker** y **broker de jobs**. El Worker y el broker son
nuevos; la API existía en 1.6, pero ningún stack de referencia la ejecutaba. El Scheduler envía
los jobs a través de la API al broker y el Worker los ejecuta. Sin los tres, el stack puede
parecer sano sin ejecutar ningún job en segundo plano.

Para fines de defensa en profundidad, recomendamos encarecidamente crear al menos tres redes Docker diferentes:

- `bw-services`: para BunkerWeb y tus servicios web
- `bw-universe`: para BunkerWeb, el programador, la API, el worker y el broker de jobs
- `bw-db`: para la base de datos (si estás usando una)

Para asegurar la comunicación entre el programador y la API de BunkerWeb, **autoriza las llamadas a la API**. Usa la configuración `API_WHITELIST_IP` para especificar las direcciones IP y subredes permitidas. Para una protección más fuerte, establece `API_TOKEN` en ambos contenedores; el programador incluirá automáticamente `Authorization: Bearer <token>`.

**Se recomienda encarecidamente usar una subred estática para la red `bw-universe`** para mejorar la seguridad. Al implementar estas medidas, puedes asegurar que solo las fuentes autorizadas puedan acceder a la API de BunkerWeb, reduciendo el riesgo de acceso no autorizado o actividades maliciosas:

```yaml
x-bw-api-env: &bw-api-env
  # Usamos un ancla para evitar repetir las mismas configuraciones en ambos contenedores
  API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
  API_TOKEN: "" # Token de API opcional para acceso autenticado a la API

services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.7.0-alpha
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
    image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
    environment:
      <<: *bw-api-env
      BUNKERWEB_INSTANCES: "bunkerweb" # Esta configuración es obligatoria para especificar la instancia de BunkerWeb
    volumes:
      - bw-storage:/data # Se utiliza para persistir la caché y otros datos como las copias de seguridad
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
        - subnet: 10.20.30.0/24 # Subred estática para que solo las fuentes autorizadas puedan acceder a la API de BunkerWeb
  bw-services:
    name: bw-services
```

### Archivo compose completo

Esta plantilla está en [`misc/integrations/docker.yml`](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations/docker.yml)
y la suite de pruebas la verifica como los demás stacks de referencia. Usa SQLite; las variantes
MariaDB, MySQL, PostgreSQL y Oracle están junto a ella (`docker.mariadb.yml` y similares), y cada
variante `.ui.yml` añade la interfaz web integrada.

```yaml
x-env: &env
  # Spelled out even though it is the default everywhere else: the worker is the one component
  # that reads an unset DATABASE_URI as "no database at all" (worker/app.py::init_worker_db)
  # rather than falling back to this path. Left blank, its jobs record no run and, worse, see
  # compiled defaults instead of the configuration below.
  DATABASE_URI: "sqlite:////var/lib/bunkerweb/db.sqlite3"
  API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
  API_URL: "http://bw-api:8888"
  API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
  CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.7.0-alpha
    restart: "unless-stopped"
    ports:
      - 80:8080
      - 443:8443
    labels:
      - "bunkerweb.INSTANCE=yes"
    environment:
      <<: *env
    volumes:
      - bw-instance-data:/data
    networks:
      - bw-universe
      - bw-services

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
    restart: "unless-stopped"
    depends_on:
      - bunkerweb
    volumes:
      - bw-storage:/data
    environment:
      <<: *env
      BUNKERWEB_INSTANCES: "bunkerweb"
      SERVER_NAME: "www.example.com"
    networks:
      - bw-universe

  bw-api:
    image: bunkerity/bunkerweb-api:1.7.0-alpha
    restart: "unless-stopped"
    volumes:
      # The shared DATABASE_URI selects SQLite at
      # /var/lib/bunkerweb/db.sqlite3 -> /data/lib/db.sqlite3. That file is the database, so the
      # scheduler, the API and the worker all mount this one volume; they run as the same
      # uid/gid (101) and SQLite is opened in WAL mode with a busy timeout. Point DATABASE_URI at
      # a real server (see the docker.<engine>.yml stacks) before putting this under load.
      - bw-storage:/data
    environment:
      <<: *env
      API_USERNAME: "changeme"
      API_PASSWORD: "Ch@ngeme1234"
    networks:
      - bw-universe

  bw-worker:
    image: bunkerity/bunkerweb-worker:1.7.0-alpha
    restart: "unless-stopped"
    depends_on:
      - bw-api
      - bw-jobs-broker
    volumes:
      - bw-storage:/data
    environment:
      <<: *env
      BUNKERWEB_INSTANCES: "bunkerweb"
    networks:
      - bw-universe

  bw-jobs-broker:
    image: valkey/valkey:8-alpine
    # noeviction on purpose: a broker that evicts under memory pressure drops queued
    # jobs on the floor, and nothing upstream would notice.
    # appendonly on purpose: a broker restart must not vaporise queued jobs.
    # AOF, not RDB ("--save" stays empty) — a 60s RDB loss window on a job queue
    # means silently dropped work, which is what the at-least-once acks exist to stop.
    command:
      [
        "valkey-server",
        "--save",
        "",
        "--appendonly",
        "yes",
        "--maxmemory",
        "256mb",
        "--maxmemory-policy",
        "noeviction",
      ]
    volumes:
      - bw-jobs-broker-data:/data
    healthcheck:
      test: ["CMD", "valkey-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 10
      start_period: 5s
    restart: "unless-stopped"
    networks:
      - bw-universe

volumes:
  bw-jobs-broker-data:
  bw-storage:
  bw-instance-data:

networks:
  bw-universe:
    name: bw-universe
    ipam:
      driver: default
      config:
        - subnet: 10.20.30.0/24
  bw-services:
    name: bw-services
```

### Compilar desde el código fuente

Alternativamente, si prefieres un enfoque más práctico, tienes la opción de compilar la imagen de Docker directamente desde el [código fuente](https://github.com/bunkerity/bunkerweb). Compilar la imagen desde el código fuente te da un mayor control y personalización sobre el proceso de despliegue. Sin embargo, ten en cuenta que este método puede tardar un tiempo en completarse, dependiendo de la configuración de tu hardware (puedes tomarte un café ☕ si es necesario).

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
  ![Descripción general](assets/img/integration-linux.svg){ align=center, width="600" }
  <figcaption>Integración con Linux</figcaption>
</figure>

Las distribuciones de Linux compatibles con BunkerWeb (arquitecturas amd64/x86_64 y arm64/aarch64) incluyen:

- Debian 12 "Bookworm"
- Debian 13 "Trixie"
- Ubuntu 22.04 "Jammy"
- Ubuntu 24.04 "Noble"
- Ubuntu 26.04 "Resolute Raccoon"
- Fedora 44
- Red Hat Enterprise Linux (RHEL), CentOS, Rocky Linux y AlmaLinux 8, 9 y 10

### Script de instalación fácil

Para una experiencia de instalación simplificada, BunkerWeb proporciona un script de instalación fácil que maneja automáticamente todo el proceso de configuración, incluida la instalación de NGINX, la configuración del repositorio y la configuración del servicio.

#### Inicio rápido

Para empezar, descarga el script de instalación y su suma de verificación, luego verifica la integridad del script antes de ejecutarlo.

```bash
# Descargar el script y su suma de verificación
curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.7.0-alpha/install-bunkerweb.sh
curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.7.0-alpha/install-bunkerweb.sh.sha256

# Verificar la suma de verificación
sha256sum -c install-bunkerweb.sh.sha256

# Si la verificación es exitosa, ejecuta el script
chmod +x install-bunkerweb.sh
sudo ./install-bunkerweb.sh
```

!!! danger "Aviso de seguridad"
    **Siempre verifica la integridad del script de instalación antes de ejecutarlo.**

    Descarga el archivo de suma de verificación y utiliza una herramienta como `sha256sum` para confirmar que el script no ha sido alterado o manipulado.

    Si la verificación de la suma de verificación falla, **no ejecutes el script**—puede que no sea seguro.

#### Detrás de un proxy

Exporta `HTTP_PROXY` y `HTTPS_PROXY` (o `http_proxy` y `https_proxy`) antes de ejecutar el instalador para dirigir las descargas, la configuración de repositorios, la obtención de claves de firma y las solicitudes del gestor de paquetes a través de tu proxy de salida. La variable opcional `NO_PROXY` (o `no_proxy`) enumera los hosts que omiten el proxy. Los valores en minúsculas tienen prioridad cuando ambas formas están definidas. Conserva estas variables al elevar privilegios, por ejemplo:

```bash
export HTTP_PROXY=http://proxy.example.com:3128
export HTTPS_PROXY=http://proxy.example.com:3128
sudo --preserve-env=HTTP_PROXY,HTTPS_PROXY,NO_PROXY,http_proxy,https_proxy,no_proxy ./install-bunkerweb.sh
```

Tu política de sudo debe permitir conservar estas variables. Estos ajustes se aplican al instalador; configura por separado los ajustes de proxy para la ejecución de BunkerWeb en `/etc/bunkerweb/variables.env`.

La descarga de imágenes Docker también requiere un proxy configurado para el demonio de Docker, por ejemplo mediante el archivo de configuración adicional de systemd `/etc/systemd/system/docker.service.d/http-proxy.conf`.

#### Cómo funciona

El script de instalación fácil es una herramienta poderosa diseñada para simplificar la configuración de BunkerWeb en un sistema Linux nuevo. Automatiza los siguientes pasos clave:

1.  **Análisis del sistema**: Detecta tu sistema operativo y lo verifica contra la lista de distribuciones compatibles.
2.  **Personalización de la instalación**: En modo interactivo, te pide que elijas un tipo de instalación (Todo en uno, Gestor, Trabajador, etc.) y decidas si habilitar el asistente de configuración basado en la web.
3.  **Integraciones opcionales**: Ofrece instalar y configurar automáticamente el [Motor de Seguridad CrowdSec](#crowdsec-integration-with-the-script) y Redis/Valkey para caché y sesiones compartidas.
4.  **Gestión de dependencias**: Instala la versión correcta de NGINX requerida por BunkerWeb desde fuentes oficiales y bloquea la versión para evitar actualizaciones no deseadas.
5.  **Instalación de BunkerWeb**: Añade el repositorio de paquetes de BunkerWeb, instala los paquetes necesarios y bloquea la versión.
6.  **Configuración del servicio**: Configura y habilita los servicios `systemd` correspondientes a tu tipo de instalación elegido.
7.  **Guía post-instalación**: Proporciona los siguientes pasos claros para ayudarte a empezar con tu nueva instancia de BunkerWeb.

#### Instalación interactiva

Cuando se ejecuta sin ninguna opción, el script entra en un modo interactivo que te guía a través del proceso de configuración. El flujo interactivo usa una TUI en línea mediante [gum](https://github.com/charmbracelet/gum) (Charmbracelet, MIT, binario estático de ~5 MB) — menús con flechas y cursor `❯`, campos de contraseña enmascarados.

!!! info "gum se obtiene de forma efímera en la primera ejecución interactiva"
    El instalador descarga gum la primera vez que se necesita una indicación interactiva y lo ejecuta desde un directorio temporal durante el script — **no se instala nada a nivel del sistema**:

    - Descarga el `gum_${VERSION}_${ARCH}.tar.gz` oficial desde la [release de GitHub](https://github.com/charmbracelet/gum/releases) por HTTPS (TLS 1.2+, rechaza redirecciones HTTP, timeout de conexión 10 s / total 30 s).
    - Verifica el tarball contra un **SHA256 fijado en este script** (ancla de confianza local — tanto la suma del propio script como la del binario gum deben coincidir).
    - Si `cosign` está instalado: también verifica el `checksums.txt` ascendente mediante su bundle de Sigstore (`checksums.txt.sigstore.json`) contra la identidad OIDC de GitHub-Actions de Charm (`https://github.com/charmbracelet/gum/...`) como defensa en profundidad, y cruza-verifica que el hash fijado coincide con el valor que Charm publicó para este tarball exacto.
    - Extrae el binario en un directorio temporal con permiso de ejecución (`/var/tmp/bw-gum.XXXXXX` por defecto; `/tmp`, `$XDG_RUNTIME_DIR` o `$HOME/.cache` cuando `/var/tmp` está montado `noexec`).
    - Añade el directorio temporal al `PATH` para el resto de la ejecución y lo elimina al salir del script (a través de un trap `EXIT`, incluso ante fallos con `set -e` o señales).

    **Lo que queda en disco al salir el instalador:** nada. Sin `/etc/apt/sources.list.d/charm.list`, sin clave GPG en `apt`/`rpm`, sin binario `gum` en `/usr/bin`/`/usr/local/bin`, sin entrada en la base de paquetes. El instalador nunca registra una fuente apt o dnf de terceros.

    Si gum no se puede descargar — anfitrión aislado, fallo de red, SHA256 incorrecto — el instalador usa un `whiptail` ya presente en el sistema (comúnmente preinstalado en imágenes cloud Debian/Ubuntu vía el paquete `newt`). Si no hay ni gum ni whiptail disponibles, recurre a **indicaciones de texto plano**.

Pasa `--no-tui` (o establece `BW_INSTALL_TUI=no`) para saltar todos los niveles de TUI, o `--tui` para abortar si ningún nivel de TUI puede renderizar. **Instalaciones aisladas (air-gapped)**: combina `--no-tui` con `--yes` y los flags `--*` / variables `*_INPUT` apropiados; no se hace ninguna llamada de red para la capa de TUI.

Si el instalador recibe la entrada por una tubería (`curl … | bash`) o si stdin no es un TTY, termina con un error claro en lugar de recorrer todos los valores predeterminados — en ese caso usa `--yes` junto con los flags `--*` adecuados para las instalaciones no interactivas.

Se te pedirá que tomes las siguientes decisiones:

1.  **Tipo de instalación**: Selecciona los componentes que quieres instalar.
    *   **Pila completa (predeterminado)**: Una instalación todo en uno que incluye BunkerWeb, el Programador y la Interfaz de Usuario Web.
    *   **Gestor**: Instala el Programador y la Interfaz de Usuario Web, destinado a gestionar uno o más trabajadores remotos de BunkerWeb. Incluye el servicio API, a través del cual funcionan el Programador y la Interfaz de Usuario Web.
    *   **Trabajador**: Instala solo la instancia de BunkerWeb, que puede ser gestionada por un Gestor remoto.
    *   **Solo Programador**: Instala solo el componente del Programador.
    *   **Solo Interfaz de Usuario Web**: Instala solo el componente de la Interfaz de Usuario Web.
    *   **Solo API**: Instala solo el servicio API para acceso programático.
2.  **Asistente de configuración**: Elige si habilitar el asistente de configuración basado en la web cuando el modo seleccionado incluye la UI web y admite el asistente. El modo Gestor siempre deshabilita el asistente.
3.  **Integración con CrowdSec**: Opta por instalar el motor de seguridad CrowdSec para una protección avanzada contra amenazas en tiempo real. La pregunta interactiva solo se muestra en las instalaciones de Pila completa; los flags de la CLI también pueden habilitar CrowdSec en las instalaciones de Gestor.
4.  **CrowdSec AppSec**: Si eliges instalar CrowdSec, también puedes habilitar el componente de Seguridad de Aplicaciones (AppSec), que añade capacidades de WAF.
5.  **Redis/Valkey**: Activa Redis/Valkey para compartir sesiones, métricas y datos de seguridad entre nodos (clustering y balanceo). Instalación local o servidor existente. Disponible solo para Pila completa y Gestor.
6.  **Base de datos**: Para las instalaciones de Pila completa y Gestor, elige SQLite, una instalación local de MariaDB/PostgreSQL o una base de datos externa existente.
7.  **Usuario administrador de la UI web**: Para las instalaciones que incluyen la UI, elige si crear de antemano el primer usuario administrador. El instalador propone crearlo por defecto cuando el asistente está deshabilitado.
8.  **Resolvers DNS**: Para instalaciones de Pila completa, Gestor y Trabajador, elija DNS4EU, Quad9, Cloudflare, Google y/o una lista personalizada de IPs de resolvers. El valor predeterminado es DNS4EU y Cloudflare (`86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1`).
9.  **API interna HTTPS**: Para instalaciones de Pila completa, Gestor y Trabajador, elija si habilitar HTTPS para la comunicación API interna entre el programador/gestor y las instancias BunkerWeb/trabajador (predeterminado: solo HTTP).
10. **Servicio de API**: Las instalaciones Pila completa, Gestor y Solo Programador ejecutan siempre el servicio API, a través del cual funcionan el Programador y la Interfaz de Usuario Web. No se pregunta.

!!! info "Instalaciones de Gestor y Programador"
    Si eliges el tipo de instalación **Gestor** o **Solo Programador**, también se te pedirá que proporciones las direcciones IP o los nombres de host de tus instancias de trabajador de BunkerWeb. Esta lista es opcional durante la instalación; si la dejas vacía, el instalador avisa y puedes añadir workers más tarde.

#### Opciones de línea de comandos

Para configuraciones no interactivas o automatizadas, el script se puede controlar con indicadores de línea de comandos:

**Opciones generales:**

| Opción                  | Descripción                                                                                                                                                                          |
| :---------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `-v, --version VERSION` | Especifica la versión de BunkerWeb a instalar (p. ej., `1.7.0~alpha`).                                                                                                               |
| `-w, --enable-wizard`   | Habilita el asistente de configuración.                                                                                                                                              |
| `-n, --no-wizard`       | Deshabilita el asistente de configuración.                                                                                                                                           |
| `-y, --yes`             | Se ejecuta en modo no interactivo usando las respuestas predeterminadas para todas las preguntas.                                                                                    |
| `--tui`                 | Exige una TUI (gum descargado o whiptail existente) y aborta si ningún nivel de TUI puede mostrarse.                                                                                 |
| `--no-tui`              | Deshabilita todos los niveles de TUI y usa indicaciones de texto plano. Equivale a `BW_INSTALL_TUI=no`.                                                                              |
| `-f, --force`           | Fuerza a que la instalación continúe incluso en una versión de SO no compatible.                                                                                                     |
| `--force-type-change`   | Permite que `--<type>` difiera del tipo de instalación detectado al actualizar (solo para migraciones HA intencionadas).                                                             |
| `-q, --quiet`           | Instalación silenciosa (suprime la salida; implica `--yes`).                                                                                                                         |
| `--api`, `--enable-api` | Ejecuta el servicio API (FastAPI, systemd); siempre activo en Pila completa, Gestor y Solo Programador. |
| `--no-api`              | Sin API en este host: define `API_URL` y `API_TOKEN` hacia una API de otro host. |
| `--server-ip IP`        | Dirección IPv4 o nombre de host (de 1 a 253 caracteres de `A-Za-z0-9.-`) que se muestra en las URL posteriores a la instalación. Anula la detección automática. No se lee del entorno. |
| `--epel`                | Instala `epel-release` en las distribuciones de la familia RHEL si falta.                                                                                                            |
| `--no-epel`             | No instala `epel-release` en las distribuciones de la familia RHEL.                                                                                                                  |
| `-h, --help`            | Muestra el mensaje de ayuda con todas las opciones disponibles.                                                                                                                      |
| `--dry-run`             | Muestra lo que se instalaría sin hacerlo.                                                                                                                                            |

**Tipos de instalación:**

| Opción             | Descripción                                                                           |
| :----------------- | :------------------------------------------------------------------------------------ |
| `--full`           | Instalación de pila completa (BunkerWeb, Programador, UI). Este es el predeterminado. |
| `--manager`        | Instala el Programador y la UI para gestionar trabajadores remotos.                   |
| `--worker`         | Instala solo la instancia de BunkerWeb.                                               |
| `--scheduler-only` | Instala solo el componente del Programador.                                           |
| `--ui-only`        | Instala solo el componente de la Interfaz de Usuario Web.                             |
| `--api-only`       | Instala solo el servicio API (puerto 8888).                                           |

**Integraciones de seguridad:**

| Opción                  | Descripción                                                             |
| :---------------------- | :---------------------------------------------------------------------- |
| `--crowdsec`            | Instala y configura el motor de seguridad CrowdSec.                     |
| `--no-crowdsec`         | Omite la instalación de CrowdSec.                                       |
| `--crowdsec-appsec`     | Instala CrowdSec con el componente AppSec (incluye capacidades de WAF). |
| `--redis`               | Instala y configura Redis localmente.                                   |
| `--no-redis`            | Omite la integración de Redis.                                          |
| `--redis-flavor FLAVOR` | Variante de la instalación local: `redis` (predeterminada) o `valkey`.  |

**Opciones avanzadas:**

| Opción                            | Descripción                                                                                                                                  |
| :-------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------- |
| `--instances "IP1 IP2"`           | Lista de instancias de BunkerWeb separadas por espacios (opcional para los modos manager/scheduler; puedes añadir workers más tarde).        |
| `--manager-ip IPs`                | IPs del manager/scheduler para la lista blanca (requerido para worker en modo no interactivo).                                               |
| `--dns-resolvers "IP1 IP2"`       | IPs de resolvers DNS personalizados (para instalaciones full, manager o worker).                                                             |
| `--api-https`                     | Habilitar HTTPS para la comunicación API interna (predeterminado: solo HTTP).                                                                |
| `--backup-dir PATH`               | Directorio para almacenar la copia de seguridad automática antes de la actualización.                                                        |
| `--no-auto-backup`                | Omitir copia de seguridad automática (DEBE haberla hecho manualmente).                                                                       |
| `--redis-host HOST`               | Host Redis para un servidor Redis/Valkey existente.                                                                                          |
| `--redis-port PORT`               | Puerto Redis para un servidor Redis/Valkey existente.                                                                                        |
| `--redis-database DB`             | Número de base de datos Redis.                                                                                                               |
| `--redis-username USER`           | Usuario Redis (Redis 6+).                                                                                                                    |
| `--redis-password PASS`           | Contraseña Redis.                                                                                                                            |
| `--redis-bind IP`                 | Dirección de enlace de Redis/Valkey para una instalación local de Manager (valor propuesto por defecto: `0.0.0.0`).                          |
| `--redis-no-password`             | Omite el `requirepass` generado automáticamente al enlazar Redis/Valkey más allá del loopback.                                               |
| `--redis-maxmemory MB`            | Límite de memoria en MB; `0` o `unlimited` mantiene el valor predeterminado de la distribución.                                              |
| `--redis-maxmemory-policy POLICY` | Política de expulsión para Redis/Valkey local (predeterminada: `volatile-lru`).                                                              |
| `--redis-ssl`                     | Habilitar SSL/TLS para la conexión Redis.                                                                                                    |
| `--redis-no-ssl`                  | Deshabilitar SSL/TLS para la conexión Redis.                                                                                                 |
| `--redis-ssl-verify`              | Verificar el certificado SSL de Redis.                                                                                                       |
| `--redis-no-ssl-verify`           | No verificar el certificado SSL de Redis.                                                                                                    |

**Opciones de base de datos (solo `--full` / `--manager`):**

| Opción               | Descripción                                                                                                                                                                                                      |
| :------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--database ENGINE`  | Estrategia: `mariadb` o `postgresql` (instalación local automática), `external` (usa una base de datos remota existente), `none` (SQLite).                                                                        |
| `--db-engine ENGINE` | Motor de la base de datos externa: `mariadb`, `mysql` o `postgresql`. Implica `--database external` cuando se indica por sí solo.                                                                                 |
| `--db-host HOST`     | Host de la base de datos externa (FQDN o IP).                                                                                                                                                                    |
| `--db-port PORT`     | Puerto TCP de la base de datos externa (valores predeterminados: 3306 para `mariadb`/`mysql`, 5432 para `postgresql`).                                                                                            |
| `--db-name NAME`     | Nombre de la base de datos (predeterminado: `bw_db`).                                                                                                                                                            |
| `--db-user USER`     | Usuario de la base de datos (predeterminado: `bunkerweb`).                                                                                                                                                       |
| `--db-password PASS` | Contraseña de la base de datos — obligatoria con `--database external`. Reglas: 8+ caracteres, sin comillas, barra invertida ni acento grave.                                                                     |
| `--db-ssl`           | Usa SSL/TLS para la conexión con la base de datos externa.                                                                                                                                                       |
| `--db-no-ssl`        | No usa SSL/TLS para la conexión con la base de datos externa.                                                                                                                                                    |
| `--db-ssl-verify`    | Verifica el certificado del servidor de la base de datos externa.                                                                                                                                                |
| `--db-no-ssl-verify` | Usa SSL pero omite la verificación del certificado.                                                                                                                                                              |
| `--db-skip-probe`    | No sondea la conectividad con la base de datos externa desde este host. Útil cuando el cliente del motor no está instalado localmente, o cuando la base de datos solo es accesible desde el segmento de red del scheduler. |

**Usuario administrador de la UI web (solo `--full` / `--manager` / `--ui-only`):**

Cuando no se indica ningún flag de administrador de la UI, el instalador interactivo ofrece una pregunta para crear el usuario administrador de la UI web en los tipos de instalación que incluyen la UI. La respuesta predeterminada cambia según el estado del asistente: **Sí** cuando el asistente está deshabilitado (siempre en modo manager; en los demás modos cuando se pasa `--no-wizard`), porque de lo contrario la UI no tiene un inicio de sesión inicial. **No** cuando el asistente está habilitado, porque el asistente recoge el usuario administrador en el primer arranque. Los operadores aún pueden optar por crear el administrador de antemano incluso con el asistente habilitado, lo que omite el paso de administrador del asistente.

| Opción                     | Descripción                                                                                                                                                                                                     |
| :------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--ui-admin-user NAME`     | Crea de antemano el primer usuario administrador de la UI web con este nombre (omite el paso de administrador del asistente de configuración).                                                                  |
| `--ui-admin-password PASS` | Contraseña del usuario administrador. Implica la creación del administrador; el nombre de usuario es `admin` si se omite. Se genera automáticamente si se omite. Reglas: 8+ caracteres, minúscula/mayúscula/dígito/especial. |
| `--no-ui-admin`            | Omite por completo la pregunta de creación del usuario administrador. Si el asistente está deshabilitado, la UI se queda sin inicio de sesión inicial hasta que las credenciales se configuren de otra forma.    |
| `--ui-https-selfsigned`    | (solo `--manager`) Genera un certificado autofirmado y habilita HTTPS en el listener de la UI web.                                                                                                              |
| `--no-ui-https-selfsigned` | (solo `--manager`) Deshabilita el HTTPS autofirmado de la UI del manager.                                                                                                                                       |

!!! warning "Notas sobre la base de datos externa"

    - `--database external` requiere `--db-engine`, `--db-host` y `--db-password` en modo no interactivo. `--db-name` y `--db-user` tienen valores predeterminados.
    - En producción, combina siempre `--db-ssl` con `--db-ssl-verify`. `--db-no-ssl-verify` acepta certificados no autenticados y deja el canal expuesto a un MitM activo.
    - El instalador sondea la conectividad una vez construido el DSN. Si el cliente del motor (`mariadb` / `mysql` / `psql`) no está instalado localmente, avisa y omite el sondeo. Si el sondeo se ejecuta y falla, el modo interactivo pregunta si se escribe el DSN de todos modos; el modo no interactivo aborta salvo que se indique `--db-skip-probe`.
    - Sustituye `YourStrongDbPassword` / `YourStrongUiPassw0rd!` de los ejemplos siguientes por valores de un gestor de secretos antes de ejecutar el comando.

**Ejemplo de uso:**

```bash
# Ejecutar en modo interactivo (recomendado para la mayoría de los usuarios)
sudo ./install-bunkerweb.sh

# Instalación no interactiva con valores predeterminados (pila completa, asistente habilitado)
sudo ./install-bunkerweb.sh --yes

# Instalar un nodo Trabajador de forma interactiva sin el asistente de configuración
sudo ./install-bunkerweb.sh --worker --no-wizard

# Instalar una versión específica
sudo ./install-bunkerweb.sh --version 1.7.0~alpha

# Configuración del Gestor con instancias de trabajador remotas (opcional en el momento de la instalación)
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11"

# Gestor con comunicación API interna HTTPS
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11" --api-https

# Trabajador con resolvers DNS personalizados y API interna HTTPS
sudo ./install-bunkerweb.sh --worker --dns-resolvers "1.1.1.1 1.0.0.1" --api-https

# Instalación completa con CrowdSec y AppSec
sudo ./install-bunkerweb.sh --crowdsec-appsec

# Instalación del Gestor con CrowdSec habilitado desde la CLI
sudo ./install-bunkerweb.sh --manager --crowdsec

# Instalación completa con un servidor Redis existente
sudo ./install-bunkerweb.sh --redis-host redis.example.com --redis-password "your-strong-password"

# Instalación completa con una base de datos MariaDB externa existente
sudo ./install-bunkerweb.sh --yes --no-wizard \
    --database external --db-engine mariadb \
    --db-host mariadb.example.com --db-port 3306 \
    --db-name bw_db --db-user bunkerweb --db-password 'YourStrongDbPassword' \
    --db-ssl --db-ssl-verify \
    --ui-admin-user admin --ui-admin-password 'YourStrongUiPassw0rd!'

# Instalación completa con una base de datos PostgreSQL externa existente
sudo ./install-bunkerweb.sh --yes --no-wizard \
    --database external --db-engine postgresql \
    --db-host pg.example.com --db-port 5432 \
    --db-name bw_db --db-user bunkerweb --db-password 'YourStrongDbPassword' \
    --ui-admin-user admin --ui-admin-password 'YourStrongUiPassw0rd!'

# Crear de antemano el usuario administrador en una instalación completa (la contraseña aleatoria se muestra al final)
sudo ./install-bunkerweb.sh --no-wizard --ui-admin-user admin

# Instalación silenciosa no interactiva
sudo ./install-bunkerweb.sh --quiet --yes

# Vista previa de la instalación sin ejecutarla
sudo ./install-bunkerweb.sh --dry-run

# Habilitar la API durante la instalación fácil (no interactiva)
sudo ./install-bunkerweb.sh --yes --api

# Error: CrowdSec no se puede usar con instalaciones worker, scheduler-only, ui-only o api-only
# sudo ./install-bunkerweb.sh --worker --crowdsec  # Esto fallará

# Error: el servicio API no está disponible para instalaciones de trabajador
# sudo ./install-bunkerweb.sh --worker --api  # Esto fallará

# Instalación no interactiva del Gestor sin trabajadores iniciales (el instalador avisa; añada trabajadores más tarde)
sudo ./install-bunkerweb.sh --manager --yes

# Instalar en modo solo API
sudo ./install-bunkerweb.sh --api-only

# Gestor con el servicio API habilitado
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11" --api
```

!!! warning "Notas importantes sobre la compatibilidad de las opciones"

    **Limitaciones de CrowdSec:**

    - Las opciones de CrowdSec (`--crowdsec`, `--crowdsec-appsec`) son compatibles con los tipos de instalación `--full` (predeterminado) y `--manager`
    - La pregunta interactiva de CrowdSec solo se muestra en la pila completa; usa los flags de la CLI para Manager
    - No se pueden usar con instalaciones `--worker`, `--scheduler-only`, `--ui-only` o `--api-only`

    **Limitaciones de Redis:**

    - Las opciones Redis (`--redis`, `--redis-*`) solo son compatibles con los tipos de instalación `--full` (predeterminado) y `--manager`
    - No se pueden usar con instalaciones `--worker`, `--scheduler-only`, `--ui-only` o `--api-only`

    **Disponibilidad del servicio API:**

    - El servicio API externo (puerto 8888) se ejecuta siempre con los tipos de instalación `--full`, `--manager` y `--scheduler-only`
    - No está disponible para instalaciones `--worker` o `--ui-only`
    - Usa `--api-only` para una instalación dedicada del servicio API

    **Requisitos de las instancias:**

    - La opción `--instances` solo es válida con los tipos de instalación `--manager` y `--scheduler-only`
    - La lista es opcional durante la instalación; si está vacía, el instalador avisa y puedes añadir workers más tarde
    - Formato: `--instances "192.168.1.10 192.168.1.11 192.168.1.12"`

    **Interactivo vs no interactivo:**

    - El modo interactivo (predeterminado) pedirá los valores requeridos que falten
    - El modo no interactivo (`--yes`) sigue requiriendo los valores que no se pueden fijar por defecto de forma segura, como `--manager-ip` en las instalaciones Worker y los campos mínimos de la base de datos externa (`--db-engine`, `--db-host` y `--db-password`)

#### Secretos, actualizaciones e instalaciones reanudadas {#installer-upgrades-and-resumes}

- **Contraseñas desde el entorno.** `BW_DB_PASSWORD`, `BW_UI_ADMIN_PASSWORD` y `BW_REDIS_PASSWORD` se validan igual que `--db-password`, `--ui-admin-password` y `--redis-password`, y se rechaza una contraseña que contenga un salto de línea.
- **Sin pregunta por la IP del servidor.** El instalador nunca pregunta por la IP del servidor. Una primera instalación muestra una nota que indica qué dirección usan las URL; pase `--server-ip` para elegir otra.
- **Actualizaciones nativas.** Una actualización instala la versión de NGINX que exige el nuevo paquete de BunkerWeb, incluso cuando NGINX está retenido (`apt-mark hold`) o bloqueado por versión (`dnf versionlock`), y comprueba que ambos paquetes se descargan antes de detener ningún servicio. Si falla la instalación de los paquetes, el script vuelve a iniciar los servicios detenidos y restaura las retenciones o bloqueos de versión originales cuando puede verificar que están instalados los paquetes anteriores o los nuevos. En caso contrario los deja como están e imprime comandos de recuperación. Una solicitud de una versión anterior a la instalada se rechaza antes de cualquier cambio, porque la base de datos no se revierte: restaure en su lugar la copia de seguridad tomada antes de la actualización (consulte [Actualización](upgrading.md)).
- **Instalaciones reanudadas.** Cuando se reanuda una instalación interrumpida, el instalador lista las opciones que volvió a pasar con un valor distinto del guardado. Una ejecución desatendida (`--yes`) se detiene en lugar de usar en silencio los valores guardados.
- **Instalaciones Docker.** El `.env` generado rechaza un valor que Compose cortaría o recortaría: un valor que contenga ` #`, con espacios en los bordes o con un salto de línea. El `TOTP_ENCRYPTION_KEYS` que escribe lo acepta la interfaz web (43 caracteres); en una reejecución de la misma versión, una llave inutilizable se reemplaza, y los usuarios con autenticación de dos factores inician sesión una vez con un código de recuperación y vuelven a registrarse. Una reejecución que encuentra el MariaDB incluido sin healthcheck lo añade, lo que recrea `bw-db` sobre su volumen de datos (un archivo compose editado a mano se deja como está), y `bw-scheduler` arranca entonces cuando `bw-db` está sano. La copia de seguridad previa a la actualización va a un directorio privado, y `.env.bak` conserva el `DATABASE_URI` y las contraseñas anteriores, así que protéjalo o elimínelo una vez confirmada la actualización.

#### Integración de CrowdSec con el script {#crowdsec-integration-with-the-script}

Si optas por instalar CrowdSec durante la configuración interactiva, el script automatiza completamente su integración con BunkerWeb:

- Añade el repositorio oficial de CrowdSec e instala el agente.
- Crea un nuevo archivo de adquisición para que CrowdSec analice los registros de BunkerWeb (`access.log`, `error.log` y `modsec_audit.log`).
- Instala colecciones esenciales (`bunkerity/bunkerweb`) y analizadores (`crowdsecurity/geoip-enrich`).
- Registra un bouncer para BunkerWeb y configura automáticamente la clave de la API en `/etc/bunkerweb/variables.env`.
- Si también seleccionas el **Componente AppSec**, instala las colecciones `appsec-virtual-patching` y `appsec-generic-rules` y configura el punto final de AppSec para BunkerWeb.

Esto proporciona una integración perfecta y lista para usar para una potente prevención de intrusiones.

#### Consideraciones sobre RHEL

!!! warning "Soporte de base de datos externa en sistemas basados en RHEL"
    Si planeas usar una base de datos externa (recomendado para producción), debes instalar el paquete de cliente de base de datos apropiado:

    ```bash
    # Para MariaDB
    sudo dnf install mariadb

    # Para MySQL
    sudo dnf install mysql

    # Para PostgreSQL
    sudo dnf install postgresql
    ```

    Esto es necesario para que el Programador de BunkerWeb se conecte a tu base de datos externa.

#### Copias de seguridad de PostgreSQL en Debian/Ubuntu {#debian-ubuntu-postgresql-backups}

!!! warning "Versión principal del cliente PostgreSQL"
    Debian 12 (Bookworm) incluye el cliente PostgreSQL 15; Debian 13 (Trixie), 17; Ubuntu 22.04 (Jammy), 14; Ubuntu 24.04 (Noble), 16; Ubuntu 26.04 (Resolute), 18. Si la versión principal del servidor PostgreSQL externo es más reciente, las copias programadas y `bwcli plugin backup save` fallan con `server version mismatch` de `pg_dump`. Instala manualmente el cliente `postgresql-client-<N>` correspondiente desde el [repositorio oficial PGDG para Debian](https://www.postgresql.org/download/linux/debian/) o [Ubuntu](https://www.postgresql.org/download/linux/ubuntu/) en el equipo que ejecuta el worker de Celery para las copias programadas o el comando de copia manual. Configura `PG_MAJOR` abajo con la versión principal del servidor (`18` es un ejemplo); estos comandos solo instalan el cliente, no un servidor de base de datos.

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

    Comprueba que `pg_dump --version` indique el cliente correspondiente antes de realizar copias. El instalador solo muestra esta advertencia; no configura PGDG ni instala un cliente más reciente.

#### Después de la instalación

Una vez completada la instalación, el script ofrece los siguientes pasos específicos de cada modo para ayudarte a poner en marcha tu despliegue de BunkerWeb.

**Resumen de los modos de instalación:**

| Modo           | Componentes                | Puertos                                                                                | Archivos de configuración                                                                                                    |
| -------------- | -------------------------- | -------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Pila completa  | BunkerWeb + Scheduler + UI | HTTP/HTTPS (80/443), UI (7000), API interna (5000), API externa (8888)       | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/scheduler.env`, `/etc/bunkerweb/ui.env`, `/etc/bunkerweb/api.env`  |
| Gestor         | Scheduler + UI             | UI (7000), API interna (5000), API externa (8888)                            | `/etc/bunkerweb/scheduler.env`, `/etc/bunkerweb/ui.env`, `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/api.env`  |
| Trabajador     | Solo BunkerWeb             | HTTP/HTTPS (80/443)                                                                    | `/etc/bunkerweb/variables.env`                                                                                               |
| Solo Scheduler | Scheduler                  | API interna (5000)                                                                     | `/etc/bunkerweb/scheduler.env`, `/etc/bunkerweb/variables.env`                                                               |
| Solo UI        | UI web                     | UI (7000)                                                                              | `/etc/bunkerweb/ui.env`                                                                                                      |
| Solo API       | API externa                | API (8888)                                                                             | `/etc/bunkerweb/api.env`                                                                                                     |

**Con el asistente de configuración habilitado (solo Pila completa):**

Mientras no exista un administrador, cualquiera que llegue a `/setup` puede crear esa cuenta: consulta [cómo proteger el asistente de configuración](quickstart-guide.md#protect-the-setup-wizard).

1. Accede al asistente de configuración en: `https://tu-ip-de-servidor/setup`
2. Sigue la configuración guiada para configurar tu primer servicio protegido
3. Configura los certificados SSL/TLS y otras configuraciones de seguridad

**Sin el asistente de configuración:**

Según tu tipo de instalación:

- **Pila completa**: Edita `/etc/bunkerweb/variables.env` para configurar BunkerWeb y luego reinicia: `sudo systemctl restart bunkerweb bunkerweb-scheduler`
- **Gestor**: Si no configuraste una base de datos durante la instalación, configura la conexión a la base de datos compartida (`DATABASE_URI`) para el Scheduler y la UI web. La UI web escucha por defecto en `127.0.0.1:7000`; expónla de forma intencionada mediante un reverse proxy, un túnel SSH o cambiando `LISTEN_ADDR`.
- **Trabajador**: Edita `/etc/bunkerweb/variables.env` para configurar BunkerWeb y luego reinicia: `sudo systemctl restart bunkerweb`
- **Solo Scheduler**: Configura `DATABASE_URI` en `/etc/bunkerweb/scheduler.env` y luego reinicia: `sudo systemctl restart bunkerweb-scheduler`
- **Solo UI**: Configura `DATABASE_URI` en `/etc/bunkerweb/ui.env` y luego reinicia: `sudo systemctl restart bunkerweb-ui`
- **Solo API**: Configura `DATABASE_URI` en `/etc/bunkerweb/api.env` y luego reinicia: `sudo systemctl restart bunkerweb-api`

!!! info "Configuración de la base de datos"
    Los despliegues independientes de Manager, Scheduler, UI y API necesitan una base de datos compartida mediante el ajuste `DATABASE_URI`. Cuando el script de instalación fácil instala o configura una base de datos para el modo Pila completa o Gestor, escribe `DATABASE_URI` en `/etc/bunkerweb/variables.env`; de lo contrario, defínelo manualmente en los archivos de entorno del servicio. El formato es: `mariadb+pymysql://user:password@host:port/database` (o `postgresql://`, `mysql+pymysql://`, `sqlite:////path/to/db.sqlite`).

!!! info "Configuración del broker de jobs"
    Desde 1.7 el Scheduler solo *envía* jobs; `bunkerweb-worker` (Celery) los ejecuta y se comunican
    mediante un **broker** Redis/Valkey. Sin un broker accesible el stack puede parecer sano pero
    no renueva certificados, actualiza listas ni GeoIP, ni hace backups.

    El instalador aprovisiona `bunkerweb-broker` en `127.0.0.1:6380`, con configuración en
    `/etc/bunkerweb/broker.conf`, y escribe `CELERY_BROKER_URL` en `/etc/bunkerweb/variables.env`.
    Worker y API leen ese archivo antes del suyo: una entrada cubre ambos. Omítelo con
    `--no-broker` o usa uno existente con `--broker-url redis://:password@host:6379/0`.

    Con paquetes, `redis-server`/`valkey` es una dependencia obligatoria y se habilita tras instalar.
    Un Redis de distribución **sin configurar** en `127.0.0.1:6379` funciona con la URL por defecto.
    Dos cambios lo rompen silenciosamente:

    - **Contraseña:** la URL no autenticada falla con `NOAUTH` si hay `requirepass`. Define
      `CELERY_BROKER_URL=redis://:<password>@127.0.0.1:6379/0`.
    - **Compartirlo con el almacén WAF bajo un límite `maxmemory`:** las políticas `volatile-*` o
      `allkeys-*` pueden expulsar los bloqueos temporales de coordinación y provocar envíos
      duplicados. Usa una instancia dedicada con `maxmemory-policy noeviction`, como los stacks
      de referencia y el instalador. Un Redis sin `maxmemory` nunca expulsa claves y es seguro
      para este uso.

    Para un broker por red, usa `rediss://` con `ssl_cert_reqs` explícito: sin él, TLS no verifica
    el certificado. Ejemplo: `rediss://:<password>@broker.example.com:6379/0?ssl_cert_reqs=required`.

### Instalación mediante el gestor de paquetes

Asegúrate de tener **NGINX 1.30.9 instalado antes de instalar BunkerWeb**. Para todas las distribuciones, es obligatorio usar los paquetes precompilados del [repositorio oficial de NGINX](https://nginx.org/en/linux_packages.html). Compilar NGINX desde el código fuente o usar paquetes de diferentes repositorios no funcionará con los paquetes precompilados oficiales de BunkerWeb. Sin embargo, tienes la opción de compilar BunkerWeb desde el código fuente.

=== "Debian Bookworm/Trixie"

    El primer paso es añadir el repositorio oficial de NGINX:

    ```shell
    sudo apt install -y curl gnupg2 ca-certificates lsb-release debian-archive-keyring && \
    curl https://nginx.org/keys/nginx_signing.key | gpg --dearmor \
    | sudo tee /usr/share/keyrings/nginx-archive-keyring.gpg >/dev/null && \
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] \
    http://nginx.org/packages/debian `lsb_release -cs` nginx" \
    | sudo tee /etc/apt/sources.list.d/nginx.list
    ```

    Ahora deberías poder instalar NGINX 1.30.9:

    ```shell
    sudo apt update && \
    sudo apt install -y --allow-downgrades nginx=1.30.9-1~$(lsb_release -cs)
    ```

    !!! info "Paquetes Linux versionados"
        Solo se publican paquetes Linux versionados. Los canales de paquetes dev, testing, *-dev y *-testing ya no están disponibles. Elija una versión publicada o utilice la etiqueta Docker testing para desarrollo y pruebas. No es necesario modificar la configuración de dpkg.

    !!! example "Deshabilitar el asistente de configuración"
        Si no quieres usar el asistente de configuración de la interfaz de usuario web cuando se instale BunkerWeb, exporta la siguiente variable:

        ```shell
        export UI_WIZARD=no
        ```

    Y finalmente instala BunkerWeb 1.7.0~alpha:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.deb.sh | sudo bash && \
    sudo apt update && \
    sudo -E apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
    ```

    Para evitar la actualización de los paquetes de NGINX y/o BunkerWeb al ejecutar `apt upgrade`, puedes usar el siguiente comando:

    ```shell
    sudo apt-mark hold nginx bunkerweb
    ```

=== "Ubuntu"

    El primer paso es añadir el repositorio oficial de NGINX:

    ```shell
    sudo apt install -y curl gnupg2 ca-certificates lsb-release ubuntu-keyring && \
    curl https://nginx.org/keys/nginx_signing.key | gpg --dearmor \
    | sudo tee /usr/share/keyrings/nginx-archive-keyring.gpg >/dev/null && \
    echo "deb [signed-by=/usr/share/keyrings/nginx-archive-keyring.gpg] \
    http://nginx.org/packages/ubuntu `lsb_release -cs` nginx" \
    | sudo tee /etc/apt/sources.list.d/nginx.list
    ```

    Ahora deberías poder instalar NGINX 1.30.9:

    ```shell
    sudo apt update && \
    sudo apt install -y --allow-downgrades nginx=1.30.9-1~$(lsb_release -cs)
    ```

    !!! info "Paquetes Linux versionados"
        Solo se publican paquetes Linux versionados. Los canales de paquetes dev, testing, *-dev y *-testing ya no están disponibles. Elija una versión publicada o utilice la etiqueta Docker testing para desarrollo y pruebas. No es necesario modificar la configuración de dpkg.

    !!! example "Deshabilitar el asistente de configuración"
        Si no quieres usar el asistente de configuración de la interfaz de usuario web cuando se instale BunkerWeb, exporta la siguiente variable:

        ```shell
        export UI_WIZARD=no
        ```

    Y finalmente instala BunkerWeb 1.7.0~alpha:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.deb.sh | sudo bash && \
    sudo apt update && \
    sudo -E apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
    ```

    Para evitar la actualización de los paquetes de NGINX y/o BunkerWeb al ejecutar `apt upgrade`, puedes usar el siguiente comando:

    ```shell
    sudo apt-mark hold nginx bunkerweb
    ```

=== "Fedora"

    !!! info "Pruebas de actualización de Fedora"
        Si no encuentras la versión de NGINX listada en el repositorio estable, puedes habilitar el repositorio `updates-testing`:

        ```shell
        sudo dnf config-manager setopt updates-testing.enabled=1
        ```

    El paquete de BunkerWeb para Fedora 44 requiere NGINX 1.30.9 de los repositorios de Fedora

    ```shell
    sudo dnf install -y --allowerasing nginx-1.30.9
    ```

    !!! example "Deshabilitar el asistente de configuración"
        Si no quieres usar el asistente de configuración de la interfaz de usuario web cuando se instale BunkerWeb, exporta la siguiente variable:

        ```shell
        export UI_WIZARD=no
        ```

    Y finalmente instala BunkerWeb 1.7.0~alpha:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.rpm.sh | sudo bash && \
  	sudo dnf makecache && \
  	sudo -E dnf install -y --allowerasing bunkerweb-1.7.0~alpha
    ```

    Para evitar la actualización de los paquetes de NGINX y/o BunkerWeb al ejecutar `dnf upgrade`, puedes usar el siguiente comando:

    ```shell
    sudo dnf versionlock add nginx && \
    sudo dnf versionlock add bunkerweb
    ```

=== "RedHat"

    El primer paso es añadir el repositorio oficial de NGINX. Crea el siguiente archivo en `/etc/yum.repos.d/nginx.repo`:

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

    Ahora deberías poder instalar NGINX 1.30.9:

    ```shell
    sudo dnf install --allowerasing nginx-1.30.9
    ```

    !!! example "Deshabilitar el asistente de configuración"
        Si no quieres usar el asistente de configuración de la interfaz de usuario web cuando se instale BunkerWeb, exporta la siguiente variable:

        ```shell
        export UI_WIZARD=no
        ```

    Y finalmente instala BunkerWeb 1.7.0~alpha:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.rpm.sh | sudo bash && \
    sudo dnf check-update && \
    sudo -E dnf install -y --allowerasing bunkerweb-1.7.0~alpha
    ```

    Para evitar la actualización de los paquetes de NGINX y/o BunkerWeb al ejecutar `dnf upgrade`, puedes usar el siguiente comando:

    ```shell
    sudo dnf versionlock add nginx && \
    sudo dnf versionlock add bunkerweb
    ```

### Configuración y servicio

La configuración manual de BunkerWeb se realiza editando el archivo `/etc/bunkerweb/variables.env`:

```conf
MY_SETTING_1=value1
MY_SETTING_2=value2
...
```

Cuando se instala, BunkerWeb viene con tres servicios `bunkerweb`, `bunkerweb-scheduler` y `bunkerweb-ui` que puedes gestionar usando `systemctl`.

Si editas manualmente la configuración de BunkerWeb usando `/etc/bunkerweb/variables.env`, un reinicio del servicio `bunkerweb-scheduler` será suficiente para generar y recargar la configuración sin ningún tiempo de inactividad. Pero dependiendo del caso (como cambiar los puertos de escucha) es posible que necesites reiniciar el servicio `bunkerweb`.

`KEEP_CONFIG_ON_RESTART` lo lee el servicio `bunkerweb` desde su entorno o desde `/etc/bunkerweb/variables.env`, nunca desde la base de datos. Con `yes` (predeterminado), un reinicio conserva la configuración generada previamente, de modo que la instancia sigue aplicando sus controles de acceso mientras pide al scheduler la más reciente. Si la configuración conservada no arranca, el servicio recurre una sola vez a la configuración de carga hasta que el scheduler envíe la más reciente. Una instalación de la configuración interrumpida (corte de energía, `kill -9`, falta de memoria) nunca se conserva: el siguiente arranque renderiza en su lugar la configuración de carga. Con `no` se renderiza la configuración de carga en cada reinicio.

### Alta disponibilidad

El programador puede separarse de la instancia de BunkerWeb para proporcionar alta disponibilidad. En este caso, el programador se instalará en un servidor separado y podrá gestionar múltiples instancias de BunkerWeb.

#### Gestor

Para instalar solo el programador en un servidor, puedes exportar las siguientes variables antes de ejecutar la instalación de BunkerWeb:

```shell
export MANAGER_MODE=yes
export UI_WIZARD=no
```

Alternativamente, también puedes exportar las siguientes variables para habilitar solo el programador:

```shell
export SERVICE_SCHEDULER=yes
export SERVICE_BUNKERWEB=no
export SERVICE_UI=no
```

#### Trabajador

En otro servidor, para instalar solo BunkerWeb, puedes exportar las siguientes variables antes de ejecutar la instalación de BunkerWeb:

```shell
export WORKER_MODE=yes
```

Alternativamente, también puedes exportar las siguientes variables para habilitar solo BunkerWeb:

```shell
export SERVICE_BUNKERWEB=yes
export SERVICE_SCHEDULER=no
export SERVICE_UI=no
```

#### Interfaz de usuario web

La interfaz de usuario web se puede instalar en un servidor separado para proporcionar una interfaz dedicada para gestionar las instancias de BunkerWeb. Para instalar solo la interfaz de usuario web, puedes exportar las siguientes variables antes de ejecutar la instalación de BunkerWeb:

```shell
export SERVICE_BUNKERWEB=no
export SERVICE_SCHEDULER=no
export SERVICE_UI=yes
```

## Autoconfiguración de Docker {#docker-autoconf}

<figure markdown>
  ![Descripción general](assets/img/integration-autoconf.svg){ align=center, width="600" }
  <figcaption>Integración de autoconfiguración de Docker</figcaption>
</figure>

!!! info "Integración con Docker"
    La integración de autoconfiguración de Docker es una "evolución" de la de Docker. Por favor, lee primero la [sección de integración con Docker](#docker) si es necesario.

Hay disponible un enfoque alternativo para solucionar el inconveniente de tener que recrear el contenedor cada vez que hay una actualización. Utilizando otra imagen llamada **autoconf**, puedes automatizar la reconfiguración en tiempo real de BunkerWeb sin necesidad de recrear el contenedor.

Para aprovechar esta funcionalidad, en lugar de definir variables de entorno para el contenedor de BunkerWeb, puedes añadir **etiquetas** a tus contenedores de aplicaciones web. La imagen **autoconf** escuchará entonces los eventos de Docker y gestionará sin problemas las actualizaciones de configuración para BunkerWeb.

Este proceso "*automágico*" simplifica la gestión de las configuraciones de BunkerWeb. Al añadir etiquetas a tus contenedores de aplicaciones web, puedes delegar las tareas de reconfiguración a **autoconf** sin la intervención manual de tener que recrear el contenedor. Esto agiliza el proceso de actualización y mejora la comodidad.

Al adoptar este enfoque, puedes disfrutar de la reconfiguración en tiempo real de BunkerWeb sin la molestia de tener que recrear el contenedor, lo que lo hace más eficiente y fácil de usar.

!!! info "Modo multisitio"
    La integración de autoconfiguración de Docker implica el uso del **modo multisitio**. Por favor, consulta la [sección de multisitio](concepts.md#multisite-mode) de la documentación para obtener más información.

!!! info "Backend de la base de datos"
    Ten en cuenta que nuestras instrucciones asumen que estás utilizando MariaDB como el backend de base de datos predeterminado, según lo configurado por el ajuste `DATABASE_URI`. Sin embargo, entendemos que puedes preferir utilizar backends alternativos para tu integración con Docker. Si ese es el caso, ten la seguridad de que otros backends de bases de datos también son posibles. Consulta los archivos docker-compose en la [carpeta misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations) del repositorio para obtener más información.

Para habilitar las actualizaciones de configuración automatizadas, incluye un contenedor adicional llamado `bw-autoconf` en la pila. Este contenedor aloja el servicio de autoconfiguración, que gestiona los cambios de configuración dinámicos para BunkerWeb.

Para admitir esta funcionalidad, utiliza un backend de base de datos "real" dedicado (p. ej., MariaDB, MySQL o PostgreSQL) para el almacenamiento de configuración sincronizado. Al integrar `bw-autoconf` y un backend de base de datos adecuado, estableces la infraestructura para una gestión de configuración automatizada y sin problemas en BunkerWeb.

Esta plantilla está en [`misc/integrations/autoconf.mariadb.yml`](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations/autoconf.mariadb.yml)
y se verifica con la suite de pruebas. Las variantes MySQL, PostgreSQL y Oracle están junto a ella
(`autoconf.mysql.yml`, `autoconf.postgres.yml`, `autoconf.oracle.yml`); cada variante `.ui.yml`
añade la interfaz web integrada.

```yaml
x-env: &env
  DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
  AUTOCONF_MODE: "yes"
  API_URL: "http://bw-api:8888"
  API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
  CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.7.0-alpha
    restart: "unless-stopped"
    ports:
      - 80:8080
      - 443:8443
    labels:
      - "bunkerweb.INSTANCE=yes"
    environment:
      <<: *env
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
    volumes:
      - bw-instance-data:/data
    networks:
      - bw-universe
      - bw-services

  bw-autoconf:
    image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
    restart: "unless-stopped"
    depends_on:
      - bunkerweb
      - bw-docker
    environment:
      <<: *env
      DOCKER_HOST: "tcp://bw-docker:2375"
    networks:
      - bw-universe
      - bw-docker
      - bw-db

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
    restart: "unless-stopped"
    depends_on:
      - bunkerweb
    volumes:
      - bw-storage:/data
    environment:
      <<: *env
      BUNKERWEB_INSTANCES: ""
      SERVER_NAME: ""
      MULTISITE: "yes"
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
    networks:
      - bw-universe
      - bw-db

  bw-api:
    image: bunkerity/bunkerweb-api:1.7.0-alpha
    restart: "unless-stopped"
    environment:
      <<: *env
      API_USERNAME: "changeme"
      API_PASSWORD: "Ch@ngeme1234"
    networks:
      - bw-universe
      - bw-db

  bw-worker:
    image: bunkerity/bunkerweb-worker:1.7.0-alpha
    restart: "unless-stopped"
    depends_on:
      - bw-api
      - bw-jobs-broker
    volumes:
      # Its own volume, not the scheduler's: this /data holds the recovery copy of every
      # instance (all its services' settings, private keys included). Keep it across
      # recreations, and treat it and its backups as secret. The SQLite stack (docker.yml) does share it, because there
      # the database IS a file under /data.
      - bw-worker-storage:/data
    environment:
      <<: *env
    networks:
      - bw-universe
      - bw-db

  bw-jobs-broker:
    image: valkey/valkey:8-alpine
    # noeviction on purpose: a broker that evicts under memory pressure drops queued
    # jobs on the floor, and nothing upstream would notice.
    # appendonly on purpose: a broker restart must not vaporise queued jobs.
    # AOF, not RDB ("--save" stays empty) — a 60s RDB loss window on a job queue
    # means silently dropped work, which is what the at-least-once acks exist to stop.
    command:
      [
        "valkey-server",
        "--save",
        "",
        "--appendonly",
        "yes",
        "--maxmemory",
        "256mb",
        "--maxmemory-policy",
        "noeviction",
      ]
    volumes:
      - bw-jobs-broker-data:/data
    healthcheck:
      test: ["CMD", "valkey-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 10
      start_period: 5s
    restart: "unless-stopped"
    networks:
      - bw-universe

  bw-db:
    image: mariadb:11
    restart: "unless-stopped"
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "changeme" # Remember to set a stronger password for the database
    volumes:
      - bw-data:/var/lib/mysql
    networks:
      - bw-db

  bw-docker:
    image: tecnativa/docker-socket-proxy:nightly
    restart: "unless-stopped"
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
    environment:
      CONTAINERS: "1"
      LOG_LEVEL: "warning"
    networks:
      - bw-docker

volumes:
  bw-jobs-broker-data:
  bw-worker-storage:
  bw-data:
  bw-storage:
  bw-instance-data:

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

!!! info "Base de datos en la red `bw-db`"
    El contenedor de la base de datos no está incluido intencionadamente en la red `bw-universe`. Es utilizado por los contenedores `bw-autoconf` y `bw-scheduler` en lugar de directamente por BunkerWeb. Por lo tanto, el contenedor de la base de datos forma parte de la red `bw-db`, lo que mejora la seguridad al dificultar el acceso externo a la base de datos. **Esta elección de diseño deliberada ayuda a proteger la base de datos y refuerza la perspectiva de seguridad general del sistema**.

!!! warning "Uso de Docker en modo sin raíz"
    Si estás utilizando [Docker en modo sin raíz](https://docs.docker.com/engine/security/rootless), necesitarás reemplazar el montaje del socket de docker con el siguiente valor: `$XDG_RUNTIME_DIR/docker.sock:/var/run/docker.sock:ro`.

### Configuraciones del contenedor de autoconf

El controlador `bw-autoconf` vigila tu orquestador y escribe cambios en la base de datos compartida.

#### Fuentes de configuración y prioridad

1. Variables de entorno (incluyendo `environment:` de Docker/Compose)
2. Secrets en `/run/secrets/<VAR>` (auto-cargados por el entrypoint)
3. Valores predeterminados integrados

#### Referencia de configuración (usuarios avanzados)

##### Modo y runtime

| Setting                    | Descripción                                                                                                                                                                                                                                | Valores aceptados                      | Predeterminado                           |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------- | ---------------------------------------- |
| `AUTOCONF_MODE`            | Habilitar el controlador de autoconf                                                                                                                                                                                                       | `yes` o `no`                           | `no`                                     |
| `SWARM_MODE`               | Observar servicios Swarm en lugar de contenedores Docker                                                                                                                                                                                   | `yes` o `no`                           | `no`                                     |
| `KUBERNETES_MODE`          | Observar ingress/pods de Kubernetes en lugar de Docker                                                                                                                                                                                     | `yes` o `no`                           | `no`                                     |
| `KUBERNETES_GATEWAY_MODE`  | Usar el controlador de Gateway API para Kubernetes                                                                                                                                                                                         | `yes` o `no`                           | `no`                                     |
| `DOCKER_HOST`              | Socket Docker / URL de API remota                                                                                                                                                                                                          | p. ej. `unix:///var/run/docker.sock`   | `unix:///var/run/docker.sock`            |
| `WAIT_RETRY_INTERVAL`      | Segundos entre comprobaciones de disponibilidad de instancias                                                                                                                                                                              | Segundos enteros                       | `5`                                      |
| `AUTOCONF_DISABLE_CLEANUP` | Cuando es `yes`, los servicios y configuraciones personalizadas eliminados del orquestador se convierten en borrador (draft) en lugar de eliminarse, por lo que sobreviven a eliminaciones transitorias y pueden borrarse desde la Web UI. | `yes` o `no`                           | `no`                                     |
| `LOG_SYSLOG_TAG`           | Tag syslog para logs de autoconf                                                                                                                                                                                                           | Cadena                                 | `bw-autoconf`                            |
| `TZ`                       | Zona horaria para logs de autoconf y marcas de tiempo                                                                                                                                                                                      | Nombre en base TZ (ej. `Europe/Paris`) | unset (default de contenedor, suele UTC) |

##### Base de datos y validación

| Setting                 | Descripción                                                                        | Valores aceptados         | Predeterminado                            |
| ----------------------- | ---------------------------------------------------------------------------------- | ------------------------- | ----------------------------------------- |
| `DATABASE_URI`          | DSN principal de base de datos (debe coincidir con la BD del programador)          | DSN de SQLAlchemy         | `sqlite:////var/lib/bunkerweb/db.sqlite3` |
| `DATABASE_URI_READONLY` | DSN opcional solo-lectura; autoconf cae a solo-lectura si es lo único que funciona | DSN de SQLAlchemy o vacío | unset                                     |
| `IGNORE_REGEX_CHECK`    | Autoconf no la lee: defínala en la API para no validar los ajustes de etiquetas/anotaciones | `yes` o `no`              | `no`                                      |

##### Logging

| Setting                         | Descripción                                                 | Valores aceptados                                 | Predeterminado                             |
| ------------------------------- | ----------------------------------------------------------- | ------------------------------------------------- | ------------------------------------------ |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Nivel base / override                                       | `debug`, `info`, `warning`, `error`, `critical`   | `info`                                     |
| `LOG_TYPES`                     | Destinos                                                    | `stderr`/`file`/`syslog` separados por espacios   | `stderr`                                   |
| `LOG_FILE_PATH`                 | Ruta para logging a archivo (si `LOG_TYPES` incluye `file`) | Ruta de archivo                                   | unset (define la tuya al habilitar `file`) |
| `LOG_SYSLOG_ADDRESS`            | Destino syslog (`udp://host:514`, `tcp://host:514`, socket) | Host:puerto, host con prefijo de protocolo o ruta | unset                                      |
| `LOG_SYSLOG_TAG`                | Ident/tag de syslog                                         | Cadena                                            | `bw-autoconf`                              |

##### Alcance y filtros de descubrimiento

| Setting                         | Descripción                                                                    | Valores aceptados                                     | Predeterminado |
| ------------------------------- | ------------------------------------------------------------------------------ | ----------------------------------------------------- | -------------- |
| `NAMESPACES`                    | Lista separada por espacios de namespaces/proyectos a gestionar; unset = todos | Cadenas separadas por espacios                        | unset          |
| `DOCKER_IGNORE_LABELS`          | Omitir contenedores/etiquetas al recopilar instancias/servicios/configs        | Claves completas o sufijos separados por espacio/coma | unset          |
| `SWARM_IGNORE_LABELS`           | Ignorar servicios/configs Swarm con etiquetas coincidentes                     | Claves completas o sufijos separados por espacio/coma | unset          |
| `KUBERNETES_IGNORE_ANNOTATIONS` | Ignorar anotaciones de ingress/pod durante el descubrimiento                   | Claves completas o sufijos separados por espacio/coma | unset          |

##### Solo Kubernetes

| Setting                                 | Descripción                                                                                     | Valores aceptados                                  | Predeterminado  |
| --------------------------------------- | ----------------------------------------------------------------------------------------------- | -------------------------------------------------- | --------------- |
| `KUBERNETES_VERIFY_SSL`                 | Verificar TLS de la API de Kubernetes                                                           | `yes` o `no`                                       | `yes`           |
| `KUBERNETES_SSL_CA_CERT`                | Ruta a un bundle de CA personalizado para la API de Kubernetes                                  | Ruta de archivo                                    | unset           |
| `USE_KUBERNETES_FQDN`                   | Usar `<pod>.<ns>.pod.<domain>` en vez de la IP del pod como hostname de instancia               | `yes` o `no`                                       | `yes`           |
| `KUBERNETES_INGRESS_CLASS`              | Procesar solo los ingress con esta clase                                                        | Cadena                                             | unset (todas)   |
| `KUBERNETES_GATEWAY_CLASS`              | Procesar solo los Gateways con esta clase                                                       | Cadena                                             | unset (todas)   |
| `KUBERNETES_SKIP_FOREIGN_CLASSES`       | Si es `yes` y no hay filtro de clase definido, omite los Ingress y Gateways cuya IngressClass o GatewayClass pertenezca a otro controlador. Requiere get/list/watch sobre `ingressclasses` / `gatewayclasses` | `yes` o `no`                                       | `no`            |
| `KUBERNETES_INGRESS_CONTROLLER`         | ID de controlador que marca una IngressClass como propia de BunkerWeb (`spec.controller`)       | Cadena                                             | `bunkerweb.io/ingress-controller` |
| `KUBERNETES_GATEWAY_CONTROLLER`         | ID de controlador que marca una GatewayClass como propia de BunkerWeb (`spec.controllerName`)   | Cadena                                             | `bunkerweb.io/gateway-controller` |
| `KUBERNETES_GATEWAY_API_VERSION`        | Versión de la Gateway API a usar (fallback automático si falta)                                 | `v1`, `v1beta1`, `v1beta2`, `v1alpha2`, `v1alpha1` | `v1`            |
| `KUBERNETES_DOMAIN_NAME`                | Sufijo de dominio del clúster al construir hosts upstream                                       | Cadena                                             | `cluster.local` |
| `KUBERNETES_SERVICE_PROTOCOL`           | Esquema usado para los hosts de reverse proxy generados                                         | `http` o `https`                                   | `http`          |
| `BUNKERWEB_SERVICE_NAME`                | Nombre del servicio que se lee al parchear el estado de Ingress/Gateway con la dirección del LB | Cadena                                             | `bunkerweb`     |
| `BUNKERWEB_NAMESPACE`                   | Namespace de ese servicio                                                                       | Cadena                                             | `bunkerweb`     |
| `KUBERNETES_REVERSE_PROXY_SUFFIX_START` | Índice inicial para `REVERSE_PROXY_HOST_n`/`REVERSE_PROXY_URL_n` generados en ingress multipath | Entero (>=0)                                       | `1`             |

### Servicios de Autoconfiguración

Una vez que la pila esté configurada, podrás crear el contenedor de la aplicación web y añadir las configuraciones como etiquetas usando el prefijo "bunkerweb." para configurar automáticamente BunkerWeb:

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

#### Conservar servicios como borradores al eliminarlos {#autoconf-disable-cleanup}

De forma predeterminada, cuando un contenedor, servicio Swarm o Ingress gestionado por autoconf desaparece del orquestador, su fila de servicio en BunkerWeb (y cualquier configuración personalizada asociada) se elimina inmediatamente de la base de datos compartida. Este comportamiento es destructivo: un fallo transitorio no puede distinguirse de un desmontaje intencional, y recuperar el servicio obliga a reconstruir la definición desde cero.

Si se establece `AUTOCONF_DISABLE_CLEANUP=yes` en el contenedor `bw-autoconf`:

- Los servicios eliminados del orquestador pasan a `is_draft = true` en lugar de borrarse. Sus filas `services_settings`, configuraciones personalizadas y cachés de trabajos se conservan.
- Los servicios en borrador quedan excluidos de la configuración NGINX renderizada (no se sirven), por lo que el sitio sigue saliendo de línea al retirar el objeto; solo se conserva el estado.
- Si autoconf vuelve a registrar el mismo servicio (mismo nombre de servidor / host de Ingress), se vuelve a poner automáticamente en línea y se republica; las configuraciones personalizadas existentes se reutilizan.
- Mientras un servicio está en ese estado "draft por autoconf", puede eliminarse desde la página **Servicios** de la Web UI — normalmente los servicios gestionados por autoconf no son eliminables desde la UI, pero el botón **Eliminar** se habilita para los servicios autoconf en borrador, permitiendo limpiar entradas obsoletas. Los servicios autoconf en línea siguen sin poder eliminarse desde la UI.

```yaml
services:
  bw-autoconf:
    image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
    environment:
      AUTOCONF_MODE: "yes"
      AUTOCONF_DISABLE_CLEANUP: "yes" # conservar como borradores los servicios eliminados
      DATABASE_URI: "mariadb+pymysql://bunkerweb:secret@bw-db:3306/db"
```

### Espacios de nombres {#namespaces}

A partir de la versión `1.6.0`, las pilas de Autoconfiguración de BunkerWeb ahora admiten espacios de nombres. Esta característica te permite gestionar múltiples "*clústeres*" de instancias y servicios de BunkerWeb en el mismo host de Docker. Para aprovechar los espacios de nombres, simplemente establece la etiqueta `NAMESPACE` en tus servicios. Aquí tienes un ejemplo:

```yaml
services:
  myapp:
    image: mywebapp:4.2
    networks:
      - bw-services
    labels:
      - "bunkerweb.NAMESPACE=my-namespace" # Establece el espacio de nombres para el servicio
      - "bunkerweb.MY_SETTING_1=value1"
      - "bunkerweb.MY_SETTING_2=value2"

networks:
  bw-services:
    external: true
    name: bw-services
```

!!! info "Comportamiento del espacio de nombres"

    Por defecto, todas las pilas de Autoconfiguración escuchan a todos los espacios de nombres. Si quieres restringir una pila a espacios de nombres específicos, puedes establecer la variable de entorno `NAMESPACES` en el servicio `bw-autoconf`:

    ```yaml
    ...
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.7.0-alpha
        labels:
          - "bunkerweb.INSTANCE=yes"
          - "bunkerweb.NAMESPACE=my-namespace" # Establece el espacio de nombres para la instancia de BunkerWeb para que el servicio de autoconfiguración pueda detectarla
      ...
      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
        environment:
          ...
          NAMESPACES: "my-namespace my-other-namespace" # Solo escucha a estos espacios de nombres
    ...
    ```

    Ten en cuenta que la variable de entorno `NAMESPACES` es una lista de espacios de nombres separados por espacios.

!!! warning "Especificaciones del espacio de nombres"

    Solo puede haber **una base de datos** y **un Programador** por espacio de nombres. Si intentas crear múltiples bases de datos o Programadores en el mismo espacio de nombres, las configuraciones terminarán en conflicto entre sí.

    El Programador no necesita la etiqueta `NAMESPACE` para funcionar correctamente. Solo necesitará que la configuración `DATABASE_URI` esté correctamente configurada para que pueda acceder a la misma base de datos que el servicio de autoconfiguración.

## Kubernetes

<figure markdown>
  ![Descripción general](assets/img/integration-kubernetes.svg){ align=center, width="600" }
  <figcaption>Integración con Kubernetes</figcaption>
</figure>

Para automatizar la configuración de las instancias de BunkerWeb en un entorno de Kubernetes,
el servicio de autoconfiguración sirve como un [controlador de Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress-controllers/) o como [controlador de Gateway API](https://kubernetes.io/docs/concepts/services-networking/gateway/).
Configura las instancias de BunkerWeb basándose en los [recursos de Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/)
y también supervisa otros objetos de Kubernetes, como [ConfigMap](https://kubernetes.io/docs/concepts/configuration/configmap/),
para configuraciones personalizadas.

!!! example "Modo Gateway API"
    El modo Gateway API está actualmente en **beta**.

    Asegúrate de que las CRD de Gateway API estén instaladas en el clúster (consulta la [guía de instalación de Gateway API](https://gateway-api.sigs.k8s.io/guides/getting-started/#installing-gateway-api)).

    Si usas la Gateway API de Kubernetes, establece `KUBERNETES_MODE=yes` y `KUBERNETES_GATEWAY_MODE=yes`.

    El controlador observa recursos `Gateway`, `HTTPRoute`, `GRPCRoute`, `TLSRoute`, `TCPRoute` y `UDPRoute` en lugar de objetos `Ingress`. Puedes limitar lo que procesa con `KUBERNETES_GATEWAY_CLASS` y elegir `KUBERNETES_GATEWAY_API_VERSION` (`v1`, `v1beta1`, `v1beta2`, `v1alpha2` o `v1alpha1`).

    El soporte de `GRPCRoute` en BunkerWeb es actualmente **experimental**.

    Si tu Service no se llama `bunkerweb`, establece `BUNKERWEB_SERVICE_NAME` para que el parcheo de estado lea el Service correcto.

### RBAC y estado de Gateway API {#gateway-api-rbac-status}

La cuenta de servicio de autoconf necesita estas reglas adicionales de ClusterRole. `GatewayClass` y su estado tienen alcance de clúster. Conserva los permisos `get`/`list`/`watch` existentes para los Gateways y los cinco tipos de ruta; la recuperación de conflictos de rutas también utiliza el `get` habitual de la ruta. Verifica estos permisos en tu despliegue; la actualización del chart de Helm se gestiona por separado en el repositorio `bunkerweb-helm`.

```yaml
- apiGroups: ["gateway.networking.k8s.io"]
  resources: ["gatewayclasses"]
  verbs: ["get", "list", "watch"]
- apiGroups: ["gateway.networking.k8s.io"]
  resources:
    - gatewayclasses/status
    - gateways/status
    - httproutes/status
    - grpcroutes/status
    - tlsroutes/status
    - tcproutes/status
    - udproutes/status
  verbs: ["patch"]
```

El estado se publica solo para recursos propios: `GatewayClass.spec.controllerName` debe coincidir con `KUBERNETES_GATEWAY_CONTROLLER`; si se define `KUBERNETES_GATEWAY_CLASS`, limita aún más la selección. Se siguen aplicando los filtros de espacios de nombres y de anotaciones ignoradas. Si se rechaza un parche de estado, autoconf registra una advertencia y sigue aplicando la configuración. Si falla una consulta de clase obligatoria, se detiene la reconciliación y se conserva la última configuración aplicada. Autoconf detecta la disponibilidad del estado y los permisos de lectura al arrancar; reinicia autoconf tras cambiar el RBAC para habilitar la publicación del estado.

!!! info "Reconciliación de ConfigMap"
    - El controlador de Ingress solo gestiona las ConfigMap que tienen la anotación `bunkerweb.io/CONFIG_TYPE`.
    - Añade `bunkerweb.io/CONFIG_SITE` si quieres limitar la configuración a un único servicio (el nombre del servidor debe existir);
      déjala sin definir para aplicarla globalmente.
    - Al quitar la anotación o eliminar la ConfigMap, se elimina la configuración personalizada correspondiente en BunkerWeb.
    - Una ConfigMap de tipo `settings` transporta ajustes en lugar de un archivo de configuración. Sin `bunkerweb.io/CONFIG_SITE`, `SERVER_NAME`, `MULTISITE` e `IS_DRAFT` se ignoran con una advertencia, porque gobiernan la lista de servicios. Con `bunkerweb.io/CONFIG_SITE`, las claves se aplican a ese servicio y `SERVER_NAME` sigue definiendo su lista de alias.

Para una configuración óptima, se recomienda definir BunkerWeb como un **[DaemonSet](https://kubernetes.io/docs/concepts/workloads/controllers/daemonset/)**, lo que asegura que se cree un pod en todos los nodos, mientras que la **autoconfiguración, el programador, la API y el worker** se definen cada uno como un **[Deployment](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/) de una sola réplica**.

Desde 1.7, el stack también incluye **API**, **Worker** y **broker de jobs**. El Scheduler envía
los jobs por la API al broker y el Worker los ejecuta. Los manifiestos de referencia los definen
como Deployments `bunkerweb-api`, `bunkerweb-worker` y `bunkerweb-jobs-broker`, con Services
`svc-bunkerweb-api` y `svc-bunkerweb-jobs-broker`
([`misc/integrations/k8s.mariadb.yml`](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations/k8s.mariadb.yml)).
Sin ellos el stack puede parecer sano pero no renueva certificados, actualiza listas ni hace backups.

El broker es una instancia Redis/Valkey **separada** del almacén compartido descrito a continuación.
Por eso tiene su propio Deployment `bunkerweb-jobs-broker`: debe usar `noeviction` para conservar
los jobs, mientras que el almacén suele tener límite y permitir expulsiones. `maxmemory-policy`
se aplica por servidor, no por base de datos; un servidor no puede tener ambas políticas.

Dada la presencia de múltiples instancias de BunkerWeb, es necesario establecer un almacén de datos compartido implementado como un servicio de [Redis](https://redis.io/) o [Valkey](https://valkey.io/). Este servicio será utilizado por las instancias para almacenar en caché y compartir datos entre ellas. Se puede encontrar más información sobre la configuración de Redis/Valkey [aquí](features.md#redis).

!!! info "Dónde colocar los ajustes de Redis (configuración gestionada por el scheduler)"
    En Kubernetes, el **scheduler** lee los ajustes y genera la configuración que envía a las
    instancias de BunkerWeb; las instancias no leen los ajustes de Redis desde su propio entorno de
    pod. Con el chart de Helm, configure Redis bajo `settings.redis` —incluido Redis Sentinel mediante
    `settings.redis.redisSentinelHosts` y `settings.redis.redisSentinelMaster` (chart ≥ v1.0.21)— o en
    `scheduler.extraEnvs` para cualquier ajuste sin clave dedicada. Con Sentinel, `REDIS_HOST` **no**
    es necesario (el maestro se resuelve a través de los Sentinels). Definirlos solo en
    `bunkerweb.extraEnvs` no tiene ningún efecto.

    ```yaml
    redis:
      enabled: false        # clúster Redis/Sentinel externo
    settings:
      redis:
        useRedis: "yes"
        redisSentinelHosts: "redis-node-01.redis:26379 redis-node-02.redis:26379 redis-node-03.redis:26379"
        redisSentinelMaster: "mymaster"
        # redisPassword / redisSentinelPassword si su maestro/sentinels requieren auth
    ```

!!! info "Backend de la base de datos"
    Ten en cuenta que nuestras instrucciones asumen que estás utilizando MariaDB como el backend de base de datos predeterminado, según lo configurado por el ajuste `DATABASE_URI`. Sin embargo, entendemos que puedes preferir utilizar backends alternativos para tu integración con Docker. Si ese es el caso, ten la seguridad de que otros backends de bases de datos también son posibles. Consulta los archivos docker-compose en la [carpeta misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations) del repositorio para obtener más información.

    La configuración de backends de bases de datos en clúster está fuera del alcance de esta documentación.

Asegúrate de que los servicios de autoconfiguración tengan acceso a la API de Kubernetes. Se recomienda utilizar la [autorización RBAC](https://kubernetes.io/docs/reference/access-authn-authz/rbac/) para este propósito.

!!! warning "CA personalizada para la API de Kubernetes"
    Si usas una CA personalizada para tu API de Kubernetes, puedes montar un archivo de paquete que contenga tus certificados intermedios y raíz en el controlador de ingress y establecer el valor del entorno `KUBERNETES_SSL_CA_CERT` en la ruta del paquete dentro del contenedor. Alternativamente, aunque no se recomienda, puedes deshabilitar la verificación de certificados estableciendo la variable de entorno `KUBERNETES_VERIFY_SSL` del controlador de ingress en `no` (el valor predeterminado es `yes`).

Además, **es crucial establecer la variable de entorno `KUBERNETES_MODE` en `yes` cuando se utiliza la integración con Kubernetes**. Esta variable es obligatoria para un funcionamiento correcto. Si usas la Gateway API, establece también `KUBERNETES_GATEWAY_MODE=yes`.

### Métodos de instalación {#kubernetes-installation}

#### Usando el chart de Helm (recomendado)

La forma recomendada de instalar Kubernetes es usar el chart de Helm disponible en `https://repo.bunkerweb.io/charts`:

```shell
helm repo add bunkerweb https://repo.bunkerweb.io/charts
```

Luego puedes usar el chart de Helm de bunkerweb de ese repositorio:

```shell
helm install -f myvalues.yaml mybunkerweb bunkerweb/bunkerweb
```

La lista completa de valores se encuentra en el archivo [charts/bunkerweb/values.yaml](https://github.com/bunkerity/bunkerweb-helm/blob/main/charts/bunkerweb/values.yaml) del repositorio [bunkerity/bunkerweb-helm](https://github.com/bunkerity/bunkerweb-helm).

#### Contenedor Sidecar + Helm

Esta documentación explica cómo desplegar BunkerWeb como sidecar para proteger tus aplicaciones de Kubernetes. En esta arquitectura, cada aplicación tiene su propio contenedor BunkerWeb que actúa como reverse proxy de seguridad.

##### Arquitectura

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

##### Requisitos previos

- Un clúster de Kubernetes en funcionamiento
- Helm 3.x instalado
- Chart de Helm de BunkerWeb desplegado con:
  - `scheduler` habilitado
  - `ui` habilitado
  - `mariadb` habilitado (para almacenar las configuraciones)
  - `redis` habilitado (para la sincronización)
  - `controller` habilitado (recomendado para el descubrimiento automático de sidecars)
  - `bunkerweb.replicas: 0` (sin despliegue independiente)

##### Modos de descubrimiento de sidecars

BunkerWeb ofrece dos modos para el descubrimiento de sidecars:

###### Modo 1: descubrimiento automático (Controller - recomendado)

El **controller de BunkerWeb** descubre automáticamente los pods con sidecars de BunkerWeb sin configuración manual.

**Ventajas:**
- ✅ Descubrimiento automático de nuevos sidecars
- ✅ No hace falta mantener `BUNKERWEB_INSTANCES` manualmente
- ✅ Escalado automático

**Configuración:**

1. Habilita el controller en `values.yaml`:
```yaml
controller:
  enabled: true
  tag: "1.7.0~alpha"
```

2. Para cada sidecar, añade:
   - **Anotación del pod**: `bunkerweb.io/INSTANCE: "yes"`
   - **Variable de entorno**: `KUBERNETES_MODE: "yes"`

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
          # Anotación obligatoria para el descubrimiento automático al usar bunkerweb-controller
          bunkerweb.io/INSTANCE: "yes"
      spec:
        containers:
          # Aplicación web cualquiera que quieras proteger
          - name: nginx
            image: nginx:latest
            ports:
              - containerPort: 80
          # Sidecar de BunkerWeb
          - name: bunkerweb
            image: bunkerity/bunkerweb:latest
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
        targetPort: 8080 # Puerto expuesto de BunkerWeb
  ```

3. **No hace falta un servicio headless**: el controller se comunica directamente con los pods

4. **No hace falta** configurar manualmente el scheduler con `BUNKERWEB_INSTANCES`: el controller se encarga del descubrimiento

###### Modo 2: configuración manual (BUNKERWEB_INSTANCES)

Configuración explícita de cada instancia mediante la variable de entorno `BUNKERWEB_INSTANCES`.

**Ventajas:**
- ✅ Control preciso de las instancias gestionadas
- ✅ Útil para entornos complejos con varios espacios de nombres

**Configuración:**

Consulta las secciones siguientes para más detalles.

##### Paso 1: configuración del scheduler

El scheduler de BunkerWeb es el componente central que distribuye las configuraciones a todos los sidecars.

###### Opción A: con Controller (recomendado)

Si usas el controller para el descubrimiento automático, **no se necesita ninguna configuración especial** para el scheduler. El controller detectará automáticamente los pods con la anotación `bunkerweb.io/INSTANCE: "yes"`.

###### Opción B: configuración manual con `BUNKERWEB_INSTANCES`

En el `values.yaml` de tu chart de BunkerWeb, configura la variable de entorno `BUNKERWEB_INSTANCES` con las URL de todos tus servicios headless:

```yaml
scheduler:
  tag: "1.7.0~alpha"
  extraEnvs:
    - name: BUNKERWEB_INSTANCES
      value: "http://app1-bunkerweb-workers.namespace.svc.cluster.local:5000 http://app2-bunkerweb-workers.namespace.svc.cluster.local:5000"
```

**Importante:**
- Separa las URL con espacios
- Usa el puerto **5000** (API interna de BunkerWeb)
- Formato: `http://<service-name>.<namespace>.svc.cluster.local:5000`

##### Paso 2: creación del Deployment con sidecar

###### Estructura del Deployment con Controller (modo automático - recomendado)

**Configuración recomendada** con descubrimiento automático:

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
        bunkerweb.io/INSTANCE: "yes"  # Habilitar el descubrimiento automático
    spec:
      containers:
        # Tu aplicación
        - name: my-app
          image: my-image:latest
          ports:
            - containerPort: 80  # Puerto en el que escucha tu aplicación

        # Sidecar de BunkerWeb
        - name: bunkerweb
          image: bunkerity/bunkerweb:1.7.0-alpha
          ports:
            - containerPort: 8080  # Puerto HTTP expuesto
            - containerPort: 5000  # API interna (obligatoria)
          env:
            - name: KUBERNETES_MODE
              value: "yes"  # Habilitar el modo Kubernetes
            - name: API_WHITELIST_IP
              value: "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
            - name: MULTISITE
              value: "yes"
            - name: USE_REVERSE_PROXY
              value: "yes"
            - name: LOG_LEVEL
              value: "info"
```

**Puntos clave del modo automático:**
- ✅ **Anotación obligatoria**: `bunkerweb.io/INSTANCE: "yes"` a nivel de pod
- ✅ **Variable de entorno obligatoria**: `KUBERNETES_MODE: "yes"`
- ✅ **No hace falta un servicio headless**: el controller se comunica directamente con los pods a través de la API de Kubernetes
- ✅ **No hace falta configurar manualmente** `BUNKERWEB_INSTANCES`

###### Estructura del Deployment sin Controller (modo manual)

Si no usas el controller:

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
        # Tu aplicación
        - name: my-app
          image: my-image:latest
          ports:
            - containerPort: 80  # Puerto en el que escucha tu aplicación

        # Sidecar de BunkerWeb
        - name: bunkerweb
          image: bunkerity/bunkerweb:1.7.0-alpha
          ports:
            - containerPort: 8080  # Puerto HTTP expuesto
            - containerPort: 5000  # API interna (obligatoria)
          env:
            - name: API_WHITELIST_IP
              value: "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
```

###### Variables de entorno importantes

| Variable                  | Valor                                                 | Descripción                                              |
| ------------------------- | ----------------------------------------------------- | -------------------------------------------------------- |
| `KUBERNETES_MODE`         | `yes`                                                 | **Obligatoria** para el descubrimiento automático mediante el controller |
| `KUBERNETES_GATEWAY_MODE` | `yes` o `no` (si usas Gateway API)                    | Usar el modo Gateway API                                 |
| `API_WHITELIST_IP`        | `127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16` | IP con permiso para acceder a la API                     |


##### Paso 3: creación de los Services

###### Service ClusterIP (exposición externa)

Service para exponer tu aplicación a través de BunkerWeb:

```yaml
apiVersion: v1
kind: Service
metadata:
  name: my-app-bunkerweb
  namespace: your-namespace
spec:
  type: ClusterIP  # o LoadBalancer según tus necesidades
  selector:
    app: my-app
  ports:
    - name: http
      port: 80
      targetPort: 8080  # Puerto de BunkerWeb
```

###### Service headless (API interna) - condicional

**Solo es necesario en modo manual (sin controller)**:

```yaml
apiVersion: v1
kind: Service
metadata:
  name: my-app-bunkerweb-workers
  namespace: your-namespace
spec:
  clusterIP: None  # Service headless
  selector:
    app: my-app
  ports:
    - name: bwapi
      protocol: TCP
      port: 5000
      targetPort: 5000
```

**Importante:**
- ⚠️ **No es necesario con controller**: el controller se comunica directamente con los pods a través de la API de Kubernetes
- ✅ **Obligatorio sin controller**: el nombre de este servicio debe añadirse manualmente a `BUNKERWEB_INSTANCES`
- El `selector` debe coincidir con las etiquetas de tu Deployment

##### Paso 4: configuración del reverse proxy

Tienes **dos opciones** para configurar el reverse proxy:

###### Opción A: mediante la interfaz web (UI)

1. Accede a la UI de BunkerWeb
2. Ve a **"Servicios"**
3. Crea un nuevo servicio con:
   - **Nombre del servidor**: `my-app.example.com`
   - **Host del reverse proxy**: `http://127.0.0.1:80` (o el puerto de tu aplicación)
   - **Usar reverse proxy**: `yes`
4. Guarda

El scheduler enviará automáticamente la configuración al sidecar a través de la API (puerto 5000).

###### Opción B: mediante variables de entorno

Añade estas variables en el contenedor `bunkerweb`:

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

**Nota:** La opción de la UI se recomienda para una gestión centralizada y dinámica.

##### Paso 5: despliegue

###### Con Controller (modo automático - recomendado)

1. **Despliega tu aplicación con el sidecar**:
   ```bash
   kubectl apply -f my-app-deployment.yaml
   ```

   Asegúrate de que:
   - La anotación `bunkerweb.io/INSTANCE: "yes"` está presente en `template.metadata.annotations`
   - La variable `KUBERNETES_MODE: "yes"` está definida en el contenedor bunkerweb

2. **Verifica que el controller detecta el sidecar**:
   ```bash
   kubectl logs -n bunkerweb deployment/bunkerweb-controller -f
   ```
   Deberías ver logs que indican el descubrimiento del nuevo pod.

3. **Crea la configuración del reverse proxy** mediante la UI de BunkerWeb

4. **Prueba tu aplicación**:
   ```bash
   curl -H "Host: my-app.example.com" http://<service-ip>
   ```

###### Sin Controller (modo manual)

1. **Despliega tu aplicación con el sidecar**:
   ```bash
   kubectl apply -f my-app-deployment.yaml
   ```

2. **Añade el service headless a `BUNKERWEB_INSTANCES`**:
   Actualiza tu `values.yaml` y actualiza el chart de Helm:
   ```bash
   helm upgrade bunkerweb bunkerity/bunkerweb -n bunkerweb -f values.yaml
   ```

3. **Verifica que el scheduler detecta el sidecar**:
   ```bash
   kubectl logs -n bunkerweb deployment/bunkerweb-scheduler -f
   ```
   Deberías ver logs que indican la conexión con el nuevo worker.

4. **Crea la configuración del reverse proxy** mediante la UI de BunkerWeb

5. **Prueba tu aplicación**:
   ```bash
   curl -H "Host: my-app.example.com" http://<service-ip>
   ```

###### Problemas comunes

| Problema                         | Causa                                     | Solución                                                   |
| -------------------------------- | ----------------------------------------- | ---------------------------------------------------------- |
| El scheduler no encuentra el sidecar | Service headless ausente o mal configurado | Verifica que el service existe y está en `BUNKERWEB_INSTANCES` |
| Error 502 Bad Gateway            | La aplicación no es accesible desde BunkerWeb | Verifica que la URL del reverse proxy es correcta (`127.0.0.1:port`) |
| Configuración no aplicada        | El sidecar no recibió la configuración    | Revisa los logs del scheduler y del sidecar                |
| Puerto 5000 no accesible         | Puerto no expuesto en el contenedor       | Añade `- containerPort: 5000` en el contenedor bunkerweb   |

##### Añadir una nueva aplicación

###### Con Controller (modo automático)

Para añadir una nueva aplicación protegida por BunkerWeb:

1. **Crea un nuevo Deployment** con el sidecar de BunkerWeb con:
   - Anotación `bunkerweb.io/INSTANCE: "yes"` en `template.metadata.annotations`
   - Variable de entorno `KUBERNETES_MODE: "yes"` en el contenedor bunkerweb

2. **Crea solo el service ClusterIP** (¡no hace falta un service headless!)

3. **Aplica el Deployment**:
   ```bash
   kubectl apply -f new-app-deployment.yaml
   ```

4. **El controller detecta automáticamente el nuevo pod**: ¡no hace falta volver a desplegar el chart!

5. **Configura el reverse proxy** en la UI

###### Sin Controller (modo manual)

Para añadir una nueva aplicación protegida por BunkerWeb:

1. **Crea un nuevo Deployment** con el sidecar de BunkerWeb (como se describió antes)

2. **Crea ambos services** (ClusterIP + Headless)

3. **Añade el nuevo service headless** a `BUNKERWEB_INSTANCES`:
   ```yaml
   extraEnvs:
     - name: BUNKERWEB_INSTANCES
       value: "http://app1-workers.ns.svc.cluster.local:5000 http://app2-workers.ns.svc.cluster.local:5000"
   ```

4. **Vuelve a desplegar el chart**:
   ```bash
   helm upgrade bunkerweb bunkerity/bunkerweb -n bunkerweb -f values.yaml
   ```

5. **Configura el reverse proxy** en la UI o mediante variables de entorno

##### Buenas prácticas

✅ **Usa el controller** para el descubrimiento automático de sidecars (más sencillo, sin service headless)
✅ **Usa un único scheduler centralizado** para gestionar todos los sidecars
✅ **Añade siempre la anotación** `bunkerweb.io/INSTANCE: "yes"` y la variable de entorno `KUBERNETES_MODE: "yes"` al usar el modo controller
✅ **No hace falta un service headless con controller**: basta con el service ClusterIP
✅ **Usa la UI** para gestionar las configuraciones (más flexible)
✅ **Define límites de recursos** para los contenedores
✅ **Usa secretos de Kubernetes** para las configuraciones sensibles
✅ **Revisa los logs** del scheduler y de los sidecars con regularidad

#### Archivos YAML completos

En lugar de usar el chart de Helm, también puedes usar las plantillas YAML dentro de la [carpeta misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations) del repositorio de GitHub. Ten en cuenta que recomendamos encarecidamente usar el chart de Helm en su lugar.

!!! warning "DNS_RESOLVERS debe nombrar el Service DNS del clúster"

    Dale a `DNS_RESOLVERS` el Service DNS del clúster, cuya ClusterIP es estable durante toda la vida del Service, y nunca una IP de pod. nginx resuelve ese valor una sola vez, cuando analiza su configuración, y reutiliza la dirección obtenida hasta la siguiente recarga: cualquier cosa ligada a pods solo funciona hasta que esos pods se mueven, y un reinicio progresivo de CoreDNS deja entonces todas las resoluciones agotando su tiempo de espera. En un clúster estándar ese Service es `kube-dns.kube-system.svc.cluster.local`, incluso cuando CoreDNS es la implementación que hay detrás.

### Recursos de Ingress

Una vez que la pila de BunkerWeb para Kubernetes esté configurada y operativa con éxito (consulta los registros de autoconfiguración para obtener información detallada), puedes proceder a desplegar aplicaciones web dentro del clúster y declarar tu recurso de Ingress.

Es importante tener en cuenta que las configuraciones de BunkerWeb deben especificarse como anotaciones para el recurso de Ingress. Para la parte del dominio, utiliza el valor especial **`bunkerweb.io`**. Al incluir las anotaciones apropiadas, puedes configurar BunkerWeb en consecuencia para el recurso de Ingress.

!!! tip "Ignorar anotaciones ruidosas"
    Cuando algunas anotaciones no deben impactar autoconf, establece `KUBERNETES_IGNORE_ANNOTATIONS` en el despliegue del controlador. Proporciona una lista de claves de anotaciones separadas por espacios o comas (por ejemplo `bunkerweb.io/EXTRA_FOO`) o solo el sufijo (`EXTRA_FOO`). Las anotaciones coincidentes se eliminan de las configuraciones derivadas del ingress, y los pods que las llevan se omiten por completo durante el descubrimiento de instancias.

!!! info "Soporte TLS"
    El controlador de ingress de BunkerWeb es totalmente compatible con certificados HTTPS personalizados utilizando la especificación tls como se muestra en el ejemplo. La configuración de soluciones como `cert-manager` para generar automáticamente secretos tls está fuera del alcance de esta documentación.

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: my-ingress
  annotations:
    # Se aplicará a todos los hosts en este ingress
    bunkerweb.io/MY_SETTING: "value"
    # Solo se aplicará al host www.example.com
    bunkerweb.io/www.example.com_MY_SETTING: "value"
spec:
  # TLS es opcional, también puedes usar Let's Encrypt integrado, por ejemplo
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

### Recursos de Gateway

Cuando el modo Gateway API está habilitado, puedes declarar recursos `Gateway`, `HTTPRoute`, `GRPCRoute`, `TLSRoute`, `TCPRoute` y `UDPRoute`.
Las configuraciones de BunkerWeb se indican como anotaciones `bunkerweb.io/<SETTING>` en el `HTTPRoute`/`GRPCRoute`; para limitar una
configuración a un host, usa `bunkerweb.io/<hostname>_<SETTING>`. El campo `hostnames` define los nombres de servidor. Para `TCPRoute`/`UDPRoute` (y `TLSRoute` sin `hostnames`), BunkerWeb genera un nombre de servidor como `<route>.<namespace>.<protocol>`. Consulta [Clase de Gateway](#gateway-class).
Las anotaciones en el `Gateway` se aplican a todas las rutas asociadas, mientras que las anotaciones en un `HTTPRoute`/`GRPCRoute` solo se aplican a esa ruta.
También puedes limitar las anotaciones del Gateway a un nombre de servidor con `bunkerweb.io/<hostname>_<SETTING>`; solo se aplicarán si existe esa ruta/nombre de servidor.

#### Recursos compatibles

- Recursos: `HTTPRoute`, `GRPCRoute` (experimental), `TLSRoute`, `TCPRoute` y `UDPRoute`.
- Reglas: solo se usa la primera regla para `TLSRoute`, `TCPRoute` y `UDPRoute`.
- Backends: solo `Service`, primer `backendRef` por regla.

#### Protocolos y TLS

- Protocolos de listener: `HTTP`/`HTTPS` para `HTTPRoute` y `GRPCRoute`, `TLS` para `TLSRoute`, `TCP` para `TCPRoute` y `UDP` para `UDPRoute`.
- TLS: certificados mediante `certificateRefs` del listener con `HTTPS` o `TLS` + `mode: Terminate` (Passthrough no está soportado para la terminación). `TLSRoute` funciona en modo stream.

!!! tip "Nombre de servidor para rutas stream"
    Para `TLSRoute`, `TCPRoute` y `UDPRoute`, puedes reemplazar el nombre de servidor generado configurando `bunkerweb.io/SERVER_NAME` en la ruta.

!!! note "Experimental Channel para rutas avanzadas"
    Si quieres usar `GRPCRoute`, `TLSRoute`, `TCPRoute` o `UDPRoute`, instala las CRD del Experimental Channel: https://gateway-api.sigs.k8s.io/guides/getting-started/#install-experimental-channel

!!! info "Soporte TLS"
    La terminación TLS se gestiona mediante los listeners del `Gateway` y sus `certificateRefs` (secrets TLS) para `HTTPRoute` con `HTTPS` o `TLS` + `mode: Terminate`. `TLSRoute` funciona en modo stream.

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
    # Se aplica a todos los hostnames de esta ruta
    bunkerweb.io/MY_SETTING: "value"
    # Se aplica solo al host www.example.com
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

### Espacios de nombres {#namespaces_1}

A partir de la versión `1.6.0`, las pilas de autoconfiguración de BunkerWeb ahora admiten espacios de nombres. Esta característica te permite gestionar múltiples clústeres de instancias y servicios de BunkerWeb en el mismo clúster de Kubernetes. Para aprovechar los espacios de nombres, simplemente establece el campo de metadatos `namespace` en tus instancias y servicios de BunkerWeb. Aquí tienes un ejemplo:

```yaml
apiVersion: apps/v1
kind: DaemonSet
metadata:
  name: bunkerweb
  namespace: my-namespace # Establece el espacio de nombres para la instancia de BunkerWeb
...
```

!!! info "Comportamiento del espacio de nombres"

    Por defecto, todas las pilas de Autoconfiguración escuchan a todos los espacios de nombres. Si quieres restringir una pila a espacios de nombres específicos, puedes establecer la variable de entorno `NAMESPACES` en el despliegue de `bunkerweb-controller`:

    ```yaml
    ...
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: bunkerweb-controller
      namespace: my-namespace # Establece el espacio de nombres para el Controlador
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
              image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
              imagePullPolicy: Always
              env:
                - name: NAMESPACES
                  value: "my-namespace my-other-namespace" # Solo escucha a estos espacios de nombres
                ...
    ...
    ```

    Ten en cuenta que la variable de entorno `NAMESPACES` es una lista de espacios de nombres separados por espacios.

    En Kubernetes, el controlador solo lista y observa los namespaces de `NAMESPACES`, así que incluya también el namespace de BunkerWeb. Bastan un Role y un RoleBinding en cada uno, más un ClusterRole para IngressClass o GatewayClass (y Nodes con un servicio `NodePort`). No se lee nada fuera de `NAMESPACES`: incluya también el namespace de cada certificado de Gateway y el del Service de BunkerWeb. Un namespace de la lista que la cuenta de servicio no pueda leer deja el controlador en estado no saludable.

!!! warning "Especificaciones del espacio de nombres"

    Solo puede haber **una base de datos** y **un Programador** por espacio de nombres. Si intentas crear múltiples bases de datos o Programadores en el mismo espacio de nombres, las configuraciones terminarán en conflicto entre sí.

    El Programador no necesita la anotación `NAMESPACE` para funcionar correctamente. Solo necesitará que la configuración `DATABASE_URI` esté correctamente configurada para que pueda acceder a la misma base de datos que el servicio de autoconfiguración.

### Clase de Ingress

Cuando se instala usando los métodos oficiales de la documentación, BunkerWeb viene con la siguiente definición de `IngressClass`:

```yaml
apiVersion: networking.k8s.io/v1
kind: IngressClass
metadata:
  name: bunkerweb
spec:
  controller: bunkerweb.io/ingress-controller
```

Para restringir los recursos `Ingress` monitoreados por el controlador de ingress, puedes establecer la variable de entorno `KUBERNETES_INGRESS_CLASS` con el valor `bunkerweb`. Luego, puedes aprovechar la directiva `ingressClassName` en tus definiciones de `Ingress`:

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

Sin un filtro de clase explícito, `KUBERNETES_SKIP_FOREIGN_CLASSES=yes` omite los recursos cuya clase existente pertenece a otro controlador. Los Ingress sin clase o sin un objeto `IngressClass` existente siguen procesándose; una clase existente debe tener `spec.controller` igual a `KUBERNETES_INGRESS_CONTROLLER`. La anotación antigua `kubernetes.io/ingress.class` solo se usa si `ingressClassName` no está definido. Concede `get`/`list`/`watch` sobre `ingressclasses`. Si falla la consulta de clases, se suspenden la reconciliación y las actualizaciones de estado y se conserva la última configuración aplicada hasta que la consulta funcione. El valor predeterminado `no` sigue procesando todas las clases; un filtro explícito `KUBERNETES_INGRESS_CLASS` conserva su comportamiento actual.

### Clase de Gateway {#gateway-class}

Cuando uses la Gateway API, BunkerWeb espera una `GatewayClass` que apunte a su controlador:

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: GatewayClass
metadata:
  name: bunkerweb
spec:
  controllerName: bunkerweb.io/gateway-controller
```

Para limitar los recursos `Gateway` monitoreados, establece `KUBERNETES_GATEWAY_CLASS` (por ejemplo, `bunkerweb`) y usa el
`gatewayClassName` correspondiente en tus recursos `Gateway`:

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

Con `KUBERNETES_SKIP_FOREIGN_CLASSES=yes` y sin filtro `KUBERNETES_GATEWAY_CLASS`, una `GatewayClass` existente debe tener `spec.controllerName` igual a `KUBERNETES_GATEWAY_CONTROLLER`. Un objeto de clase ausente sigue aceptándose. Concede `get`/`list`/`watch` sobre `gatewayclasses`; si falla la consulta, se suspenden la reconciliación y las actualizaciones de estado y se conserva la última configuración aplicada.

### Nombre de dominio personalizado

Si usas un nombre de dominio personalizado para tu clúster de Kubernetes diferente al predeterminado `kubernetes.local`, puedes establecer el valor usando la variable de entorno `KUBERNETES_DOMAIN_NAME` en el contenedor del programador.

### Usar con un controlador de ingress existente

!!! info "Mantener tanto el controlador de ingress existente como BunkerWeb"

    Este es un caso de uso en el que quieres mantener un controlador de ingress existente como el de nginx. El flujo de tráfico típico será: Balanceador de Carga => Controlador de Ingress => BunkerWeb => Aplicación.

#### Instalación del controlador de ingress de nginx

Instala el repositorio de helm de ingress nginx:

```bash
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update
```

Instala el controlador de ingress de nginx con los valores predeterminados (puede que no funcione en tu propio clúster sin modificaciones, por favor consulta la [documentación](https://kubernetes.github.io/ingress-nginx/)):

```bash
helm install --namespace nginx --create-namespace nginx ingress-nginx/ingress-nginx
```

Extrae la dirección IP del LB:

```bash
kubectl get svc nginx-ingress-nginx-controller -n nginx -o jsonpath='{.status.loadBalancer.ingress[0].ip}'
```

Configura las entradas DNS a la IP del LB (p. ej., subdominio `bunkerweb` para la UI de BW y `myapp` para la aplicación):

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

**Instalación de BunkerWeb**

Instala el repositorio de helm de BunkerWeb:

```bash
helm repo add bunkerweb https://repo.bunkerweb.io/charts
helm repo update
```

Crea el archivo `values.yaml`:

```yaml
# Aquí configuraremos los valores necesarios para configurar BunkerWeb detrás de un controlador de ingress existente
# Flujo de tráfico con BW: LB => Controlador de Ingress existente => BunkerWeb => Servicio
# Flujo de tráfico sin BW: LB => Controlador de Ingress existente => Servicio

# Configuraciones globales
settings:
  misc:
    # Reemplaza con tu resolvedor de DNS
    # para obtenerlo: kubectl exec en un pod aleatorio y luego cat /etc/resolv.conf
    # si tienes una IP como servidor de nombres, haz una búsqueda de DNS inversa: nslookup <IP>
    # la mayoría de las veces es kube-dns.kube-system.svc.cluster.local, el Service
    # detrás del cual está CoreDNS en un clúster estándar
    dnsResolvers: "kube-dns.kube-system.svc.cluster.local"
  kubernetes:
    # Solo consideramos los recursos de Ingress con ingressClass bunkerweb para evitar conflictos con el controlador de ingress existente
    ingressClass: "bunkerweb"
    # Opcional: puedes elegir el(los) espacio(s) de nombres donde BunkerWeb escuchará los cambios de Ingress/ConfigMap
    # El valor predeterminado (en blanco) es todos los espacios de nombres
    namespaces: ""

# Sobrescribe el tipo de servicio bunkerweb-external a ClusterIP
# Ya que no necesitamos exponerlo al mundo exterior
# Usaremos el controlador de ingress existente para enrutar el tráfico a BunkerWeb
service:
  type: ClusterIP

# Configuraciones de BunkerWeb
bunkerweb:
  tag: 1.7.0~alpha

# Configuraciones del programador
scheduler:
  tag: 1.7.0~alpha
  extraEnvs:
    # Habilita el módulo de IP real para obtener la IP real de los clientes
    - name: USE_REAL_IP
      value: "yes"

# Configuraciones del controlador
controller:
  tag: 1.7.0~alpha

# Configuraciones de la UI
ui:
  tag: 1.7.0~alpha
```

Instala BunkerWeb con valores personalizados:

```bash
helm install --namespace bunkerweb --create-namespace -f values.yaml bunkerweb bunkerweb/bunkerweb
```

Revisa los registros y espera hasta que todo esté listo.

**Instalación de la Interfaz de Usuario Web**

Configura el siguiente ingress (asumiendo que el controlador de nginx está instalado):

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: ui-bunkerweb
  # Reemplaza con tu espacio de nombres de BW si es necesario
  namespace: bunkerweb
  annotations:
    # HTTPS es obligatorio para la interfaz de usuario web, incluso si el tráfico es interno
    nginx.ingress.kubernetes.io/backend-protocol: "HTTPS"
    # Debemos establecer SNI para que BW pueda servir el vhost correcto
    # Reemplaza con tu dominio
    nginx.ingress.kubernetes.io/proxy-ssl-name: "bunkerweb.example.com"
    nginx.ingress.kubernetes.io/proxy-ssl-server-name: "on"
spec:
  # Solo servido por el controlador de nginx y no por BW
  ingressClassName: nginx
  # Descomenta y edita si quieres usar tu propio certificado
  # tls:
  # - hosts:
  #   - bunkerweb.example.com
  #   secretName: tls-secret
  rules:
  # Reemplaza con tu dominio
  - host: bunkerweb.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            # Creado por el chart de Helm
            name: bunkerweb-ui
            port:
              # Usar el puerto HTTPS es obligatorio para la UI
              number: 443
```

Y ahora puedes proceder al asistente de configuración navegando a `https://bunkerweb.example.com/setup`. Mientras no exista un administrador, cualquiera que llegue a `/setup` puede crear esa cuenta: consulta [cómo proteger el asistente de configuración](quickstart-guide.md#protect-the-setup-wizard).

**Protegiendo una aplicación existente**

**En primer lugar, deberás ir a los Ajustes globales, seleccionar el plugin SSL y luego deshabilitar la redirección automática de HTTP a HTTPS. Ten en cuenta que solo necesitas hacerlo una vez.**

Supongamos que tienes una aplicación en el espacio de nombres `myapp` que es accesible a través del servicio `myapp-service` en el puerto `5000`.

Necesitarás añadir un nuevo servicio en la interfaz de usuario web y rellenar la información requerida:

- Nombre del servidor: el dominio público de tu aplicación (p. ej., `myapp.example.com`)
- SSL/TLS: tu controlador de ingress se encarga de esa parte, así que no lo habilites en BunkerWeb ya que el tráfico es interno dentro del clúster
- Host del proxy inverso: la URL completa de tu aplicación dentro del clúster (p. ej., `http://myapp-service.myapp.svc.cluster.local:5000`)

Una vez que se haya añadido el nuevo servicio, ahora puedes declarar un recurso de Ingress para ese servicio y enrutarlo al servicio de BunkerWeb en el puerto HTTP:

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: myapp
  # Reemplaza con tu espacio de nombres de BW si es necesario
  namespace: bunkerweb
spec:
  # Solo servido por el controlador de nginx y no por BW
  ingressClassName: nginx
  # Descomenta y edita si quieres usar tu propio certificado
  # tls:
  # - hosts:
  #   - myapp.example.com
  #   secretName: tls-secret
  rules:
  # Reemplaza con tu dominio
  - host: myapp.example.com
    http:
      paths:
      - path: /
        pathType: Prefix
        backend:
          service:
            # Creado por el chart de Helm
            name: bunkerweb-external
            port:
              number: 80
```

Puedes visitar `http(s)://myapp.example.com`, que ahora está protegido con BunkerWeb 🛡️


### Migrar desde el controlador de ingress nginx {#migrate-from-nginx-ingress-controller}

#### Introducción

Esta guía práctica le acompaña en la migración de sus recursos **NGINX Ingress** a **BunkerWeb**. Se centra en la conversión de sus manifiestos de Kubernetes existentes con ejemplos de uso.

**Requisitos previos**: BunkerWeb debe estar instalado en su clúster (consulte [métodos de instalación](#kubernetes-installation)).

#### Estrategia de migración

Enfoque recomendado: _Coexistencia_

1. **Instalar BunkerWeb en paralelo** con NGINX Ingress
2. **Duplicar su Ingress** con la clase `bunkerweb`
3. **Probar** con la IP del LoadBalancer de BunkerWeb
4. **Cambiar el DNS** una vez validado
5. **Eliminar** los recursos antiguos de NGINX Ingress

#### Flujo de trabajo de migración

```bash
# 1. Hacer copia de seguridad de su Ingress actual
kubectl get ingress --all-namespaces -o yaml > nginx-ingress-backup.yaml

# 2. Convertir y crear el nuevo Ingress de BunkerWeb
kubectl apply -f bunkerweb-ingress.yaml

# 3. Probar con la IP de BunkerWeb
BUNKERWEB_IP=$(kubectl get svc -n bunkerweb bunkerweb-external -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
curl -H "Host: your-domain.com" http://$BUNKERWEB_IP

# 4. Una vez validado, cambiar el DNS y luego eliminar el antiguo
kubectl delete ingress <old-ingress> -n <namespace>
```

---

#### Ejemplo 1: Ingress estándar

##### Escenario

Una aplicación web simple con HTTPS automático a través de cert-manager.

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
        # Let's Encrypt automático de BunkerWeb (alternativa a cert-manager)
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # O mantener cert-manager (comentar AUTO_LETS_ENCRYPT arriba)
        # cert-manager.io/cluster-issuer: "letsencrypt-prod"
    spec:
      ingressClassName: bunkerweb  # Cambio principal: clase Ingress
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

##### Diferencias clave

| Aspecto          | NGINX                                   | BunkerWeb                              |
| ---------------- | --------------------------------------- | -------------------------------------- |
| Clase Ingress    | Anotación `kubernetes.io/ingress.class` | Campo `ingressClassName`               |
| Certificados SSL | cert-manager requerido                  | cert-manager O Let's Encrypt integrado |
| Seguridad        | Ninguna por defecto                     | WAF activado por defecto               |

---

#### Ejemplo 2: Ingress con anotaciones

##### Escenario

API REST con limitación de tasa, CORS, redirección HTTPS y configuración de timeout.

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

        # Redirección HTTPS
        nginx.ingress.kubernetes.io/ssl-redirect: "true"
        nginx.ingress.kubernetes.io/force-ssl-redirect: "true"

        # CORS
        nginx.ingress.kubernetes.io/enable-cors: "true"
        nginx.ingress.kubernetes.io/cors-allow-origin: "https://app.example.com,https://admin.example.com"
        nginx.ingress.kubernetes.io/cors-allow-methods: "GET, POST, PUT, DELETE, OPTIONS"
        nginx.ingress.kubernetes.io/cors-allow-credentials: "true"

        # Limitación de tasa
        nginx.ingress.kubernetes.io/limit-rps: "20"
        nginx.ingress.kubernetes.io/limit-burst-multiplier: "5"

        # Timeouts y tamaño
        nginx.ingress.kubernetes.io/proxy-connect-timeout: "10"
        nginx.ingress.kubernetes.io/proxy-send-timeout: "60"
        nginx.ingress.kubernetes.io/proxy-read-timeout: "60"
        nginx.ingress.kubernetes.io/proxy-body-size: "20m"

        # Cabeceras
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
        # SSL automático
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # Redirección HTTPS
        bunkerweb.io/REDIRECT_HTTP_TO_HTTPS: "yes"

        # CORS
        bunkerweb.io/USE_CORS: "yes"
        bunkerweb.io/CORS_ALLOW_ORIGIN: "^https://(app|admin).example.com$"
        bunkerweb.io/CORS_ALLOW_METHODS: "GET, POST, PUT, DELETE, OPTIONS"
        bunkerweb.io/CORS_ALLOW_CREDENTIALS: "yes"

        # Limitación de tasa
        bunkerweb.io/USE_LIMIT_REQ: "yes"
        bunkerweb.io/LIMIT_REQ_URL: "/"
        bunkerweb.io/LIMIT_REQ_RATE: "20r/s"

        # Timeouts
        bunkerweb.io/REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
        bunkerweb.io/REVERSE_PROXY_SEND_TIMEOUT: "60s"
        bunkerweb.io/REVERSE_PROXY_READ_TIMEOUT: "60s"

        # Tamaño máximo del cuerpo
        bunkerweb.io/MAX_CLIENT_SIZE: "20m"

        # Cabeceras personalizadas
        bunkerweb.io/CUSTOM_HEADER: "X-API-Version: v1"

        # Seguridad adicional (bonus BunkerWeb)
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

##### Conversión de anotaciones

| Funcionalidad            | NGINX Ingress                         | BunkerWeb Ingress                                                                     |
| ------------------------ | ------------------------------------- | ------------------------------------------------------------------------------------- |
| Redirección HTTPS        | `ssl-redirect: "true"`                | `REDIRECT_HTTP_TO_HTTPS: "yes"`                                                       |
| Activar CORS             | `enable-cors: "true"`                 | `USE_CORS: "yes"`                                                                     |
| Orígenes CORS            | `cors-allow-origin: "https://..."`    | `CORS_ALLOW_ORIGIN: "^https://..."` (expresión regular PCRE o `*` o `self`)           |
| Métodos CORS             | `cors-allow-methods: "GET, POST"`     | `CORS_ALLOW_METHODS: "GET, POST"`                                                     |
| Limitación de tasa       | `limit-rps: "20"`                     | `USE_LIMIT_REQ: "yes"` + `LIMIT_REQ_URL: "/"` + `LIMIT_REQ_RATE: "20r/s"`             |
| Timeouts                 | `proxy-*-timeout: "60"`               | `REVERSE_PROXY_*_TIMEOUT: "60s"`                                                      |
| Tamaño del cuerpo        | `proxy-body-size: "20m"`              | `MAX_CLIENT_SIZE: "20m"`                                                              |
| Cabeceras personalizadas | `proxy-set-headers: "custom-headers"` | `CUSTOM_HEADER: "Header-Name: value"` (múltiples anotaciones para varios encabezados) |
| Seguridad                | N/A                                   | `USE_MODSECURITY: "yes"` + `USE_BAD_BEHAVIOR: "yes"`                                  |

---

#### Ejemplo 3: Ingress con configuración NGINX personalizada

##### Escenario

Aplicación con reglas NGINX personalizadas a través de `configuration-snippet`: reglas de reescritura complejas, autenticación, cabeceras especiales.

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

        # Autenticación básica
        nginx.ingress.kubernetes.io/auth-type: basic
        nginx.ingress.kubernetes.io/auth-secret: basic-auth
        nginx.ingress.kubernetes.io/auth-realm: "Authentication Required"

        # Lista blanca de IP
        nginx.ingress.kubernetes.io/whitelist-source-range: "10.0.0.0/8,172.16.0.0/12"

        # Configuración personalizada mediante snippet
        nginx.ingress.kubernetes.io/configuration-snippet: |
          # Reescritura personalizada
          rewrite ^/old-path/(.*)$ /new-path/$1 permanent;

          # Cabeceras condicionales
          if ($request_uri ~* ^/api/) {
            add_header X-API-Gateway "true";
          }

          # Bloquear ciertos user agents
          if ($http_user_agent ~* (bot|crawler|spider)) {
            return 403;
          }

          # Caché para assets
          location ~* \.(jpg|jpeg|png|gif|ico|css|js)$ {
            expires 7d;
            add_header Cache-Control "public, immutable";
          }

          # Límite de conexiones concurrentes
          limit_conn addr 10;

          # Proxy a servicio externo para una ruta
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
    # ConfigMap para autenticación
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

    <!-- ###### Opción A: Uso de funciones nativas de BunkerWeb -->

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

        # Autenticación básica (nativa BunkerWeb)
        bunkerweb.io/USE_AUTH_BASIC: "yes"
        bunkerweb.io/AUTH_BASIC_LOCATION: "sitewide" # O "/secure" o "^~ /admin/"
        bunkerweb.io/AUTH_BASIC_USER: "user"
        bunkerweb.io/AUTH_BASIC_PASSWORD: "password"  # O usar un Secret
        bunkerweb.io/AUTH_BASIC_USER_1: "user1"
        bunkerweb.io/AUTH_BASIC_PASSWORD_1: "otherpassword"  # O usar un Secret
        bunkerweb.io/AUTH_BASIC_TEXT: "Authentication Required"

        # Lista blanca de IP (nativa BunkerWeb)
        bunkerweb.io/WHITELIST_IP: "10.0.0.0/8 172.16.0.0/12"

        # Bloqueo de User-Agent (nativa BunkerWeb)
        bunkerweb.io/USE_BAD_BEHAVIOR: "yes"
        bunkerweb.io/BLACKLIST_USER_AGENT: "bot crawler spider" # O regex PCRE

        # Caché (nativa BunkerWeb)
        bunkerweb.io/USE_CLIENT_CACHE: "yes"
        bunkerweb.io/CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|css|js|otf|ttf|eot|woff|woff2"
        bunkerweb.io/CLIENT_CACHE_CONTROL: "public, max-age=15552000" # Valor del encabezado HTTP Cache-Control
        bunkerweb.io/CLIENT_CACHE_ETAG: "yes" # Habilitar encabezado ETag

        # Límite de conexiones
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

=== "BunkerWeb Ingress con ConfigMap"

    <!-- ###### Opción B: Uso de ConfigMaps para configuración personalizada -->

    Para reglas sin equivalentes directos (reescrituras complejas, proxy externo), use un ConfigMap:

    ```yaml title="bunkerweb-ingress-configmap.yaml"
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: custom-app-ingress
      namespace: production
      annotations:
        bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
        bunkerweb.io/EMAIL_LETS_ENCRYPT: "admin@example.com"

        # Funcionalidades nativas
        bunkerweb.io/USE_AUTH_BASIC: "yes"
        bunkerweb.io/AUTH_BASIC_LOCATION: "sitewide" # O "/secure" o "^~ /admin/"
        bunkerweb.io/AUTH_BASIC_USER: "user"
        bunkerweb.io/AUTH_BASIC_PASSWORD: "password"  # O usar un Secret
        bunkerweb.io/AUTH_BASIC_USER_1: "user1"
        bunkerweb.io/AUTH_BASIC_PASSWORD_1: "otherpassword"  # O usar un Secret
        bunkerweb.io/AUTH_BASIC_TEXT: "Authentication Required"

        bunkerweb.io/WHITELIST_IP: "10.0.0.0/8 172.16.0.0/12"

        bunkerweb.io/USE_BAD_BEHAVIOR: "yes"

        bunkerweb.io/BLACKLIST_USER_AGENT: "bot crawler spider" # O regex PCRE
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
    # ConfigMap para configuración NGINX personalizada
    apiVersion: v1
    kind: ConfigMap
    metadata:
      name: custom-app-nginx-config
      namespace: production
      annotations:
        # Indicar que es una configuración HTTP para este sitio
        bunkerweb.io/CONFIG_TYPE: "http"
        bunkerweb.io/CONFIG_SITE: "custom-app.example.com"
    data:
      custom-rules.conf: |
        # Reescritura personalizada
        rewrite ^/old-path/(.*)$ /new-path/$1 permanent;

        # Cabeceras condicionales para APIs
        location ^~ /api/ {
          add_header X-API-Gateway "true";
          proxy_pass http://custom-app-service.production.svc.cluster.local;
        }

        # Caché para assets estáticos
        location ~* \.(jpg|jpeg|png|gif|ico|css|js)$ {
          expires 7d;
          add_header Cache-Control "public, immutable";
          proxy_pass http://custom-app-service.production.svc.cluster.local;
        }

        # Proxy a servicio externo
        location /external-api {
          proxy_pass https://external-service.com;
          proxy_set_header Host external-service.com;
          proxy_ssl_server_name on;
        }
    ```

##### Comparación: Funcionalidades nativas vs ConfigMap

| Regla NGINX                | Enfoque BunkerWeb                          |
| -------------------------- | ------------------------------------------ |
| `auth-type: basic`         | ✅ Anotación nativa: `USE_AUTH_BASIC`       |
| `whitelist-source-range`   | ✅ Anotación nativa: `WHITELIST_IP`         |
| `if ($http_user_agent ~*)` | ✅ Anotación nativa: `BLACKLIST_USER_AGENT` |
| `expires 7d` para caché    | ✅ Anotación nativa: `USE_CLIENT_CACHE`     |
| `limit_conn addr 10`       | ✅ Anotación nativa: `USE_LIMIT_CONN`       |
| `rewrite` complejo         | ⚠️ ConfigMap: `CONFIG_TYPE: http`           |
| `location` personalizada   | ⚠️ ConfigMap: `CONFIG_TYPE: http`           |
| `proxy_pass` externo       | ⚠️ ConfigMap: `CONFIG_TYPE: http`           |

## Swarm

<figure markdown>
  ![Descripción general](assets/img/integration-swarm.svg){ align=center, width="600" }
  <figcaption>Integración con Docker Swarm</figcaption>
</figure>

!!! tip "Soporte PRO"
    **Si necesitas ayuda con la integración de Swarm**, por favor contáctanos en [contact@bunkerity.com](mailto:contact@bunkerity.com) o a través del [formulario de contacto](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc).

!!! info "Autoconfiguración de Docker"
    La integración con Swarm es similar a la de autoconfiguración de Docker (pero con servicios en lugar de contenedores). Por favor, lee primero la [sección de integración de autoconfiguración de Docker](#docker-autoconf) si es necesario.

Para permitir la configuración automática de las instancias de BunkerWeb, el servicio **autoconf** requiere acceso a la API de Docker. Este servicio escucha los eventos de Docker Swarm, como la creación o eliminación de servicios, y configura sin problemas las **instancias de BunkerWeb** en tiempo real sin ningún tiempo de inactividad. También supervisa otros objetos de Swarm, como los [configs](https://docs.docker.com/engine/swarm/configs/), para configuraciones personalizadas.

Al igual que en la [integración de autoconfiguración de Docker](#docker-autoconf), la configuración de los servicios web se define mediante etiquetas que comienzan con el prefijo **bunkerweb**.

Para una configuración óptima, se recomienda programar el **servicio BunkerWeb** como un ***servicio global*** en todos los nodos, mientras que los **servicios de autoconf, programador y proxy de la API de Docker** deben programarse como ***servicios replicados únicos***. Ten en cuenta que el servicio de proxy de la API de Docker debe programarse en un nodo gestor, a menos que lo configures para usar una API remota (lo que no se cubre en la documentación).

Dado que se están ejecutando múltiples instancias de BunkerWeb, se debe crear un almacén de datos compartido implementado como un servicio de [Redis](https://redis.io/) o [Valkey](https://valkey.io/). Estas instancias utilizarán el servicio Redis/Valkey para almacenar en caché y compartir datos. Se pueden encontrar más detalles sobre la configuración de Redis/Valkey [aquí](features.md#redis).

En cuanto al volumen de la base de datos, la documentación no especifica un enfoque concreto. La elección de una carpeta compartida o un controlador específico para el volumen de la base de datos depende de tu caso de uso particular y se deja como ejercicio para el lector.

!!! info "Backend de la base de datos"
    Ten en cuenta que nuestras instrucciones asumen que estás utilizando MariaDB como el backend de base de datos predeterminado, según lo configurado por el ajuste `DATABASE_URI`. Sin embargo, entendemos que puedes preferir utilizar backends alternativos para tu integración con Docker. Si ese es el caso, ten la seguridad de que otros backends de bases de datos también son posibles. Consulta los archivos docker-compose en la [carpeta misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations) del repositorio para obtener más información.

    La configuración de backends de bases de datos en clúster está fuera del alcance de esta documentación.

Aquí está la plantilla de la pila, guardada en el repositorio en [`misc/integrations/swarm.mariadb.yml`](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations/swarm.mariadb.yml) y verificada por la suite de pruebas como cualquier otra pila de referencia. Despliéguela con `docker stack deploy -c swarm.mariadb.yml bunkerweb`, **no** con `docker compose up`: un stack deploy ignora silenciosamente `container_name`, `depends_on`, `links`, `profiles` y la clave `restart:` de nivel superior, así que ninguna de ellas aparece abajo — el orden proviene del propio bucle de disponibilidad de cada componente más `deploy.restart_policy`. Las variantes de MySQL, PostgreSQL y Oracle están junto a ella (`swarm.mysql.yml`, `swarm.postgres.yml`, `swarm.oracle.yml`), y un `.ui.yml` hermano de cada una añade la interfaz web integrada.

Antes de desplegar, etiquete una vez el nodo que albergará los servicios con estado:

```shell
docker node update --label-add bw-state=true <node>
```

```yaml
x-env: &env
  DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
  SWARM_MODE: "yes"
  API_URL: "http://bw-api:8888"
  API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
  CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.7.0-alpha
    # `mode: global` is REQUIRED, not a recommendation. The autoconf controller registers each
    # instance under the task's DNS name `<service>.<NodeID>.<TaskID>`, which only resolves for a
    # global service; a replicated one produces `<service>.<slot>.<TaskID>` and the control plane
    # can never reach it. SwarmController refuses a non-global INSTANCE service and says so.
    deploy:
      mode: global
      # Service labels, not container labels: the controller reads `Spec.Labels` off the SERVICE.
      # A `labels:` block at service level would set CONTAINER labels, which it never looks at --
      # the stack would come up perfectly and the instance would simply never be discovered.
      labels:
        - "bunkerweb.INSTANCE=yes"
      restart_policy:
        condition: any
    ports:
      # `mode: host`, not the default routing mesh. The mesh source-NATs every connection, so
      # BunkerWeb would see the ingress network's address instead of the client's and every
      # IP-based decision it makes -- whitelist, blacklist, country, rate limit, bans -- would be
      # taken against the wrong address. `mode: host` on a global service publishes on each node
      # directly and preserves the real client IP.
      - target: 8080
        published: 80
        protocol: tcp
        mode: host
      - target: 8443
        published: 443
        protocol: tcp
        mode: host
    environment:
      <<: *env
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
    networks:
      - bw-universe
      - bw-services

  bw-autoconf:
    image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
    deploy:
      # The controller talks to the Swarm API, which only a manager serves.
      placement:
        constraints:
          - "node.role == manager"
      restart_policy:
        condition: any
    environment:
      <<: *env
      DOCKER_HOST: "tcp://bw-docker:2375"
    networks:
      - bw-universe
      - bw-docker
      - bw-db

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
    deploy:
      placement:
        constraints:
          - "node.labels.bw-state == true" # owns bw-storage; see the header
      restart_policy:
        condition: any
    volumes:
      - bw-storage:/data
    environment:
      <<: *env
      BUNKERWEB_INSTANCES: ""
      SERVER_NAME: ""
      MULTISITE: "yes"
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
    networks:
      - bw-universe
      - bw-db

  bw-api:
    image: bunkerity/bunkerweb-api:1.7.0-alpha
    deploy:
      restart_policy:
        condition: any
    environment:
      <<: *env
      API_USERNAME: "changeme"
      API_PASSWORD: "Ch@ngeme1234"
    networks:
      - bw-universe
      - bw-db

  bw-worker:
    image: bunkerity/bunkerweb-worker:1.7.0-alpha
    deploy:
      placement:
        constraints:
          - "node.labels.bw-state == true" # owns bw-worker-storage; see the header
      restart_policy:
        condition: any
    volumes:
      # Its own volume: this /data holds the recovery copy of every instance (all its services'
      # settings, private keys included). Keep it across recreations, and treat it and its backups as secret.
      - bw-worker-storage:/data
    environment:
      <<: *env
    networks:
      - bw-universe
      - bw-db

  bw-jobs-broker:
    image: valkey/valkey:8-alpine
    # noeviction on purpose: a broker that evicts under memory pressure drops queued jobs on the
    # floor, and nothing upstream would notice.
    # appendonly on purpose: a broker restart must not vaporise queued jobs. AOF, not RDB
    # ("--save" stays empty) -- a 60s RDB loss window on a job queue means silently dropped work.
    # This is a DIFFERENT server from any Redis/Valkey used as the WAF datastore (which runs
    # volatile-lru): one is a durable queue, the other a cache, and 1.7 separated the two roles.
    command:
      [
        "valkey-server",
        "--save",
        "",
        "--appendonly",
        "yes",
        "--maxmemory",
        "256mb",
        "--maxmemory-policy",
        "noeviction",
      ]
    deploy:
      placement:
        constraints:
          - "node.labels.bw-state == true" # the AOF is a LOCAL volume; see the header
      restart_policy:
        condition: any
    volumes:
      - bw-jobs-broker-data:/data
    healthcheck:
      test: ["CMD", "valkey-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 10
      start_period: 5s
    networks:
      - bw-universe

  bw-db:
    image: mariadb:11
    command: --max-allowed-packet=67108864
    deploy:
      placement:
        constraints:
          - "node.labels.bw-state == true" # owns bw-data; see the header
      restart_policy:
        condition: any
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "changeme" # Remember to set a stronger password for the database
    volumes:
      - bw-data:/var/lib/mysql
    networks:
      - bw-db

  bw-docker:
    image: tecnativa/docker-socket-proxy:nightly
    deploy:
      # The Swarm API is only served by a manager, and the socket has to be a manager's socket.
      placement:
        constraints:
          - "node.role == manager"
      restart_policy:
        condition: any
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
    environment:
      # Wider than the Docker-autoconf proxy on purpose: the Swarm controller lists and inspects
      # SERVICES and CONFIGS and reads their events, and resolves TASKS to build instance
      # hostnames. CONTAINERS stays off -- it never looks at one.
      SERVICES: "1"
      TASKS: "1"
      NODES: "1"
      CONFIGS: "1"
      EVENTS: "1"
      SWARM: "1"
      LOG_LEVEL: "warning"
    networks:
      - bw-docker

volumes:
  bw-jobs-broker-data:
  bw-worker-storage:
  bw-data:
  bw-storage:

networks:
  bw-universe:
    name: bw-universe
    driver: overlay
    # attachable so `docker run --network bw-universe` can reach the control plane for a one-off
    # diagnostic; a stack-only network refuses a plain container.
    attachable: true
    ipam:
      driver: default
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


Las restricciones `node.labels.bw-state == true` anteriores anclan cada servicio con un volumen con nombre (`bw-db`, `bw-scheduler`, `bw-worker`, `bw-jobs-broker`) al nodo etiquetado — un volumen con nombre en Swarm es local a un nodo, así que reprogramar uno de estos servicios sin el anclaje lo arranca contra un estado vacío, silenciosamente; para el broker de jobs eso significa que cada job en cola se pierde sin que nada quede registrado en ningún sitio. Eso cambia failover por durabilidad: si el nodo anclado muere, esos servicios no vuelven a levantarse en otro lugar. La alternativa de alta disponibilidad es un driver de volumen compartido (NFS, CephFS, un driver de bloque en la nube) en los cuatro volúmenes, tras lo cual las restricciones pueden eliminarse — un prerrequisito de infraestructura que esta documentación no asume, así que una puerta de CI de un solo nodo no puede ejercitar ese camino y permanece sin verificar por pruebas automatizadas.

!!! danger "La pila publicada antes de la 1.7 no arranca en la 1.7"
    Una pila copiada de una versión anterior no tiene `bw-api`, ni `API_URL`/`API_TOKEN` ni `bw-worker`/`CELERY_BROKER_URL`: `bw-autoconf` entonces espera indefinidamente una API que nunca arranca, y ningún job en segundo plano (renovación de certificados, actualizaciones de CRS, sincronización de bloqueos, …) llega a ejecutarse jamás. Vuelva a desplegar desde el archivo de referencia anterior en lugar de parchear el antiguo.

!!! info "Configuración obligatoria de Swarm"
    Ten en cuenta que la variable de entorno `SWARM_MODE: "yes"` es obligatoria cuando se utiliza la integración con Swarm.

!!! tip "Omitir servicios etiquetados"
    ¿Necesitas excluir un servicio de Swarm de autoconf? Establece `SWARM_IGNORE_LABELS` en el controlador. Proporciona una lista de claves de etiquetas separadas por espacios o comas (por ejemplo `bunkerweb.SERVER_NAME`) o sufijos (`SERVER_NAME`) y cualquier servicio que lleve esas etiquetas será ignorado durante el descubrimiento.

### Servicios de Swarm

Una vez que la pila de BunkerWeb Swarm esté configurada y en funcionamiento (consulta los registros de autoconfiguración y del programador para obtener más información), podrás desplegar aplicaciones web en el clúster y usar etiquetas para configurar dinámicamente BunkerWeb:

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

### Espacios de nombres {#namespaces_2}

A partir de la versión `1.6.0`, las pilas de Autoconfiguración de BunkerWeb ahora admiten espacios de nombres. Esta característica te permite gestionar múltiples "*clústeres*" de instancias y servicios de BunkerWeb en el mismo host de Docker. Para aprovechar los espacios de nombres, simplemente establece la etiqueta `NAMESPACE` en tus servicios. Aquí tienes un ejemplo:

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
        - "bunkerweb.NAMESPACE=my-namespace" # Establece el espacio de nombres para el servicio
        - "bunkerweb.MY_SETTING_1=value1"
        - "bunkerweb.MY_SETTING_2=value2"

networks:
  bw-services:
    external: true
    name: bw-services
```

!!! info "Comportamiento del espacio de nombres"

    Por defecto, todas las pilas de Autoconfiguración escuchan a todos los espacios de nombres. Si quieres restringir una pila a espacios de nombres específicos, puedes establecer la variable de entorno `NAMESPACES` en el servicio `bw-autoconf`:

    ```yaml
    ...
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.7.0-alpha
        ...
        deploy:
          mode: global
          placement:
            constraints:
              - "node.role == worker"
          labels:
            - "bunkerweb.INSTANCE=yes"
            - "bunkerweb.NAMESPACE=my-namespace" # Establece el espacio de nombres para la instancia de BunkerWeb
      ...
      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
        environment:
          NAMESPACES: "my-namespace my-other-namespace" # Solo escucha a estos espacios de nombres
          ...
        deploy:
          placement:
            constraints:
              - "node.role == worker"
    ...
    ```

    Ten en cuenta que la variable de entorno `NAMESPACES` es una lista de espacios de nombres separados por espacios.

!!! warning "Especificaciones del espacio de nombres"

    Solo puede haber **una base de datos** y **un Programador** por espacio de nombres. Si intentas crear múltiples bases de datos o Programadores en el mismo espacio de nombres, las configuraciones terminarán en conflicto entre sí.

    El Programador no necesita la etiqueta `NAMESPACE` para funcionar correctamente. Solo necesitará que la configuración `DATABASE_URI` esté correctamente configurada para que pueda acceder a la misma base de datos que el servicio de autoconfiguración.

## Terraform

### Introducción

El proveedor de Terraform para BunkerWeb le permite administrar sus instancias, servicios y configuraciones de BunkerWeb mediante Infraestructura como Código (IaC). Este proveedor interactúa con la API de BunkerWeb para automatizar el despliegue y la gestión de sus configuraciones de seguridad.

### Requisitos previos

- [Terraform](https://developer.hashicorp.com/terraform/downloads) >= 1.12
- Una instancia de BunkerWeb con la API habilitada
- Un token de API o credenciales de autenticación básica

### Instalación

El proveedor está disponible en el [Terraform Registry](https://registry.terraform.io/providers/bunkerity/bunkerweb/latest). Añádalo a su configuración de Terraform:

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

### Configuración

#### Autenticación por Bearer Token (recomendada)

```terraform
provider "bunkerweb" {
  api_endpoint = "https://bunkerweb.example.com:8888"
  api_token    = var.bunkerweb_token
}
```

#### Autenticación básica

```terraform
provider "bunkerweb" {
  api_endpoint = "https://bunkerweb.example.com:8888"
  api_username = var.bunkerweb_username
  api_password = var.bunkerweb_password
}
```

### Ejemplos de uso

#### Crear un servicio web

```terraform
resource "bunkerweb_service" "app" {
  server_name = "app.example.com"

  variables = {
    upstream = "10.0.0.12:8080"
    mode     = "production"
  }
}
```

#### Registrar una instancia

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

#### Configurar un parámetro global

```terraform
resource "bunkerweb_global_config_setting" "retry" {
  key   = "retry_limit"
  value = "10"
}
```

#### Banear una dirección IP

```terraform
resource "bunkerweb_ban" "suspicious_ip" {
  ip       = "192.0.2.100"
  reason   = "Multiple failed login attempts"
  duration = 3600  # 1 hora en segundos
}
```

#### Configuración personalizada

```terraform
resource "bunkerweb_config" "custom_rules" {
  service_id = "app.example.com"
  type       = "http"
  name       = "custom-rules.conf"
  content    = file("${path.module}/configs/custom-rules.conf")
}
```

### Recursos disponibles

El proveedor expone los siguientes recursos:

- **bunkerweb_service**: Gestión de servicios web
- **bunkerweb_instance**: Registro y gestión de instancias
- **bunkerweb_global_config_setting**: Configuración global
- **bunkerweb_config**: Configuraciones personalizadas
- **bunkerweb_ban**: Gestión de baneos de IP
- **bunkerweb_plugin**: Instalación y gestión de plugins

### Fuentes de datos

Las fuentes de datos permiten leer información existente:

- **bunkerweb_service**: Leer un servicio existente
- **bunkerweb_global_config**: Leer la configuración global
- **bunkerweb_plugins**: Listar plugins disponibles
- **bunkerweb_cache**: Información de la caché
- **bunkerweb_jobs**: Estado de trabajos programados

### Recursos efímeros

Para operaciones puntuales:

- **bunkerweb_run_jobs**: Desencadenar trabajos bajo demanda
- **bunkerweb_instance_action**: Ejecutar acciones en instancias (reload, stop, etc.)
- **bunkerweb_service_snapshot**: Capturar el estado de un servicio
- **bunkerweb_config_upload**: Carga masiva de configuraciones

### Ejemplo completo

Aquí hay un ejemplo de una infraestructura completa con BunkerWeb:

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

# Configuración global
resource "bunkerweb_global_config_setting" "rate_limit" {
  key   = "rate_limit"
  value = "10r/s"
}

# Servicio principal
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

# Servicio API con configuración diferente
resource "bunkerweb_service" "api" {
  server_name = "api.example.com"

  variables = {
    upstream        = "10.0.1.20:3000"
    mode            = "production"
    use_cors        = "yes"
    cors_allow_origin = "*"
  }
}

# Instancia worker
resource "bunkerweb_instance" "worker1" {
  hostname     = "bw-worker-1.internal"
  name         = "Production Worker 1"
  port         = 8080
  listen_https = true
  https_port   = 8443
  server_name  = "bw-worker-1.internal"
  method       = "api"
}

# Configuración personalizada para el servicio webapp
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

# Banear una IP sospechosa
resource "bunkerweb_ban" "blocked_ip" {
  ip       = "203.0.113.50"
  reason   = "Detected malicious activity"
  duration = 86400  # 24 horas
}

output "webapp_service_id" {
  value = bunkerweb_service.webapp.id
}

output "api_service_id" {
  value = bunkerweb_service.api.id
}
```

### Recursos adicionales

- [Documentación completa del proveedor](https://registry.terraform.io/providers/bunkerity/bunkerweb/latest/docs)
- [Repositorio GitHub](https://github.com/bunkerity/terraform-provider-bunkerweb)
- [Ejemplos de uso](https://github.com/bunkerity/terraform-provider-bunkerweb/tree/main/examples)
- [Documentación de la API de BunkerWeb](https://docs.bunkerweb.io/latest/api/)

### Soporte y contribución

Para reportar errores o sugerir mejoras, visite el [repositorio GitHub del proveedor](https://github.com/bunkerity/terraform-provider-bunkerweb/issues).


## Microsoft Azure

<figure markdown>
  ![Descripción general](assets/img/integration-azure.webp){ align=center, width="600" }
  <figcaption>Integración con Azure</figcaption>
</figure>

!!! info "Tamaño de VM recomendado"
    Ten en cuenta al elegir el SKU de la VM. Debes seleccionar un SKU compatible con VM de Gen2 y recomendamos empezar con la serie B2s o Ds2 para un uso óptimo.

Puedes desplegar fácilmente BunkerWeb en tu suscripción de Azure de varias maneras:

- Azure CLI en Cloud Shell
- Plantilla ARM de Azure
- Portal de Azure a través del Marketplace

=== "Cloud Shell"

    Crea un grupo de recursos. Reemplaza el valor `RG_NAME`

    ```bash
    az group create --name "RG_NAME" --location "LOCATION"
    ```

    Crea una VM con el SKU `Standard_B2s` en la ubicación del grupo de recursos. Reemplaza los valores `RG_NAME`, `VM_NAME`, `VNET_NAME`, `SUBNET_NAME`

    ```bash

    az vm create --resource-group "RG_NAME" --name "VM_NAME" --image bunkerity:bunkerweb:bunkerweb:latest --accept-term --generate-ssh-keys --vnet-name "VNET_NAME" --size Standard_B2s --subnet "SUBNET_NAME"
    ```

    Comando completo. Reemplaza los valores `RG_NAME`, `VM_NAME`, `LOCATION`, `HOSTNAME`, `USERNAME`, `PUBLIC_IP`, `VNET_NAME`, `SUBNET_NAME`, `NSG_NAME`

    ```bash
    az vm create --resource-group "RG_NAME" --name "VM_NAME" --location "LOCATION" --image bunkerity:bunkerweb:bunkerweb:latest --accept-term --generate-ssh-keys --computer-name "HOSTNAME" --admin-username "USERNAME" --public-ip-address "PUBLIC_IP" --public-ip-address-allocation Static --size Standard_B2s --public-ip-sku Standard --os-disk-delete-option Delete --nic-delete-option Delete --vnet-name "VNET_NAME" --subnet "SUBNET_NAME" --nsg "NSG_NAME"
    ```

=== "Plantilla ARM"

    !!! info "Requisito de permisos"
        Para desplegar una plantilla ARM, necesitas acceso de escritura en los recursos que estás desplegando y acceso a todas las operaciones en el tipo de recurso Microsoft.Resources/deployments.
        Para desplegar una máquina virtual, necesitas los permisos Microsoft.Compute/virtualMachines/write y Microsoft.Resources/deployments/*. La operación what-if tiene los mismos requisitos de permisos.

    Despliega la plantilla ARM:

    [![Desplegar en Azure](assets/img/integration-azure-deploy.svg)](https://portal.azure.com/#create/Microsoft.Template/uri/https%3A%2F%2Fraw.githubusercontent.com%2Fbunkerity%2Fbunkerweb%2Fmaster%2Fmisc%2Fintegrations%2Fazure-arm-template.json){:target="_blank"}

=== "Marketplace"

    Inicia sesión en el [portal de Azure](https://portal.azure.com){:target="_blank"}.

    Obtén BunkerWeb desde el menú [Crear un recurso](https://portal.azure.com/#view/Microsoft_Azure_Marketplace/GalleryItemDetailsBladeNopdl/id/bunkerity.bunkerweb){:target="_blank"}.

    También puedes ir a través del [Marketplace](https://azuremarketplace.microsoft.com/fr-fr/marketplace/apps/bunkerity.bunkerweb?tab=Overview){:target="_blank"}.

Puedes acceder al asistente de configuración navegando a la URI `https://your-ip-address/setup` de tu máquina virtual. Mientras no exista un administrador, cualquiera que llegue a `/setup` puede crear esa cuenta: consulta [cómo proteger el asistente de configuración](quickstart-guide.md#protect-the-setup-wizard).
