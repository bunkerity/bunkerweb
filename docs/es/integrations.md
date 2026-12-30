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
    A[Cliente] -->|HTTPS| B[ejemplo.com]
    B -->|Resolución DNS| C[Load Balancer54984654.bunkerweb.cloud]
    C -->|Tráfico| D[BunkerWeb CloudWAF + Reverse Proxy]
    D -->|HTTPS/HTTP| E[Servidor ejemplo.comInfraestructura Cliente]

    style C fill:#e1f5fe,color:#222
    style D fill:#f3e5f5,color:#222
    style E fill:#e8f5e8,color:#222
```

#### Arquitectura compleja - Múltiples servicios

```mermaid
graph LR
    A[Clientes] -->|HTTPS| B[ejemplo.comotro-ejemplo.comun-otro-ejemplo.com]
    B -->|Resolución DNS| C[Load Balancer54984654.bunkerweb.cloud]
    C -->|Tráfico| D[BunkerWeb CloudWAF + Reverse ProxySSL SNI Habilitado]
    D -->|HTTPS con SNI| E[Gateway ClienteReverse Proxy/LB]
    E -->|Enrutamiento interno| F[Servicio 1]
    E -->|Enrutamiento interno| G[Servicio 2]
    E -->|Enrutamiento interno| H[Servicio N]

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
ejemplo.com.        IN  CNAME  54984654.bunkerweb.cloud.
www.ejemplo.com.    IN  CNAME  54984654.bunkerweb.cloud.
```

**Importante:** Reemplaza `54984654` con tu identificador de load balancer proporcionado durante la suscripción.

#### Validación de la configuración

Verifica la resolución DNS:

```bash
dig ejemplo.com
nslookup ejemplo.com
```

El resultado debería apuntar a tu punto final de BunkerWeb Cloud.

### Configuración del servicio

#### Servicio único

Para un servicio simple alojado en tu infraestructura:

**Configuración en la IU de BunkerWeb:**

1. **Server Name**: `ejemplo.com`
2. **Use Reverse Proxy**: `yes`
3. **Reverse Proxy Host**: `185.87.1.100:443` (IP de tu servidor)

Puedes encontrar todas las opciones de configuración en la [Documentación de Reverse Proxy](https://docs.bunkerweb.io/1.6/settings/#reverse-proxy)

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
SERVICE_NAME: ejemplo-com
SERVER_NAME: ejemplo.com
REVERSE_PROXY_HOST: https://gateway.interno.dominio.com
REVERSE_PROXY_PORT: 443
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: ejemplo.com

# Servicio 2
SERVICE_NAME: otro-ejemplo-com
SERVER_NAME: otro-ejemplo.com
REVERSE_PROXY_HOST: https://gateway.interno.dominio.com
REVERSE_PROXY_PORT: 443
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: otro-ejemplo.com
```

Puedes encontrar todas las opciones de configuración en la [Documentación de Reverse Proxy](https://docs.bunkerweb.io/1.6/settings/#reverse-proxy)

##### Detalles técnicos de SNI

SNI permite a BunkerWeb Cloud:

1. **Identificar el servicio objetivo** durante la conexión TLS
2. **Transmitir el nombre de dominio correcto** al backend
3. **Permitir al gateway cliente** seleccionar el certificado correcto
4. **Enrutar correctamente** al servicio apropiado

**Sin SNI habilitado:**

```mermaid
graph LR
    A[Cliente] --> B[BunkerWeb]
    B --> C["Gateway (certificado por defecto)"]
    C --> D[Error SSL]

    style B fill:#f3e5f5,color:#222
    style C fill:#fff3e0,color:#222
    style D fill:#ff4d4d,color:#fff,stroke:#b30000,stroke-width:2px
```

**Con SNI habilitado:**

```mermaid
graph LR
    A[Cliente] --> B[BunkerWeb]
    B --> C["Gateway (certificado específico ejemplo.com)"]
    C --> D[Servicio Correcto]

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
    A[BunkerWeb Cloud] --> B[Gateway Cliente]
    B --> C[Servicio 1]
    B --> D[Servicio 2]
    B --> E[Servicio 3]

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
REVERSE_PROXY_SSL_SNI_NAME: ejemplo.com
REVERSE_PROXY_SSL_VERIFY: no  # Si el certificado es autofirmado en el lado del cliente
REVERSE_PROXY_HEADERS: Host $host

# Configuración para api.ejemplo.com
REVERSE_PROXY_SSL_SNI: yes
REVERSE_PROXY_SSL_SNI_NAME: api.ejemplo.com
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
    server_name ejemplo.com;

    ssl_certificate /path/to/ejemplo.com.crt;
    ssl_certificate_key /path/to/ejemplo.com.key;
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
    server_name api.ejemplo.com;

    ssl_certificate /path/to/api.ejemplo.com.crt;
    ssl_certificate_key /path/to/api.ejemplo.com.key;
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
      - --certificatesresolvers.myresolver.acme.email=admin@ejemplo.com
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
      - "traefik.http.routers.dashboard.rule=Host(`traefik.ejemplo.com`)"
      - "traefik.http.routers.dashboard.tls.certresolver=myresolver"

  service1:
    image: your-app:latest
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.service1.rule=Host(`ejemplo.com`)"
      - "traefik.http.routers.service1.entrypoints=websecure"
      - "traefik.http.routers.service1.tls.certresolver=myresolver"
      - "traefik.http.services.service1.loadbalancer.server.port=8080"
      - "traefik.http.routers.service1.middlewares=security-headers@file,compress@file"

  api-service:
    image: your-api:latest
    labels:
      - "traefik.enable=true"
      - "traefik.http.routers.api.rule=Host(`api.ejemplo.com`)"
      - "traefik.http.routers.api.entrypoints=websecure"
      - "traefik.http.routers.api.tls.certresolver=myresolver"
      - "traefik.http.services.api.loadbalancer.server.port=3000"
      - "traefik.http.routers.api.middlewares=security-headers@file,rate-limit@file,compress@file"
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
      rule: "Host(`ejemplo.com`)"
      service: "service1"
      tls:
        certResolver: "myresolver"
      middlewares:
        - "security-headers"
        - "compress"

    api:
      rule: "Host(`api.ejemplo.com`)"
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

Si defines el middleware en `dynamic.yml`, generalmente basta con actualizar el archivo. Traefik recarga automáticamente los cambios del proveedor de archivos. Si defines el middleware mediante etiquetas de Docker, debes volver a crear el contenedor afectado para que Traefik reciba las etiquetas actualizadas.

</details>

##### Apache

<details>
<summary>Configuración Apache</summary>

```apache
# Configuración Apache con SNI
<VirtualHost *:443>
    ServerName ejemplo.com
    DocumentRoot /var/www/html

    # Configuración SSL
    SSLEngine on
    SSLProtocol all -SSLv3 -TLSv1 -TLSv1.1
    SSLCipherSuite ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256
    SSLHonorCipherOrder off
    SSLCertificateFile /path/to/ejemplo.com.crt
    SSLCertificateKeyFile /path/to/ejemplo.com.key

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
    ErrorLog ${APACHE_LOG_DIR}/ejemplo.com_error.log
    CustomLog ${APACHE_LOG_DIR}/ejemplo.com_access.log combined
</VirtualHost>

<VirtualHost *:443>
    ServerName api.ejemplo.com

    SSLEngine on
    SSLProtocol all -SSLv3 -TLSv1 -TLSv1.1
    SSLCipherSuite ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256
    SSLCertificateFile /path/to/api.ejemplo.com.crt
    SSLCertificateKeyFile /path/to/api.ejemplo.com.key

    ProxyPass / http://api-service:3000/
    ProxyPassReverse / http://api-service:3000/
    ProxyPreserveHost On

    # Configuración específica de API
    ProxyTimeout 300
    ProxyBadHeader Ignore

    ErrorLog ${APACHE_LOG_DIR}/api.ejemplo.com_error.log
    CustomLog ${APACHE_LOG_DIR}/api.ejemplo.com_access.log combined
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
    bind *:443 ssl crt /etc/ssl/certs/ejemplo.com.pem crt /etc/ssl/certs/api.ejemplo.com.pem

    # Cabeceras de seguridad
    http-response set-header X-Frame-Options DENY
    http-response set-header X-Content-Type-Options nosniff
    http-response set-header X-XSS-Protection "1; mode=block"
    http-response set-header Strict-Transport-Security "max-age=31536000; includeSubDomains"

    # Enrutamiento basado en SNI
    acl is_ejemplo hdr(host) -i ejemplo.com
    acl is_api hdr(host) -i api.ejemplo.com

    use_backend service1_backend if is_ejemplo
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
openssl s_client -connect tu-dominio.com:443 -servername tu-dominio.com

# Verificación de cabeceras
curl -I https://tu-dominio.com

# Prueba SNI
curl -H "Host: ejemplo.com" https://54984654.bunkerweb.cloud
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
    server_name ejemplo.com;

    # Lista blanca de IP de BunkerWeb Cloud
    allow 192.168.1.0/24;
    allow 10.0.0.0/16;
    allow 172.16.0.0/12;
    deny all;

    ssl_certificate /path/to/ejemplo.com.crt;
    ssl_certificate_key /path/to/ejemplo.com.key;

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
    server_name ejemplo.com;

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
    ejemplo-router:
      rule: "Host(`ejemplo.com`)"
      service: "ejemplo-service"
      middlewares:
        - "bunkerweb-whitelist"
        - "security-headers"
      tls:
        certResolver: "myresolver"

    api-router:
      rule: "Host(`api.ejemplo.com`)"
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
      - "traefik.http.routers.service1.rule=Host(`ejemplo.com`)"
      - "traefik.http.routers.service1.middlewares=bunkerweb-whitelist"
      - "traefik.http.middlewares.bunkerweb-whitelist.ipwhitelist.sourcerange=192.168.1.0/24,10.0.0.0/16,172.16.0.0/12"
```

</details>

##### Apache

<details>
<summary>Configuración Apache</summary>

```apache
<VirtualHost *:443>
    ServerName ejemplo.com

    # Lista blanca de IP de BunkerWeb Cloud
    <RequireAll>
        Require ip 192.168.1.0/24
        Require ip 10.0.0.0/16
        Require ip 172.16.0.0/12
    </RequireAll>

    SSLEngine on
    SSLCertificateFile /path/to/ejemplo.com.crt
    SSLCertificateKeyFile /path/to/ejemplo.com.key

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
    ServerName api.ejemplo.com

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
    bind *:443 ssl crt /path/to/certificados/

    # ACL para la lista blanca de BunkerWeb Cloud
    acl bunkerweb_ips src 192.168.1.0/24 10.0.0.0/16 172.16.0.0/12

    # Bloquear todo excepto BunkerWeb Cloud
    http-request deny unless bunkerweb_ips

    # Cabeceras de seguridad
    http-response set-header X-Frame-Options DENY
    http-response set-header X-Content-Type-Options nosniff

    # Enrutamiento
    acl is_ejemplo hdr(host) -i ejemplo.com
    acl is_api hdr(host) -i api.ejemplo.com

    use_backend app_servers if is_ejemplo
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

echo "Configuración de iptables aplicada con éxito"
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

Puedes encontrar todas las opciones de configuración en la [Documentación de Real Ip](https://docs.bunkerweb.io/1.6/settings/#real-ip)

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
    server_name ejemplo.com;

    # Configuración SSL
    ssl_certificate /path/to/ejemplo.com.crt;
    ssl_certificate_key /path/to/ejemplo.com.key;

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
    ServerName ejemplo.com

    # Configuración SSL
    SSLEngine on
    SSLCertificateFile /path/to/ejemplo.com.crt
    SSLCertificateKeyFile /path/to/ejemplo.com.key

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
    acl is_ejemplo hdr(host) -i ejemplo.com
    use_backend app_servers if is_ejemplo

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
    ejemplo-router:
      rule: "Host(`ejemplo.com`)"
      service: "ejemplo-service"
      middlewares:
        - "real-ip"
      tls:
        certResolver: "myresolver"

  services:
    ejemplo-service:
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
     https://ejemplo.com/test-ip

# Test 2: Analizar registros
tail -f /var/log/nginx/access.log | grep "203.0.113.1"

# Test 3: Prueba desde diferentes fuentes
curl -v https://ejemplo.com/whatismyip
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
curl -H "X-Real-IP: 1.2.3.4" https://tu-dominio.com/debug-headers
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
openssl s_client -connect backend.com:443 -servername ejemplo.com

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
curl -v https://tu-dominio.com

# Prueba con cabeceras personalizadas
curl -H "Host: ejemplo.com" -v https://54984654.bunkerweb.cloud

# Verificación DNS
dig +trace ejemplo.com

# Prueba SSL
openssl s_client -connect ejemplo.com:443 -servername ejemplo.com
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
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

Por defecto, el contenedor expone:

- 8080/tcp para HTTP
- 8443/tcp para HTTPS
- 8443/udp para QUIC
- 7000/tcp para el acceso a la interfaz de usuario web sin BunkerWeb delante (no recomendado para producción)
- 8888/tcp para la API cuando `SERVICE_API=yes` (uso interno; prefiere exponerla a través de BunkerWeb como un proxy inverso en lugar de publicarla directamente)

Se requiere un volumen nombrado (o un bind mount) para persistir la base de datos SQLite, la caché y las copias de seguridad almacenadas en `/data` dentro del contenedor:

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

La imagen Todo en Uno viene con varios servicios integrados, que se pueden controlar mediante variables de entorno:

- `SERVICE_UI=yes` (predeterminado) - Habilita el servicio de la interfaz de usuario web
- `SERVICE_SCHEDULER=yes` (predeterminado) - Habilita el servicio del Programador
- `SERVICE_API=no` (predeterminado) - Habilita el servicio de la API (plano de control de FastAPI)
- `AUTOCONF_MODE=no` (predeterminado) - Habilita el servicio de autoconfiguración
- `USE_REDIS=yes` (predeterminado) - Habilita la instancia de [Redis](#redis-integration) integrada
- `USE_CROWDSEC=no` (predeterminado) - La integración con [CrowdSec](#crowdsec-integration) está deshabilitada por defecto
- `HIDE_SERVICE_LOGS=` (opcional) - Lista separada por comas de servicios cuyos registros se silencian en los logs del contenedor. Valores admitidos: `api`, `autoconf`, `bunkerweb`, `crowdsec`, `redis`, `scheduler`, `ui`, `nginx.access`, `nginx.error`, `modsec`.
- **Registros**: La imagen todo en uno envía el stdout y el stderr de cada servicio a la salida del contenedor. Usa `docker logs bunkerweb-aio` (o tu controlador de logs de contenedores preferido) para ver y rotar los logs. La imagen no escribe archivos de log en disco para sus servicios Python.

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
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

Recomendado (detrás de BunkerWeb) — no publiques el `8888`; en su lugar, haz un proxy inverso:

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

### Integración con Redis {#redis-integration}

La imagen **Todo en Uno** de BunkerWeb incluye Redis listo para usar para la [persistencia de baneos e informes](advanced.md#persistence-of-bans-and-reports). Ten en cuenta:

- El servicio Redis integrado solo se inicia cuando `USE_REDIS=yes` **y** `REDIS_HOST` se mantiene en su valor predeterminado (`127.0.0.1`/`localhost`).
- Escucha en la interfaz de loopback del contenedor, por lo que solo está disponible para los procesos del contenedor, no para otros contenedores ni para el host.
- Sobrescribe `REDIS_HOST` únicamente cuando tengas un extremo Redis/Valkey externo disponible; de lo contrario, la instancia integrada no se iniciará.
- Para deshabilitar Redis por completo, establece `USE_REDIS=no`.
- **Precedencia de configuración (importante):** el Redis integrado se lanza desde `/var/lib/bunkerweb/redis-runtime.conf`, generado en el arranque copiando `/etc/redis.conf` y añadiendo valores por defecto basados en variables de entorno **solo para las directivas que la configuración no especifica**. Un `/etc/redis.conf` montado siempre gana; las variables de entorno de abajo solo rellenan los huecos.
- **Ajuste de memoria:** los valores por defecto siguen las [buenas prácticas de Redis](features.md#mejores-practicas-de-redis) — `maxmemory 256mb` y `maxmemory-policy volatile-lru`. Sobrescribe con `REDIS_MAXMEMORY` y `REDIS_MAXMEMORY_POLICY` cuando la configuración no los fije.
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
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

* El **agente CrowdSec integrado solo se inicia** cuando el contenedor tiene la variable de entorno sin prefijo `USE_CROWDSEC=yes` y una `CROWDSEC_API` local. Activar CrowdSec solo para un servicio (`www.example.com_USE_CROWDSEC=yes`) no lo inicia.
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
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

!!! info "Cómo funciona internamente"

    El script recorre cada nombre e instala o actualiza según sea necesario, sin necesidad de pasos manuales.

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
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

Notas:
- La lista se aplica después de que se instalen/actualicen los elementos requeridos; solo se eliminan los analizadores que listas.
- Usa los slugs del hub como se muestra en `cscli parsers list` (p. ej., `crowdsecurity/geoip-enrich`).

---

#### Desactivar la API central

Para desactivar el registro en la Central API y la Console, sin enviar señales ni descargar la lista de bloqueo comunitaria, establezca `DISABLE_ONLINE_API` en `true`. Esto no detiene las actualizaciones del hub: el catálogo de colecciones y parsers se sigue obteniendo del hub de CrowdSec independientemente de este ajuste:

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

Es el mismo nombre de variable que usan las imágenes oficiales de CrowdSec, por lo que una configuración existente sigue siendo válida.

Notas:
- Su instancia deja de **enviar** señales de ataque y de **recibir** la lista de bloqueo comunitaria. La detección y la remediación locales no cambian: los escenarios instalados siguen ejecutándose y baneando.
- El ajuste se lee en cada arranque, así que puede volver a activarlo más adelante. Si la instancia ya estaba registrada, las credenciales almacenadas se eliminan al desactivarlo, y se realiza un nuevo registro si lo vuelve a activar.
- Solo se aplica cuando CrowdSec se ejecuta dentro del contenedor. Si `CROWDSEC_API` apunta a una instancia remota, lo que cuenta es el ajuste de esa instancia.

---

#### Actualizaciones periódicas del Hub

Por defecto, `cscli hub update` y las actualizaciones de colecciones solo se ejecutan al iniciar el contenedor all-in-one. Para mantener actualizados los parches virtuales de AppSec, escenarios y parsers entre reinicios, active la opción con `CROWDSEC_HUB_AUTO_UPDATE=yes`:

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

Notas:
- `CROWDSEC_HUB_AUTO_UPDATE` tiene como valor predeterminado `no` (acepta `yes` o `true` para activarlo).
- `CROWDSEC_HUB_UPDATE_INTERVAL` define el intervalo en segundos (por defecto: `86400`, es decir, 24 horas; mínimo: `3600`, es decir, 1 hora — los valores menores se ajustan a `3600` para evitar sobrecargar CrowdSec Hub). La marca de tiempo de la última ejecución exitosa se guarda en `/var/lib/crowdsec` para que los reinicios y recargas del contenedor no retrasen indefinidamente las actualizaciones.
- Ejecuta `cscli hub update` y `cscli hub upgrade` como `nginx`, vuelve a aplicar `CROWDSEC_DISABLE_PARSERS` (tenga en cuenta que CrowdSec marca como *tainted* las colecciones cuyas dependencias se eliminaron y omite su actualización sin `--force`), valida la configuración en disco (`crowdsec -t -no-api`) antes de detener CrowdSec, reinicia únicamente el proceso supervisado `crowdsec` cuando hay cambios en elementos o archivos de datos (NGINX no se reinicia) y verifica después la disponibilidad de LAPI (y AppSec local si está habilitado).
- **Ventana de reinicio:** Mientras `crowdsec` se reinicia (normalmente unos segundos, más en hardware lento), la Local API (`127.0.0.1:8000`) y AppSec (`127.0.0.1:7422`) no están disponibles brevemente y la adquisición de registros se pausa. En modo `stream` las decisiones de IP en caché siguen aplicándose; en modo `live` las consultas de IP fuera de caché recurren a las decisiones restauradas y suelen permitirse por defecto, salvo que no se pueda actualizar el punto de control de aplicación (en cuyo caso devuelven un bloqueo). En servicios con AppSec activo, las solicitudes durante esta ventana siguen `CROWDSEC_APPSEC_FAILURE_ACTION` (`passthrough` omite la inspección de AppSec; `deny` rechaza las solicitudes con la acción de respaldo).
- Solo se aplica cuando CrowdSec se ejecuta dentro del contenedor (`USE_CROWDSEC=yes` con un `CROWDSEC_API` local). Los registros llevan el prefijo `[CROWDSEC-HUB]` y siguen la clave `crowdsec` en `HIDE_SERVICE_LOGS`.

---

#### Conmutador de AppSec

Las características de [AppSec](https://docs.crowdsec.net/docs/appsec/intro/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) de CrowdSec —impulsadas por las colecciones `appsec-virtual-patching` y `appsec-generic-rules`— están **habilitadas por defecto**.

Para **deshabilitar** toda la funcionalidad de AppSec (WAF/parches virtuales), establece:

```bash
-e CROWDSEC_APPSEC_URL=""
```

Esto desactiva efectivamente el punto final de AppSec para que no se apliquen reglas.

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
  bunkerity/bunkerweb-all-in-one:1.6.21-rc1
```

*   El **registro local** se omite cuando `CROWDSEC_API` no es `127.0.0.1` o `localhost`.
*   **AppSec** se deshabilita por defecto cuando se usa una API externa. Para habilitarlo, establece `CROWDSEC_APPSEC_URL` en tu punto final deseado.
*   El registro del bouncer todavía se realiza contra la API remota.
*   Para reutilizar una clave de bouncer existente, proporciona `CROWDSEC_API_KEY` con tu token pregenerado.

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
docker pull bunkerity/bunkerweb:1.6.21-rc1
```

Las imágenes de Docker también están disponibles en [GitHub packages](https://github.com/orgs/bunkerity/packages?repo_name=bunkerweb) y se pueden descargar usando la dirección del repositorio `ghcr.io`:

```shell
docker pull ghcr.io/bunkerity/bunkerweb:1.6.21-rc1
```

Los conceptos clave para la integración con Docker incluyen:

- **Variables de entorno**: Configura BunkerWeb fácilmente usando variables de entorno. Estas variables te permiten personalizar varios aspectos del comportamiento de BunkerWeb, como la configuración de red, las opciones de seguridad y otros parámetros.
- **Contenedor del programador**: Gestiona la configuración y ejecuta trabajos usando un contenedor dedicado llamado el [programador](concepts.md#scheduler).
- **Redes**: Las redes de Docker desempeñan un papel vital en la integración de BunkerWeb. Estas redes tienen dos propósitos principales: exponer puertos a los clientes y conectarse a los servicios web ascendentes. Al exponer los puertos, BunkerWeb puede aceptar solicitudes entrantes de los clientes, permitiéndoles acceder a los servicios web protegidos. Además, al conectarse a los servicios web ascendentes, BunkerWeb puede enrutar y gestionar el tráfico de manera eficiente, proporcionando una mayor seguridad y rendimiento.

!!! info "Backend de la base de datos"
    Ten en cuenta que nuestras instrucciones asumen que estás utilizando SQLite como el backend de base de datos predeterminado, según lo configurado por el ajuste `DATABASE_URI`. Sin embargo, también se admiten otros backends de bases de datos. Consulta los archivos docker-compose en la [carpeta misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) del repositorio para obtener más información.

### Etiquetas de las imágenes Docker {#docker-image-tags}

Cada imagen se publica con las mismas etiquetas en Docker Hub (`bunkerity/`), GHCR (`ghcr.io/bunkerity/`) y el registro de GitLab (`registry.gitlab.com/bunkerity/bunkerweb/`). `X.Y` designa una versión menor como `1.6` y `X.Y.Z` una versión completa como `1.6.18`.

| Etiqueta                          | Apunta a                                                             | Úsela para                                                           |
| --------------------------------- | -------------------------------------------------------------------- | -------------------------------------------------------------------- |
| `X.Y.Z`, `X.Y.Z-rcN`              | Una versión o candidata a versión concreta, nunca cambia             | Producción: fije estas etiquetas                                     |
| `latest`                          | La última versión estable de cualquier versión menor                 | Pruebas rápidas: salta a la siguiente versión menor cuando sale      |
| `X.Y`                             | La última versión estable de esa versión menor                       | Seguir una versión menor y recibir sus versiones de corrección       |
| `X.Y-edge`                        | La última candidata a versión o versión estable de esa versión menor | Probar la próxima versión antes de tiempo y seguirla una vez estable |
| `X.Y-rc`, `X.Y-beta`, `X.Y-alpha` | La última candidata a versión, beta o alfa de esa versión menor      | Probar las preversiones de una versión menor concreta                |
| `rc`, `beta`                      | La última candidata a versión o beta publicada, sea cual sea su versión; volver a publicar una versión anterior hace retroceder la etiqueta | Nombres heredados: prefiera las etiquetas por versión menor          |
| `testing`                         | La última compilación del pipeline de staging (ramas `staging` y `fix-cve` o una ejecución manual) | Probar cambios sin publicar, nunca en producción                     |
| `dev`                             | La última compilación del pipeline de dev (rama `dev` o una ejecución manual) | Colaboradores, nunca en producción                                   |

Solo la primera fila es inmutable. Las demás etiquetas se mueven cada vez que se publica una nueva compilación: use una etiqueta de versión completa en producción y actualícela de forma deliberada.

### Variables de entorno

Las configuraciones se pasan al Programador usando las variables de entorno de Docker:

```yaml
...
services:
  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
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
    A diferencia de los ajustes anteriores, `KEEP_CONFIG_ON_RESTART` es leído directamente por el propio entrypoint del contenedor `bunkerweb` desde su entorno de proceso, no desde el scheduler ni la base de datos, por lo que debe establecerse en el propio contenedor `bunkerweb`. Establézcalo en `yes` para mantener la configuración generada previamente al reiniciar el contenedor en lugar de renderizar la configuración de carga. Si la configuración conservada no arranca, la instancia recurre a la configuración de carga hasta que el scheduler envíe la más reciente. Una instalación de la configuración interrumpida (contenedor detenido a la fuerza, falta de memoria) nunca se conserva: el siguiente arranque renderiza en su lugar la configuración de carga. Predeterminado `no`.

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
docker pull bunkerity/bunkerweb-scheduler:1.6.21-rc1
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
        image: bunkerity/bunkerweb:1.6.21-rc1
        environment:
          # Esto establecerá las configuraciones de la API para el contenedor de BunkerWeb
          <<: *bw-api-env
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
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
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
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

### Configuraciones del contenedor del programador

El programador es el worker del plano de control que lee configuraciones, genera configs y las envía a las instancias de BunkerWeb. Las opciones están centralizadas aquí con defaults y valores aceptados.

#### Fuentes de configuración y prioridad

1. Variables de entorno (incluyendo `environment:` de Docker/Compose)
2. Secrets en `/run/secrets/<VAR>` (cargados automáticamente por el entrypoint)
3. Valores predeterminados integrados

#### Referencia de configuración (usuarios avanzados)

##### Runtime y seguridad

| Setting                         | Descripción                                                                                                                                                                                                                                                                                                                                                            | Valores aceptados                             | Predeterminado                               |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------- | -------------------------------------------- |
| `HEALTHCHECK_INTERVAL`          | Segundos entre healthchecks del programador                                                                                                                                                                                                                                                                                                                            | Segundos enteros                              | `30`                                         |
| `RELOAD_MIN_TIMEOUT`            | Segundos mínimos entre recargas consecutivas                                                                                                                                                                                                                                                                                                                           | Segundos enteros                              | `5`                                          |
| `SEND_FILES_MIN_TIMEOUT`        | Tiempo mínimo de espera de lectura para el envío de carpetas de configuración y caché; un valor explícito nunca se reduce, y solo el valor derivado del número de servicios se limita a 120 segundos, por lo que el tiempo efectivo es el mayor de los dos. El tiempo de conexión permanece fijo en 5 segundos y el envío del cuerpo tiene su propio tiempo de espera. | Segundos enteros                              | `30`                                         |
| `DISABLE_CONFIGURATION_TESTING` | Saltar pruebas de configuración antes de aplicar                                                                                                                                                                                                                                                                                                                       | `yes` o `no`                                  | `no`                                         |
| `IGNORE_FAIL_SENDING_CONFIG`    | Continuar incluso si algunas instancias no reciben la configuración                                                                                                                                                                                                                                                                                                    | `yes` o `no`                                  | `no`                                         |
| `IGNORE_REGEX_CHECK`            | Omitir validación regex de configuraciones (compartido con autoconf)                                                                                                                                                                                                                                                                                                   | `yes` o `no`                                  | `no`                                         |
| `SCHEDULER_MAX_WORKERS`         | Número máximo de hilos en el ejecutor de jobs del Scheduler. Cada hilo activo puede mantener una conexión a la BD, limitando la presión sobre el pool desde el Scheduler. Al iniciar se emite una advertencia si el valor resuelto supera `DATABASE_POOL_SIZE` + `DATABASE_POOL_MAX_OVERFLOW`.                                                                         | Entero positivo                               | `min(8, max(2, cpu_count*2))`                |
| `TZ`                            | Zona horaria para logs del programador, jobs tipo cron, backups y marcas de tiempo                                                                                                                                                                                                                                                                                     | Nombre en base TZ (ej. `UTC`, `Europe/Paris`) | unset (default de contenedor, suele ser UTC) |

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
- Tus servicios

Para fines de defensa en profundidad, recomendamos encarecidamente crear al menos tres redes Docker diferentes:

- `bw-services`: para BunkerWeb y tus servicios web
- `bw-universe`: para BunkerWeb y el programador
- `bw-db`: para la base de datos (si estás usando una)

Para asegurar la comunicación entre el programador y la API de BunkerWeb, **autoriza las llamadas a la API**. Usa la configuración `API_WHITELIST_IP` para especificar las direcciones IP y subredes permitidas. Para una protección más fuerte, establece `API_TOKEN` en ambos contenedores; el programador incluirá automáticamente `Authorization: Bearer <token>`.

**Se recomienda encarecidamente usar una subred estática para la red `bw-universe`** para mejorar la seguridad. Al implementar estas medidas, puedes asegurar que solo las fuentes autorizadas puedan acceder a la API de BunkerWeb, reduciendo el riesgo de acceso no autorizado o actividades maliciosas:

```yaml
x-bw-api-env: &bw-api-env
  # Usamos un ancla para evitar repetir las mismas configuraciones en ambos contenedores
  API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
  API_TOKEN: "" # Token de API opcional
  # Token de API opcional para acceso autenticado a la API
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

```yaml
x-bw-api-env: &bw-api-env
  # Usamos un ancla para evitar repetir las mismas configuraciones para ambos contenedores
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
      BUNKERWEB_INSTANCES: "bunkerweb" # Esta configuración es obligatoria para especificar la instancia de BunkerWeb
      SERVER_NAME: "www.example.com"
    volumes:
      - bw-storage:/data # Se utiliza para persistir la caché y otros datos como las copias de seguridad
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
        - subnet: 10.20.30.0/24 # Subred estática para que solo las fuentes autorizadas puedan acceder a la API de BunkerWeb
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
- Fedora 44 y 45
- Red Hat Enterprise Linux (RHEL), CentOS, Rocky Linux y AlmaLinux 8, 9 y 10

### Script de instalación fácil

Para una experiencia de instalación simplificada, BunkerWeb proporciona un script de instalación fácil que maneja automáticamente todo el proceso de configuración, incluida la instalación de NGINX, la configuración del repositorio y la configuración del servicio.

#### Inicio rápido

Para empezar, descarga el script de instalación y su suma de verificación, luego verifica la integridad del script antes de ejecutarlo.

```bash
# Descargar el script y su suma de verificación
curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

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
2.  **Personalización de la instalación**: En modo interactivo, te pide que elijas un tipo de instalación (Pila completa, Gestor, Trabajador, etc.) y decidas si habilitar el asistente web cuando el modo elegido lo admite.
3.  **Integraciones opcionales**: Ofrece instalar y configurar automáticamente el [Motor de Seguridad CrowdSec](#crowdsec-integration-with-the-script) y Redis/Valkey si son compatibles con el tipo de instalación.
4.  **Gestión de dependencias**: Instala la versión correcta de NGINX requerida por BunkerWeb desde fuentes oficiales y bloquea la versión para evitar actualizaciones no deseadas.
5.  **Instalación de BunkerWeb**: Añade el repositorio de paquetes de BunkerWeb, instala los paquetes necesarios y bloquea la versión.
6.  **Configuración del servicio**: Configura y habilita los servicios `systemd` correspondientes a tu tipo de instalación elegido.
7.  **Guía post-instalación**: Proporciona los siguientes pasos claros para ayudarte a empezar con tu nueva instancia de BunkerWeb.

#### Instalación interactiva

Cuando se ejecuta sin ninguna opción, el script entra en un modo interactivo que te guía a través del proceso de configuración. La interfaz de terminal de [gum](https://github.com/charmbracelet/gum) (Charmbracelet, MIT, binario estático de unos 5 MB) ofrece menús con teclas de flecha y cursor `❯`, y oculta las contraseñas al escribirlas.

!!! info "gum se obtiene de forma efímera en la primera ejecución interactiva"
    El instalador descarga gum la primera vez que se necesita una indicación interactiva y lo ejecuta desde un directorio temporal durante el script — **no se instala nada a nivel del sistema**:

    - Descarga el `gum_${VERSION}_${ARCH}.tar.gz` oficial desde la [release de GitHub](https://github.com/charmbracelet/gum/releases) por HTTPS (TLS 1.2+, rechaza redirecciones HTTP, timeout de conexión 10 s / total 30 s).
    - Verifica el tarball contra un **SHA256 fijado en este script** (ancla de confianza local — tanto la suma del propio script como la del binario gum deben coincidir).
    - Si está instalado `cosign`, el instalador también verifica la firma de `checksums.txt` con su paquete Sigstore (`checksums.txt.sigstore.json`). Comprueba la identidad del flujo de publicación de Charm (`https://github.com/charmbracelet/meta/.github/workflows/goreleaser.yml@refs/heads/main`, emitida para `charmbracelet/gum`) y que el hash fijado coincida con el que Charm publicó para ese archivo.
    - Extrae el binario en un directorio temporal con permiso de ejecución (`/var/tmp/bw-gum.XXXXXX` por defecto; `/tmp`, `$XDG_RUNTIME_DIR` o `$HOME/.cache` cuando `/var/tmp` está montado `noexec`).
    - Añade el directorio temporal al `PATH` para el resto de la ejecución y lo elimina al salir del script (a través de un trap `EXIT`, incluso ante fallos con `set -e` o señales).

    **Lo que queda en disco al salir el instalador:** nada. Sin `/etc/apt/sources.list.d/charm.list`, sin clave GPG en `apt`/`rpm`, sin binario `gum` en `/usr/bin`/`/usr/local/bin`, sin entrada en la base de paquetes. El instalador nunca registra una fuente apt o dnf de terceros.

    Si gum no está disponible (equipo aislado, fallo de red, SHA256 incorrecto, fallo de cosign, por ejemplo si cosign 2.2.x no puede leer el paquete Sigstore, o un terminal que no responde a consultas mediante secuencias de control), el instalador usa `whiptail` si está instalado. Las imágenes de Debian/Ubuntu para la nube suelen incluirlo mediante el paquete `newt`. Sin gum ni whiptail, se usan **indicaciones de texto**.

Usa `--no-tui` o `BW_INSTALL_TUI=no` para omitir todas las interfaces de terminal, o `--tui` para cancelar si ninguna funciona. **Instalaciones sin conexión:** combina `--no-tui`, `--yes` y las opciones `--*` correspondientes. Puedes proporcionar los secretos mediante las variables de entorno `BW_DB_PASSWORD`, `BW_UI_ADMIN_PASSWORD`, `BW_REDIS_PASSWORD`, `BW_API_TOKEN` y `BW_DATABASE_URI` (véase más abajo). La interfaz de terminal no necesita acceder a la red.

Si el instalador recibe la entrada por una tubería (`curl … | bash`) o la entrada estándar no es un TTY, se detiene con un mensaje de error. Para instalaciones desatendidas, usa `--yes` con las opciones `--*` correspondientes.

Se te pedirá que tomes las siguientes decisiones:

1.  **Tipo de instalación**: Selecciona los componentes que quieres instalar.
    *   **Pila completa (predeterminado)**: Una instalación todo en uno que incluye BunkerWeb, el Programador y la Interfaz de Usuario Web.
    *   **Gestor**: Instala el Programador y la Interfaz de Usuario Web, destinado a gestionar uno o más trabajadores remotos de BunkerWeb. (Linux) Puedes incluir el servicio API.
    *   **Trabajador**: Instala solo la instancia de BunkerWeb, que puede ser gestionada por un Gestor remoto.
    *   **Solo Programador**: Instala solo el componente del Programador.
    *   **Solo Interfaz de Usuario Web**: Instala solo el componente de la Interfaz de Usuario Web.
    *   **Solo API**: Instala solo el servicio API para acceso programático.
2.  **Instancias de trabajadores**: En los modos Gestor y Solo Programador, indica las IP o los nombres de los trabajadores. Si dejas la lista vacía, el instalador muestra un aviso. Puedes añadir trabajadores más adelante.
3.  **Acceso del gestor a la API**: En el gestor, acepta la IPv4 local detectada o indica una única IPv4 local para autorizar el acceso a la API interna. No se admiten subredes. En un trabajador, indica las IP de los gestores o programadores que lo controlan.
4.  **Resolución DNS**: En Pila completa, Gestor y Trabajador, **DNS4EU** y **Cloudflare** están preseleccionados. Puedes elegir también **Quad9**, **Google** y **Custom** (las IP de tus propios servidores DNS). La selección se guarda en `DNS_RESOLVERS`.
5.  **HTTPS para la API interna**: En Pila completa, Gestor y Trabajador puedes habilitar HTTPS para la comunicación entre el programador o gestor y los trabajadores de BunkerWeb. Por defecto se usa HTTP.
6.  (Linux) **Acceso a la interfaz web**: En Pila completa, la interfaz se publica detrás de BunkerWeb en los puertos 80/443 por defecto. También puedes publicarla directamente en su propia IP y puerto (por defecto, `7000`). El acceso directo desactiva el asistente. El instalador ofrece crear un administrador (respuesta predeterminada: sí), solicita la dirección y el puerto, y ofrece HTTPS con un certificado autofirmado (activado por defecto).
7.  **Asistente de configuración**: Elige si deseas habilitarlo cuando el modo incluya la interfaz web y admita el asistente. El modo Gestor y el acceso directo a la interfaz lo desactivan.
8.  **Interfaz web del gestor**: Elige si el gestor debe iniciar la interfaz web después de la instalación.
9.  **Administrador de la interfaz web**: En instalaciones con interfaz web puedes crear el primer administrador por adelantado. Si el asistente está desactivado, se crea por defecto.
10. (Linux) **HTTPS en la interfaz del gestor**: Si inicias la interfaz web del gestor, puedes habilitar HTTPS en su dirección de escucha local con un certificado autofirmado.
11. **CrowdSec**: El instalador ofrece CrowdSec en instalaciones completas. En Linux también puedes activarlo en el gestor por línea de comandos.
12. (Linux) **Servicio API**: En Pila completa y Gestor puedes habilitar la API externa. En Linux está desactivada por defecto.
13. (Linux) **Dirección y puerto de la API**: En Pila completa con la API habilitada y en Solo API, elige la dirección IPv4 y el puerto TCP del servicio (por defecto, `127.0.0.1:8888`).
14. **CrowdSec AppSec**: Si instalas CrowdSec, puedes añadir el componente AppSec, que incorpora funciones de WAF.
15. **Redis/Valkey**: En Pila completa y Gestor puedes compartir sesiones, métricas y datos de seguridad para el funcionamiento en clúster y el reparto de carga. Elige un servidor existente o instala Redis o Valkey localmente. Para la instalación local, elige contraseña y límite de memoria y, en el gestor, la dirección de escucha.
16. **Base de datos**: En Pila completa y Gestor, elige una instalación local de MariaDB o PostgreSQL, una base de datos externa existente o, en Linux, `none` (SQLite). Con Docker, la elección es MariaDB, MySQL, PostgreSQL o una base de datos externa existente.

#### Registros locales de la interfaz web con Docker Compose

En instalaciones **Full Docker** (estándar o con `--autoconf`), el instalador puede recopilar registros localmente para la interfaz web. Las instalaciones interactivas nuevas usan **Sí** de forma predeterminada; en instalaciones desatendidas, elige explícitamente `--syslog` o `--no-syslog`:

```bash
sudo ./install-bunkerweb.sh --docker --full --yes --syslog
sudo ./install-bunkerweb.sh --docker --full --yes --no-syslog
```

Al activarlo, la pila generada añade un recolector `bw-syslog` en la red interna `bw-universe`, sin publicar su puerto syslog en el host. Los registros se guardan en el volumen persistente `bw-logs` y se montan en `bw-ui`; `syslog-ng.conf` se genera junto a `docker-compose.yml`. Los componentes de BunkerWeb también siguen registrando en la salida de error estándar, por lo que `docker compose logs` continúa disponible. La configuración generada usa nombres de archivo fijos y una rotación limitada (aproximadamente 100 MB por archivo con 7 rotaciones).

La elección se guarda como `BW_INSTALL_SYSLOG=yes|no` en `.env` y se conserva durante actualizaciones y nuevas ejecuciones salvo que se sobrescriba explícitamente. Al desactivarla, solo se elimina el recolector administrado por el instalador después de que la pila actualizada esté lista; se conservan el historial de `bw-logs` y el archivo de configuración. Los archivos de Compose y syslog-ng modificados por el operador no se sustituyen silenciosamente.

#### CrowdSec con Docker Compose {#crowdsec-with-docker-compose}

En una **instalación completa de Docker** (estándar o con `--autoconf`), usa `--crowdsec` para activar solo el motor o `--crowdsec-appsec` para incluir AppSec. Ambas opciones requieren Docker Compose 2.23.1 o posterior. En una instalación interactiva nueva, la respuesta predeterminada a ambas preguntas es **Sí**. Con `--yes`, ambas funciones están desactivadas por defecto.

De forma predeterminada, CrowdSec se registra en su API central, recibe la lista de bloqueo de la comunidad y envía una señal por cada alerta de un escenario del Hub sin modificar. Para dejar de enviar señales, establece `api.server.online_client.sharing` en `false` en el archivo `/etc/crowdsec/config.yaml.local` del volumen persistente `crowdsec-config` y reinicia CrowdSec.

Si escribes tu propio archivo Compose, usa en `CROWDSEC_API` y `CROWDSEC_APPSEC_URL` un nombre con punto, como el alias de red `crowdsec.bunkerweb.internal`, porque mientras el contenedor está detenido Docker reenvía los nombres sin punto a los servidores DNS del host y cada solicitud espera la respuesta.

CrowdSec activa automáticamente `bw-syslog` y lee los registros de acceso y errores de `bw-logs` en modo de solo lectura. BunkerWeb aplica las decisiones de CrowdSec a través de la red interna. No se publica ningún puerto de CrowdSec.

Al volver a ejecutar el instalador, se conservan las opciones y la clave del bouncer en `.env` (0600). En instalaciones anteriores, CrowdSec permanece desactivado hasta que lo actives. `--no-crowdsec` elimina el contenedor gestionado cuando la pila actualizada está lista y conserva los volúmenes y la clave. Añade `--no-syslog` para detener también la recopilación de registros.

#### Redis y redes con Docker Compose {#redis-and-networking-with-docker-compose}

Las instalaciones completas incluyen Redis de forma predeterminada. Usa `--redis-flavor valkey` para elegir Valkey, `--redis-maxmemory` para cambiar el límite de 256 MB y `--redis-maxmemory-policy` para cambiar la política `volatile-lru`. Redis y Valkey usan volúmenes separados. Al cambiar de motor se conserva el volumen anterior sin migrar los datos.

Para usar un servidor externo, indica `--redis-host HOST` y las opciones de conexión siguientes. Es preferible usar `BW_REDIS_PASSWORD` en lugar de pasar la contraseña en la línea de comandos. Al cambiar de host, vuelve a indicar las credenciales y las opciones TLS. Usa `--no-redis` para desactivar Redis o `--redis` para volver al servicio integrado. El instalador guarda estas opciones en `.env` (0600).

Los gestores nuevos solo publican el puerto TCP 6379 de forma predeterminada si la dirección IPv4 principal es privada. En caso contrario, la instalación desatendida omite Redis por defecto y se detiene si solicitas Redis integrado sin `--redis-bind IP`. Para usar Redis integrado, pasa `--redis-bind IP` o escribe una dirección accesible desde los trabajadores cuando se te solicite. El instalador genera una contraseña obligatoria. **Limita el acceso a trabajadores de confianza en una red privada. El tráfico de Redis no está cifrado.** Los gestores existentes mantienen el servicio privado hasta que indiques una opción de Redis. Con `--scheduler-only`, Redis sigue siendo privado y los trabajadores remotos no pueden acceder por el nombre del servicio.

En instalaciones completas y trabajadores, `--dns-resolvers "IP1 IP2"` configura las direcciones IPv4 de los servidores DNS ascendentes del contenedor BunkerWeb. Docker conserva `127.0.0.11` para resolver los nombres de los servicios. Usa `--dns-resolvers default` para restablecer los valores predeterminados.

Usa `--api-https` en una instalación completa o tanto en el gestor como en los trabajadores. Los trabajadores publican el puerto TCP 5443 en lugar del 5000. Si cambias `--api-port`, incluye el puerto en `--instances` del gestor, por ejemplo `worker.example.org:6500`. Restringe el acceso al gestor. La API interna puede usar HTTP durante la configuración del certificado. Usa `--no-api-https` para volver a HTTP.

#### Interfaz web y API con Docker Compose {#web-ui-and-api-with-docker-compose}

En una pila completa, incluso con `--autoconf`, `--api` añade `bw-api` en `127.0.0.1:8888` con la base de datos compartida. Cambia la dirección y el puerto del host con `--api-listen-ip` y `--api-listen-port` (alias `--fastapi-port`). `--no-api` elimina el contenedor gestionado cuando la pila está lista y conserva el volumen y las credenciales. Si se agota el tiempo de espera, comprueba el puerto y vuelve a intentarlo. Un gestor Docker no admite este servicio adicional.

Por defecto, en una pila completa BunkerWeb usa HTTP interno para acceder a la interfaz web. `--no-wizard` vacía `UI_HOST` y desactiva el proxy de configuración predeterminado. Si no hay un servicio de interfaz configurado, usa `--enable-wizard` o `--ui-direct` para recuperar el acceso. El modo directo publica HTTP en `127.0.0.1:7000` y cambia el puerto del contenedor a 7001 para que los proxies existentes hacia `bw-ui:7000` dejen de funcionar. Revisa las rutas personalizadas. Para volver al modo anterior, usa `--ui-reverse-proxy`. Cambia la dirección y el puerto del host con `--ui-listen-ip` y `--ui-listen-port` (alias `--ui-port`).

El gestor y el modo de solo interfaz admiten las opciones de escucha de la interfaz. El modo de solo API admite las de la API. Los tres publican en todas las interfaces por defecto. Limita el acceso HTTP a clientes de confianza. Docker rechaza `--ui-https-selfsigned` porque el servidor temporal de arranque usa HTTP. Usa un proxy TLS para el acceso remoto.

Docker guarda las opciones en `.env` (0600) y crea un administrador por defecto. `--no-ui-admin` omite las credenciales y conserva las cuentas existentes. Para volver a crear el administrador, indica `--ui-admin-user` y preferiblemente `BW_UI_ADMIN_PASSWORD`. **Si la base de datos no tiene administrador, cualquiera que acceda a la interfaz puede crear la primera cuenta de administrador.** Restringe el acceso antes de arrancar. Desactivar el proxy de configuración no elimina la ruta `/setup` de la aplicación.

#### Base de datos con Docker Compose {#database-with-docker-compose}

En instalaciones **Full Docker** (`--docker --full`, con o sin `--autoconf`, y `--docker --manager`), elige la base de datos con `--database`. El instalador interactivo hace la misma pregunta y preselecciona `mariadb`.

| Valor                    | Base de datos                                                                                                  |
| ------------------------ | -------------------------------------------------------------------------------------------------------------- |
| `mariadb` (predeterminado) | MariaDB en un contenedor `bw-db` incluido.                                                                   |
| `mysql`                  | MySQL en un contenedor `bw-db` incluido.                                                                       |
| `postgresql`             | PostgreSQL en un contenedor `bw-db` incluido.                                                                  |
| `external`               | Sin contenedor de base de datos. BunkerWeb se conecta a un servidor que ya administras, consulta el ejemplo siguiente. |

```bash
# Contenedor PostgreSQL incluido
sudo ./install-bunkerweb.sh --docker --yes --database postgresql

# Servidor externo existente
sudo ./install-bunkerweb.sh --docker --yes --database external \
    --db-engine mariadb --db-host db.example.com --db-password 'YourStrongDbPassword'
```

Con un motor incluido, `--db-password` define la contraseña del usuario `bunkerweb` (8 o más caracteres entre letras, dígitos y `. _ ~ -`); si la omites, se genera una aleatoria. Las opciones de conexión `--db-*` y `--database-uri` solo se aplican a `--database external`. `--database-uri` por sí sola también selecciona `external`. El instalador nunca sondea el servidor externo desde el host, así que `--db-skip-probe` no tiene efecto.

`--database none` (SQLite) se rechaza con `--docker`: el programador, la interfaz web y autoconf se ejecutan en contenedores separados y necesitan un único servidor de base de datos al que todos lleguen.

Al volver a ejecutar el script sobre una pila existente se conserva su motor de base de datos, y una pila creada antes de esta elección se considera MariaDB. Pedir otro motor detiene el script antes de cambiar nada, porque los datos no se migran. Una nueva ejecución que da otro `--database-uri`, o un conjunto completo de `--db-engine`, `--db-host` y `--db-password`, sustituye el `DATABASE_URI` guardado y recrea los servicios que lo usan, sin descargar ninguna imagen. Un conjunto parcial de opciones de conexión se rechaza.

Una instalación nueva con base de datos integrada se rechaza cuando ya existe un volumen llamado `<project>_bw-data`, donde `<project>` es el nombre de proyecto de Compose tomado del nombre del directorio de Compose en minúsculas: una pila anterior con ese nombre lo dejó, y la nueva base de datos montaría sus datos. Instala desde un directorio con otro nombre o, cuando ya no necesites los datos antiguos, elimina tú mismo el volumen con `docker volume rm <project>_bw-data`. La comprobación también se aplica cuando el directorio contiene un `.env` que este script no escribió. El script pasa a cada llamada de Compose el nombre de proyecto de la pila (el `COMPOSE_PROJECT_NAME` de su `.env`, si no el nombre del directorio), así que un `COMPOSE_PROJECT_NAME` exportado en tu shell se ignora y se avisa de ello, salvo que nombre el proyecto bajo el que corre la pila existente: el script se detiene entonces sin cambiar nada, y registras ese nombre en la línea `COMPOSE_PROJECT_NAME=` del `.env`. Toda variable que define el `.env` también gana a la misma variable exportada en tu shell, salvo los seis ajustes del cliente Docker (`DOCKER_HOST`, `DOCKER_CONTEXT`, `DOCKER_CONFIG`, `DOCKER_TLS`, `DOCKER_TLS_VERIFY`, `DOCKER_CERT_PATH`), que el script y Compose leen ambos de tu shell. Quita las demás con `unset` antes de ejecutar `docker compose` a mano en ese directorio.

El scheduler espera a la base de datos integrada: `bw-db` tiene un healthcheck y `bw-scheduler` solo arranca cuando está sana (`depends_on` con `condition: service_healthy`), así que el primer arranque ya no escribe avisos `Can't connect to database ... retrying`. Una pila generada por una versión anterior recibe ambos en su próxima ejecución, y `bw-db` se recrea sobre su volumen de datos, salvo que hayas editado `docker-compose.yml` (un archivo editado se conserva tal cual). Antes de reescribirlos, cada ejecución copia `.env` y `docker-compose.yml` a `.env.bak.<timestamp>` y `docker-compose.yml.bak.<timestamp>` (modo `0600`). `.env.bak.<timestamp>` aún contiene el `DATABASE_URI` y las contraseñas anteriores: elimínalo con `shred -u` cuando la nueva configuración funcione.

#### Opciones de línea de comandos

Para configuraciones no interactivas o automatizadas, el script se puede controlar con indicadores de línea de comandos:

**Opciones generales:**

| Opción                  | Descripción                                                                                                                                                                                                      |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `-v, --version VERSION` | Especifica la versión de BunkerWeb a instalar (p. ej., `1.6.20`).                                                                                                                                            |
| `-w, --enable-wizard`   | Habilita el asistente de configuración.                                                                                                                                                                          |
| `-n, --no-wizard`       | Deshabilita el asistente de configuración.                                                                                                                                                                       |
| `-y, --yes`             | Se ejecuta en modo no interactivo usando las respuestas predeterminadas para todas las preguntas.                                                                                                                |
| `--tui`                 | Exige una TUI (gum descargado o whiptail instalado). Cancela si ninguna puede mostrarse.                                                                                                                         |
| `--no-tui`              | Deshabilita todos los niveles de TUI y usa indicaciones de texto plano. Equivale a `BW_INSTALL_TUI=no`.                                                                                                          |
| `-f, --force`           | Fuerza a que la instalación continúe incluso en una versión de SO no compatible.                                                                                                                                 |
| `--force-type-change`   | Permite que `--<type>` difiera del tipo detectado al actualizar. Solo para migraciones de alta disponibilidad planificadas.                                                                                      |
| `-q, --quiet`           | Suprime la salida e implica `--yes`.                                                                                                                                                                             |
| `--api`, `--enable-api` | (`--docker --full` → `bw-api`) Habilita el servicio systemd de la API (FastAPI) (deshabilitado por defecto).                                                                                                                                    |
| `--no-api`              | Deshabilita explícitamente el servicio de la API.                                                                                                                                                                |
| `--server-ip IP\|FQDN`  | Host de las URL que se muestran tras instalar: una IPv4 o un nombre de host de 1 a 253 caracteres de `A-Z a-z 0-9 . -`. Si el valor no es válido, se muestra un aviso y se detecta la dirección automáticamente. |
| `--epel`                | Instala `epel-release` si falta en distribuciones basadas en RHEL.                                                                                                                                               |
| `--no-epel`             | Omite la instalación de `epel-release` en distribuciones basadas en RHEL.                                                                                                                                        |
| `--restart-install`     | Descarta el estado guardado de una ejecución interrumpida y vuelve a empezar.                                                                                                                                    |
| `-h, --help`            | Muestra el mensaje de ayuda con todas las opciones disponibles.                                                                                                                                                  |
| `--dry-run`             | Muestra lo que se instalaría sin hacerlo.                                                                                                                                                                        |

Si existe un estado guardado de una instalación nueva interrumpida, el script la reanuda y conserva los ajustes guardados. Las opciones que vuelva a pasar con un valor distinto se muestran primero: una ejecución interactiva las lista antes del menú Resume / Start over / Cancel (Resume conserva los valores guardados, Start over usa los nuevos), y una ejecución desatendida (`--yes`, `--quiet`) se detiene con código de salida 1 antes de instalar nada y conserva el estado guardado. Vuelva a ejecutar el script sin esas opciones para reanudar con los valores guardados, o añada `--restart-install` para empezar de nuevo con los nuevos. Las contraseñas, claves y tokens se ocultan en esta lista: solo se muestra el nombre de la opción (el instalador sigue imprimiendo las credenciales que genera en su resumen final). Si una variable de contraseña `BW_*` (`BW_DB_PASSWORD`, `BW_UI_ADMIN_PASSWORD`, `BW_REDIS_PASSWORD`) entra en conflicto y quiere reanudar con los ajustes guardados, elimínela con `unset` antes de volver a ejecutar el script.

**Tipos de instalación:**

| Opción             | Descripción                                                                           |
| ------------------ | ------------------------------------------------------------------------------------- |
| `--full`           | Instalación de pila completa (BunkerWeb, Programador, UI). Este es el predeterminado. |
| `--manager`        | Instala el Programador y la UI para gestionar trabajadores remotos.                   |
| `--worker`         | Instala solo la instancia de BunkerWeb.                                               |
| `--scheduler-only` | Instala solo el componente del Programador.                                           |
| `--ui-only`        | Instala solo el componente de la Interfaz de Usuario Web.                             |
| `--api-only`       | Instala solo el servicio API (puerto 8888).                                           |

**Integraciones de seguridad:**

| Opción                  | Descripción                                                             |
| ----------------------- | ----------------------------------------------------------------------- |
| `--crowdsec`            | Instala y configura el motor de seguridad CrowdSec.                     |
| `--no-crowdsec`         | Omite la instalación de CrowdSec.                                       |
| `--crowdsec-appsec`     | Instala CrowdSec con el componente AppSec (incluye capacidades de WAF). |
| `--redis`               | Instala y configura Redis localmente.                                   |
| `--no-redis`            | Omite la integración de Redis.                                          |
| `--redis-flavor FLAVOR` | Motor local: `redis` (por defecto) o `valkey`.                          |

**Opciones avanzadas:**

| Opción                            | Descripción                                                                                                                                 |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `--instances "IP1 IP2"`           | Lista de instancias de BunkerWeb separadas por espacios. Opcional para el gestor y el programador. Puedes añadir trabajadores más adelante. |
| `--manager-ip IPs`                | (Linux) IP permitidas de gestores o programadores (obligatorias para el trabajador en modo desatendido). El gestor solo usa la primera IPv4.        |
| `--dns-resolvers "IP1 IP2"`       | (Linux) IPs de resolvers DNS personalizados (para instalaciones full, manager o worker).                                                            |
| `--api-https`                     | Habilitar HTTPS para la comunicación API interna (predeterminado: solo HTTP).                                                               |
| `--backup-dir PATH`               | Directorio para almacenar la copia de seguridad automática antes de la actualización.                                                       |
| `--no-auto-backup`                | Omitir copia de seguridad automática (DEBE haberla hecho manualmente).                                                                      |
| `--redis-host HOST`               | Host Redis para un servidor Redis/Valkey existente.                                                                                         |
| `--redis-port PORT`               | Puerto Redis para un servidor Redis/Valkey existente.                                                                                       |
| `--redis-database DB`             | Número de base de datos Redis.                                                                                                              |
| `--redis-username USER`           | Usuario Redis (Redis 6+).                                                                                                                   |
| `--redis-password PASS`           | Contraseña Redis.                                                                                                                           |
| `--redis-bind IP`                 | (Linux) Dirección de escucha de Redis/Valkey local en el gestor (valor sugerido: `0.0.0.0`).                                                        |
| `--redis-no-password`             | (Linux) Omite el `requirepass` automático cuando Redis/Valkey escucha fuera de la interfaz de bucle local.                                          |
| `--redis-maxmemory MB`            | Límite de memoria en MB. `0` o `unlimited` conserva el valor de la distribución.                                                            |
| `--redis-maxmemory-policy POLICY` | Política de expulsión para Redis/Valkey local (por defecto: `volatile-lru`).                                                                |
| `--redis-ssl`                     | Habilitar SSL/TLS para la conexión Redis.                                                                                                   |
| `--redis-no-ssl`                  | Deshabilitar SSL/TLS para la conexión Redis.                                                                                                |
| `--redis-ssl-verify`              | Verificar el certificado SSL de Redis.                                                                                                      |
| `--redis-no-ssl-verify`           | No verificar el certificado SSL de Redis.                                                                                                   |

**Opciones de base de datos (solo `--full` / `--manager`):**

Esta tabla describe las instalaciones en el host. Con `--docker`, consulta [Base de datos con Docker Compose](#database-with-docker-compose).

| Opción               | Descripción                                                                                                                                                      |
| -------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--database ENGINE`  | Estrategia: instalar `mariadb` o `postgresql` localmente, usar una base de datos remota existente con `external` o usar SQLite con `none`.                       |
| `--db-engine ENGINE` | Motor externo: `mariadb`, `mysql` o `postgresql`. Por sí sola, esta opción implica `--database external`.                                                        |
| `--db-host HOST`     | Host de la base de datos externa (FQDN o IP).                                                                                                                    |
| `--db-port PORT`     | Puerto TCP externo (por defecto: 3306 para `mariadb`/`mysql`, 5432 para `postgresql`).                                                                           |
| `--db-name NAME`     | Nombre de la base de datos (por defecto: `bw_db`).                                                                                                               |
| `--db-user USER`     | Usuario de la base de datos (por defecto: `bunkerweb`).                                                                                                          |
| `--db-password PASS` | Contraseña obligatoria para `--database external`. Al menos 8 caracteres, sin comillas, barras invertidas ni acentos graves.                                     |
| `--db-ssl`           | Usa SSL/TLS para conectar con la base de datos externa.                                                                                                          |
| `--db-no-ssl`        | Desactiva SSL/TLS para la conexión con la base de datos externa.                                                                                                 |
| `--db-ssl-verify`    | Verifica el certificado del servidor de base de datos externo.                                                                                                   |
| `--db-no-ssl-verify` | Usa SSL sin verificar el certificado.                                                                                                                            |
| `--db-skip-probe`    | Omite la prueba de conexión desde este host. Útil si falta el cliente local o solo se puede acceder a la base de datos desde el segmento de red del programador. |

**Linux · Administrador de la interfaz web (solo `--full` / `--manager` / `--ui-only`):**

Sin opciones de administrador, el instalador interactivo pregunta si debe crear la primera cuenta en los modos con interfaz web. Si el asistente está desactivado (siempre en el gestor, o con `--no-wizard` en otros modos), el valor predeterminado es **Sí**, porque de otro modo no habría una cuenta inicial. Con el asistente activado, el valor es **No**: el asistente crea la cuenta al arrancar por primera vez. Si eliges crearla por adelantado, el asistente omite ese paso.

| Opción                     | Descripción                                                                                                                                                                                                   |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--ui-admin-user NAME`     | Crea el primer administrador de la interfaz web con este nombre y omite ese paso del asistente.                                                                                                               |
| `--ui-admin-password PASS` | Contraseña del administrador. Activa la creación de la cuenta (nombre por defecto: `admin`). Si se omite, se genera una contraseña. Mínimo 8 caracteres con minúscula, mayúscula, dígito y carácter especial. |
| `--no-ui-admin`            | Omite la pregunta de creación del administrador. Si el asistente está desactivado, no se podrá iniciar sesión hasta configurar las credenciales por otra vía.                                                 |
| `--ui-https-selfsigned`    | Con `--manager` o `--full` más `--ui-direct`, genera un certificado autofirmado y habilita HTTPS en la interfaz web. Activado por defecto con `--full --ui-direct` en modo interactivo.                       |
| `--no-ui-https-selfsigned` | Con `--manager` o `--full` más `--ui-direct`, desactiva HTTPS con certificado autofirmado en la interfaz web.                                                                                                 |

**Linux · Direcciones y puertos de la interfaz web y la API:**

| Opción                | Descripción                                                                                                                      |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `--ui-direct`         | Solo `--full`: expone la interfaz web directamente en su propio puerto y desactiva el asistente. Alias: `--no-ui-reverse-proxy`. |
| `--ui-reverse-proxy`  | Solo `--full`: mantiene la interfaz web detrás de BunkerWeb (por defecto).                                                       |
| `--ui-listen-ip IP`   | Con `--full` y `--ui-direct`: IPv4 de escucha de la interfaz web (por defecto: IP principal).                                    |
| `--ui-listen-port N`  | Con `--full` y `--ui-direct`: puerto TCP de la interfaz web (por defecto: `7000`).                                               |
| `--api-listen-ip IP`  | Con `--full` o `--api-only`: IPv4 de escucha de la API (por defecto: `127.0.0.1`). Indica una IP accesible para exponerla.       |
| `--api-listen-port N` | Con `--full` o `--api-only`: puerto TCP de la API (por defecto: `8888`).                                                         |

**Opciones de Docker (con `--docker`):**

Combina `--docker` con un tipo de instalación, por ejemplo `--docker --manager`. Al ejecutar de nuevo el script en el directorio de una pila que generó, actualiza esa pila sin moverla.

| Opción                    | Descripción                                                                                                                     |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `--docker`                | Despliega una pila de Docker Compose en lugar de instalar paquetes en el host.                                                  |
| `--autoconf`              | Añade la integración autoconf (solo `--full`).                                                                                  |
| `--no-autoconf`           | Omite la integración autoconf (por defecto).                                                                                    |
| `--image-tag TAG`         | Etiqueta de la imagen Docker (por defecto se deriva de `--version`).                                                            |
| `--compose-dir PATH`      | Directorio para `docker-compose.yml` y `.env` (por defecto: directorio actual).                                                 |
| `--syslog`, `--no-syslog` | Solo `--full`: recopila u omite los registros locales para la interfaz web (véase más arriba).                                  |
| `--overwrite-compose`     | Guarda una copia de los archivos Compose existentes y los sobrescribe sin preguntar.                                            |
| `--install-docker`        | Instala Docker con el script oficial si no está disponible.                                                                     |
| `--no-pull`               | Omite `docker compose pull` antes de iniciar la pila.                                                                           |
| `--docker-wait-timeout N` | Segundos de espera hasta que la pila esté lista (por defecto: `600`).                                                           |
| `--http-port N`           | Puerto HTTP del host (por defecto: `80`).                                                                                       |
| `--https-port N`          | Puerto HTTPS/QUIC del host (por defecto: `443`).                                                                                |
| `--api-port N`            | Puerto del host para la API interna del trabajador (`5000` por defecto o `5443` con `--api-https`). |
| `--ui-port N`             | Puerto del host para la interfaz web (por defecto: `7000`).                                                                     |
| `--fastapi-port N`        | Puerto del host para el servicio API (por defecto: `8888`).                                                                     |
| `--api-token TOKEN`       | Token de API compartido e idéntico en todos los hosts. Obligatorio para pilas desatendidas de gestor, trabajador y programador. |
| `--database ENGINE`       | (`--full` y `--manager`) `mariadb` (predeterminado), `mysql`, `postgresql` o `external`, véase arriba. `none` se rechaza. |
| `--database-uri URI`      | `DATABASE_URI` externa. Obligatoria para pilas desatendidas de programador, interfaz web y API. Con `--full` o `--manager`, equivale a `--database external`. |
| `--db-*`                  | (`--full` y `--manager`) Opciones de conexión de `--database external`, véase la tabla de opciones de base de datos. Con un motor incluido, solo se aplica `--db-password`. |

Las opciones de puerto permiten ejecutar varias pilas en un mismo host.

**Secretos mediante variables de entorno:**

Exporta los secretos antes de ejecutar el script para evitar que aparezcan en la línea de comandos que muestra `ps` o en las trazas de `set -x`. Si proporcionas ambos valores, la opción de línea de comandos tiene prioridad.

| Variable               | Equivale a            |
| ---------------------- | --------------------- |
| `BW_DB_PASSWORD`       | `--db-password`       |
| `BW_UI_ADMIN_PASSWORD` | `--ui-admin-password` |
| `BW_REDIS_PASSWORD`    | `--redis-password`    |
| `BW_API_TOKEN`         | `--api-token`         |
| `BW_DATABASE_URI`      | `--database-uri`      |

!!! warning "Bases de datos externas"

    - Con `--database external`, el modo desatendido requiere `--db-engine`, `--db-host` y `--db-password`. Hay valores predeterminados para `--db-name` y `--db-user`.
    - En producción, combina siempre `--db-ssl` con `--db-ssl-verify`. Con `--db-no-ssl-verify` se aceptan certificados sin autenticar y la conexión queda expuesta a ataques activos de intermediario.
    - El instalador comprueba la conexión tras construir el DSN. Si falta el cliente local (`mariadb`, `mysql` o `psql`), avisa y omite la prueba. Si la prueba falla, en modo interactivo pregunta si debe guardar el DSN de todos modos. En modo desatendido cancela, salvo que se indique `--db-skip-probe`.
    - Antes de ejecutar los ejemplos, sustituye `YourStrongDbPassword` y `YourStrongUiPassw0rd!` por valores de un gestor de secretos.

**Ejemplos de uso:**

```bash
# Instalación interactiva (recomendada para la mayoría de los usuarios)
sudo ./install-bunkerweb.sh

# Instalación desatendida con valores predeterminados (pila completa con asistente)
sudo ./install-bunkerweb.sh --yes

# Instalar un trabajador de forma interactiva sin asistente
sudo ./install-bunkerweb.sh --worker --no-wizard

# Instalar una versión concreta
sudo ./install-bunkerweb.sh --version 1.6.21~rc1

# Gestor con trabajadores remotos (opcionales al instalar)
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11"

# Gestor con HTTPS para la API interna
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11" --api-https

# Trabajador con servidores DNS propios y HTTPS para la API interna
sudo ./install-bunkerweb.sh --worker --dns-resolvers "1.1.1.1 1.0.0.1" --api-https

# Pila completa con CrowdSec y AppSec
sudo ./install-bunkerweb.sh --crowdsec-appsec

# Activar CrowdSec en el gestor desde la línea de comandos
sudo ./install-bunkerweb.sh --manager --crowdsec

# Pila completa con un servidor Redis existente
sudo ./install-bunkerweb.sh --redis-host redis.example.com --redis-password "your-strong-password"

# Pila completa con MariaDB externa
sudo ./install-bunkerweb.sh --yes --no-wizard \
    --database external --db-engine mariadb \
    --db-host mariadb.example.com --db-port 3306 \
    --db-name bw_db --db-user bunkerweb --db-password 'YourStrongDbPassword' \
    --db-ssl --db-ssl-verify \
    --ui-admin-user admin --ui-admin-password 'YourStrongUiPassw0rd!'

# Pila completa con PostgreSQL externo
sudo ./install-bunkerweb.sh --yes --no-wizard \
    --database external --db-engine postgresql \
    --db-host pg.example.com --db-port 5432 \
    --db-name bw_db --db-user bunkerweb --db-password 'YourStrongDbPassword' \
    --ui-admin-user admin --ui-admin-password 'YourStrongUiPassw0rd!'

# Crear el administrador por adelantado (la contraseña aleatoria se muestra al final)
sudo ./install-bunkerweb.sh --no-wizard --ui-admin-user admin

# Instalación desatendida silenciosa
sudo ./install-bunkerweb.sh --quiet --yes

# Simular la instalación sin aplicar cambios
sudo ./install-bunkerweb.sh --dry-run

# Activar la API en una instalación desatendida
sudo ./install-bunkerweb.sh --yes --api

# Error: CrowdSec no está disponible en Trabajador, Solo Programador, Solo Interfaz Web ni Solo API
# sudo ./install-bunkerweb.sh --worker --crowdsec  # Este comando fallará

# Error: el servicio API no está disponible en el trabajador
# sudo ./install-bunkerweb.sh --worker --api  # Este comando fallará

# Instalar el gestor sin trabajadores en modo desatendido (se avisa y se pueden añadir después)
sudo ./install-bunkerweb.sh --manager --yes

# Instalar solo la API
sudo ./install-bunkerweb.sh --api-only

# Gestor con el servicio API activado
sudo ./install-bunkerweb.sh --manager --instances "192.168.1.10 192.168.1.11" --api
```

!!! warning "Notas importantes sobre la compatibilidad de las opciones"

    **Limitaciones de CrowdSec:**

    - Con Docker, `--crowdsec`, `--crowdsec-appsec` y `--no-crowdsec` requieren `--full` (por defecto).
    - En Linux, usa `--full` o activa CrowdSec en `--manager` por línea de comandos.
    - No se pueden usar con `--worker`, `--scheduler-only`, `--ui-only` ni `--api-only`.

    **Limitaciones de Redis:**

    - Las opciones Redis (`--redis`, `--redis-*`) solo son compatibles con `--full` (predeterminado) y `--manager`
    - No se pueden usar con `--worker`, `--scheduler-only`, `--ui-only` o `--api-only`

    **Disponibilidad del servicio API:**

    - El servicio API externo (puerto 8888) está disponible para los tipos de instalación `--full` y `--manager` (Linux)
    - No está disponible para instalaciones `--worker`, `--scheduler-only` o `--ui-only`
    - Usa `--api-only` para una instalación dedicada del servicio API

    **Requisitos de las instancias:**

    - La opción `--instances` solo es válida con los tipos de instalación `--manager` y `--scheduler-only`
    - La lista es opcional durante la instalación; si está vacía, el instalador avisa y los workers se pueden añadir después.
    - Formato: `--instances "192.168.1.10 192.168.1.11 192.168.1.12"`

    **Interactivo vs No interactivo:**

    - El modo interactivo (predeterminado) pedirá los valores requeridos que falten
    - El modo desatendido (`--yes`) exige valores sin un valor predeterminado seguro: `--manager-ip` para trabajadores y `--db-engine`, `--db-host` y `--db-password` para bases de datos externas.

#### Integración de CrowdSec con el script {#crowdsec-integration-with-the-script}

Si eliges instalar CrowdSec durante la configuración interactiva o mediante las opciones de línea de comandos, el script automatiza completamente su integración con BunkerWeb:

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
    Debian 12 (Bookworm) incluye el cliente PostgreSQL 15; Debian 13 (Trixie), 17; Ubuntu 22.04 (Jammy), 14; Ubuntu 24.04 (Noble), 16; Ubuntu 26.04 (Resolute), 18. Si la versión principal del servidor PostgreSQL externo es más reciente, las copias programadas y `bwcli plugin backup save` fallan con `server version mismatch` de `pg_dump`. Instala manualmente el cliente `postgresql-client-<N>` correspondiente desde el [repositorio oficial PGDG para Debian](https://www.postgresql.org/download/linux/debian/) o [Ubuntu](https://www.postgresql.org/download/linux/ubuntu/) en el equipo que ejecuta el Programador o el comando de copia. Configura `PG_MAJOR` abajo con la versión principal del servidor (`18` es un ejemplo); estos comandos solo instalan el cliente, no un servidor de base de datos.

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

Al terminar, el instalador indica los pasos que corresponden al modo elegido.

**Resumen de los modos de instalación:**

| Modo              | Componentes                            | Puertos                                                                                                                                 | Archivos de configuración                                                                                                   |
| ----------------- | -------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Pila completa     | BunkerWeb + Programador + interfaz web | HTTP/HTTPS (80/443), interfaz web (7000, detrás de BunkerWeb salvo con `--ui-direct`), API interna (5000), API externa opcional (8888)  | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/scheduler.env`, `/etc/bunkerweb/ui.env`, Opcional: `/etc/bunkerweb/api.env` |
| Gestor            | Programador + interfaz web             | Interfaz web (7000, por defecto solo local), API externa opcional (8888). Accede a la API interna de los trabajadores en el puerto 5000 | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/scheduler.env`, `/etc/bunkerweb/ui.env`, Opcional: `/etc/bunkerweb/api.env` |
| Trabajador        | Solo BunkerWeb                         | HTTP/HTTPS (80/443), API interna (5000, restringida a las IP de los gestores)                                                           | `/etc/bunkerweb/variables.env`                                                                                              |
| Solo Programador  | Programador                            | Ninguno. Accede a la API interna de los trabajadores en el puerto 5000                                                                  | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/scheduler.env`                                                              |
| Solo interfaz web | Interfaz web                           | Interfaz web (7000)                                                                                                                     | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/ui.env`                                                                     |
| Solo API          | API externa                            | API (8888, por defecto solo local)                                                                                                      | `/etc/bunkerweb/variables.env`, `/etc/bunkerweb/api.env`                                                                    |

**Con el asistente activado (solo Pila completa):**

Mientras no exista un administrador, cualquiera que llegue a `/setup` puede crear esa cuenta: consulta [cómo proteger el asistente de configuración](quickstart-guide.md#protect-the-setup-wizard).

1.  Accede al asistente de configuración en: `https://your-server-ip/setup`
2.  Sigue la configuración guiada para configurar tu primer servicio protegido
3.  Configura los certificados SSL/TLS y otras configuraciones de seguridad

**Sin el asistente:**

Según el modo de instalación:

- **Pila completa**: Edita los ajustes de BunkerWeb en `/etc/bunkerweb/variables.env` y recarga el programador con `sudo systemctl reload bunkerweb-scheduler`. El programador regenera la configuración y recarga BunkerWeb. Tras cambiar `DATABASE_URI` u opciones del programador como `HEALTHCHECK_INTERVAL`, `RELOAD_MIN_TIMEOUT` o sus ajustes de registro, reinicia con `sudo systemctl restart bunkerweb bunkerweb-scheduler`, porque el programador solo los lee al arrancar.
- **Gestor**: Si no configuraste una base de datos al instalar, configura la conexión compartida (`DATABASE_URI`) para el programador y la interfaz web. La interfaz escucha en `127.0.0.1:7000` por defecto. Para exponerla, configura un proxy inverso, un túnel SSH o cambia `LISTEN_ADDR`.
- **Trabajador**: Edita los ajustes de BunkerWeb en `/etc/bunkerweb/variables.env` y reinicia el servicio con `sudo systemctl restart bunkerweb`.
- **Solo Programador**: Configura `DATABASE_URI` en `/etc/bunkerweb/scheduler.env` y reinicia con `sudo systemctl restart bunkerweb-scheduler`.
- **Solo interfaz web**: Configura `DATABASE_URI` en `/etc/bunkerweb/ui.env` y reinicia con `sudo systemctl restart bunkerweb-ui`.
- **Solo API**: Configura `DATABASE_URI` en `/etc/bunkerweb/api.env` y reinicia con `sudo systemctl restart bunkerweb-api`.

!!! info "Configuración de la base de datos"
    Las instalaciones independientes de gestor, programador, interfaz web y API necesitan una base de datos compartida mediante `DATABASE_URI`. Si el instalador instala o conecta una base de datos en Pila completa o Gestor, escribe `DATABASE_URI` en `/etc/bunkerweb/variables.env`. En los demás casos, define el valor en los archivos de entorno de los servicios. Formato: `mariadb+pymysql://user:password@host:port/database` (o `postgresql://`, `mysql+pymysql://`, `sqlite:////path/to/db.sqlite`).

### Instalación mediante el gestor de paquetes

En Debian, Ubuntu y RHEL, instala **NGINX 1.30.9 antes de instalar BunkerWeb**. Usa los paquetes precompilados del [repositorio oficial de NGINX](https://nginx.org/en/linux_packages.html). Compilar NGINX desde el código fuente o usar paquetes de diferentes repositorios no funcionará con los paquetes precompilados oficiales de BunkerWeb. Sin embargo, tienes la opción de compilar BunkerWeb desde el código fuente.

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

    !!! example "Deshabilitar el asistente de configuración"
        Si no quieres usar el asistente de configuración de la interfaz de usuario web cuando se instale BunkerWeb, exporta la siguiente variable:

        ```shell
        export UI_WIZARD=no
        ```

    Y finalmente instala BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.deb.sh | sudo bash && \
    sudo apt update && \
    sudo -E apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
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

    !!! example "Deshabilitar el asistente de configuración"
        Si no quieres usar el asistente de configuración de la interfaz de usuario web cuando se instale BunkerWeb, exporta la siguiente variable:

        ```shell
        export UI_WIZARD=no
        ```

    Y finalmente instala BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.deb.sh | sudo bash && \
    sudo apt update && \
    sudo -E apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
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

    Los paquetes de BunkerWeb para Fedora 44 y 45 requieren NGINX 1.30.9 de los repositorios de Fedora.

    ```shell
    sudo dnf install -y --allowerasing nginx-1.30.9
    ```

    !!! example "Deshabilitar el asistente de configuración"
        Si no quieres usar el asistente de configuración de la interfaz de usuario web cuando se instale BunkerWeb, exporta la siguiente variable:

        ```shell
        export UI_WIZARD=no
        ```

    Y finalmente instala BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.rpm.sh | sudo bash && \
	sudo dnf makecache && \
	sudo -E dnf install -y --allowerasing bunkerweb-1.6.21~rc1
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

    El paquete `bunkerweb` depende de `ssdeep-libs`, que solo está disponible en el repositorio EPEL, así que habilítalo primero:

    ```shell
    sudo dnf install -y epel-release
    ```

    En Red Hat Enterprise Linux, `epel-release` no está en los repositorios predeterminados: instala el paquete de publicación de EPEL como describe la [documentación de EPEL](https://docs.fedoraproject.org/en-US/epel/getting-started/).

    !!! example "Deshabilitar el asistente de configuración"
        Si no quieres usar el asistente de configuración de la interfaz de usuario web cuando se instale BunkerWeb, exporta la siguiente variable:

        ```shell
        export UI_WIZARD=no
        ```

    Y finalmente instala BunkerWeb 1.6.21~rc1:

    ```shell
    curl -s https://repo.bunkerweb.io/install/script.rpm.sh | sudo bash && \
    sudo dnf makecache && \
    sudo -E dnf install -y --allowerasing bunkerweb-1.6.21~rc1
    ```

    Para evitar la actualización de los paquetes de NGINX y/o BunkerWeb al ejecutar `dnf upgrade`, puedes usar el siguiente comando, que primero instala el plugin `versionlock` de `dnf`:

    ```shell
    sudo dnf install -y python3-dnf-plugin-versionlock && \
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

Si editas manualmente la configuración de BunkerWeb usando `/etc/bunkerweb/variables.env`, una recarga del servicio `bunkerweb-scheduler` (`sudo systemctl reload bunkerweb-scheduler`) será suficiente para generar y recargar la configuración sin ningún tiempo de inactividad; un reinicio también funciona. Pero dependiendo del caso (como cambiar los puertos de escucha) es posible que necesites reiniciar el servicio `bunkerweb`.

El entrypoint del servicio `bunkerweb` también lee directamente la siguiente variable, fuera del flujo normal de configuración:

| Ajuste                   | Descripción                                                                                                                                                                                                                   | Valores aceptados | Predeterminado |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------- | -------------- |
| `KEEP_CONFIG_ON_RESTART` | Mantiene la configuración generada previamente al reiniciar el servicio `bunkerweb` en lugar de renderizar la configuración de carga. Si la configuración conservada no arranca, la instancia recurre a la configuración de carga hasta que el scheduler envíe la más reciente. Se lee desde el entorno o `/etc/bunkerweb/variables.env`, nunca desde la base de datos. | `yes` o `no`      | `no`           |

### Gestión de la configuración (Ansible, Puppet)

No existe un rol de Ansible ni un módulo de Puppet oficial para BunkerWeb, y el antiguo rol `bunkerity/bunkerweb-ansible` está archivado y ya no se mantiene. Los ejemplos siguientes se probaron con ansible-core 2.16 y 2.14 y OpenVox (Puppet) 8 en Ubuntu 24.04 y Rocky Linux 9, con la base de datos SQLite predeterminada. Tómalos como punto de partida y adáptalos a tu entorno.

Suponen que los repositorios de paquetes de NGINX y BunkerWeb ya están configurados como en [Instalación mediante el gestor de paquetes](#instalacion-mediante-el-gestor-de-paquetes), con EPEL en la familia RHEL. El módulo `apt` de Ansible también necesita `python3-apt` en los destinos Debian y Ubuntu.

Sea cual sea la herramienta, la automatización debe:

- **Instalar NGINX y BunkerWeb en una sola transacción.** El paquete `bunkerweb` requiere una versión exacta de NGINX, así que dos instalaciones separadas fallan en una actualización mientras los paquetes están retenidos.
- **Retener ambos paquetes y volver a retenerlos tras cada actualización.** apt quita la retención de un paquete retenido que actualiza. En la familia RHEL, los ejemplos gestionan toda entrada de retención de exactamente `nginx` y `bunkerweb`, sea cual sea su forma (por ejemplo `nginx-1.*` o `nginx-[12].*`), las reescriben con las versiones instaladas en cada ejecución y no tocan las retenciones de otros paquetes. Los ejemplos editan el archivo de lista que el plugin tiene configurado (`locklist` en `/etc/dnf/plugins/versionlock.conf`). Aplica la retención después del paso de instalación en cada ejecución.
- **Definir `UI_WIZARD=no` en el entorno de la instalación**, para omitir el asistente de configuración.
- **Escribir `/etc/bunkerweb/variables.env` después del paquete**, como archivo completo, con propietario `root:nginx` y modo `0660`. El script de instalación del paquete restablece el propietario de `/etc/bunkerweb` y crea un archivo provisional, que el tuyo sustituye.
- **Aplicar los cambios reiniciando solo `bunkerweb-scheduler`, como hacen los ejemplos.** El programador lee `variables.env` al iniciarse, así que esto aplica los ajustes que gestiona el programador, incluidos los que solo lee al iniciarse, como `DATABASE_URI`, algo que una recarga no hace. NGINX sigue sirviendo durante el reinicio y el programador lo recarga. Las excepciones descritas en [Configuración y servicio](#configuracion-y-servicio), el cambio de los puertos de escucha y `KEEP_CONFIG_ON_RESTART`, siguen requiriendo un reinicio de `bunkerweb`, que los ejemplos no hacen. Un reinicio justo después de una instalación nueva puede tardar unos 40 segundos (el registro muestra `Timeout while waiting scheduler to stop`), lo cual es normal.

Tras un reinicio correcto, los ejemplos guardan el SHA-256 del archivo aplicado en `/var/lib/bunkerweb-cm/variables.env.sha256` (los ejemplos crean `/var/lib/bunkerweb-cm` como `root:root 0700` y lo imponen en cada ejecución) y reinician siempre que `variables.env` ya no coincida con ella o falte el archivo, de modo que la siguiente ejecución termina una que se quedó a medias. Borrar ese archivo fuerza un reinicio en la siguiente ejecución. El reinicio también se produce si ese archivo no es un archivo regular propiedad de root. Los ejemplos nunca reinician `bunkerweb`, así que un cambio de los puertos de escucha sigue requiriendo ese reinicio a mano. En una nueva ejecución sin cambios, Ansible indica `changed=0` y Puppet termina con el código 0 (con `--detailed-exitcodes`, 2 significa que cambió algo).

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

    Guárdalo como `bunkerweb.yml` y ejecútalo:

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

    Guárdalo como `bunkerweb.pp` y ejecútalo:

    ```shell
    sudo puppet apply bunkerweb.pp
    ```

Para actualizar, cambia las dos variables de versión (`nginx_version` y `bunkerweb_version` en Ansible, `$nginx_version` y `$bunkerweb_version` en Puppet) y vuelve a ejecutar la automatización. Actualiza ambos paquetes en una sola transacción y vuelve a poner las retenciones.

Los ejemplos no están probados en Fedora, que usa DNF 5 y gestiona las retenciones de versión de otra forma.

### Páginas enormes transparentes {#linux-transparent-huge-pages}

Con las páginas enormes transparentes (THP) en `always`, el valor por defecto en algunas distribuciones, el kernel puede convertir la memoria que los workers de NGINX comparten con el proceso maestro en páginas privadas de 2 MB. Tras una recarga, los nuevos workers pueden arrancar con cientos de MB más de memoria privada (un informe midió unos 800 MB más por recarga en Debian 12), y el scheduler puede conservar memoria que sus tareas ya no usan, porque una página de 2 MB sigue asignada mientras algo en ella siga en uso. Este ajuste pertenece al kernel del host y lo comparten todos los contenedores del host, así que también afecta a los hosts Docker.

Configúrelo en `madvise`, para que solo los programas que piden páginas enormes las reciban. Compruebe el valor actual (el activo aparece entre corchetes):

```shell
cat /sys/kernel/mm/transparent_hugepage/enabled
```

Cámbielo hasta el próximo reinicio:

```shell
echo madvise | sudo tee /sys/kernel/mm/transparent_hugepage/enabled
```

Consérvelo tras los reinicios con una entrada de systemd `tmpfiles.d`:

```shell
echo 'w /sys/kernel/mm/transparent_hugepage/enabled - - - - madvise' | sudo tee /etc/tmpfiles.d/thp.conf
```

o añada `transparent_hugepage=madvise` a la línea de comandos del kernel (por ejemplo en `GRUB_CMDLINE_LINUX` de `/etc/default/grub` y regenere después la configuración de GRUB).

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
    Ten en cuenta que nuestras instrucciones asumen que estás utilizando MariaDB como el backend de base de datos predeterminado, según lo configurado por el ajuste `DATABASE_URI`. Sin embargo, entendemos que puedes preferir utilizar backends alternativos para tu integración con Docker. Si ese es el caso, ten la seguridad de que otros backends de bases de datos también son posibles. Consulta los archivos docker-compose en la [carpeta misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) del repositorio para obtener más información.

Para habilitar las actualizaciones de configuración automatizadas, incluye un contenedor adicional llamado `bw-autoconf` en la pila. Este contenedor aloja el servicio de autoconfiguración, que gestiona los cambios de configuración dinámicos para BunkerWeb.

Para admitir esta funcionalidad, utiliza un backend de base de datos "real" dedicado (p. ej., MariaDB, MySQL o PostgreSQL) para el almacenamiento de configuración sincronizado. Al integrar `bw-autoconf` y un backend de base de datos adecuado, estableces la infraestructura para una gestión de configuración automatizada y sin problemas en BunkerWeb.

```yaml
x-bw-env: &bw-env
  # Usamos un ancla para evitar repetir las mismas configuraciones para ambos contenedores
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
      - "bunkerweb.INSTANCE=yes" # Etiqueta obligatoria para que el servicio de autoconfiguración identifique la instancia de BunkerWeb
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
      BUNKERWEB_INSTANCES: "" # No necesitamos especificar la instancia de BunkerWeb aquí, ya que son detectadas automáticamente por el servicio de autoconfiguración
      SERVER_NAME: "" # El nombre del servidor se rellenará con las etiquetas de los servicios
      MULTISITE: "yes" # Configuración obligatoria para la autoconfiguración
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Recuerda establecer una contraseña más segura para la base de datos
    volumes:
      - bw-storage:/data # Se utiliza para persistir la caché y otros datos como las copias de seguridad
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
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Recuerda establecer una contraseña más segura para la base de datos
      DOCKER_HOST: "tcp://bw-docker:2375" # El socket de Docker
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
    # Establecemos el tamaño máximo de paquete permitido para evitar problemas con consultas grandes
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "changeme" # Recuerda establecer una contraseña más segura para la base de datos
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
| `IGNORE_REGEX_CHECK`    | Saltar validación regex de configuraciones provenientes de etiquetas/anotaciones   | `yes` o `no`              | `no`                                      |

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

| Setting                                 | Descripción                                                                                                                                                                                                   | Valores aceptados                                  | Predeterminado                    |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------- | --------------------------------- |
| `KUBERNETES_VERIFY_SSL`                 | Verificar TLS de la API de Kubernetes                                                                                                                                                                         | `yes` o `no`                                       | `yes`                             |
| `KUBERNETES_SSL_CA_CERT`                | Ruta a un bundle de CA personalizado para la API de Kubernetes                                                                                                                                                | Ruta de archivo                                    | unset                             |
| `USE_KUBERNETES_FQDN`                   | Usar `<pod>.<ns>.pod.<domain>` en vez de la IP del pod como hostname de instancia                                                                                                                             | `yes` o `no`                                       | `yes`                             |
| `KUBERNETES_INGRESS_CLASS`              | Procesar solo los ingress con esta clase                                                                                                                                                                      | Cadena                                             | unset (todas)                     |
| `KUBERNETES_GATEWAY_MODE`               | Usar el controlador de Gateway API en lugar de Ingress                                                                                                                                                        | `yes` o `no`                                       | `no`                              |
| `KUBERNETES_GATEWAY_CLASS`              | Procesar solo los Gateways con esta clase                                                                                                                                                                     | Cadena                                             | unset (todas)                     |
| `KUBERNETES_SKIP_FOREIGN_CLASSES`       | Si es `yes` y no hay filtro de clase definido, omite los Ingress y Gateways cuya IngressClass o GatewayClass pertenezca a otro controlador. Requiere get/list/watch sobre `ingressclasses` / `gatewayclasses` | `yes` o `no`                                       | `no`                              |
| `KUBERNETES_INGRESS_CONTROLLER`         | ID de controlador que marca una IngressClass como propia de BunkerWeb (`spec.controller`)                                                                                                                     | Cadena                                             | `bunkerweb.io/ingress-controller` |
| `KUBERNETES_GATEWAY_CONTROLLER`         | ID de controlador que marca una GatewayClass como propia de BunkerWeb (`spec.controllerName`)                                                                                                                 | Cadena                                             | `bunkerweb.io/gateway-controller` |
| `KUBERNETES_GATEWAY_API_VERSION`        | Versión de la Gateway API a usar (fallback automático si falta)                                                                                                                                               | `v1`, `v1beta1`, `v1beta2`, `v1alpha2`, `v1alpha1` | `v1`                              |
| `KUBERNETES_DOMAIN_NAME`                | Sufijo de dominio del clúster al construir hosts upstream                                                                                                                                                     | Cadena                                             | `cluster.local`                   |
| `KUBERNETES_SERVICE_PROTOCOL`           | Esquema usado para los hosts de reverse proxy generados                                                                                                                                                       | `http` o `https`                                   | `http`                            |
| `BUNKERWEB_SERVICE_NAME`                | Nombre del servicio que se lee al parchear el estado de Ingress/Gateway con la dirección del LB                                                                                                               | Cadena                                             | `bunkerweb`                       |
| `BUNKERWEB_NAMESPACE`                   | Namespace de ese servicio                                                                                                                                                                                     | Cadena                                             | `bunkerweb`                       |
| `KUBERNETES_REVERSE_PROXY_SUFFIX_START` | Índice inicial para `REVERSE_PROXY_HOST_n`/`REVERSE_PROXY_URL_n` generados en ingress multipath                                                                                                               | Entero (>=0)                                       | `1`                               |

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
    image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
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
        image: bunkerity/bunkerweb:1.6.21-rc1
        labels:
          - "bunkerweb.INSTANCE=yes"
          - "bunkerweb.NAMESPACE=my-namespace" # Establece el espacio de nombres para la instancia de BunkerWeb para que el servicio de autoconfiguración pueda detectarla
      ...
      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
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

!!! info "Reconciliación de ConfigMap"
    - El controlador de Ingress solo gestiona las ConfigMap que tienen la anotación `bunkerweb.io/CONFIG_TYPE`.
    - Añade `bunkerweb.io/CONFIG_SITE` si quieres limitar la configuración a un único servicio (el nombre del servidor debe existir);
      déjala sin definir para aplicarla globalmente.
    - Al quitar la anotación o eliminar la ConfigMap, se elimina la configuración personalizada correspondiente en BunkerWeb.

Para una configuración óptima, se recomienda definir BunkerWeb como un **[DaemonSet](https://kubernetes.io/docs/concepts/workloads/controllers/daemonset/)**, lo que asegura que se cree un pod en todos los nodos, mientras que la **autoconfiguración y el programador** se definen como un **único [Deployment](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/) replicado**.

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
    Ten en cuenta que nuestras instrucciones asumen que estás utilizando MariaDB como el backend de base de datos predeterminado, según lo configurado por el ajuste `DATABASE_URI`. Sin embargo, entendemos que puedes preferir utilizar backends alternativos para tu integración con Docker. Si ese es el caso, ten la seguridad de que otros backends de bases de datos también son posibles. Consulta los archivos docker-compose en la [carpeta misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) del repositorio para obtener más información.

    La configuración de backends de bases de datos en clúster está fuera del alcance de esta documentación.

Asegúrate de que los servicios de autoconfiguración tengan acceso a la API de Kubernetes. Se recomienda utilizar la [autorización RBAC](https://kubernetes.io/docs/reference/access-authn-authz/rbac/) para este propósito.

!!! warning "CA personalizada para la API de Kubernetes"
    Si usas una CA personalizada para tu API de Kubernetes, puedes montar un archivo de paquete que contenga tus certificados intermedios y raíz en el controlador de ingress y establecer el valor del entorno `KUBERNETES_SSL_CA_CERT` en la ruta del paquete dentro del contenedor. Alternativamente, aunque no se recomienda, puedes deshabilitar la verificación de certificados estableciendo la variable de entorno `KUBERNETES_SSL_VERIFY` del controlador de ingress en `no` (el valor predeterminado es `yes`).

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

#### Sidecar Container + Helm

This documentation explains how to deploy BunkerWeb as a sidecar to protect your Kubernetes applications. In this architecture, each application has its own BunkerWeb container acting as a security reverse proxy.

##### Architecture

```mermaid
flowchart TB

  %% ---------- Estilos ----------
  classDef scheduler     fill:#eef2ff,stroke:#4c1d95,stroke-width:1px,rx:6px,ry:6px;
  classDef podContainer  fill:none,stroke:#9ca3af,stroke-width:1px,stroke-dasharray:6 3,rx:6px,ry:6px;
  classDef component     fill:#f9fafb,stroke:#6b7280,stroke-width:1px,rx:4px,ry:4px;
  classDef lb            fill:#e0f2fe,stroke:#0369a1,stroke-width:1px,rx:6px,ry:6px;

  %% ---------- Arriba: Programador ----------
  SCHED["Programador de BunkerWeb (centralizado)<br/>+ IU + MariaDB + Redis"]:::scheduler

  %% ---------- Grupo de Pods ----------
  subgraph PODS["Pods"]
    %% Pod de aplicación 1 ----------
    subgraph POD1["Pod de aplicación"]
      BW1["BunkerWeb"]:::component
      APP1["Aplicación<br/>(puerto 80)"]:::component
      BW1 -->|solicitudes legítimas| APP1
    end
    class POD1 podContainer

    %% Pod de aplicación 2 ----------
    subgraph POD2["Pod de aplicación"]
      BW2["BunkerWeb"]:::component
      APP2["Aplicación<br/>(puerto XX)"]:::component
      BW2 -->|solicitudes legítimas| APP2
    end
    class POD2 podContainer
  end

  %% ---------- Balanceador de carga (inferior) ----------
  LB["Balanceador de carga"]:::lb

  %% ---------- Conexiones ----------
  %% El programador controla las instancias de BunkerWeb (API)
  SCHED -->|API 5000| BW1
  SCHED -->|API 5000| BW2
  %% El balanceador de carga envía tráfico a BunkerWeb
  LB -->|HTTP/HTTPS| BW1
  LB -->|HTTP/HTTPS| BW2
  %% ---------- Auxiliar de diseño (oculto) ----------
  %% Coloca el balanceador de carga debajo del grupo PODS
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

    La lista blanca y el token son las capas de protección que obtiene cada clúster. En una CNI que aplique `NetworkPolicy`, cierre también el puerto 5000 para todo excepto los pods que realizan las llamadas y mantenga abiertos los puertos servidos. El pod sidecar siguiente se selecciona mediante la etiqueta `app: nginx-bw` de su Deployment, no mediante la anotación `bunkerweb.io/INSTANCE`; adapte el selector a la etiqueta de su propio Deployment. Permita únicamente al Scheduler y a la interfaz web como componentes que llaman a la API; si además despliega el servicio API, añada la etiqueta `app` que lleven sus propios pods, ya que este ejemplo no define ninguna. El puerto 9113 queda abierto porque el sidecar anterior expone las métricas en él. La regla cubre toda la API interna, incluidas las rutas de los plugins, ya que comparten el servidor `bwapi` cuya fase de acceso comprueba el token primero. El puerto 5443 está para `API_LISTEN_HTTPS`, y el 5000 sigue abierto con él: el certificado de la API llega al worker mediante el envío de la caché por la API HTTP, y NGINX solo activa el listener TLS cuando ese archivo ha llegado.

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

#### Archivos YAML completos

En lugar de usar el chart de Helm, también puedes usar las plantillas YAML dentro de la [carpeta misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) del repositorio de GitHub. Ten en cuenta que recomendamos encarecidamente usar el chart de Helm en su lugar.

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
              image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
              imagePullPolicy: Always
              env:
                - name: NAMESPACES
                  value: "my-namespace my-other-namespace" # Solo escucha a estos espacios de nombres
                ...
    ...
    ```

    Ten en cuenta que la variable de entorno `NAMESPACES` es una lista de espacios de nombres separados por espacios.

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

Cuando `KUBERNETES_INGRESS_CLASS` no está definido, establece `KUBERNETES_SKIP_FOREIGN_CLASSES=yes` para dejar en paz los Ingress que pertenecen a otro controlador en lugar de servirlos todos. Un Ingress se procesa cuando no tiene clase, cuando su clase nombra un objeto `IngressClass` que no existe, o cuando el `spec.controller` de ese objeto coincide con `KUBERNETES_INGRESS_CONTROLLER`; se omite cuando el objeto existe y apunta a otro controlador. La anotación heredada `kubernetes.io/ingress.class` se lee de la misma forma cuando `ingressClassName` no está definido. Esto requiere `get`/`list`/`watch` sobre `ingressclasses`; sin ese RBAC el controlador registra una única advertencia y procesa todos los Ingress, como si el ajuste fuera `no`. Activarlo puede dejar de servir un Ingress que conservó una clase obsoleta (por ejemplo, una `IngressClass` `nginx` sobrante tras eliminar ingress-nginx): establece `ingressClassName: bunkerweb` en él, o elimina la `IngressClass` obsoleta.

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

Las mismas reglas de `KUBERNETES_SKIP_FOREIGN_CLASSES` se aplican a los Gateways: con `KUBERNETES_GATEWAY_CLASS` sin definir, un Gateway se omite cuando su `gatewayClassName` nombra una `GatewayClass` cuyo `spec.controllerName` no es `KUBERNETES_GATEWAY_CONTROLLER`. Sin `get`/`list`/`watch` sobre `gatewayclasses`, el controlador registra una única advertencia y procesa todos los Gateways.

BunkerWeb también escribe el estado de los recursos `GatewayClass`, `Gateway` y de ruta que gestiona (`Accepted`, `Programmed`, listeners y parents de las rutas), de modo que herramientas como `kubectl wait` y Argo CD los vean como listos. Las instalaciones que no usan el chart de Helm deben conceder `get`, `list` y `watch` sobre `gatewayclasses`, y `patch` sobre el subrecurso `status` de `gateways`, `gatewayclasses` y los tipos de ruta (`httproutes`, `grpcroutes`, `tlsroutes`, `tcproutes`, `udproutes`). Sin ellos, el controlador sigue aplicando la configuración, registra una advertencia y no escribe ningún estado.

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
  tag: 1.6.21~rc1

# Configuraciones del programador
scheduler:
  tag: 1.6.21~rc1
  extraEnvs:
    # Habilita el módulo de IP real para obtener la IP real de los clientes
    - name: USE_REAL_IP
      value: "yes"

# Configuraciones del controlador
controller:
  tag: 1.6.21~rc1

# Configuraciones de la UI
ui:
  tag: 1.6.21~rc1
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
curl -H "Host: su-dominio.com" http://$BUNKERWEB_IP

# 4. Una vez validado, cambiar el DNS y luego eliminar el antiguo
kubectl delete ingress <ingress-antiguo> -n <namespace>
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

!!! warning "Obsoleto"
    La integración con Swarm está obsoleta y se eliminará en una futura versión. Por favor, considera usar la [integración con Kubernetes](#kubernetes) en su lugar.

!!! tip "Soporte PRO"
    **Si necesitas soporte para Swarm**, por favor contáctanos en [contact@bunkerity.com](mailto:contact@bunkerity.com) o a través del [formulario de contacto](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc).

!!! info "Autoconfiguración de Docker"
    La integración con Swarm es similar a la de autoconfiguración de Docker (pero con servicios en lugar de contenedores). Por favor, lee primero la [sección de integración de autoconfiguración de Docker](#docker-autoconf) si es necesario.

Para permitir la configuración automática de las instancias de BunkerWeb, el servicio **autoconf** requiere acceso a la API de Docker. Este servicio escucha los eventos de Docker Swarm, como la creación o eliminación de servicios, y configura sin problemas las **instancias de BunkerWeb** en tiempo real sin ningún tiempo de inactividad. También supervisa otros objetos de Swarm, como los [configs](https://docs.docker.com/engine/swarm/configs/), para configuraciones personalizadas.

Al igual que en la [integración de autoconfiguración de Docker](#docker-autoconf), la configuración de los servicios web se define mediante etiquetas que comienzan con el prefijo **bunkerweb**.

Para una configuración óptima, se recomienda programar el **servicio BunkerWeb** como un ***servicio global*** en todos los nodos, mientras que los **servicios de autoconf, programador y proxy de la API de Docker** deben programarse como ***servicios replicados únicos***. Ten en cuenta que el servicio de proxy de la API de Docker debe programarse en un nodo gestor, a menos que lo configures para usar una API remota (lo que no se cubre en la documentación).

Dado que se están ejecutando múltiples instancias de BunkerWeb, se debe crear un almacén de datos compartido implementado como un servicio de [Redis](https://redis.io/) o [Valkey](https://valkey.io/). Estas instancias utilizarán el servicio Redis/Valkey para almacenar en caché y compartir datos. Se pueden encontrar más detalles sobre la configuración de Redis/Valkey [aquí](features.md#redis).

En cuanto al volumen de la base de datos, la documentación no especifica un enfoque concreto. La elección de una carpeta compartida o un controlador específico para el volumen de la base de datos depende de tu caso de uso particular y se deja como ejercicio para el lector.

!!! info "Backend de la base de datos"
    Ten en cuenta que nuestras instrucciones asumen que estás utilizando MariaDB como el backend de base de datos predeterminado, según lo configurado por el ajuste `DATABASE_URI`. Sin embargo, entendemos que puedes preferir utilizar backends alternativos para tu integración con Docker. Si ese es el caso, ten la seguridad de que otros backends de bases de datos también son posibles. Consulta los archivos docker-compose en la [carpeta misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) del repositorio para obtener más información.

    La configuración de backends de bases de datos en clúster está fuera del alcance de esta documentación.

Aquí está la plantilla de la pila que puedes desplegar usando `docker stack deploy`:

```yaml
x-bw-env: &bw-env
  # Usamos un ancla para evitar repetir las mismas configuraciones para ambos servicios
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
        - "bunkerweb.INSTANCE=yes" # Etiqueta obligatoria para que el servicio de autoconfiguración identifique la instancia de BunkerWeb

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    environment:
      <<: *bw-env
      BUNKERWEB_INSTANCES: "" # No necesitamos especificar la instancia de BunkerWeb aquí, ya que son detectadas automáticamente por el servicio de autoconfiguración
      SERVER_NAME: "" # El nombre del servidor se rellenará con las etiquetas de los servicios
      MULTISITE: "yes" # Configuración obligatoria para la autoconfiguración
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Recuerda establecer una contraseña más segura para la base de datos
      USE_REDIS: "yes"
      REDIS_HOST: "bw-redis"
    volumes:
      - bw-storage:/data # Se utiliza para persistir la caché y otros datos como las copias de seguridad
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
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Recuerda establecer una contraseña más segura para la base de datos
      DOCKER_HOST: "tcp://bw-docker:2375" # El socket de Docker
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
    # Establecemos el tamaño máximo de paquete permitido para evitar problemas con consultas grandes
    command: --max-allowed-packet=67108864
    environment:
      MYSQL_RANDOM_ROOT_PASSWORD: "yes"
      MYSQL_DATABASE: "db"
      MYSQL_USER: "bunkerweb"
      MYSQL_PASSWORD: "changeme" # Recuerda establecer una contraseña más segura para la base de datos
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
        image: bunkerity/bunkerweb:1.6.21-rc1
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
        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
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
- [Documentación de la API de BunkerWeb](https://docs.bunkerweb.io/1.6/api/)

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

## Compilar desde el código fuente

Esta guía explica cómo compilar los artefactos de BunkerWeb desde el código fuente.

### Alcance

Esta sección cubre:

- Imágenes de contenedor de la comunidad (`bunkerweb`, `scheduler`, `autoconf`, `ui`, `api`, `all-in-one`)
- Paquetes de Linux (`.deb`, `.rpm`)

Todos los comandos deben ejecutarse desde la raíz del repositorio.

Usuarios de FreeBSD: BunkerWeb está disponible como port oficial; consulta <https://www.freshports.org/www/bunkerweb/>.

### Estándares de compilación

- Compila desde un árbol de trabajo limpio y actualizado.
- Utiliza la versión de `src/VERSION` (los scripts de empaquetado la leen automáticamente).
- Mantén los artefactos reproducibles utilizando los scripts y Dockerfiles proporcionados.

### Requisitos previos

- Para contenedores y paquetes de Linux:
- Docker (se recomienda Buildx)

### Matriz de artefactos

| Artefacto                    | Ruta de compilación                               | Comando principal                         |
| ---------------------------- | ------------------------------------------------- | ----------------------------------------- |
| Imágenes de contenedor       | `src/*/Dockerfile`                                | `docker build -f <Dockerfile> -t <tag> .` |
| Paquetes Linux (`deb`/`rpm`) | `src/linux/Dockerfile-*` + `src/linux/package.sh` | `./src/linux/package.sh <linux> <arch>`   |

### Compilar imágenes de contenedor de la comunidad

#### Imágenes de destino

| Imagen       | Dockerfile                  |
| ------------ | --------------------------- |
| `bunkerweb`  | `src/bw/Dockerfile`         |
| `scheduler`  | `src/scheduler/Dockerfile`  |
| `autoconf`   | `src/autoconf/Dockerfile`   |
| `ui`         | `src/ui/Dockerfile`         |
| `api`        | `src/api/Dockerfile`        |
| `all-in-one` | `src/all-in-one/Dockerfile` |

#### Compilar una imagen

```sh
docker build -f src/bw/Dockerfile -t local/bunkerweb:dev .
```

#### Compilar todas las imágenes de la comunidad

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

#### Argumento de compilación solo para desarrollo (no para producción)

Utilízalo solo para iteraciones locales en imágenes que admitan argumentos de minificación (`bw`, `ui`, `all-in-one`).
Reduce el tiempo de compilación al omitir la minificación de recursos, pero no genera artefactos aptos para producción.

```sh
docker build -f src/all-in-one/Dockerfile \
  --build-arg SKIP_MINIFY=yes \
  -t local/all-in-one:dev .
```

### Compilar paquetes de Linux (`.deb` / `.rpm`)

La generación de paquetes de Linux puede realizarse directamente con Docker en 2 pasos:

1. Compila la imagen de construcción de paquetes para tu distribución.
2. Ejecuta esa imagen con un directorio de salida del host montado en `/data`.

#### Identificadores de distribuciones compatibles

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

=== "Método local rápido (recomendado)"

    Este es el flujo de trabajo de la comunidad más sencillo para compilar paquetes localmente.
    En `-v <host-dir>:/data`, puedes elegir cualquier directorio del host.
    El contenedor exporta los archivos de paquete generados a ese mismo directorio del host.

    === "Compilar un `.deb` (ejemplo con Ubuntu)"

        ```sh
        docker build \
          -t bunkerweb_ubuntu \
          -f src/linux/Dockerfile-ubuntu . && \
        docker run --rm \
          -v "$(pwd)/out/deb:/data" \
          bunkerweb_ubuntu
        ```

        Salida:

        - `<your-chosen-host-dir>/bunkerweb.deb` (para el ejemplo anterior: `$(pwd)/out/deb/bunkerweb.deb`)

    === "Compilar un `.rpm` (ejemplo con Fedora)"

        ```sh
        docker build \
          -t bunkerweb_fedora44 \
          -f src/linux/Dockerfile-fedora-44 . && \
        docker run --rm \
          -v "$(pwd)/out/rpm:/data" \
          bunkerweb_fedora44
        ```

        Salida:

        - `<your-chosen-host-dir>/bunkerweb.rpm` (para el ejemplo anterior: `$(pwd)/out/rpm/bunkerweb.rpm`)

    ##### Opciones de desarrollo (no para producción)

    Utiliza estas opciones solo para desarrollo local y resolución de problemas:

    - `SKIP_MINIFY=yes` (`docker build --build-arg`): omite la minificación de recursos estáticos para acelerar las compilaciones; la salida está menos optimizada.
    - `FPM_DEBUG=yes` (`docker run -e`): habilita registros detallados de FPM/depuración durante la creación del paquete.
    - `FPM_SKIP_COMPRESSION=yes` (`docker run -e`): desactiva la compresión de paquetes para acelerar el empaquetado y simplificar la inspección; los paquetes resultantes son más grandes.

    No utilices estas opciones para artefactos de versión destinados a los usuarios.
    !!! example "Ejemplo de desarrollo / resolución de problemas"

        Utilízalo solo al depurar la generación de paquetes (registros detallados de FPM, sin compresión). Puedes seguir eligiendo cualquier directorio del host montado en `/data`; los artefactos se escribirán allí.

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

=== "Método mediante script (`package.sh`)"

    Utiliza este método si quieres la convención de nombres del repositorio en `package-<linux>/`.

    #### Paso 1: compilar la imagen de construcción

    Ejemplo (`ubuntu`):

    ```sh
    docker build -f src/linux/Dockerfile-ubuntu -t local/bunkerweb-ubuntu:latest .
    ```

    #### Paso 2: compilar el paquete

    ```sh
    chmod +x src/linux/package.sh
    ./src/linux/package.sh ubuntu amd64
    ```

    Los artefactos se escriben en `package-<linux>/`.

    Ejemplos:

    ```sh
    # Debian/Ubuntu package
    docker build -f src/linux/Dockerfile-debian-bookworm -t local/bunkerweb-debian-bookworm:latest .
    ./src/linux/package.sh debian-bookworm amd64

    # RPM package
    docker build -f src/linux/Dockerfile-fedora-44 -t local/bunkerweb-fedora-44:latest .
    ./src/linux/package.sh fedora-44 x86_64
    ```

    !!! abstract "Notas"

        - Para RPM, utiliza la nomenclatura de arquitectura de Linux (`x86_64`, `aarch64`, ...).
        - Para DEB, utiliza la nomenclatura de arquitectura de Debian (`amd64`, `arm64`, ...).
        - `curl` es un requisito en tiempo de ejecución para las integraciones ACME del scheduler (especialmente los flujos ZeroSSL/EAB).
        - Los Dockerfiles de los constructores de paquetes Linux están preconfigurados con su tipo de paquete:
          - Los Dockerfiles de Debian/Ubuntu ejecutan `fpm.sh deb`
          - Los Dockerfiles de Fedora/RHEL ejecutan `fpm.sh rpm`

### Paridad con CI (referencia)

Si quieres que las compilaciones locales reproduzcan el comportamiento de CI, utiliza estas referencias de flujos de trabajo:

- Compilaciones de contenedores: `.github/workflows/container-build.yml`
- Compilaciones de paquetes Linux: `.github/workflows/linux-build.yml`

### Publicar artefactos

Base de seguridad:

- Nunca pegues tokens o contraseñas reales directamente en líneas de comandos ni en el historial del shell.
- Para publicaciones locales/manuales, prefiere solicitudes de inicio de sesión interactivas.
- Utiliza tokens de corta duración con los permisos mínimos necesarios.
- Utiliza almacenes de secretos de CI para la automatización.
- Elimina las variables de entorno sensibles después de publicar.

#### Publicar imágenes Docker (`docker.io` y `ghcr.io`)

Define los metadatos de la imagen:

```sh
export VERSION="$(cat src/VERSION)"
export DOCKERHUB_ORG="<dockerhub-org-or-user>"
export GHCR_ORG="<github-org-or-user>"
```

Autentícate en los registros:

```sh
docker login docker.io
docker login ghcr.io -u "<github-user>"
```

!!! abstract "Notas"

    - Los comandos `docker login` anteriores solicitan las credenciales de forma segura (entrada oculta).
    - En pipelines automatizados, lee las credenciales desde secretos de CI y evita valores codificados directamente.

Etiqueta y publica una imagen (ejemplo: `all-in-one`):

```sh
docker tag local/all-in-one:dev docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:$VERSION
docker tag local/all-in-one:dev ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:$VERSION

docker push docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:$VERSION
docker push ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:$VERSION
```

Etiqueta continua opcional (`latest`) solo para versiones estables:

```sh
docker tag local/all-in-one:dev docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:latest
docker tag local/all-in-one:dev ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:latest

docker push docker.io/$DOCKERHUB_ORG/bunkerweb-all-in-one:latest
docker push ghcr.io/$GHCR_ORG/bunkerweb-all-in-one:latest
```

#### Publicar paquetes Linux en Packagecloud

Instala y autentica la CLI `package_cloud` y, a continuación, sube los paquetes generados.

Instala primero la CLI:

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

Ejemplos:

```sh
# Ubuntu/Debian
package_cloud push "$PACKAGECLOUD_REPO/ubuntu/jammy" package-ubuntu/*.deb
package_cloud push "$PACKAGECLOUD_REPO/debian/bookworm" package-debian-bookworm/*.deb

# Fedora/RHEL
package_cloud push "$PACKAGECLOUD_REPO/fedora/44" package-fedora-44/*.rpm
package_cloud push "$PACKAGECLOUD_REPO/el/9" package-rhel-9/*.rpm
```

!!! abstract "Notas"

    - Utiliza la ruta de distribución correcta que espera tu repositorio de Packagecloud.
    - Sube solo artefactos de versión; evita las opciones de desarrollo (`SKIP_MINIFY`, `FPM_DEBUG`, `FPM_SKIP_COMPRESSION`) en las compilaciones destinadas a publicación.
    - Verifica la retención, los metadatos y la política de firma del repositorio antes de publicar.
    - Ejecuta `unset PACKAGECLOUD_TOKEN` cuando finalicen las subidas.

!!! tip "Validación rápida"

    ```sh
    # Check generated package files
    ls -lh package-*/*.{deb,rpm} 2>/dev/null || true
    ls -lh bunkerweb-*.pkg 2>/dev/null || true

    # Check local images
    docker image ls | grep -E 'local/(bunkerweb|scheduler|autoconf|ui|api|all-in-one)'
    ```
