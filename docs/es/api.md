# API

## Rol de la API

La API de BunkerWeb es el plano de control para gestionar instancias, servicios, bloqueos, plugins, trabajos y configuraciones personalizadas. Se ejecuta como una app FastAPI detrás de Gunicorn y debe mantenerse en una red de confianza. Docs interactivas en `/docs` (o `<API_ROOT_PATH>/docs`); el esquema OpenAPI en `/openapi.json`.

!!! warning "Manténla privada"
    No expongas la API directamente a Internet. Mantenla en una red interna, restringe IPs de origen y exige autenticación.

!!! info "Datos rápidos"
    - Endpoints de salud: `GET /ping` y `GET /health`
    - Ruta raíz: define `API_ROOT_PATH` al usar reverse proxy en subruta para que docs y OpenAPI funcionen
    - Auth obligatoria: tokens Biscuit, Basic admin o un Bearer de override
    - Lista blanca IP por defecto a rangos RFC1918 (`API_WHITELIST_IPS`); desactiva solo si el upstream controla el acceso
    - Rate limiting activado por defecto; `/auth` siempre tiene su propio límite

## Checklist de seguridad

- Red: mantén el tráfico interno; escucha en loopback o interfaz interna y restringe IPs de origen con `API_WHITELIST_IPS` (activo por defecto).
- Auth presente: define `API_USERNAME`/`API_PASSWORD` (admin) y, si hace falta, `API_ACL_BOOTSTRAP_FILE` para más usuarios/ACL; guarda un `API_TOKEN` solo para emergencias.
- Ámbitos de ACL: los permisos de **escritura** de config, service, plugin y global settings son equivalentes a admin (su contenido se renderiza tal cual como NGINX/Lua, es decir, ejecución de código): concédelos solo a usuarios de plena confianza. `instances_create` e `instances_update` también lo son, por otra vía: las llamadas a una instancia registrada llevan el override de admin `API_TOKEN`, y el scheduler envía la configuración generada y la caché (claves privadas TLS incluidas) a cada instancia registrada. Ver [Permisos y ACL](#permisos-y-acl).
- Ocultar ruta: con reverse proxy, elige un `API_ROOT_PATH` poco obvio y refléjalo en el proxy.
- Rate limiting: déjalo activado salvo que otra capa imponga límites equivalentes; `/auth` siempre está limitado.
- TLS: termina en el proxy o usa `API_SSL_ENABLED=yes` con rutas de cert/clave.

## Ejecución

Elige el sabor que encaje con tu entorno.

=== "Docker"

    Layout Compose mínimo con la API detrás de BunkerWeb. Ajusta versiones y contraseñas antes de usar.

    ```yaml
    x-bw-env: &bw-env
      # Usamos un ancla para no repetir ajustes entre servicios
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Ajusta el rango IP correcto para que el scheduler envíe la config a la instancia (API interna de BunkerWeb)
      # Opcional: define un token y refléjalo en ambos contenedores (API interna de BunkerWeb)
      API_TOKEN: ""
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Usa una contraseña más fuerte para la base de datos

    services:
      bunkerweb:
        # Nombre que usará el scheduler para identificar la instancia
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Para QUIC / HTTP3
        environment:
          <<: *bw-env # Reutilizamos el ancla para evitar duplicados
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Asegúrate de poner el nombre de instancia correcto
          SERVER_NAME: "api.example.com"
          MULTISITE: "yes"
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
          DISABLE_DEFAULT_SERVER: "yes"
          AUTO_LETS_ENCRYPT: "yes"
          api.example.com_USE_TEMPLATE: "api"
          api.example.com_USE_REVERSE_PROXY: "yes"
          api.example.com_REVERSE_PROXY_URL: "/"
          api.example.com_REVERSE_PROXY_HOST: "http://bw-api:8888"
        volumes:
          - bw-storage:/data # Persistir caché y backups
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.6.21-rc1
        environment:
          <<: *bw-env
          API_USERNAME: "admin"
          API_PASSWORD: "Str0ng&P@ss!"
          # API_TOKEN: "admin-override-token" # opcional
          FORWARDED_ALLOW_IPS: "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16" # Cuidado: solo úsalo si el reverse proxy es la única vía
          API_ROOT_PATH: "/"
        networks:
          - bw-universe
          - bw-db

      bw-db:
        image: mariadb:11
        # Max allowed packet más grande para evitar problemas con queries grandes
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Usa una contraseña más fuerte
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      redis: # Redis para persistir reports/bans/stats
        image: redis:8-alpine
        command: >
          redis-server
          --maxmemory 256mb
          --maxmemory-policy volatile-lru
          --save 60 1000
          --appendonly yes
        volumes:
          - redis-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe

    volumes:
      bw-data:
      bw-storage:
      redis-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # Ajusta el rango IP correcto para que el scheduler envíe la config a la instancia
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Todo en uno"

    ```bash
    docker run -d \
      --name bunkerweb-aio \
      -e SERVICE_API=yes \
      -e API_WHITELIST_IPS="127.0.0.0/8" \
      -p 80:8080/tcp -p 443:8443/tcp -p 443:8443/udp \
      bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

=== "Linux"

    Los paquetes DEB/RPM incluyen `bunkerweb-api.service`, gestionado por `/usr/share/bunkerweb/scripts/bunkerweb-api.sh`.

    - Activar/iniciar: `sudo systemctl enable --now bunkerweb-api.service`
    - Recargar: `sudo systemctl reload bunkerweb-api.service`
    - Logs: journal más `/var/log/bunkerweb/api.log`
    - Escucha por defecto: `127.0.0.1:8888` con `API_WHITELIST_IPS=127.0.0.1`
    - Archivos de config: `/etc/bunkerweb/api.env` (se crea con defaults comentados al primer arranque) y `/etc/bunkerweb/api.yml`
    - Fuentes de entorno: `api.env`, `variables.env`, `/run/secrets/<VAR>` y luego exportadas al proceso Gunicorn

    Edita `/etc/bunkerweb/api.env` para definir `API_USERNAME`/`API_PASSWORD`, allowlist, TLS, límites de tasa o `API_ROOT_PATH`, luego `systemctl restart bunkerweb-api`.

## Autenticación y autorización

- `/auth` emite tokens Biscuit. Las credenciales pueden venir por Basic auth, campos de formulario, cuerpo JSON o un header Bearer igual a `API_TOKEN` (override admin).
- Los administradores pueden llamar rutas protegidas directamente con HTTP Basic (sin Biscuit).
- Si el Bearer coincide con `API_TOKEN`, el acceso es total/admin. Si no, el guard de Biscuit aplica ACL.
- El payload de Biscuit incluye usuario, tiempo, IP cliente, host, versión, un rol amplio `role("api_user", ["read", "write"])` y `admin(true)` o permisos finos `api_perm(resource_type, resource_id|*, permission)`.
- TTL es `API_BISCUIT_TTL_SECONDS` (0/off desactiva expiración). Las llaves viven en `/var/lib/bunkerweb/.api_biscuit_private_key` y `.api_biscuit_public_key` salvo que se pasen con `BISCUIT_PRIVATE_KEY`/`BISCUIT_PUBLIC_KEY`.
- Para rotar las llaves, define `BISCUIT_PRIVATE_KEY` y `BISCUIT_PUBLIC_KEY` (las cadenas `ed25519-private/…` y `ed25519/…` de un mismo par de llaves) y reinicia la API: reemplazan los archivos de llaves y todo token firmado con la llave anterior se rechaza entonces con `401`. Si defines solo una de ellas, o dos llaves que no coinciden, el arranque se detiene con un error en el log. Si no defines ninguna, se siguen usando los archivos de llaves existentes.
- Los endpoints de auth solo están expuestos cuando existe al menos un usuario de API en la base.

!!! tip "Auth rápido"
    1. Define `API_USERNAME` y `API_PASSWORD` (y `OVERRIDE_API_CREDS=yes` si necesitas resembrar).
    2. Llama a `POST /auth` con Basic; lee `.token` de la respuesta.
    3. Usa `Authorization: Bearer <token>` en las siguientes llamadas.

## Permisos y ACL

- Rol grueso: GET/HEAD/OPTIONS requieren `read`; verbos de escritura requieren `write`.
- ACL fina se aplica cuando las rutas declaran permisos; `admin(true)` omite chequeos.
- Tipos de recurso: `instances`, `global_config`, `services`, `configs`, `plugins`, `cache`, `bans`, `jobs`.
- Nombres de permisos:
  - `instances_*`: `instances_read`, `instances_update`, `instances_delete`, `instances_create`, `instances_execute`
  - `global_config`: `global_config_read`, `global_config_update`
  - `services`: `service_read`, `service_create`, `service_update`, `service_delete`, `service_convert`, `service_export`
  - `configs`: `configs_read`, `config_read`, `config_create`, `config_update`, `config_delete`
  - `plugins`: `plugin_read`, `plugin_create`, `plugin_delete`
  - `cache`: `cache_read`, `cache_delete`
  - `bans`: `ban_read`, `ban_update`, `ban_delete`, `ban_created`
  - `jobs`: `job_read`, `job_run`
- `resource_id` suele ser el segundo componente del path (ej. `/services/{id}`); "*" da acceso global.
- Inicializa usuarios no admin y permisos con `API_ACL_BOOTSTRAP_FILE` o un `/var/lib/bunkerweb/api_acl_bootstrap.json` montado. Cada usuario admite una `password` en texto plano o un `password_hash`/`password_bcrypt` pre-hasheado (ver el consejo a continuación).
- El archivo enumera permisos que añadir, junto a los concedidos mediante la API; no es el estado deseado completo. En cada arranque se concede un permiso puesto en `true` y se revoca uno puesto en `false` (`"config_update": false`, o `"granted": false` en la forma de lista). Solo un `true` JSON concede y solo un `false` JSON revoca: cualquier otro valor (`0`, `null`, `"false"`, `"no"`, `1`, `"true"`) se ignora con una advertencia en los logs de la API. Un permiso que el archivo no menciona se deja como está.
- Un `false` quita solo el permiso que nombra: un permiso global (`"*"`) sigue cubriendo cualquier id de recurso, y un permiso acotado a un id sigue funcionando tras revocar el global. Revoca ambos para quitar todo el acceso.
- `"admin": false` en un admin existente le quita el indicador de admin; si falta la clave `admin` no cambia nada, y `"admin": true` nunca asciende a un usuario existente. La degradación mediante el archivo es irreversible. Para traspasar el rol de admin, indica el usuario a degradar antes del nuevo admin: el archivo crea al nuevo usuario como admin solo mientras no exista ningún admin, y si no, como no admin, y la instalación se queda sin admin.

!!! warning "Los permisos revocados y las degradaciones solo afectan a tokens nuevos"
    Un token emitido antes de una revocación o de una degradación conserva sus permisos (o `admin(true)`) hasta que expira (`API_BISCUIT_TTL_SECONDS`) o se rotan las llaves Biscuit.

!!! danger "Estos permisos de escritura equivalen a los de administrador"
    Conceder cualquiera de los siguientes equivale a otorgar acceso administrativo completo. El contenido que escriben — configuraciones personalizadas, variables de servicio (p. ej., `REVERSE_PROXY_URL`), plugins subidos y ajustes globales — se representa **literalmente** como configuración NGINX / OpenResty Lua sin procesar, que se ejecuta en los workers y el scheduler de BunkerWeb. Un token que tenga uno de ellos puede ejecutar código arbitrario con los permisos del usuario del proceso de BunkerWeb. Los permisos de escritura de instancias equivalen a los de administrador por otro motivo: cada llamada a una instancia registrada incluye la excepción administrativa `API_TOKEN`, y el scheduler distribuye la configuración generada y la caché (incluidas las claves privadas TLS) a todas las instancias de la base de datos; por tanto, registrar un único endpoint permite recopilar todo ese contenido:

    - `instances`: `instances_create`, `instances_update`
    - `configs`: `config_create`, `config_update`, `config_delete` (and `POST /configs/upload`)
    - `services`: `service_create`, `service_update`, `service_convert`
    - `plugins`: `plugin_create`
    - `global_config`: `global_config_update`

    Trátalos como permisos de administrador: **no los concedas nunca a alguien en quien no confiarías como administrador.** Reserva los permisos de lectura (`*_read`, `service_export`, `cache_read`, …) para tokens limitados o de automatización. Conceder uno de ellos a un usuario no administrador genera una advertencia en los registros de la API.

!!! tip "Contraseñas de arranque pre-hasheadas"
    Reemplaza la `password` en texto plano de un usuario por un **hash bcrypt** mediante `password_hash` (o `password_bcrypt`) para que las credenciales nunca queden en el archivo como texto plano. El hash debe ser un hash bcrypt válido (`$2a$`/`$2b$`/`$2y$`) cuyo factor de coste sea al menos `10` (se recomienda `12`+). Un hash malformado o demasiado débil se **ignora**: el cargador recurre a la `password` en texto plano del usuario si existe; de lo contrario, un usuario nuevo recibe una contraseña aleatoria segura que no conocerás, y un usuario existente conserva la suya actual. Una `password` en texto plano se somete a una comprobación de robustez (8+ caracteres con mayúsculas/minúsculas/dígito/carácter especial). La variable de entorno `API_PASSWORD` del admin solo acepta texto plano — el pre-hasheo se aplica a estos usuarios de la ACL.

    Genera un hash:

    ```bash
    python3 -c "import bcrypt; print(bcrypt.hashpw(b'Str0ng&P@ss!', bcrypt.gensalt(rounds=13)).decode())"
    ```

    Luego úsalo en el archivo de arranque en lugar de `password`:

    ```json
    "password_hash": "$2b$13$replace-with-the-hash-printed-above"
    ```

??? example "ACL mínima"
    ```json
    {
      "users": {
        "ci": {
          "admin": false,
          "password": "Str0ng&P@ss!",
          "permissions": {
            "services": { "*": { "service_read": true } },
            "configs": { "*": { "config_read": true, "config_update": true } }
          }
        }
      }
    }
    ```

!!! warning "El ejemplo anterior concede un ámbito equivalente al de administrador"
    `config_update` es un permiso capaz de ejecutar código (consulta la nota de peligro anterior), así que este usuario `ci` es tan poderoso como un administrador para escribir configuración. Emite un token así solo para automatización en la que confíes por completo. Para una integración de solo lectura, quita `config_update` y conserva solo los ámbitos `*_read`.

## Limitación de velocidad

Activa por defecto con dos cadenas: `API_RATE_LIMIT` (global, por defecto `100r/m`) y `API_RATE_LIMIT_AUTH` (por defecto `10r/m` u `off`). Acepta notación estilo NGINX (`3r/s`, `40r/m`, `200r/h`) o formas verbosas (`100/minute`, `200 per 30 minutes`). Una petición con credenciales HTTP Basic también cuenta contra `API_RATE_LIMIT_AUTH` en cualquier ruta, con un único presupuesto por cliente. Configura mediante:

- `API_RATE_LIMIT`, `API_RATE_LIMIT_AUTH`
- `API_RATE_LIMIT_ENABLED`, `API_RATE_LIMIT_HEADERS_ENABLED`
- `API_RATE_LIMIT_RULES` (cadena CSV/JSON/YAML o ruta a archivo)
- `API_RATE_LIMIT_STRATEGY`, `API_RATE_LIMIT_KEY`, `API_RATE_LIMIT_EXEMPT_IPS`
- Almacenamiento en memoria o Redis/Valkey con `USE_REDIS=yes` más ajustes `REDIS_*` (Sentinel soportado).

Estrategias del limitador (proveídas por `limits`):

- `fixed-window` (predeterminado): el bucket se reinicia en cada borde de intervalo; más barato y suficiente para límites gruesos.
- `moving-window`: ventana deslizante real con timestamps precisos; más suave pero más costosa en operaciones de almacenamiento.
- `sliding-window-counter`: híbrido que suaviza con conteos ponderados de la ventana previa; más liviano que moving y más suave que fixed.

Más detalles y trade-offs: [https://limits.readthedocs.io/en/stable/strategies.html](https://limits.readthedocs.io/en/stable/strategies.html)

??? example "CSV en línea"
    ```
    API_RATE_LIMIT_RULES='POST /auth 10r/m, GET /instances* 200r/m, POST|PATCH /services* 40r/m'
    ```

??? example "Archivo YAML"
    ```yaml
    API_RATE_LIMIT: 200r/m
    API_RATE_LIMIT_AUTH: 15r/m
    API_RATE_LIMIT_RULES:
      - path: "/auth"
        methods: "POST"
        rate: "10r/m"
      - path: "/instances*"
        methods: "GET|POST"
        rate: "100r/m"
    ```

## Fuentes de configuración y prioridad

1. Variables de entorno (incluyendo `environment:` de Docker/Compose)
2. Secrets en `/run/secrets/<VAR>` (Docker)
3. YAML en `/etc/bunkerweb/api.yml`
4. Archivo env en `/etc/bunkerweb/api.env`
5. Valores predeterminados

### Tiempo de ejecución y zona horaria

| Setting | Descripción                                                                                            | Valores aceptados                                | Predeterminado                                  |
| ------- | ------------------------------------------------------------------------------------------------------ | ------------------------------------------------ | ----------------------------------------------- |
| `TZ`    | Zona horaria para logs de la API y claims basados en tiempo (p. ej. TTL de Biscuit y marcas de tiempo) | Nombre de base TZ (p. ej. `UTC`, `Europe/Paris`) | unset (default del contenedor, normalmente UTC) |

Desactiva docs o esquema poniendo sus URLs en `off|disabled|none|false|0`. Define `API_SSL_ENABLED=yes` con `API_SSL_CERTFILE` y `API_SSL_KEYFILE` para terminar TLS en la API. Con reverse proxy, define `API_FORWARDED_ALLOW_IPS` a las IPs del proxy para que Gunicorn confíe en los `X-Forwarded-*`.

### Referencia de configuración (power users)

#### Superficie y docs

| Setting                                            | Descripción                                                                          | Valores aceptados             | Predeterminado                       |
| -------------------------------------------------- | ------------------------------------------------------------------------------------ | ----------------------------- | ------------------------------------ |
| `API_DOCS_URL`, `API_REDOC_URL`, `API_OPENAPI_URL` | Rutas para Swagger, ReDoc y OpenAPI; pon `off/disabled/none/false/0` para desactivar | Ruta o `off`                  | `/docs`, `/redoc`, `/openapi.json`   |
| `API_ROOT_PATH`                                    | Prefijo de montaje al usar reverse proxy                                             | Ruta (ej. `/api`)             | vacío                                |
| `API_FORWARDED_ALLOW_IPS`                          | IPs de proxy confiables para `X-Forwarded-*`                                         | IPs/CIDRs separadas por comas | `127.0.0.1,::1` (default de paquete) |
| `API_PROXY_ALLOW_IPS`                              | IPs de proxy confiables para el protocolo PROXY                                      | IPs/CIDRs separadas por comas | `FORWARDED_ALLOW_IPS`                |

#### Auth, ACL, Biscuit

| Setting                                     | Descripción                                                                 | Valores aceptados                                             | Predeterminado             |
| ------------------------------------------- | --------------------------------------------------------------------------- | ------------------------------------------------------------- | -------------------------- |
| `API_USERNAME`, `API_PASSWORD`              | Usuario admin inicial                                                       | Strings; contraseña fuerte requerida fuera de debug           | unset                      |
| `OVERRIDE_API_CREDS`                        | Reaplicar credenciales admin al arranque                                    | `yes/no/on/off/true/false/0/1`                                | `no`                       |
| `API_TOKEN`                                 | Bearer de override admin                                                    | Cadena opaca                                                  | unset                      |
| `API_ACL_BOOTSTRAP_FILE`                    | Ruta JSON para usuarios/permisos                                            | Ruta o `/var/lib/bunkerweb/api_acl_bootstrap.json` montado    | unset                      |
| `BISCUIT_PRIVATE_KEY`, `BISCUIT_PUBLIC_KEY` | Par de claves Biscuit; reemplaza los archivos de claves si se definen ambas | Las cadenas `ed25519-private/…` y `ed25519/…` de un mismo par | auto-generadas/persistidas |
| `API_BISCUIT_TTL_SECONDS`                   | Vida del token; `0/off` desactiva expiración                                | Entero en segundos o `off/disabled`                           | `3600`                     |
| `CHECK_PRIVATE_IP`                          | Liga Biscuit a la IP cliente (excepto privada)                              | `yes/no/on/off/true/false/0/1`                                | `yes`                      |

#### Allowlist

| Setting                 | Descripción                          | Valores aceptados              | Predeterminado           |
| ----------------------- | ------------------------------------ | ------------------------------ | ------------------------ |
| `API_WHITELIST_ENABLED` | Alternar middleware de lista blanca  | `yes/no/on/off/true/false/0/1` | `yes`                    |
| `API_WHITELIST_IPS`     | IPs/CIDRs separadas por espacio/coma | IPs/CIDRs                      | Rangos RFC1918 en código |

#### Limitación

| Setting                          | Descripción                                  | Valores aceptados                                         | Predeterminado |
| -------------------------------- | -------------------------------------------- | --------------------------------------------------------- | -------------- |
| `API_RATE_LIMIT`                 | Límite global (cadena estilo NGINX)          | `3r/s`, `100/minute`, `500 per 30 minutes`                | `100r/m`       |
| `API_RATE_LIMIT_AUTH`            | Límite de `/auth` y de peticiones Basic (o `off`)| igual que arriba o `off/disabled/none/false/0`            | `10r/m`        |
| `API_RATE_LIMIT_ENABLED`         | Activar limitador                            | `yes/no/on/off/true/false/0/1`                            | `yes`          |
| `API_RATE_LIMIT_HEADERS_ENABLED` | Inyectar headers de límite                   | igual que arriba                                          | `yes`          |
| `API_RATE_LIMIT_RULES`           | Reglas por ruta (CSV/JSON/YAML o ruta)       | Cadena o ruta                                             | unset          |
| `API_RATE_LIMIT_STRATEGY`        | Algoritmo                                    | `fixed-window`, `moving-window`, `sliding-window-counter` | `fixed-window` |
| `API_RATE_LIMIT_KEY`             | Selector de clave                            | `ip`, `header:<Name>`                                     | `ip`           |
| `API_RATE_LIMIT_EXEMPT_IPS`      | Saltar límites para estas IPs/CIDRs          | Separadas por espacio/coma                                | unset          |
| `API_RATE_LIMIT_STORAGE_OPTIONS` | JSON mezclado en la config de almacenamiento | Cadena JSON                                               | unset          |

#### Redis/Valkey (para rate limits)

| Setting                                              | Descripción             | Valores aceptados                 | Predeterminado     |
| ---------------------------------------------------- | ----------------------- | --------------------------------- | ------------------ |
| `USE_REDIS`                                          | Habilitar backend Redis | `yes/no/on/off/true/false/0/1`    | `no`               |
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_DATABASE`         | Detalles de conexión    | Host, int, int                    | unset, `6379`, `0` |
| `REDIS_USERNAME`, `REDIS_PASSWORD`                   | Auth                    | Cadenas                           | unset              |
| `REDIS_SSL`, `REDIS_SSL_VERIFY`                      | TLS y verificación      | `yes/no/on/off/true/false/0/1`    | `no`, `yes`        |
| `REDIS_TIMEOUT`                                      | Timeout (ms)            | Entero                            | `1000`             |
| `REDIS_KEEPALIVE_POOL`                               | Keepalive de pool       | Entero                            | `10`               |
| `REDIS_SENTINEL_HOSTS`                               | Hosts de Sentinel       | `host:port` separados por espacio | unset              |
| `REDIS_SENTINEL_MASTER`                              | Nombre de maestro       | Cadena                            | unset              |
| `REDIS_SENTINEL_USERNAME`, `REDIS_SENTINEL_PASSWORD` | Auth de Sentinel        | Cadenas                           | unset              |

!!! info "Redis de la BD"
    Si la config de la base de datos de BunkerWeb incluye Redis/Valkey, la API la reutiliza automáticamente para rate limiting incluso sin `USE_REDIS` en el entorno. Sobrescribe con variables de entorno cuando necesites otro backend.

#### Listener y TLS

| Setting                               | Descripción                  | Valores aceptados              | Predeterminado                          |
| ------------------------------------- | ---------------------------- | ------------------------------ | --------------------------------------- |
| `API_LISTEN_ADDR`, `API_LISTEN_PORT`  | Dirección/puerto de Gunicorn | IP o hostname, int             | `127.0.0.1`, `8888` (script de paquete) |
| `API_SSL_ENABLED`                     | Activar TLS en la API        | `yes/no/on/off/true/false/0/1` | `no`                                    |
| `API_SSL_CERTFILE`, `API_SSL_KEYFILE` | Rutas de cert y clave PEM    | Rutas de archivo               | unset                                   |
| `API_SSL_CA_CERTS`                    | CA/cadena opcional           | Ruta de archivo                | unset                                   |

#### Logging y runtime (defaults de paquete)

| Setting                         | Descripción                                                                   | Valores aceptados                                 | Predeterminado                                            |
| ------------------------------- | ----------------------------------------------------------------------------- | ------------------------------------------------- | --------------------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Nivel base / override                                                         | `debug`, `info`, `warning`, `error`, `critical`   | `info`                                                    |
| `LOG_TYPES`                     | Destinos                                                                      | `stderr`/`file`/`syslog` separados por espacio    | `stderr`                                                  |
| `LOG_FILE_PATH`                 | Ubicación del log (si `LOG_TYPES` incluye `file` o `CAPTURE_OUTPUT=yes`)      | Ruta de archivo                                   | `/var/log/bunkerweb/api.log` si file/capture, si no unset |
| `LOG_SYSLOG_ADDRESS`            | Destino syslog (`udp://host:514`, `tcp://host:514`, socket)                   | Host:puerto, host con prefijo proto o ruta socket | unset                                                     |
| `LOG_SYSLOG_TAG`                | Tag de syslog                                                                 | Cadena                                            | `bw-api`                                                  |
| `MAX_WORKERS`, `MAX_THREADS`    | Workers/hilos de Gunicorn                                                     | Entero o unset para auto                          | unset                                                     |
| `MAX_REQUESTS`                  | Solicitudes antes de reciclar el worker Gunicorn (previene exceso de memoria) | Entero                                            | `1000`                                                    |
| `CAPTURE_OUTPUT`                | Capturar stdout/stderr de Gunicorn hacia los handlers configurados            | `yes` o `no`                                      | `no`                                                      |

## Superficie de la API (mapa de capacidades)

- **Core**
  - `GET /ping`, `GET /health`: checks de vida de la propia API.
- **Auth**
  - `POST /auth`: emite tokens Biscuit; acepta Basic, formulario, JSON o Bearer de override cuando `API_TOKEN` coincide.
- **Instances**
  - `GET /instances`: lista instancias con metadata de creación/último seen.
  - `POST /instances`: registra una instancia (hostname/port/server_name/method).
  - `GET/PATCH/DELETE /instances/{hostname}`: inspeccionar, actualizar campos mutables o borrar instancias gestionadas por la API.
  - `DELETE /instances`: borrar en masa instancias gestionadas por la API; las ajenas se omiten.
  - Límites: `name` y `server_name` están limitados a 256 caracteres, y un `port` o `https_port` fuera del rango 1 a 65535 se rechaza, ambos con `422` en `POST /instances` y `PATCH /instances/{hostname}`.
  - Salud/acciones: `GET /instances/ping`, `GET /instances/{hostname}/ping`, `POST /instances/reload?test=yes|no`, `POST /instances/{hostname}/reload`, `POST /instances/stop`, `POST /instances/{hostname}/stop`.
- **Global settings**
  - `GET /global_settings`: por defecto solo no-defaults; añade `full=true` para todos los ajustes, `methods=true` para incluir procedencia. Los ajustes secretos (contraseñas, claves privadas, tokens, credenciales dentro de URL) se enmascaran como `********` para un llamante que no puede escribirlos.
  - `PATCH /global_settings`: upsert de globals propiedad de la API; claves de solo lectura se rechazan. Si otro guardado mantiene el bloqueo de la configuración, la API responde con `409`. No se ha guardado ningún cambio y se puede reenviar la petición.
- **Services**
  - `GET /services`: lista servicios (incluye borradores por defecto).
  - `GET /services/{service}`: obtiene no-defaults o config completa (`full=true`); `methods=true` incluye procedencia. Los ajustes secretos se enmascaran como `********` para un llamante que no puede escribirlos, igual que en `GET /global_settings`.
  - `POST /services`: crea un servicio (draft u online), define variables y actualiza `SERVER_NAME` de forma atómica. Si la configuración cambia entre la lectura y el guardado, `POST`, `PATCH`, `DELETE` y `convert` en `/services` hacen hasta tres intentos de guardado antes de responder con `409`. En ese caso no se ha guardado ningún cambio y se puede reenviar la petición. Si MariaDB o MySQL están bajo carga, cada uno de los tres intentos puede tener que esperar a que se libere el bloqueo.
  - `PATCH /services/{service}`: renombrar, actualizar variables, alternar draft. Al renombrar un servicio, sus configuraciones personalizadas, ajustes específicos y caché de trabajos pasan al nuevo nombre en la misma operación. Los permisos de API limitados al nombre anterior no se transfieren. Aquí no se pueden renombrar servicios definidos fuera de la API (entorno, autoconf o asistente).
  - `DELETE /services/{service}`: eliminar servicio y claves derivadas de config.
  - `POST /services/{service}/convert?convert_to=online|draft`: cambiar rápido entre draft/online.
  - Valores de los ajustes: `PATCH /global_settings` y `POST /services` responden `400`, y `PATCH /services/{service}` responde `422`, cuando un valor no coincide con su ajuste. La respuesta nombra la clave, no el valor. Solo se comprueban los valores que cambian, así que un valor almacenado reenviado sin cambios no se rechaza. `API_HTTP_PORT` y `API_HTTPS_PORT` deben ser un puerto de 1 a 65535. Una escritura que envía `********` para un ajuste cuyo valor se enmascara al leer se rechaza con `400` en las tres rutas: envía el valor real o deja la clave fuera.
- **Custom configs**
  - `GET /configs`: lista snippets (servicio por defecto `global`); `with_data=true` incrusta contenido imprimible.
  - `POST /configs`, `POST /configs/upload`: crea snippets vía JSON o subida de archivo.
  - `GET /configs/{service}/{type}/{name}`: obtiene snippet; `with_data=true` para el contenido.
  - `PATCH /configs/{service}/{type}/{name}`, `PATCH .../upload`: actualizar o mover snippets gestionados por la API. Mover exige además `config_update` en el servicio de destino (`global` cuenta como servicio); un cuerpo JSON sin `service` conserva el servicio actual.
  - `DELETE /configs` o `DELETE /configs/{service}/{type}/{name}`: eliminar snippets gestionados por la API; los gestionados por plantillas se omiten.
  - Tipos soportados: `http`, `server_http`, `default_server_http`, `modsec`, `modsec_crs`, `stream`, `server_stream`, hooks de CRS/plug-in.
- **Bans**
  - `GET /bans`: agrega bans activos desde las instancias.
  - `POST /bans` o `/bans/ban`: aplica uno o varios bans; payload puede ser objeto, array o JSON como string.
  - `POST /bans/unban` o `DELETE /bans`: eliminar bans globalmente o por servicio. Para un ban de CrowdSec (`kind: "crowdsec_lease"`), envíe además `remove_crowdsec_decisions: true`, `confirmed: true` y `decision_keys` (las claves de la vista previa `409`) para eliminar las decisiones de CrowdSec que lo originan; la llamada requiere `crowdsec_delete` en cada conexión afectada, responde `409` si la selección cambió y `502` ante un resultado parcial.
- **Plugins (UI)**
  - `GET /plugins`: lista plugins; `with_data=true` incluye los bytes del paquete cuando están disponibles.
  - `POST /plugins/upload`: instala plugins de UI desde `.zip`, `.tar.gz`, `.tar.xz`.
  - `DELETE /plugins/{id}`: elimina un plugin por ID.
- **Cache (artefactos de jobs)**
  - `GET /cache`: lista archivos de caché con filtros (`service`, `plugin`, `job_name`); `with_data=true` incrusta contenido imprimible.
  - `GET /cache/{service}/{plugin}/{job}/{file}`: obtiene/descarga un archivo de caché específico (`download=true`).
  - `DELETE /cache` o `DELETE /cache/{service}/{plugin}/{job}/{file}`: borra archivos de caché. Solo se notifica al scheduler para un plugin cuya fila se borró de verdad; un `plugin` que no posee el job se rechaza y no se borra nada.
  - Entradas sensibles (nombre almacenado `secret` o terminado en `.secret`, más algunas entradas del core con claves privadas o credenciales, como las claves de cliente mTLS hacia el upstream, el archivo de copia de seguridad de failover, las credenciales DNS y el archivo de certificados de Let's Encrypt, el archivo ACME de PRO y el par de claves del exportador Prometheus de PRO): `GET /cache/{service}/{plugin}/{job}/{file}` devuelve `403` y `GET /cache?with_data=true` omite `data` y `printable` (los metadatos se mantienen), salvo que quien llama use HTTP Basic como administrador de la API o el `API_TOKEN`. Un token Biscuit se rechaza incluso si se emitió para un administrador. El `403` también se devuelve para un nombre sensible que no existe. `DELETE` no cambia y sigue necesitando `cache_delete`. Consulta [Entradas sensibles de la caché de jobs](plugins.md#entradas-sensibles-de-la-cache-de-jobs).
- **Jobs**
  - `GET /jobs`: lista jobs, horarios y resúmenes de caché.
  - `POST /jobs/run`: marca plugins como cambiados para disparar los jobs asociados.

## Comportamiento operativo

- Respuestas de error normalizadas a `{"status": "error", "message": "..."}` con códigos HTTP adecuados.
- Las operaciones de escritura se persisten en la base de datos compartida; las instancias consumen cambios vía sincronización del scheduler o tras un reload.
- `API_ROOT_PATH` debe coincidir con la ruta del reverse proxy para que `/docs` y enlaces funcionen.
- El arranque falla si no existe un camino de autenticación (sin claves Biscuit, sin usuario admin y sin `API_TOKEN`); los errores se registran en `/var/tmp/bunkerweb/api.error`.
