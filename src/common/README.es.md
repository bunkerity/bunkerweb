El plugin General proporciona el marco de configuración principal para BunkerWeb, permitiéndote definir los ajustes esenciales que controlan cómo se protegen y entregan tus servicios web. Este plugin fundamental gestiona aspectos básicos como los modos de seguridad, los valores predeterminados del servidor, el comportamiento de los registros y los parámetros operativos críticos para todo el ecosistema de BunkerWeb.

**Cómo funciona:**

1. Cuando BunkerWeb se inicia, el plugin General carga y aplica tus ajustes de configuración principales.
2. Los modos de seguridad se establecen de forma global o por sitio, determinando el nivel de protección aplicado.
3. Los ajustes predeterminados del servidor establecen valores de respaldo para cualquier configuración multisitio no especificada.
4. Los parámetros de registro controlan qué información se graba y cómo se formatea.
5. Estos ajustes crean la base sobre la que operan todos los demás plugins y funcionalidades de BunkerWeb.

### Modo Multisite {#multisite-mode}

Cuando `MULTISITE` se establece en `yes`, BunkerWeb puede alojar y proteger múltiples sitios web, cada uno con su propia configuración única. Esta característica es particularmente útil para escenarios como:

- Alojar múltiples dominios con configuraciones distintas
- Ejecutar múltiples aplicaciones con diferentes requisitos de seguridad
- Aplicar políticas de seguridad personalizadas a diferentes servicios

En el modo multisitio, cada sitio se identifica por un `SERVER_NAME` único. Para aplicar ajustes específicos a un sitio, antepón el `SERVER_NAME` principal al nombre del ajuste. Por ejemplo:

- `www.example.com_USE_ANTIBOT=captcha` habilita el CAPTCHA para `www.example.com`.
- `myapp.example.com_USE_GZIP=yes` habilita la compresión GZIP para `myapp.example.com`.

Este enfoque asegura que los ajustes se apliquen al sitio correcto en un entorno multisitio.

### Ajustes Múltiples {#multiple-settings}

Algunos ajustes en BunkerWeb admiten múltiples configuraciones para la misma característica. Para definir múltiples grupos de ajustes, añade un sufijo numérico al nombre del ajuste. Por ejemplo:

- `REVERSE_PROXY_URL_1=/subdir` y `REVERSE_PROXY_HOST_1=http://myhost1` configuran el primer proxy inverso.
- `REVERSE_PROXY_URL_2=/anotherdir` y `REVERSE_PROXY_HOST_2=http://myhost2` configuran el segundo proxy inverso.

Este patrón te permite gestionar múltiples configuraciones para características como proxies inversos, puertos u otros ajustes que requieren valores distintos para diferentes casos de uso.

### Orden de ejecución de plugins {#plugin-order}

Puede ajustar el orden con listas separadas por espacios:

- Fases globales: `PLUGINS_ORDER_INIT`, `PLUGINS_ORDER_INIT_WORKER`, `PLUGINS_ORDER_INIT_WORKERS`, `PLUGINS_ORDER_SSL_CLIENT_HELLO`, `PLUGINS_ORDER_TIMER`.
- Fases por sitio: `PLUGINS_ORDER_SET`, `PLUGINS_ORDER_ACCESS`, `PLUGINS_ORDER_SSL_CERTIFICATE`, `PLUGINS_ORDER_HEADER`, `PLUGINS_ORDER_LOG`, `PLUGINS_ORDER_PREREAD`, `PLUGINS_ORDER_LOG_STREAM`, `PLUGINS_ORDER_LOG_DEFAULT`.
- Semántica: los plugins listados se ejecutan primero en esa fase; el resto se ejecuta después en su secuencia normal. Separe los IDs solo con espacios.

| Parámetro                        | Valor por defecto                                                                                                                                        | Contexto  | Múltiple | Descripción                                                                               |
| -------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | -------- | ----------------------------------------------------------------------------------------- |
| `PLUGINS_ORDER_INIT`             | `sessions whitelist blacklist greylist bunkernet limit authbasic securitytxt robotstxt crowdsec dnsbl headers customcert letsencrypt selfsigned`         | global    | No       | Plugins que se ejecutan primero durante la fase `init`, en el orden indicado.             |
| `PLUGINS_ORDER_INIT_WORKER`      | `redis bunkernet dnsbl`                                                                                                                                  | global    | No       | Plugins que se ejecutan primero durante la fase `init_worker`, en el orden indicado.      |
| `PLUGINS_ORDER_SET`              | `sessions whitelist letsencrypt customcert selfsigned ui`                                                                                                | multisite | No       | Plugins que se ejecutan primero durante la fase `set`, en el orden indicado.              |
| `PLUGINS_ORDER_ACCESS`           | `ssl mtls whitelist letsencrypt blacklist greylist country dnsbl bunkernet crowdsec reversescan limit authbasic misc cors securitytxt robotstxt antibot` | multisite | No       | Plugins que se ejecutan primero durante la fase `access`, en el orden indicado.           |
| `PLUGINS_ORDER_SSL_CLIENT_HELLO` |                                                                                                                                                          | global    | No       | Plugins que se ejecutan primero durante la fase `ssl_client_hello`, en el orden indicado. |
| `PLUGINS_ORDER_SSL_CERTIFICATE`  | `customcert letsencrypt selfsigned`                                                                                                                      | multisite | No       | Plugins que se ejecutan primero durante la fase `ssl_certificate`, en el orden indicado.  |
| `PLUGINS_ORDER_HEADER`           | `headers cors antibot misc`                                                                                                                              | multisite | No       | Plugins que se ejecutan primero durante la fase `header`, en el orden indicado.           |
| `PLUGINS_ORDER_LOG`              | `badbehavior bunkernet errors metrics`                                                                                                                   | multisite | No       | Plugins que se ejecutan primero durante la fase `log`, en el orden indicado.              |
| `PLUGINS_ORDER_PREREAD`          | `whitelist blacklist greylist country dnsbl reversescan`                                                                                                 | multisite | No       | Plugins que se ejecutan primero durante la fase `preread`, en el orden indicado.          |
| `PLUGINS_ORDER_LOG_STREAM`       | `badbehavior bunkernet`                                                                                                                                  | multisite | No       | Plugins que se ejecutan primero durante la fase `log_stream`, en el orden indicado.       |
| `PLUGINS_ORDER_LOG_DEFAULT`      | `badbehavior bunkernet misc metrics`                                                                                                                     | multisite | No       | Plugins que se ejecutan primero durante la fase `log_default`, en el orden indicado.      |
| `PLUGINS_ORDER_TIMER`            | `metrics badbehavior sessions`                                                                                                                           | global    | No       | Plugins que se ejecutan primero durante la fase `timer`, en el orden indicado.            |
| `PLUGINS_ORDER_INIT_WORKERS`     |                                                                                                                                                          | global    | No       | Plugins que se ejecutan primero durante la fase `init_workers`, en el orden indicado.     |

### Modos de Seguridad {#security-modes}

El ajuste `SECURITY_MODE` determina cómo BunkerWeb maneja las amenazas detectadas. Esta característica flexible te permite elegir entre monitorizar o bloquear activamente la actividad sospechosa, dependiendo de tus necesidades específicas:

- **`detect`**: Registra las amenazas potenciales sin bloquear el acceso. Este modo es útil para identificar y analizar falsos positivos de una manera segura y no disruptiva.
- **`block`** (predeterminado): Bloquea activamente las amenazas detectadas mientras registra los incidentes para prevenir el acceso no autorizado y proteger tu aplicación.

Cambiar al modo `detect` puede ayudarte a identificar y resolver posibles falsos positivos sin interrumpir a los clientes legítimos. Una vez que estos problemas se resuelvan, puedes volver con confianza al modo `block` para una protección completa.

### Descartar baneos en el handshake TLS {#bans-tls-drop}

Un cliente baneado normalmente completa el handshake TLS y después recibe la página de baneo (403). `BANS_TLS_DROP_REASONS` enumera los motivos de baneo para los que BunkerWeb cierra la conexión al comienzo del handshake, antes de cualquier trabajo de certificado o de intercambio de claves. El cliente ve un error TLS, no una página. Esto ahorra CPU cuando las direcciones baneadas se reconectan sin parar.

El valor es una lista de motivos separados por espacios, entre `crowdsec`, `bad_behavior`, `manual`, `ui` y `api`. El valor por defecto está vacío, lo que mantiene la página 403 para todos los baneos. Recomendamos `crowdsec`.

- Solo cuenta el motivo del baneo que se aplica. Para una IP con un baneo `manual` y un baneo de CrowdSec, indicar solo `crowdsec` no descarta nada y el cliente recibe la página 403.
- El descarte se omite, y la página 403 se mantiene, cuando `USE_REAL_IP` es `yes` con un origen basado en cabecera, o cuando `USE_PROXY_PROTOCOL` es `yes` sin que `USE_REAL_IP` sea `yes` y `REAL_IP_HEADER` sea `proxy_protocol`, porque en ese momento no se conoce la dirección del cliente. Con los tres definidos, el descarte usa la dirección del protocolo PROXY cuando el par que se conecta está en `REAL_IP_FROM`, y la dirección del par en caso contrario. También se omite para las IP permitidas por una whitelist local.
- Con Redis activado, un handshake se descarta solo después de que una solicitud de la IP baneada haya pasado por la comprobación de baneos habitual, por lo que la primera solicitud sigue recibiendo la página 403.
- Con `SECURITY_MODE` en `detect`, el handshake continúa y se registra una advertencia.
- Las conexiones HTTP/3 (QUIC) nunca se descartan. Reciben la página 403.
- Cada descarte se contabiliza por motivo en las métricas.
- El estado de esta función y de los baneos de CrowdSec vive en la zona de memoria compartida `bans_meta`. Siempre se declara con 10 MiB, pero su memoria solo se utiliza cuando se define `BANS_TLS_DROP_REASONS` o `CROWDSEC_BAN_REFRESH`.

### Ajustes de Configuración

=== "Ajustes Principales"

    | Parámetro             | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                                                     |
    | --------------------- | ----------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------- |
    | `SERVER_NAME`         | `www.example.com` | multisite | No       | **Dominio Principal:** El nombre de dominio principal (o dirección IP) para este sitio. Requerido en modo multisitio.           |
    | `BUNKERWEB_INSTANCES` | `127.0.0.1`       | global    | No       | **Instancias de BunkerWeb:** Lista de instancias de BunkerWeb separadas por espacios.                                           |
    | `MULTISITE`           | `no`              | global    | No       | **Múltiples Sitios:** Establécelo en `yes` para permitir el alojamiento de múltiples sitios web con diferentes configuraciones. |
    | `SECURITY_MODE`       | `block`           | multisite | No       | **Nivel de Seguridad:** Controla el nivel de aplicación de la seguridad. Opciones: `detect` o `block`.                          |
    | `BANS_TLS_DROP_REASONS` | | multisite | No | **Baneos descartados en TLS:** Motivos de baneo (`crowdsec`, `bad_behavior`, `manual`, `ui`, `api`, separados por espacios) cuyas IP baneadas se descartan en el handshake TLS en lugar de recibir la página 403. Se omite con IP real basada en cabecera y tras el protocolo PROXY, salvo que `REAL_IP_HEADER` sea `proxy_protocol`. Nunca se aplica a HTTP/3. |
    | `SERVER_TYPE`         | `http`            | multisite | No       | **Tipo de Servidor:** Define si el servidor es de tipo `http` o `stream`.                                                       |

=== "Ajustes de la API"

    | Parámetro          | Valor por defecto | Contexto | Múltiple | Descripción                                                                                                                             |
    | ------------------ | ----------------- | -------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_API`          | `yes`             | global   | No       | **Activar API:** Activa la API para controlar BunkerWeb.                                                                                |
    | `API_HTTP_PORT`    | `5000`            | global   | No       | **Puerto de la API:** Número de puerto de escucha para la API.                                                                          |
    | `API_HTTPS_PORT`   | `5443`            | global   | No       | **Puerto HTTPS de la API:** Número de puerto de escucha (TLS) para la API.                                                              |
    | `API_LISTEN_HTTP`  | `yes`             | global   | No       | **Escucha HTTP de la API:** Habilita el listener HTTP para la API.                                                                      |
    | `API_LISTEN_HTTPS` | `no`              | global   | No       | **Escucha HTTPS de la API:** Habilita el listener HTTPS (TLS) para la API.                                                              |
    | `API_LISTEN_IP`    | `0.0.0.0`         | global   | No       | **IP de Escucha de la API:** Dirección IP de escucha para la API.                                                                       |
    | `API_SERVER_NAME`  | `bwapi`           | global   | No       | **Nombre del Servidor de la API:** Nombre del servidor (host virtual) para la API.                                                      |
    | `API_WHITELIST_IP` | `127.0.0.0/8`     | global   | No       | **IP de la Lista Blanca de la API:** Lista de IP/redes permitidas para contactar con la API.                                            |
    | `API_TOKEN`        |                   | global   | No       | **Token de Acceso a la API (opcional):** Si se establece, todas las solicitudes a la API deben incluir `Authorization: Bearer <token>`. |

    Nota: por razones de arranque, si habilitas `API_TOKEN` debes establecerlo en el entorno de AMBAS, la instancia de BunkerWeb y el Programador. El Programador incluye automáticamente el encabezado `Authorization` cuando `API_TOKEN` está presente en su entorno. Si no se establece, no se envía ningún encabezado y BunkerWeb no aplicará la autenticación por token. Puedes exponer la API a través de HTTPS estableciendo `API_LISTEN_HTTPS=yes` (puerto: `API_HTTPS_PORT`, predeterminado `5443`).

    Prueba de ejemplo con curl (reemplaza el token y el host):

    ```bash
    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         http://<bunkerweb-host>:5000/ping

    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         --insecure \
         https://<bunkerweb-host>:5443/ping
    ```

=== "Ajustes de Red y Puertos"

    | Parámetro                | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                                                             |
    | ------------------------ | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------- |
    | `HTTP_PORT`              | `8080`            | global    | Sí       | **Puerto HTTP:** Número de puerto para el tráfico HTTP. Dejar vacío para desactivar la escucha HTTP.                                    |
    | `HTTPS_PORT`             | `8443`            | global    | Sí       | **Puerto HTTPS:** Número de puerto para el tráfico HTTPS. Dejar vacío para desactivar la escucha HTTPS.                                 |
    | `USE_IPV6`               | `no`              | global    | No       | **Soporte IPv6:** Habilita la conectividad IPv6.                                                                                        |
    | `DNS_RESOLVERS`          | `127.0.0.11`      | global    | No       | **Resolutores DNS:** Direcciones DNS de los resolutores a usar.                                                                         |
    | `DNS_FAILURE_CACHE_TIME` | `60`              | global    | No       | **Tiempo de caché de fallos DNS:** Segundos durante los que se recuerda una consulta DNS fallida antes de volver a enviarla (1 a 3600). |
    | `CLIENT_BODY_TIMEOUT`    | `10s`             | multisite | No       | **Timeout del cuerpo del cliente:** Tiempo límite para leer el cuerpo de la solicitud del cliente.                                      |
    | `CLIENT_HEADER_TIMEOUT`  | `10s`             | multisite | No       | **Timeout de cabeceras del cliente:** Tiempo límite para leer las cabeceras de la solicitud del cliente.                                |
    | `KEEPALIVE_TIMEOUT`      | `15s`             | global    | No       | **Timeout keepalive:** Tiempo límite para conexiones keepalive del cliente.                                                             |
    | `SEND_TIMEOUT`           | `10s`             | global    | No       | **Timeout de envío:** Tiempo límite para transmitir una respuesta al cliente.                                                           |

    Configure `CLIENT_HEADER_TIMEOUT` y `CLIENT_BODY_TIMEOUT` por servicio para streams gRPC de larga duración (por ejemplo, `netbird.example.com_CLIENT_HEADER_TIMEOUT=1d`). Mantenga corto el valor global de `CLIENT_HEADER_TIMEOUT`: también limita las negociaciones TLS en el servidor predeterminado y cuánto tiempo las negociaciones incompletas pueden mantener activos los workers antiguos tras una recarga. Las directivas `client_header_timeout` o `client_body_timeout` existentes en configuraciones personalizadas `server-http` siguen funcionando cuando el servicio hereda el valor global. Elimine la directiva personalizada correspondiente al configurar un timeout distinto por servicio para evitar directivas duplicadas.

    Un fallo de resolución DNS (tiempo agotado, SERVFAIL, REFUSED) se recuerda durante `DNS_FAILURE_CACHE_TIME` segundos, de modo que una caída del resolutor ya no envía consultas DNS inversas ni DNSBL en cada solicitud. Un fallo recordado nunca se trata como un registro inexistente.

=== "Ajustes del Servidor de Stream"

    | Parámetro                | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                                               |
    | ------------------------ | ----------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------- |
    | `LISTEN_STREAM`          | `yes`             | multisite | No       | **Escucha de Stream:** Habilita la escucha para no-ssl (passthrough).                                                     |
    | `LISTEN_STREAM_PORT`     | `1337`            | multisite | Sí       | **Puerto de Stream:** Puerto de escucha para no-ssl (passthrough). Dejar vacío para desactivar la escucha stream non-SSL. |
    | `LISTEN_STREAM_PORT_SSL` | `4242`            | multisite | Sí       | **Puerto SSL de Stream:** Puerto de escucha para ssl (passthrough). Dejar vacío para desactivar la escucha stream SSL.    |
    | `USE_TCP`                | `yes`             | multisite | No       | **Escucha TCP:** Habilita la escucha TCP (stream).                                                                        |
    | `USE_UDP`                | `no`              | multisite | No       | **Escucha UDP:** Habilita la escucha UDP (stream).                                                                        |

=== "Ajustes de Workers"

    | Parámetro                 | Valor por defecto | Contexto | Múltiple | Descripción                                                                                                                                                                                            |
    | ------------------------- | ----------------- | -------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
    | `WORKER_PROCESSES`        | `auto`            | global   | No       | **Procesos Worker:** Número de procesos worker. Establécelo en `auto` para usar los núcleos disponibles.                                                                                               |
    | `WORKER_CONNECTIONS`      | `1024`            | global   | No       | **Conexiones por Worker:** Número máximo de conexiones por worker.                                                                                                                                     |
    | `WORKER_RLIMIT_NOFILE`    | `2048`            | global   | No       | **Límite de Descriptores de Archivo:** Número máximo de archivos abiertos por worker.                                                                                                                  |
    | `WORKER_SHUTDOWN_TIMEOUT` | `30s`             | global   | No       | **Tiempo de espera de apagado de Workers:** Tiempo de espera para el apagado ordenado de los procesos worker. Los workers antiguos se terminan forzosamente después de este plazo durante una recarga. |

=== "Ajustes de Memoria"

    | Parámetro                         | Valor por defecto | Contexto | Múltiple | Descripción                                                                                                                                                              |
    | --------------------------------- | ----------------- | -------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
    | `WORKERLOCK_MEMORY_SIZE`          | `48k`             | global   | No       | **Tamaño de Memoria de Workerlock:** Tamaño de lua_shared_dict para los workers de inicialización (por ejemplo `8192`, `48k`, `16m`).                                    |
    | `INTERNALSTORE_MEMORY_SIZE`       | `64m`             | global   | No       | Memoria reservada para el almacenamiento interno.                                                                                                                        |
    | `DATASTORE_MEMORY_SIZE`           | `64m`             | global   | No       | **Tamaño de Memoria del Datastore:** Tamaño del datastore interno (por ejemplo `8192`, `64k`, `64m`).                                                                    |
    | `DATASTORE_LRU_SIZE`              | `10k`             | global   | No       | **Tamaño del LRU del Datastore:** Número de ranuras del LRU del datastore compartido por worker. Acepta un entero o los sufijos `k`/`m` (por ejemplo `1k`, `10k`, `1m`). |
    | `CACHESTORE_MEMORY_SIZE`          | `64m`             | global   | No       | **Tamaño de Memoria del Cachestore:** Tamaño del cachestore interno (por ejemplo `8192`, `64k`, `64m`).                                                                  |
    | `CACHESTORE_IPC_MEMORY_SIZE`      | `16m`             | global   | No       | **Tamaño de Memoria IPC del Cachestore:** Tamaño del cachestore interno (ipc) (por ejemplo `8192`, `16k`, `16m`).                                                        |
    | `CACHESTORE_MISS_MEMORY_SIZE`     | `16m`             | global   | No       | **Tamaño de Memoria de Fallos del Cachestore:** Tamaño del cachestore interno (fallos) (por ejemplo `8192`, `16k`, `16m`).                                               |
    | `CACHESTORE_LOCKS_MEMORY_SIZE`    | `16m`             | global   | No       | **Tamaño de Memoria de Bloqueos del Cachestore:** Tamaño del cachestore interno (bloqueos) (por ejemplo `8192`, `16k`, `16m`).                                           |
    | `SESSIONS_REVOCATION_MEMORY_SIZE` | `16m`             | global   | No       | **Tamaño de Memoria de Revocación de Sesiones:** Tamaño del almacén de identificadores de sesión de cookie revocados (por ejemplo `8192`, `16k`, `16m`).                 |

=== "Ajustes de Registro"

    | Parámetro          | Valor por defecto                                                                                                                    | Contexto | Múltiple | Descripción                                                                                                                                                                 |
    | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------ | -------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `LOG_FORMAT`       | `$host $remote_addr - $request_id $bw_log_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"` | global   | Sí       | **Formato de Registro:** El formato a usar para los registros de acceso.                                                                                                    |
    | `ACCESS_LOG`       | `/var/log/bunkerweb/access.log`                                                                                                      | global   | Sí       | **Ruta de Registro de Acceso:** Archivo, `syslog:server=host[:port][,param=valor]` o búfer compartido `memory:nombre:tamaño`; establezca `off` para desactivar el registro. |
    | `ERROR_LOG`        | `/var/log/bunkerweb/error.log`                                                                                                       | global   | Sí       | **Ruta de Registro de Errores:** Archivo, `stderr`, `syslog:server=host[:port][,param=valor]` o `memory:tamaño`.                                                            |
    | `LOG_LEVEL`        | `notice`                                                                                                                             | global   | Sí       | **Nivel de Registro:** Nivel de verbosidad para los registros de errores. Opciones: `debug`, `info`, `notice`, `warn`, `error`, `crit`, `alert`, `emerg`.                   |
    | `TIMERS_LOG_LEVEL` | `debug`                                                                                                                              | global   | No       | **Nivel de Registro de Temporizadores:** Nivel de registro para los temporizadores. Opciones: `debug`, `info`, `notice`, `warn`, `err`, `crit`, `alert`, `emerg`.           |

    !!! tip "Mejores Prácticas de Registro"
        - Para entornos de producción, usa los niveles de registro `notice`, `warn`, o `error` para minimizar el volumen de registros.
        - Para depurar problemas, establece temporalmente el nivel de registro en `debug` para obtener información más detallada.

=== "Ajustes de Integración"

    | Parámetro                | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                                                                                           |
    | ------------------------ | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `AUTOCONF_MODE`          | `no`              | global    | No       | **Modo Autoconf:** Habilita la integración con Docker Autoconf.                                                                                                       |
    | `SWARM_MODE`             | `no`              | global    | No       | **Modo Swarm:** Habilita la integración con Docker Swarm.                                                                                                             |
    | `KUBERNETES_MODE`        | `no`              | global    | No       | **Modo Kubernetes:** Habilita la integración con Kubernetes.                                                                                                          |
    | `USE_TEMPLATE`           |                   | multisite | No       | **Usar Plantilla:** Plantilla de configuración que sobrescribe los valores predeterminados de ajustes específicos; un valor definido en el servicio prevalece sobre la plantilla.                                           |

=== "Ajustes de Nginx"

    | Parámetro                       | Valor por defecto | Contexto | Múltiple | Descripción                                                                                                    |
    | ------------------------------- | ----------------- | -------- | -------- | -------------------------------------------------------------------------------------------------------------- |
    | `NGINX_PREFIX`                  | `/etc/nginx/`     | global   | No       | **Prefijo de Nginx:** Dónde buscará Nginx las configuraciones.                                                 |
    | `SERVER_NAMES_HASH_BUCKET_SIZE` |                   | global   | No       | **Tamaño del Bucket de Hash de Nombres de Servidor:** Valor para la directiva `server_names_hash_bucket_size`. |

### Configuraciones de Ejemplo

=== "Configuración Básica de Producción"

    Una configuración estándar para un sitio de producción con seguridad estricta:

    ```yaml
    SECURITY_MODE: "block"
    SERVER_NAME: "example.com"
    LOG_LEVEL: "notice"
    ```

=== "Modo de Desarrollo"

    Configuración para un entorno de desarrollo con registro adicional:

    ```yaml
    SECURITY_MODE: "detect"
    SERVER_NAME: "dev.example.com"
    LOG_LEVEL: "debug"
    ```

=== "Configuración Multisite"

    Configuración para alojar múltiples sitios web:

    ```yaml
    MULTISITE: "yes"

    # Primer sitio
    site1.example.com_SERVER_NAME: "site1.example.com"
    site1.example.com_SECURITY_MODE: "block"

    # Segundo sitio
    site2.example.com_SERVER_NAME: "site2.example.com"
    site2.example.com_SECURITY_MODE: "detect"
    ```

=== "Configuración del Servidor de Stream"

    Configuración para un servidor TCP/UDP:

    ```yaml
    SERVER_TYPE: "stream"
    SERVER_NAME: "stream.example.com"
    LISTEN_STREAM: "yes"
    LISTEN_STREAM_PORT: "1337"
    USE_TCP: "yes"
    USE_UDP: "no"
    ```

=== "Desactivar modos de escucha"

    Puede desactivar modos de escucha específicos dejando vacíos los ajustes de puerto:

    ```yaml
    # Desactivar la escucha HTTP (solo HTTPS)
    HTTP_PORT: ""
    HTTPS_PORT: "8443"

    # Desactivar la escucha HTTPS (solo HTTP)
    HTTP_PORT: "8080"
    HTTPS_PORT: ""

    # Stream: desactivar la escucha no SSL (solo SSL)
    LISTEN_STREAM_PORT: ""
    LISTEN_STREAM_PORT_SSL: "4242"

    # Stream: desactivar la escucha SSL (solo no SSL)
    LISTEN_STREAM_PORT: "1337"
    LISTEN_STREAM_PORT_SSL: ""
    ```
