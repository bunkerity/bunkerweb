# Interfaz Web

## Rol de la interfaz web

La interfaz web es el plano de control visual de BunkerWeb. Administra servicios, ajustes globales, bloqueos, plugins, trabajos, caché, registros y actualizaciones sin usar la CLI. Es una app Flask servida por Gunicorn y normalmente se coloca detrás de un reverse proxy BunkerWeb.

!!! warning "Manténla detrás de BunkerWeb"
    La UI puede cambiar configuración, ejecutar trabajos y desplegar fragmentos personalizados. Ubícala en una red de confianza, enrútala mediante BunkerWeb y protégela con credenciales fuertes y 2FA.

!!! info "Datos rápidos"
    - Escucha por defecto: `0.0.0.0:7000` en contenedores, `127.0.0.1:7000` en paquetes (cambia con `UI_LISTEN_ADDR`/`UI_LISTEN_PORT`)
    - Consciente de reverse proxy: respeta `X-Forwarded-*` via `UI_FORWARDED_ALLOW_IPS`; ajusta `PROXY_NUMBERS` si varios proxies agregan cabeceras
    - Auth: cuenta admin local (política de contraseña aplicada), roles opcionales, 2FA TOTP con `TOTP_ENCRYPTION_KEYS`
    - Sesiones: firmadas con `FLASK_SECRET`, vida útil por defecto 12 h, fijadas a IP y User-Agent; `ALWAYS_REMEMBER` controla cookies persistentes
    - Logs: `/var/log/bunkerweb/ui.log` (+ access log si se captura), UID/GID 101 dentro del contenedor
    - Salud: `GET /healthcheck` opcional si `ENABLE_HEALTHCHECK=yes`
    - Dependencias: lee y escribe la configuración mediante la API; el Scheduler, Worker, broker de jobs y base de datos deben estar disponibles

## Checklist de seguridad

- Ejecuta la UI detrás de BunkerWeb en una red interna; usa un `REVERSE_PROXY_URL` difícil de adivinar y limita IPs de origen.
- Establece `ADMIN_USERNAME` / `ADMIN_PASSWORD` fuertes; usa `OVERRIDE_ADMIN_CREDS=yes` solo cuando quieras forzar un reseteo.
- Proporciona `TOTP_ENCRYPTION_KEYS` y habilita TOTP en cuentas admin; guarda los códigos de recuperación.
- Prefiere passkeys cuando sea posible: define `UI_WEBAUTHN_RP_ID` (o una sola entrada `UI_ALLOWED_HOSTS`) y registra al menos dos por cuenta. Resisten el phishing: no firman para un origen incorrecto.
- Usa TLS (terminado en BunkerWeb o `UI_SSL_ENABLED=yes` con rutas de cert/clave); fija `UI_FORWARDED_ALLOW_IPS` a proxies de confianza.
- Persiste secretos: monta `/var/lib/bunkerweb` para conservar `FLASK_SECRET`, llaves Biscuit y material TOTP entre reinicios.
- Mantén `CHECK_PRIVATE_IP=yes` (por defecto) para ligar sesiones a la IP; deja `ALWAYS_REMEMBER=no` salvo que requieras cookies largas.
- Asegura que `/var/log/bunkerweb` permita escritura a UID/GID 101 (o el UID mapeado en rootless) para que la UI pueda leer logs.

## Puesta en marcha

La interfaz accede a BunkerWeb mediante la API. Ejecútala con Scheduler, Worker, broker dedicado y base de datos, como en los stacks de referencia.

=== "Inicio rápido (asistente)"

    Usa las imágenes publicadas y la estructura de la [guía rápida](quickstart-guide.md#__tabbed_1_3)
    para levantar el stack, y completa el asistente en el navegador.

    Mientras no exista un administrador, cualquiera que llegue a `/setup` puede crear esa cuenta: consulta [cómo proteger el asistente de configuración](quickstart-guide.md#protect-the-setup-wizard).

=== "Avanzado (entorno presembrado)"

    Omite el asistente precargando credenciales y red; ejemplo Compose con sidecar syslog:

    ```yaml
    x-service-env: &service-env
      # We anchor the environment variables to avoid duplication
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
      API_URL: "http://bw-api:8888"
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      LOG_TYPES: "stderr syslog" # Service logs from supporting components
      LOG_SYSLOG_ADDRESS: "udp://bw-syslog:514"

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # QUIC
        environment:
          <<: *service-env
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
        volumes:
          - bw-instance-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        restart: "unless-stopped"
        environment:
          <<: *service-env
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
          <<: *service-env
          BUNKERWEB_INSTANCES: "bunkerweb"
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

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *service-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Make sure to set the correct instance name
          SERVER_NAME: "www.example.com"
          MULTISITE: "yes"
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
          ACCESS_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb_access"
          ERROR_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb"
          DISABLE_DEFAULT_SERVER: "yes"
          www.example.com_USE_TEMPLATE: "ui"
          www.example.com_USE_REVERSE_PROXY: "yes"
          www.example.com_REVERSE_PROXY_URL: "/changeme" # Change it to a hard-to-guess URI
          www.example.com_REVERSE_PROXY_HOST: "http://bw-ui:7000"
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.7.0-alpha
        environment:
          <<: *service-env
          ADMIN_USERNAME: "admin"
          ADMIN_PASSWORD: "Str0ng&P@ss!" # Remember to set a stronger password for the admin user
          # TOTP_ENCRYPTION_KEYS: "changeme" # Optional: generated in the bw-ui-data volume when unset; a key must be 43 characters
          UI_FORWARDED_ALLOW_IPS: "10.20.30.0/24"
        volumes:
          - bw-logs:/var/log/bunkerweb # This is the volume used to store the logs
          - bw-ui-data:/data # This is used to persist the UI secrets (Flask secret, TOTP encryption keys, Biscuit keys)
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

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

      bw-syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # Bind to low ports
          - NET_BROADCAST  # Send broadcasts
          - NET_RAW  # Use raw sockets
          - DAC_READ_SEARCH  # Read files bypassing permissions
          - DAC_OVERRIDE  # Override file permissions
          - CHOWN  # Change ownership
          - SYSLOG  # Write to system logs
        volumes:
          - bw-logs:/var/log/bunkerweb # This is the volume used to store the logs
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # This is the syslog-ng configuration file
        restart: "unless-stopped"
        networks:
          - bw-universe

    volumes:
      bw-instance-data:
      bw-worker-storage:
      bw-jobs-broker-data:
      bw-data:
      bw-storage:
      bw-logs:
      bw-ui-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Docker Autoconf"

    Añade `bunkerweb-autoconf` y aplica labels al contenedor de la UI en vez de `BUNKERWEB_INSTANCES`. El scheduler sigue haciendo reverse proxy a la UI mediante la plantilla `ui` y un `REVERSE_PROXY_URL` secreto.

=== "Linux"

    El paquete instala el servicio systemd `bunkerweb-ui`. Se activa automáticamente con easy-install (el asistente también se inicia por defecto). Para ajustar o reconfigurar, edita `/etc/bunkerweb/ui.env` y luego:

    ```bash
    sudo systemctl enable --now bunkerweb-ui
    sudo systemctl restart bunkerweb-ui  # después de cambios
    ```

    Publícalo detrás de BunkerWeb (plantilla `ui`, `REVERSE_PROXY_URL=/changeme`, upstream `http://127.0.0.1:7000`). Monta `/var/lib/bunkerweb` y `/var/log/bunkerweb` para persistir secretos y logs.

### Específicos Linux vs Docker

- Enlaces por defecto: imágenes Docker escuchan en `0.0.0.0:7000`; paquetes Linux en `127.0.0.1:7000`. Cambia con `UI_LISTEN_ADDR` / `UI_LISTEN_PORT`.
- Cabeceras de proxy: `UI_FORWARDED_ALLOW_IPS` por defecto `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16`; `UI_PROXY_ALLOW_IPS` toma por defecto el valor de `FORWARDED_ALLOW_IPS`. En Linux ajústalos a las IP de tu proxy para endurecer.
- Secretos y estado: `/var/lib/bunkerweb` guarda `FLASK_SECRET`, llaves Biscuit y material TOTP. Móntalo en Docker; en Linux lo gestiona el paquete.
- Logs: `/var/log/bunkerweb` debe ser legible por UID/GID 101 (o el UID mapeado en rootless). Los paquetes crean la ruta; los contenedores necesitan un volumen con permisos adecuados.
- Asistente: easy-install en Linux arranca la UI y el asistente automáticamente; en Docker se accede al asistente vía la URL reverse-proxificada salvo que preselecciones variables de entorno.

## Autenticación y sesiones

- Cuenta admin: créala con el asistente o con `ADMIN_USERNAME` / `ADMIN_PASSWORD`. La contraseña debe incluir minúsculas, mayúsculas, dígito y carácter especial. `OVERRIDE_ADMIN_CREDS=yes` fuerza la resiembra aunque ya exista.
- Límite de longitud de contraseña: bcrypt solo usa los primeros **72 bytes** de un secreto, por lo que las contraseñas se limitan a 72 bytes en todos los lugares donde se configuran (asistente de configuración, página de perfil, `ADMIN_PASSWORD` / `API_PASSWORD`). Un valor más largo se rechaza con un error o registro explicativo en lugar de truncarse silenciosamente. Ten en cuenta que los caracteres no ASCII (acentos, emoji) consumen varios bytes cada uno; una frase de contraseña de "72 caracteres" formada por esos caracteres puede superar el límite. Los valores bcrypt pre-hasheados están exentos (el hash ya codifica el límite).
- Roles: `admin`, `writer` y `reader` se crean automáticamente; las cuentas viven en la base de datos.
- Secretos: `FLASK_SECRET` se guarda en `/var/lib/bunkerweb/.flask_secret`; las llaves Biscuit al lado. Un par `BISCUIT_PUBLIC_KEY` / `BISCUIT_PRIVATE_KEY` en el entorno reemplaza los archivos de llaves almacenados, igual que en la API: defina ambas o ninguna (una sola, o dos llaves que no corresponden entre sí, detiene la interfaz web con un error en su log), y use el mismo par en la API y en la interfaz web.
- 2FA: habilita TOTP con `TOTP_ENCRYPTION_KEYS` (separadas por espacios o JSON). Genera una llave:

    ```bash
    python3 -c "from passlib import totp; print(totp.generate_secret())"
    ```

    Los códigos de recuperación se muestran una sola vez; si pierdes las llaves de cifrado, se eliminan los secretos TOTP almacenados.
- Passkeys (WebAuthn / FIDO2): al resolver `UI_WEBAUTHN_RP_ID` (ver abajo), la pestaña **Seguridad** del perfil muestra **Claves de acceso**. Una passkey permite entrar sin usuario ni contraseña: el autenticador verifica localmente, sin pedir TOTP. Puedes registrar varias, cada una con nombre, fecha de creación y último uso. Una llave FIDO2 antigua no descubrible no inicia sesión por sí sola, pero sirve como alternativa a TOTP después de la contraseña.

    Es una vía *alternativa*, no un requisito adicional: registrar una passkey no la exige después
    de la contraseña. No tienen códigos de recuperación y perder el dispositivo podría bloquear
    la cuenta. Contraseña y TOTP siguen funcionando igual; las cuentas sin passkey no cambian.
    Usa TOTP con códigos de recuperación para *exigir* un segundo factor.
- Sesiones: duración de inactividad por defecto 12 h (`SESSION_LIFETIME_HOURS`), refrescada en cada petición. Se aplica un límite absoluto vía `SESSION_ABSOLUTE_HOURS` (por defecto `168` = 7 días) — superado ese tiempo, los usuarios son desconectados aunque sigan activos. Rotación opcional del identificador de sesión (`SESSION_ROLLING_HOURS`, por defecto `0` = deshabilitada) regenera el ID de sesión en ese intervalo. Sesiones fijadas a IP y User-Agent; `CHECK_PRIVATE_IP=no` relaja el control de IP solo en rangos privados. `ALWAYS_REMEMBER=yes` fuerza cookies persistentes.
- Recordarme: un inicio de sesión con «Recordarme» sin marcar (y `ALWAYS_REMEMBER=no`) recibe una cookie de sesión sin fecha de caducidad, que el navegador descarta al cerrarse; el usuario vuelve a iniciar sesión tras reiniciar el navegador. La duración del lado del servidor indicada arriba no cambia. Las sesiones almacenadas antes de una actualización y los inicios de sesión SSO de PRO conservan su cookie. El identificador de sesión se renueva una vez aceptado el código TOTP o la llave de seguridad.
- Un valor de `TOTP_ENCRYPTION_KEYS` que se rechaza (ninguna llave de 43 caracteres) se notifica en el log de la interfaz web. Un secreto de dos factores que las llaves actuales no pueden leer ya no bloquea los códigos de recuperación: inicie sesión con un código de recuperación y vuelva a registrar el segundo factor.
- Almacenamiento de sesiones: las sesiones residen en Redis cuando `USE_REDIS` es `yes` y Redis responde, y en un almacén de archivos local en caso contrario. Si Redis deja de responder o rechaza escrituras después de que la interfaz web haya arrancado, las sesiones afectadas pasan al almacén local de ese host y vuelven a Redis cuando se recupera, en lugar de hacer fallar cada petición hasta que se reinicien los workers. Con varias réplicas de la interfaz web, las demás dejan de ver una sesión que pasó a un almacén local y piden iniciar sesión. Un desalojo silencioso por parte de Redis no está cubierto. Una sesión revocada mientras Redis no está disponible sigue revocada: la marca también se guarda en el almacén local. Defina `UI_USE_REDIS=no` en el entorno de la interfaz web (en la instalación Linux, `/etc/bunkerweb/ui.env`) para mantener las sesiones de la interfaz web fuera de Redis solo en esa instancia; `USE_REDIS` sigue aplicándose a todo lo demás. Valor por defecto `yes`.
- Limitación de inicios de sesión: los inicios de sesión fallidos (contraseña, código TOTP o código de recuperación incorrectos) se cuentan por IP del cliente y por nombre de usuario en la base de datos, así que todos los workers y réplicas de la UI comparten la cuenta. `LOGIN_MAX_ATTEMPTS` fallos (por defecto `5`) en `LOGIN_WINDOW_MINUTES` minutos (por defecto `15`) bloquean esa IP, o ese nombre de usuario, hasta `LOGIN_LOCKOUT_MINUTES` minutos (por defecto `15`) después de su último fallo. Un intento bloqueado recibe un `429` con el mensaje genérico de credenciales inválidas y la espera, sin comprobar la contraseña. Un inicio de sesión completo borra la cuenta de ese nombre de usuario. Los nombres desconocidos también se cuentan, así que un bloqueo nunca revela si una cuenta existe; a cambio, cualquiera puede bloquear un nombre conocido fallando con él. La IP del cliente es la resuelta desde `X-Forwarded-*` mediante `PROXY_NUMBERS`: si los usuarios acceden a la UI directamente, sin proxy delante, define `PROXY_NUMBERS=0`; de lo contrario un cliente puede falsificar su IP y solo se mantiene el límite por nombre de usuario. `LOGIN_THROTTLE=no` desactiva la limitación. Con una base de datos de solo lectura los fallos no se pueden registrar, así que no aparece ningún bloqueo nuevo. Las entradas de la *contraseña actual* de la página de perfil (cambio de contraseña, gestión de 2FA y passkeys, cierre de las otras sesiones) alimentan los mismos contadores y obedecen el mismo bloqueo, así que una sesión robada no puede adivinar allí la contraseña. Una passkey o clave de seguridad es posesión, no un secreto adivinable: no se cuenta ni se bloquea, y un inicio de sesión con passkey borra el contador de su usuario. Estos ajustes se leen del entorno de la UI web. La limitación falla en modo cerrado: si la UI no alcanza el endpoint de limitación de la API, responde `503` sin comprobar la contraseña, en lugar de dejar pasar intentos sin contar. Si estás bloqueado, espera a que termine el bloqueo o define `LOGIN_THROTTLE=no` en el entorno de la UI (en la instalación Linux, `/etc/bunkerweb/ui.env`) y reiníciala. Los fallos se purgan cada vez que se registra uno nuevo; los que queden (por ejemplo tras desactivar la limitación) los elimina la tarea diaria `cleanup-expired-ui-sessions` pasado `DATABASE_MAX_SESSION_AGE_DAYS`.
- Ajusta `PROXY_NUMBERS` si varios proxies añaden `X-Forwarded-*`.

!!! tip "Contraseña de administrador pre-hasheada"
    `ADMIN_PASSWORD` acepta un **hash bcrypt** (`$2a$`/`$2b$`/`$2y$`) y lo almacena tal cual, manteniendo el texto plano fuera de tus archivos de entorno y secretos. Se omite la política de fortaleza (tú eres responsable de la contraseña de origen), pero se **rechaza** un factor de coste inferior a `10`; `10`–`11` registra una advertencia (se recomienda `12`+). Solo en creación por entorno y `OVERRIDE_ADMIN_CREDS`: el asistente y el perfil siguen requiriendo texto plano.

    Genera un hash:

    ```bash
    python3 -c "import bcrypt; print(bcrypt.hashpw(b'Str0ng&P@ss!', bcrypt.gensalt(rounds=13)).decode())"
    ```

!!! warning "Un hash incorrecto te bloquea"
    Usa un hash solo si conoces su texto plano. Un hash válido pero incorrecto en la primera creación no se puede revertir y un reinicio no lo arregla. Recupera con un `ADMIN_PASSWORD` distinto y `OVERRIDE_ADMIN_CREDS=yes`.

!!! warning "El 2FA desaparece al recrear el contenedor"
    Los secretos TOTP se guardan cifrados en la base de datos, pero las claves que los descifran viven **en disco**, no en la base de datos. En cada arranque la interfaz toma la primera fuente disponible: `/var/lib/bunkerweb/.totp_encryption_keys.json`, luego el antiguo `.totp_secrets.json`, y después `TOTP_ENCRYPTION_KEYS` (alias `TOTP_SECRETS`). Si ninguna sirve, genera un conjunto aleatorio nuevo, los secretos almacenados dejan de poder descifrarse, la inscripción del administrador se elimina de la base de datos y todos los usuarios deben inscribirse de nuevo.

    Reiniciar un contenedor es inofensivo. Lo que pierde las claves es perder el sistema de ficheros del contenedor: `docker compose down` y luego `up`, una recreación tras cambiar la imagen o el entorno, `docker rm`, o un pod nuevo. Basta con montar un volumen persistente en `/data` en el contenedor `bw-ui`, y todos los ejemplos de esta página lo hacen — `/var/lib/bunkerweb` es un enlace simbólico a `/data/lib` en la imagen — lo que deja `TOTP_ENCRYPTION_KEYS` como opcional.

    Defina la variable usted mismo solo si ese volumen no puede persistirse, o para controlar la rotación. Si lo hace, atienda a la longitud: un marcador como `changeme` **no** es una clave válida — las claves tienen 43 caracteres, tal como las produce `generate_secret()` de `passlib`. Un valor inválido se descarta y se sustituye por una clave aleatoria y, a diferencia de una variable sin definir, además impide que se restablezca la inscripción del administrador, de modo que el 2FA queda inutilizable hasta que se borre manualmente. La rotación es posible con un mapa JSON: conserve las claves antiguas junto a la nueva y las inscripciones existentes seguirán siendo válidas.

## Fuentes de configuración y prioridad

1. Variables de entorno (incl. `environment:` de Docker/Compose)
2. Secrets en `/run/secrets/<VAR>` (Docker)
3. Archivo env `/etc/bunkerweb/ui.env` (paquetes Linux)
4. Valores por defecto integrados

## Borradores en el editor RAW

El editor RAW marca cada línea rechazada (una clave que no es un ajuste, una línea sin `=`, o una clave que aparece dos veces) con una fila teñida y una marca roja en el margen, las lista debajo del editor con un enlace de salto a cada línea, y convierte el botón Guardar en una negativa que las nombra. El cuadro de búsqueda cuenta las coincidencias (`2 / 7`). El editor RAW de un servicio o de los ajustes globales puede conservar un ajuste como **borrador**: el valor se guarda pero no se aplica, y el valor efectivo sigue siendo el heredado (global), el de la plantilla o el predeterminado. Coloque el cursor al inicio de una línea `KEY=value` y pulse `#` para alternar el estado de borrador, o `Backspace` en una línea en borrador para activarla, y guarde. Las líneas en borrador se resaltan y conservan su valor entre guardados, de modo que un cambio puede prepararse y activarse más tarde en un solo guardado; eliminar una línea en borrador elimina el borrador. Los demás editores muestran el valor efectivo de un ajuste en borrador y no tocan el borrador. Un ajuste que no se puede editar desde la UI (gestionado por autoconf, o un valor predeterminado de plugin que no puede sobrescribirse) no puede cambiar de estado de borrador, y los ajustes estructurales (`SERVER_NAME`, `MULTISITE`, `USE_TEMPLATE`) nunca pueden ser borradores. Esto es independiente de poner todo el servicio en borrador.

Los borradores creados con 1.6.15 siguen siendo borradores tras la actualización. Si los borradores no se pueden leer desde la API, la página RAW se niega a abrirse en lugar de mostrar los valores efectivos. La API expone el mismo estado: `PUT /global_settings/config` acepta un mapa `draft_settings` (`true` pone una clave en borrador, `false` la activa, `null` elimina el borrador), y `GET /global_settings` y `GET /services/{service}` devuelven los borradores con su valor almacenado solo cuando se piden con `with_setting_drafts=true`.

## Referencia de configuración

### Tiempo de ejecución y zona horaria

| Ajuste | Descripción                                            | Valores aceptados                      | Predeterminado                              |
| ------ | ------------------------------------------------------ | -------------------------------------- | ------------------------------------------- |
| `TZ`   | Zona horaria para logs de la UI y acciones programadas | Nombre TZ (ej. `UTC`, `Europe/Madrid`) | sin definir (normalmente UTC en contenedor) |

### Listener y TLS

| Ajuste                              | Descripción                               | Valores aceptados                    | Predeterminado                                        |
| ----------------------------------- | ----------------------------------------- | ------------------------------------ | ----------------------------------------------------- |
| `UI_LISTEN_ADDR`                    | Dirección de escucha de la UI             | IP o hostname                        | `0.0.0.0` (Docker) / `127.0.0.1` (paquete)            |
| `UI_LISTEN_PORT`                    | Puerto de escucha de la UI                | Entero                               | `7000`                                                |
| `LISTEN_ADDR`, `LISTEN_PORT`        | Alternativas si faltan vars de UI         | IP/hostname, entero                  | `0.0.0.0`, `7000`                                     |
| `UI_SSL_ENABLED`                    | Habilitar TLS en el contenedor UI         | `yes` o `no`                         | `no`                                                  |
| `UI_SSL_CERTFILE`, `UI_SSL_KEYFILE` | Rutas de cert/clave PEM con TLS           | Rutas de archivo                     | sin definir                                           |
| `UI_SSL_CA_CERTS`                   | CA/cadena opcional                        | Ruta de archivo                      | sin definir                                           |
| `UI_FORWARDED_ALLOW_IPS`            | Proxies de confianza para `X-Forwarded-*` | IPs/CIDRs separados por espacio/coma | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `UI_PROXY_ALLOW_IPS`                | Proxies de confianza para protocolo PROXY | IPs/CIDRs separados por espacio/coma | `FORWARDED_ALLOW_IPS`                                 |

### Auth, sesiones y cookies

| Ajuste                                      | Descripción                                                                                                            | Valores aceptados       | Predeterminado            |
| ------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- | ----------------------- | ------------------------- |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD`          | Inicializar cuenta admin (política de contraseña; `ADMIN_PASSWORD` también acepta un hash bcrypt, almacenado tal cual) | Cadenas / hash bcrypt   | sin definir               |
| `OVERRIDE_ADMIN_CREDS`                      | Forzar actualización de credenciales admin desde env                                                                   | `yes` o `no`            | `no`                      |
| `FLASK_SECRET`                              | Secreto de firma de sesión (persistido en `/var/lib/bunkerweb/.flask_secret`)                                          | Cadena hex/base64/opaca | generado automáticamente  |
| `TOTP_ENCRYPTION_KEYS` (`TOTP_SECRETS`)     | Claves para cifrar TOTP (espacio o JSON)                                                                               | Cadenas / JSON          | generadas si faltan       |
| `BISCUIT_PUBLIC_KEY`, `BISCUIT_PRIVATE_KEY` | Claves Biscuit (hex) para tokens de UI                                                                                 | Cadenas hex             | autogeneradas y guardadas |
| `SESSION_LIFETIME_HOURS`                    | Duración de inactividad de sesión (TTL deslizante, refrescada por petición)                                            | Número (horas)          | `12`                      |
| `SESSION_ABSOLUTE_HOURS`                    | Límite absoluto de sesión independiente de la actividad                                                                | Número (horas)          | `168`                     |
| `SESSION_ROLLING_HOURS`                     | Intervalo de rotación del ID de sesión (`0` deshabilita la rotación)                                                   | Número (horas)          | `0`                       |
| `ALWAYS_REMEMBER`                           | Activar siempre “Recordarme”                                                                                          | `yes` o `no`            | `no`                      |
| `CHECK_PRIVATE_IP`                          | Ligar sesión a IP (relaja en redes privadas con `no`)                                                                  | `yes` o `no`            | `yes`                     |
| `UI_USE_REDIS` | Mantener las sesiones de la interfaz web fuera de Redis solo en esta instancia (`USE_REDIS` sigue aplicándose a todo lo demás) | `yes` o `no` | `yes` |
| `PROXY_NUMBERS`                             | Saltos de proxy confiables para `X-Forwarded-*`                                                                        | Entero                  | `1`                       |
| `LOGIN_THROTTLE` | Contar los inicios de sesión fallidos y bloquear una IP o un usuario que falla demasiado | `yes` o `no` | `yes` |
| `LOGIN_MAX_ATTEMPTS` | Fallos dentro de la ventana que bloquean una IP o un usuario | Entero | `5` |
| `LOGIN_WINDOW_MINUTES` | Ventana en la que se cuentan los fallos | Entero (minutos) | `15` |
| `LOGIN_LOCKOUT_MINUTES` | Duración del bloqueo, contada desde el último fallo | Entero (minutos) | `15` |
| `UI_WEBAUTHN_RP_ID` | Identificador de parte confiable WebAuthn (dominio sin esquema ni puerto). Por defecto, la única entrada no comodín de `UI_ALLOWED_HOSTS`. | Nombre de dominio | derivado; si no, deshabilitado |
| `UI_WEBAUTHN_ORIGINS` | Orígenes exactos aceptados durante la operación. | URLs separadas por espacios/comas | `https://<RP ID>` |

!!! warning "El RP ID forma parte del límite de seguridad"
    Las credenciales WebAuthn están vinculadas criptográficamente al RP ID. Nunca se deduce de
    `Host`, controlable por un atacante. Se usa `UI_WEBAUTHN_RP_ID`; en su ausencia, la única
    entrada de `UI_ALLOWED_HOSTS` si no es comodín (sin `:port`); si no hay ninguna válida, las
    passkeys quedan desactivadas y la interfaz registra el motivo al arrancar.

    **Cambiar el dominio de la interfaz invalida todas las passkeys registradas.** Los usuarios
    deben registrar otras en el nuevo dominio; no se pueden migrar porque el autenticador incorpora
    el RP ID. Conserva TOTP o contraseña como alternativa antes de cambiar el dominio. Estas
    operaciones requieren HTTPS, salvo `localhost` (por eso funciona `http://localhost:7000` en desarrollo).

### Gestor de certificados {#certificate-manager}

| Ajuste | Descripción | Valores aceptados | Predeterminado |
| ------ | ----------- | ----------------- | -------------- |
| `CERTIFICATE_ENCRYPTION_KEYS` | Anillo de claves AES-256-GCM para las claves privadas almacenadas. | Objeto JSON de IDs a claves de 32 bytes en base64 | sin definir |
| `CERTIFICATE_ENCRYPTION_ACTIVE_KEY` | ID de clave para nuevas claves privadas importadas o generadas. | Clave presente en el anillo | sin definir |

Ambas variables son necesarias para crear, importar y renovar certificados autofirmados. Conserva
los IDs antiguos mientras haya certificados que los usen y proporciona el mismo anillo a todos
los procesos API y worker que gestionen certificados. Los endpoints de descarga nunca exponen claves privadas.

La API concentra en `/certificates` el inventario: listado, metadatos, asignaciones, eliminación de
certificados no gestionados y descargas públicas. El ciclo de vida depende del proveedor:
`/selfsigned/certificates` crea y renueva autofirmados, `/customcert/certificates/upload` importa
PEM y `/letsencrypt/certificates` programa ACME y expone la consulta de estados huérfanos. Así los
proveedores siguen siendo extensibles y la interfaz no evita la API.

Las asignaciones del gestor organizan el inventario; no sustituyen los ajustes de Let's Encrypt o
certificados personalizados por servicio que controlan el TLS activo. Los registros Let's Encrypt
se sincronizan desde la caché certbot. La eliminación gestionada por el proveedor no está disponible
hasta que el worker pueda confirmar y reintentar operaciones específicas de caché de forma duradera:
eliminar el estado ACME todavía no elimina automáticamente su registro del inventario.

### Logging

| Ajuste                          | Descripción                                                 | Valores aceptados                               | Predeterminado                              |
| ------------------------------- | ----------------------------------------------------------- | ----------------------------------------------- | ------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Nivel base / override                                       | `debug`, `info`, `warning`, `error`, `critical` | `info`                                      |
| `LOG_TYPES`                     | Destinos                                                    | `stderr`/`file`/`syslog` separados por espacio  | `stderr`                                    |
| `LOG_FILE_PATH`                 | Ruta para logs a archivo (`file` o `CAPTURE_OUTPUT=yes`)    | Ruta de archivo                                 | `/var/log/bunkerweb/ui.log` si file/capture |
| `CAPTURE_OUTPUT`                | Enviar stdout/stderr de Gunicorn a handlers                 | `yes` o `no`                                    | `no`                                        |
| `LOG_SYSLOG_ADDRESS`            | Destino syslog (`udp://host:514`, `tcp://host:514`, socket) | Host:puerto / URL / socket                      | sin definir                                 |
| `LOG_SYSLOG_TAG`                | Tag/ident syslog                                            | Cadena                                          | `bw-ui`                                     |

### Runtime misceláneo

| Ajuste                          | Descripción                                                                   | Valores aceptados                           | Predeterminado                                        |
| ------------------------------- | ----------------------------------------------------------------------------- | ------------------------------------------- | ----------------------------------------------------- |
| `MAX_WORKERS`, `MAX_THREADS`    | Workers/hilos de Gunicorn                                                     | Entero                                      | `cpu_count()-1` (mín 1), `workers*2`                  |
| `MAX_REQUESTS`                  | Solicitudes antes de reciclar el worker Gunicorn (previene exceso de memoria); espera mientras se aplica un cambio | Entero                                      | `1000`                                                |
| `ENABLE_HEALTHCHECK`            | Exponer `GET /healthcheck`                                                    | `yes` o `no`                                | `no`                                                  |
| `FORWARDED_ALLOW_IPS`           | Alias para lista de proxies                                                   | IPs/CIDRs                                   | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `PROXY_ALLOW_IPS`               | Alias para lista de PROXY                                                     | IPs/CIDRs                                   | `FORWARDED_ALLOW_IPS`                                 |
| `DISABLE_CONFIGURATION_TESTING` | Saltar reloads de prueba al aplicar config                                    | `yes` o `no`                                | `no`                                                  |
| `IGNORE_REGEX_CHECK`            | Omitir validación regex de ajustes                                            | `yes` o `no`                                | `no`                                                  |
| `MAX_CONTENT_LENGTH`            | Tamaño máximo de subida (Flask `MAX_CONTENT_LENGTH`)                          | Tamaño con unidad (`50M`, `1G`, `52428800`) | `50MB`                                                |

La interfaz web comprime sus recursos estáticos (CSS, JavaScript, JSON, SVG, fuentes) y sus respuestas JSON de más de 1 KiB con Brotli o gzip, según lo que acepte el navegador. Nunca comprime las páginas HTML: contienen el token CSRF y reflejan valores de la petición, lo que las expondría a ataques del tipo BREACH. La API comprime con gzip, de la misma forma, sus respuestas JSON de más de 1 KiB. Cuando BunkerWeb está delante de la interfaz, sus propios ajustes `USE_GZIP` y `USE_BROTLI` siguen decidiendo qué comprime para ese servicio.

## Acceso a logs

La UI lee logs de NGINX/servicios desde `/var/log/bunkerweb`. Alimenta ese directorio con un demonio syslog o un volumen:

- El UID/GID del contenedor es 101. En el host hazlos legibles: `chown root:101 bw-logs && chmod 770 bw-logs` (ajusta para rootless).
- Envía access/error logs de BunkerWeb vía `ACCESS_LOG` / `ERROR_LOG` al sidecar syslog; logs de componentes con `LOG_TYPES=syslog`.

Ejemplo de `syslog-ng.conf` para escribir logs por programa:

```conf
@version: 4.10
source s_net { udp(ip("0.0.0.0")); };
template t_imp { template("$MSG\n"); template_escape(no); };
destination d_dyna_file {
  file("/var/log/bunkerweb/${PROGRAM}.log"
       template(t_imp) owner("101") group("101")
       dir_owner("root") dir_group("101")
       perm(0440) dir_perm(0770) create_dirs(yes));
};
log { source(s_net); destination(d_dyna_file); };
```

## Capacidades

- Panel para solicitudes, bloqueos, caché y jobs; reinicio/recarga de instancias.
- Crear/actualizar/eliminar servicios y ajustes globales con validación contra esquemas de plugins.
- Subir y gestionar configs personalizadas (NGINX/ModSecurity) y plugins (externos o PRO).
- Ver logs, buscar reportes e inspeccionar artefactos de caché.
- Gestionar usuarios de UI, roles, sesiones y TOTP con códigos de recuperación.
- Actualizar a BunkerWeb PRO y ver estado de licencia en la página dedicada.

### La entrada del servidor predeterminado {#the-default-server-entry}

Con `MULTISITE=yes`, la lista de servicios muestra arriba una entrada fijada **Servidor por defecto** con una explicación.
Es `default-server`, que responde a peticiones sin servicio coincidente: hostname desconocido, IP
directa o un `Host` no servido. La entrada reservada no existe en modo de sitio único.

Permite configurar certificado, TLS, cabeceras, páginas de error y lista blanca. No ofrece proxy
inverso, gRPC, redirecciones, sesiones, antibot, mTLS, CORS ni autenticación HTTP básica: no tiene
hostname que enrutar ni identidad de servicio a la que vincularlos. Tampoco permite eliminar,
clonar o convertir; es permanente y nunca cuenta para la cuota PRO.

### Creación de un servicio

**Servicios → Nuevo servicio** abre una página de cuatro pasos en lugar de un cuadro de diálogo: **Servicio** (nombres de servidor, un pool upstream existente y las redirecciones que se asocian), **Plantillas** (las capas de plantilla, añadidas desde una lista con búsqueda, reordenadas y eliminadas; no se aplica ninguna que no esté en la lista, y **Usar Seguridad media** añade la plantilla `medium` con un clic), **Certificado** (ninguno, uno existente, una solicitud automática de Let's Encrypt o ZeroSSL, o un par PEM subido) y **Revisión**. El servicio siempre se crea como **borrador**: no recibe tráfico hasta que lo pones en línea desde su página. Un nombre ya usado por un servicio (borradores incluidos) o por un alias se rechaza antes de crear nada. El enlace **Usar plantilla** de la página Plantillas abre la página con esa plantilla como primera capa. **Importar servicios** sigue abriendo el cuadro de importación de la lista de Servicios, y `/services/new?clone=<service>` sigue abriendo el formulario de ajustes de un clon.

La página crea el servicio y después asocia el upstream, las redirecciones y el certificado uno tras otro, y escribe `USE_TEMPLATE` al final. Si la configuración cambió mientras tanto, o el nombre se rechaza, no se crea nada y la página conserva lo que escribiste. Si falla un paso posterior a la creación, el borrador se conserva y la página indica qué pasos se hicieron, cuáles fallaron con el mensaje de la API y cuáles se omitieron, con un enlace a la pestaña que termina el trabajo. Un servicio cuyas plantillas definen pasos se abre en modo **Fácil**, cualquier otro en **Componer**.

### Página del servicio

La página del servicio tiene tres modos, uno junto al otro: **Fácil**, **Componer** (el predeterminado) y **Sin procesar**.

- **Fácil** muestra los pasos de las plantillas del servicio de uno en uno (un selector nativo elige la plantilla cuando hay varias). Cada campo indica de dónde procede su valor (`Definido por <template>`, `Sobrescribe`, `Sobrescrito por`, `Valor predeterminado del plugin`). Cuando la última capa de plantilla se impone a una anterior, el valor mostrado es el de la última capa. Un valor que cambias se guarda como un ajuste de servicio normal, se muestra como **Sobrescrito** con el valor de la plantilla debajo, y **Restablecer al de la plantilla** elimina la sobrescritura en el siguiente guardado. Fácil no se ofrece para un servicio sin plantilla o cuyas plantillas no tienen pasos, ni en un servicio nuevo ni en el servidor predeterminado. Las configuraciones personalizadas y los ajustes de tipo archivo de un paso no se pueden editar en Fácil: usa la página Configuraciones o el modo Componer.
- La cabecera alterna el servicio entre **Bloquear** y **Detectar** (`SECURITY_MODE`) tras una confirmación. El botón guarda todo el formulario de Componer, de modo que cualquier otro cambio sin guardar de la página se guarda con él. Se deshabilita indicando el motivo cuando `SECURITY_MODE` pertenece a otro método, y se oculta para una cuenta de solo lectura y para el servidor predeterminado. Un selector con búsqueda en la cabecera salta a otro servicio; los borradores aparecen marcados.
- La pestaña **Plantilla** lista las capas de `USE_TEMPLATE` en orden. Arrastra una capa por su asa (o usa los botones de subir y bajar) para reordenarla, y abre sus detalles para ver su número de ajustes, qué capas posteriores la sobrescriben y a qué capas anteriores se impone. La pestaña **Orden de ejecución** reordena de la misma forma los plugins ordenados.
- La pestaña **Recursos asociados** se abre en **Todos**, una sola tabla con cada upstream, redirección y certificado asociado, con un botón **Desconectar** por fila. Una vista **Plugins** lista los plugins habilitados; desconectar uno pide confirmación, lo desactiva y guarda el formulario de Componer. Las filas de upstream abren un cuadro de diálogo con la dirección, el peso y el rol de cada servidor. Con más de ocho redirecciones, la pestaña añade un cuadro de búsqueda, un filtro de estado, un paginador (10 por página) y selección múltiple con **Separar seleccionados**; la desconexión múltiple ejecuta una llamada a la API por redirección y se detiene en la primera negativa, conservando las desconexiones anteriores.

El panel de plugins de Componer lista, por plugin, cuántos ajustes define el servicio o la configuración global: la página del servicio añade la plantilla ganadora (la última capa de `USE_TEMPLATE` que define el plugin, con `+N` cuando varias lo hacen), y la página global el número de servicios que sobrescriben el plugin (Activo, Sobrescrito o Heredado, y *Solo global* para un plugin sin ajuste multisitio).

Un guardado se rechaza con un mensaje y no guarda nada (la API responde `409`) cuando otro guardado llega entre el momento en que la solicitud lee el token de configuración y el momento en que guarda: repítelo. Una página abierta antes del otro guardado no se rechaza por ese motivo. Esto abarca el formulario del servicio, la conversión múltiple y la eliminación múltiple.

### Modo del servicio {#service-mode}

Un servicio es `standard` o `redirect_only`. Un servicio redirect-only no hace nada más que
redirigir — no lleva proxy inverso, ni servicio de archivos, ni configuración NGINX
personalizada, ni plantilla, ni upstream o workflow adjunto — y dejará de contar para la cuota
PRO en cuanto se active la facturación redirect-only. En todo lo demás sigue siendo un servicio
normal: conserva su propia página, sus métricas y su lugar en la lista de servicios.

La declaración es explícita. Nunca se infiere de los ajustes de redirección, y se hace desde la
tarjeta **Modo del servicio** en la página de ajustes del servicio, no desde el formulario de
ajustes. Si el servicio todavía tiene algo que un servicio redirect-only no puede tener — o le
falta algo que debe tener, como un destino `REDIRECT_TO`, o `SERVE_FILES` puesto explícitamente
en `no`, ya que por defecto vale `yes` —, la tarjeta lista cada motivo y la acción permanece
deshabilitada hasta que desaparecen. La tarjeta no
aparece en un servicio en borrador — un borrador nunca cuenta de ningún modo — aunque la
conversión por la API sigue funcionando para él.

La lista de servicios marca cada servicio que calificaría, para encontrar el ahorro sin abrir
cada página.

### Registro de instancias {#instance-enrollment}

Una instancia mostrada en la página **Instancias** puede recibir su propia credencial del plano de control en lugar de compartir el `API_TOKEN` global. El botón de llave de la fila emite un código de registro de un solo uso, mostrado una vez, que la instancia canjea al arrancar mediante `INSTANCE_ENROLLMENT_CODE`; a partir de entonces solo responde a la credencial que el plano de control acuñó para ella. La mecánica completa, incluidos los endpoints de la API y la diferencia entre `manual` y `autoconf`, está en la [referencia de la API](api.md#enrollment-an-alternative-to-setting-credential-by-hand).

El registro funciona para una fila creada desde la UI o la API, y para una fila declarada mediante el entorno (`BUNKERWEB_INSTANCES` / `BUNKERWEB_INSTANCE_*`) — la forma predeterminada de un despliegue Docker o Linux. **No** funciona para una fila descubierta por autoconf: esa fila se vuelve a obtener de un orquestador activo en cada reconciliación, lo que devolvería el token del entorno por encima de una credencial acuñada, así que los botones de registrar, rotar y revocar están deshabilitados en ella.

Una instancia que declara su propio `BUNKERWEB_INSTANCE_API_TOKEN_<n>` muestra el mismo chip **Inscrita** que una registrada mediante código, porque la página interpreta "tiene una credencial por instancia" y un token declarado se almacena como tal. Los botones no son peligrosos ahí, pero son casi inútiles: el siguiente guardado de configuración del scheduler vuelve a tomar el token declarado, lo que sobrescribe una credencial acuñada y levanta una revocación de todas formas. Elige una u otra opción para una instancia dada — regístrala o declara un token para ella, no ambas cosas.

!!! warning "Dele a la instancia un volumen persistente"
    La credencial vive en `/var/lib/bunkerweb`, que la imagen Docker enlaza simbólicamente a `/data`. Un contenedor recreado **sin** volumen para `/data` pierde la credencial y el marcador que de otro modo detectaría la pérdida: vuelve como una instancia nueva, no registrada, mientras el plano de control sigue creyendo que está registrada, y cada envío de configuración hacia ella se rechaza sin explicar por qué. Con un volumen montado, la instancia detecta la pérdida por sí misma y **se niega a arrancar**, indicando la causa y la solución. Los paquetes Linux ya persisten `/var/lib/bunkerweb`, así que esto es una salvedad exclusiva de contenedores — ver los archivos compose en la [guía de inicio rápido](quickstart-guide.md) y en `misc/integrations/`, que montan todos uno.

!!! note "Una fila `manual` sigue sin poder eliminarse desde aquí"
    Registrar, rotar o revocar una fila declarada en el entorno funciona desde esta página, pero eliminarla no — el siguiente guardado de configuración la vuelve a crear a partir de `BUNKERWEB_INSTANCES` / `BUNKERWEB_INSTANCE_*`. En su lugar, quite el hostname del entorno, lo que también elimina su registro.

### Grupos de recursos {#resource-groups}

En **Configurar → Grupos de recursos** mantén listas reutilizables de IP/CIDR, países, ASN, sufijos
DNS inversos, patrones de User-Agent y URI. Cada entrada tiene un tipo y un comentario opcional.
El editor trabaja tipo por tipo: cada tipo es una tarjeta con su propio campo de valores (separa los valores con una coma, un punto y coma, un tabulador o un salto de línea, o importa un archivo `.txt` o `.csv`), cada valor es un chip con un botón para quitarlo, y **Añadir un tipo** añade una tarjeta. Un valor que el servidor rechazaría se nombra en la tarjeta y nunca se añade, y un grupo necesita al menos un valor para poder guardarse. Un comentario ya almacenado en un valor se conserva (se muestra en el chip), pero no se puede editar desde la tarjeta. Puedes clonar grupos, exportarlos en JSON y consultar todas sus referencias antes de cambiarlos.

Usa `@alias` en un ajuste compatible, por ejemplo `@office 203.0.113.5`. Las listas de Whitelist,
Blacklist, Greylist, Real IP, DNSBL y Antibot admiten referencias. El token se conserva en la base
y se expande al generar la configuración según el tipo del ajuste: modificar el grupo actualiza
todos sus consumidores en el siguiente envío. Los workflows seleccionan grupos por ID estable.

El alias tiene entre 1 y 64 letras, cifras, guiones o guiones bajos. `@EU`, `@G7` y `@SCHENGEN`
están reservados. Se rechazan grupos inexistentes o sin entradas del tipo requerido y no se puede
eliminar un grupo mientras lo use un ajuste o workflow.

#### Grupos de recursos integrados

| ID | Tipo | Propósito |
| --- | --- | --- |
| `ai-search-crawlers` | `user_agent` | Tokens User-Agent declarados para crawlers que indexan contenido para búsquedas asistidas por IA; los tokens se pueden falsificar. |
| `ai-training-crawlers` | `user_agent` | Tokens User-Agent declarados para crawlers que recopilan contenido para entrenar modelos de IA o crear conjuntos de datos reutilizables; los tokens se pueden falsificar. |
| `ai-user-fetchers` | `user_agent` | Tokens User-Agent declarados para servicios de IA que obtienen contenido a petición del usuario; los tokens se pueden falsificar. |
| `good-bots` | `rdns` / `asn` | Crawlers legítimos identificados mediante sufijos DNS inversos y el ASN del crawler. |
| `private-ranges` | `ip` | Rangos IP privados, de loopback y de enlace local para redes no públicas. |

### Servidores de origen {#upstreams}

En **Configurar → Servidores de origen** mantén pools reutilizables HTTP, gRPC o stream y adjúntalos a varios
servicios. Cada pool tiene nombre, protocolo (`http`, `grpc`, `stream`), método de balanceo
(`round_robin`, `least_conn`, `ip_hash`), hasta 64 servidores con peso, max-fails, fail-timeout y
rol primary/backup/down, un número opcional de conexiones keepalive y `backend_ssl`. La asociación
registra la ruta del proxy inverso (`/` por defecto); un pool admite hasta 100 servicios.

Un servidor se introduce como **dirección** y **puerto** en dos campos (una dirección IPv6 entre corchetes, como `[2001:db8::1]`, conserva sus corchetes, y un puerto va de 1 a 65535 o queda vacío). El protocolo se elige en un selector de cinco opciones: HTTP, HTTPS, gRPC, gRPCs y Stream (TCP/UDP). HTTPS y gRPCs son los protocolos HTTP y gRPC con TLS hacia el backend, de modo que TLS sigue al protocolo y no hay un interruptor aparte.

La página usa `GET /upstreams`, `POST /upstreams`, `PATCH /upstreams/{id}`, `DELETE /upstreams/{id}`
y `POST/DELETE /upstreams/{id}/attachments[/{service}]` para listar, crear, editar, eliminar y asociar o separar.

### Plantillas {#templates}

En **Configurar → Plantillas** puedes explorar, crear y gestionar plantillas reutilizables: ajustes,
pasos ordenados y configuraciones personalizadas que un servicio adopta mediante `USE_TEMPLATE`.
La galería muestra cuántos servicios, incluidos borradores, usan cada plantilla y sus funciones.
El editor usa el mismo catálogo de ajustes multisitio que los servicios y permite empezar desde
cero o clonar una plantilla. La pestaña **Disponible** ofrece plantillas preparadas de la comunidad.
Instalarlas requiere `admin`, no basta con `write`: pueden contener configuración NGINX guardada
sin validar el contenido. Los ajustes siempre se verifican contra la tabla de ajustes de esta
versión; una plantilla que nombre un ajuste desconocido se rechaza.

El editor tiene los campos **ID de Plantilla** y **Nombre** sobre sus pestañas (**Ajustes**, **Configuraciones personalizadas**, **Pasos**, **Revisión**). La pestaña Ajustes tiene una barra lateral de plugins con el número de ajustes por plugin, un cuadro de adición rápida de un ajuste, **Quitar valores predeterminados** y **Restablecer todo**. La pestaña Pasos tiene deshacer, un cuadro de búsqueda, un bloque **En ningún paso** con asignación múltiple, y un selector de paso en cada fila de ajuste. Los problemas se listan en un banner antes de guardar, cada uno con un enlace a su campo. La pestaña Revisión puede mostrar una vista previa de solo lectura en **Modo Fácil** de la plantilla. Mientras editas, el editor guarda un borrador en el navegador cada 10 segundos y ofrece restaurarlo o descartarlo cuando reabres la página; el borrador conserva solo la estructura (ID, nombre, claves y valores de los ajustes, pasos, el tipo y el nombre de cada configuración), nunca el cuerpo de una configuración ni el valor de un ajuste de contraseña, token, secreto o clave. Una restauración recupera esos datos de la página guardada cuando la plantilla sigue coincidiendo, y avisa de que están vacíos en caso contrario. No hay campo de descripción: las plantillas no tienen columna de descripción.

Desde 1.7, `USE_TEMPLATE` acepta varias plantillas por servicio, aplicadas en orden; ante un
conflicto gana la última. Esta página permite crear esos bloques reutilizables.

Cualquier plantilla — creada en la UI, o una copia de una plantilla propiedad de un plugin o del catálogo — puede exportarse a un archivo JSON `bunkerweb-template/1` y volver a importarse, desde las acciones Exportar/Importar de la galería o mediante `GET /templates/{id}/export` y `POST /templates/import` en la API. Una importación siempre aterriza como una plantilla UI normal, sin importar la propiedad original de la plantilla exportada; importar sobre un id existente necesita una confirmación explícita de «reemplazar» y solo reemplaza una plantilla propiedad de la UI. Una vez instalada una plantilla del catálogo, la galería muestra una acción **Actualizar** en cuanto la copia del catálogo difiere de la instalada — previsualiza lo que cambió (ajustes, pasos y configuraciones) antes de aplicarlo, con la misma cadencia de actualización del catálogo que usa la página Plugins.

### Plugins

La página **Plugins** lista los plugins instalados y los disponibles. Su menú **Subir** tiene **Desde un archivo**, que abre el cuadro de subida (`.zip`, `.tar.gz` o `.tar.xz`), y **Desde una URL**, que aparece atenuado porque la instalación desde una URL no está disponible. **Explorar el marketplace**, visible cuando el catálogo es accesible, se desplaza hasta la cuadrícula del catálogo. Los archivos subidos esperan en una carpeta que pertenece a tu inicio de sesión hasta que confirmes con **Añadir plugins**: otro administrador que abra la página, o tú al abrir la página de un plugin, ya no los vacía, y un archivo dejado por una versión anterior en la antigua carpeta compartida debe subirse de nuevo. Un plugin se empaqueta con el ID declarado en su `plugin.json`, sea cual sea el nombre del archivo.

**Configurar → Uso de plugins** (`/plugin-usage`) responde a «quién usa este plugin»: elige un plugin en la lista y lee la pestaña **Servicios** (una fila por servicio, con filtros *Sobrescritos*, *Activación propia* y *Desactivados*, ordenación y paginación de 10, 25, 50 o 100 filas) o la pestaña **Global**. Un servicio cuenta como sobrescritor cuando guardó su propio valor para un ajuste del plugin; un valor que viene de una plantilla no es una sobrescritura. El engranaje de la fila abre los ajustes del plugin de ese servicio. La página solo lee: no cambia nada. Un plugin sin ajuste de activación es *Siempre activo*, y un plugin con solo ajustes globales muestra *Global*.

### Gestión de la caché web {#web-cache-management}

**Caché web** gestiona la caché NGINX del proxy inverso. Muestra el estado de informe de cada
instancia, entradas y tamaño en disco, servicios con `USE_PROXY_CACHE` efectivo y contadores
`HIT`, `MISS`, `BYPASS` y `STALE` cuando Metrics los proporciona.

Puedes purgar una URL HTTP(S) absoluta o toda la caché. Para una URL se reconstruye el
`PROXY_CACHE_KEY` exacto; proporciona la plantilla personalizada del servicio si difiere de la
predeterminada. La API admite hasta 100 URLs por petición.

!!! warning "Una purga completa afecta a todos los servicios con caché"
    `scope: "all"` vacía la zona compartida `proxycache` en cada instancia accesible. No se limita
    a un servicio ni recarga NGINX. Una instancia inaccesible se omite sin encolar trabajo:
    comprueba el resultado por instancia antes de dar por terminada la purga de toda la flota.

### Panel de inicio

La página **Inicio** es la página de aterrizaje tras iniciar sesión. Su cabecera incluye un botón **Actualizar**, un selector de rango de fechas (los últimos 7 días por defecto) que controla el indicador de tendencia y la línea temporal de peticiones bloqueadas, y un enlace **Obtener asistencia**.

- **Banda de estado**: el plan (Gratis o PRO, con la fecha de renovación y el número de servicios licenciados en PRO), la tarjeta **RAM del Sistema** y la proporción de peticiones bloqueadas en los últimos 7 días, con una tendencia respecto al periodo anterior del rango seleccionado.
- Tarjetas de **Instancias**, **Servicios**, **Servidores de origen** y **Certificados**: instancias activas, caídas y cargando (una instancia en `failover` cuenta como caída), servicios en línea y en borrador, número de pools upstream, y certificados caducados o que caducan en 30 días.
- Mini-tarjetas **Bloqueos activos**, **IP Únicas Bloqueadas**, **Tareas programadas** y **Solicitudes Totales**. El recuento de bloqueos proviene de la base de datos, por lo que no cae a cero tras reiniciar una instancia. Aparece un banner rojo sobre la página cuando un trabajo falló en su última ejecución.
- Gráficos: peticiones bloqueadas en el rango seleccionado, distribución de estados HTTP, las 10 IPs más bloqueadas, los principales motivos de informe, un mapa mundial de peticiones bloqueadas por país (con un enlace al [Mapa de amenazas](#threatmap) en vivo), peticiones bloqueadas a lo largo del tiempo, y el feed de noticias de BunkerWeb. Los agregados pesados se cargan después de mostrarse la página, de modo que un backend de métricas lento retrasa los gráficos, no la página.

La tarjeta **RAM del Sistema** lee el límite de memoria del contenedor en el que se ejecuta la UI web cuando hay uno definido, y la memoria del host en caso contrario. La caché de páginas reclamable no se cuenta como usada, igual que hace `docker stats`. Su color depende únicamente del porcentaje usado:

| Usado    | Color   |
| -------- | ------- |
| < 70 %   | verde   |
| 70-85 %  | neutro  |
| 85-95 %  | aviso   |
| >= 95 %  | peligro |

Las tarjetas de gráficos (excepto las IPs más bloqueadas) y la tarjeta de noticias pueden ocultarse desde su propio menú. La elección se guarda por cuenta, por lo que te sigue entre navegadores, y un botón **Restaurar tarjetas ocultas** aparece en la cabecera solo mientras al menos una tarjeta esté oculta.

### Bloqueos

La página **Bloqueos** lista todos los bloqueos activos. La lista se lee de la base de datos, la fuente de verdad descrita en [Persistencia de bloqueos e informes](advanced.md#persistence-of-bans-and-reports): un bloqueo añadido aquí, desde la API, `bwcli` o una decisión automática se guarda primero y luego se envía a las instancias, y el trabajo `sync-bans` reconcilia las instancias con la base de datos cada minuto.

- La página tiene dos pestañas. **Bloqueos activos** muestra los contadores (**Bloqueos activos**, **Caducan en ≤ 1 h**, **Ámbito global**, **Manuales**) y la tabla. **Tendencias** muestra **Países**, **Motivo principal**, **Direcciones IP individuales**, **Bloqueos permanentes**, el gráfico **Baneos activos por intervalo** en el rango seleccionado, **Bloqueos por motivo**, **Bloqueos por país** y **Tiempo restante**. Un rebloqueo reescribe la fecha de inicio de un bloqueo, por lo que ese gráfico muestra ocupación, no un historial de eventos de bloqueo.
- En la tabla se puede buscar y filtrar por fecha de bloqueo, ámbito (global o un servicio), fecha de fin y servicio, y exportar a CSV o Excel. El botón de alcance de la barra de herramientas (**Todos los alcances** al principio) limita la lista a los bloqueos de **Global** o **Servicios**; las acciones filtradas y las exportaciones lo siguen. **Desbloquear todo** (en la cabecera de la página) te pide escribir la frase que muestra, en el idioma de la interfaz (`desbloquear todo` en español), y elimina todos los bloqueos, sea cual sea el alcance seleccionado.
- **Añadir bloqueos** toma una o varias direcciones IP, una fecha de fin o **Permanente**, un motivo (`ui` por defecto) y un ámbito: todos los servicios, o uno elegido de la lista.
- El menú **Acciones** actúa sobre las filas seleccionadas. **Desbloquear** elimina los bloqueos, cada uno en su propio ámbito. **Establecer 1 Hora**, **Establecer 24 Horas**, **Establecer 1 Semana** y **Establecer Permanente** cambian su duración, y **Actualizar Duración del Bloqueo** admite además una fecha de fin personalizada. Un cambio de duración conserva el motivo original.
- El menú **Acciones filtradas** hace lo mismo con todos los bloqueos que coincidan con los filtros actuales, con **Desbloquear todos los bloqueos coincidentes** y **Actualizar la duración de todos los bloqueos coincidentes**.
- Cada fila de un bloqueo de CrowdSec (motivo `crowdsec`) tiene un botón **Investigar** que abre la página [CrowdSec](#investigacion-crowdsec) para esa IP.
- Un bloqueo creado a partir de una decisión de CrowdSec (`CROWDSEC_BAN_REFRESH` mayor que 0) se muestra con una insignia **Concesión CrowdSec**, y las exportaciones CSV y Excel incorporan una columna `Kind`. Una concesión de menos de un minuto se muestra desde las instancias incluso antes de que la base de datos la haya aprendido.
- Al desbloquear un bloqueo de CrowdSec, BunkerWeb primero lista las decisiones de CrowdSec que lo respaldan, con una advertencia para las decisiones que proceden de una fuente comunitaria o de una lista (vuelven cuando la lista se actualiza) y para las que cubren un rango de red. Confirme para eliminar esas decisiones y quitar el bloqueo; si no se eliminan, el bloqueo volvería en la siguiente petición. Esto requiere el permiso `crowdsec_delete` en cada conexión de CrowdSec implicada.

Añadir, eliminar y cambiar bloqueos requiere el permiso de escritura y una base de datos en la que se pueda escribir; en modo de solo lectura los botones están deshabilitados. La página **Informes** también puede bloquear a los infractores que lista.

### Investigación CrowdSec

La página **CrowdSec** (`/crowdsec`, también accesible desde el botón **Investigar** de una fila de Bloqueos o Informes) muestra lo que saben los motores CrowdSec conectados a tus instancias, y permite a un administrador eliminar una decisión en el origen. Requiere que el plugin `crowdsec` esté activado; cada instancia que lo ejecuta informa de sus conexiones.

- **Conexión de CrowdSec**: una tarjeta por conexión CrowdSec, con su instancia, los servicios que cubre, su modo, si su sincronización de decisiones está al día o desactualizada, la última sincronización exitosa y, cuando se usa AppSec, la última observación de AppSec. Las instancias que no se pudieron leer se listan con su error. La conexión seleccionada se aplica a todo lo que sigue.
- **Decisiones activas**: las decisiones actualmente mantenidas por el motor seleccionado, filtrables por IP, origen y escenario, 50 por página. Es un estado en vivo leído de CrowdSec, no una copia.
- **Investigar una IP**: una vista única de una dirección a través de las decisiones actuales y las pruebas de alerta del motor seleccionado, los propios bloqueos actuales de BunkerWeb y sus informes recientes para los servicios que cubre la conexión, y las listas de confianza del motor. Cada parte tiene un límite (200 decisiones, 50 alertas, 50 informes) e indica cuándo se truncó; una parte que no pudo leerse se muestra como no disponible en lugar de vacía. Los informes llevan la evidencia de CrowdSec capturada en el momento de la petición (origen, remediación, escenario, ámbito de servicio), que describe lo que ocurrió entonces, no el estado actual de la decisión.
- **Listas de confianza**: las listas de confianza del motor y una comprobación para una IP. La página solo las lee; añade o elimina entradas con `cscli` en el motor CrowdSec (CrowdSec 1.7 o posterior), o en la Consola de CrowdSec para las listas gestionadas por la Consola.

Las alertas, las listas de confianza y la eliminación de decisiones requieren una cuenta de máquina CrowdSec dedicada: define `CROWDSEC_MANAGEMENT_LOGIN` y `CROWDSEC_MANAGEMENT_PASSWORD` en el plugin `crowdsec`. Sin ellas, la página sigue listando conexiones y decisiones a través de la clave de bouncer, y las demás operaciones informan de que las credenciales de gestión no están configuradas.

!!! warning "Eliminar una decisión afecta a todos los bouncers"
    **Quitar** borra la decisión seleccionada en el propio motor CrowdSec, por lo que deja de aplicarse para todos los bouncers conectados a ese motor, no solo a BunkerWeb. Está restringido a administradores, requiere una base de datos en la que se pueda escribir y el permiso de escritura, y pide una confirmación explícita que nombre el ámbito, el objetivo, el tipo, el escenario y el origen. Una eliminación no levanta un bloqueo local de BunkerWeb, otra decisión sobre un rango más amplio, ni una coincidencia de AppSec, y las instancias pueden conservar una decisión en caché hasta su próxima sincronización. Cada eliminación enviada a CrowdSec se registra con el usuario, la conexión, la decisión y el resultado. A través de la API, la eliminación requiere el permiso `crowdsec_delete` (ver la [referencia de la API](api.md#api-surface-capability-map)).

### Panel de informes {#reports-dashboard}

La página **Informes** cubre peticiones HTTP bloqueadas y sesiones STREAM bloqueadas. **Resumen**
muestra la actividad del intervalo seleccionado, **Patrones de ataque** agrupa reglas ModSecurity y
familias de ataque, **Principales atacantes** clasifica IP, países y ASN, y **Registro de eventos** ofrece búsqueda
en el servidor, filtros, columnas ordenables, detalles y exportación CSV o Excel. Los administradores
pueden bloquear un infractor, filas seleccionadas o todas las IP del resultado filtrado.

Un informe incluye peticiones bloqueadas con 4xx, detecciones bajo `SECURITY_MODE=detect` y sesiones
STREAM bloqueadas. También conserva tres acciones por su motivo aunque no respondan con bloqueo:
un desafío de detección de bots CrowdSec 1.8, servido por BunkerWeb con 200 sin llegar a la aplicación;
una redirección de workflows con 3xx; y un desafío Antibot, servido igual que el de CrowdSec.
Un desafío Antibot se muestra a cualquier visitante no identificado, no solo a
atacantes, y puede llenar el búfer `METRICS_MAX_BLOCKED_REQUESTS` (por worker, `1k` por defecto)
o `METRICS_MAX_BLOCKED_REQUESTS_REDIS` con Redis. El búfer descarta primero lo más antiguo y puede
perder bloqueos reales para guardar desafíos. Aumenta primero ese límite y después dimensiona
`METRICS_RETENTION_DAYS` y `METRICS_RETENTION_MAX_ROWS`. Las pestañas analíticas y el mapa solo
cuentan peticiones bloqueadas o detectadas, nunca desafíos servidos.

La columna **Motivo** muestra la decisión registrada por el plugin, por ejemplo
*CrowdSec AppSec: desafío de detección de bots*, *CrowdSec LAPI: solicitud bloqueada (escenario: “…”)*,
*Desafío antibot (captcha) presentado* o *Workflow de seguridad “api-shield”: solicitud redirigida*. Los detalles
conservan los campos originales. Ordenación y filtro siguen usando el valor subyacente: los
filtros guardados mantienen su significado.

`METRICS_PERSIST_TO_DB=yes` es el predeterminado y conserva un historial central, limitado por
`METRICS_RETENTION_DAYS` y `METRICS_RETENTION_MAX_ROWS`. Sin persistencia, los informes quedan en
memoria o Redis y pueden caducar antes. Si falla la API Metrics, el registro usa la consulta
heredada de instancias/Redis y las pestañas analíticas quedan vacías hasta que Metrics se recupere.

### Mapa de amenazas {#threatmap}

**Mapa de amenazas** es una vista personal para una pantalla mural de los mismos informes almacenados.
Dibuja arcos del país de origen al centro simbólico (ilustra el origen, no un ataque geolocalizado:
no se recogen coordenadas ni un nombre de servicio tiene posición), colorea países por volumen
bloqueado y muestra principales infractores y eventos recientes. Requiere `METRICS_PERSIST_TO_DB=yes`;
si está desactivado, lo explica. El modo de pantalla completa oculta el marco de la aplicación.
`GET /threatmap/data` refresca las cifras con un retraso aproximado de uno a dos minutos, el
intervalo del job que recopila los informes.

### Tiempos de ejecución {#timings}

**Tiempos de ejecución** muestra `METRICS_COLLECT_TIMINGS`: tiempo consumido por las fases de cada plugin,
agregado en la flota y ordenado por coste total. Los porcentajes usan la duración completa de la
petición que la fase `request` de Metrics registra siempre. `init`, `init_worker(s)`, `timer` y
la API interna no tienen porcentaje porque no se ejecutan una vez por petición. Cuando ninguna
instancia informa, la página distingue la función desactivada (consulta `METRICS_COLLECT_TIMINGS`)
de una API inaccesible, en lugar de presentar una tabla vacía como si no hubiera actividad.

### Ejecuciones de jobs diferidas

La página **Tareas** puede mostrar un tercer resultado de ejecución además de los habituales pills verde de Éxito y rojo de Fallido: **Diferido**, en el color de advertencia, con un icono de reloj. Aparece cuando un job se detiene deliberadamente antes de completar su entrega, en lugar de fallar: el cambio aún no está aplicado, el job en sí no tiene ningún error, y la entrega se reintenta automáticamente. La causa varía. La habitual es `push-configs` al encontrar inalcanzable a toda instancia registrada, y un envío de caché rechazado o fallido se registra del mismo modo. Pasa el cursor sobre el pill para ver el motivo concreto (`Entrega aplazada: <motivo>`); la etiqueta corta es también lo que coincide con el filtro de estado de la página.

El primer diferimiento tras una ejecución exitosa también genera un banner de advertencia descartable en la parte superior de cada página, distinto del banner existente (y más grave) de "push fallido". Dice "Configuración aún no aplicada — la entrega está aplazada y se reintentará automáticamente." y enlaza a la página Tareas para ver el motivo, para que un cambio que simplemente espera su entrega no parezca averiado.

### Instancias: último error de recarga

La página **Instancias** tiene una columna **Último error de recarga**, visible por defecto y vacía cuando la última recarga de la instancia fue aceptada. Muestra lo que respondió la instancia cuando rechazó una recarga. Cada mensaje se corta a 8192 caracteres, y el estado almacenado de todas las instancias a 65000 bytes, de modo que una instancia con un rechazo enorme no pueda ocultar a las demás.

### Banner de conmutación por error de NGINX

La interfaz web muestra un banner cuando una instancia rechazó su configuración y NGINX volvió a la anterior (failover). El banner se rastrea **por instancia**: una recarga rechazada lo activa, venga del push de caché del worker, de la API o de la interfaz web, y una recarga aceptada de esa misma instancia lo borra. Una instancia ocupada o inalcanzable lo deja sin cambios, por lo que nunca se informa como failover. El banner lista un bloque por instancia y conserva los saltos de línea de NGINX. Un banner generado por una versión anterior conserva su texto hasta que una recarga tenga éxito en toda la flota.

### Preferencias del perfil

La página **Perfil** tiene una tarjeta **Preferencias** con el tema, **Editores de código y registros** (Automático sigue el tema de la página, o fuerza Claro u Oscuro), el idioma y **Países** (mostrar un país como su bandera o como su código ISO, en todas las tablas y en las vistas del mapa de amenazas y de los principales atacantes; por defecto la bandera). Se guardan por usuario. Una base de datos de solo lectura rechaza el cambio y lo indica.

La pestaña **Sesiones** lista cada sesión con su sistema operativo y su navegador. **Revocar** cierra otra sesión tras volver a introducir tu contraseña (la sesión actual no se puede revocar así; **Cerrar las demás sesiones** sigue cerrándolas todas). Los códigos de recuperación de la pestaña Seguridad se muestran enmascarados, con **Mostrar**, **Ocultar**, **Copiar** y **Descargar**, y la llave de configuración de TOTP se muestra en grupos de cuatro caracteres (una aplicación de autenticación la acepta con los espacios). **Eliminar la cuenta** aparece atenuado: la API no tiene ninguna ruta para eliminar un usuario.

### Certificados, Registros y otras listas

- **Certificados** separa **Plugin** (la fuente que gestiona el certificado, con una explicación al pasar el cursor) de **Emisor** (la autoridad de certificación). Las acciones de fila están agrupadas: como máximo dos botones y un menú **⋯**, con **Eliminar** al final y deshabilitado, con el motivo, mientras el certificado esté asociado a un servicio. En la edición Community, **Programar la emisión de ACME** en el menú **Nuevo certificado** aparece atenuado con una etiqueta PRO y su cuadro de diálogo no se puede enviar.
- La lista de **Servicios** muestra el **Upstream** y el **Certificado** asociados a cada servicio (si hay varios se muestran como `first +1`); las celdas abren las páginas de Servidores de origen y Certificados.
- **Registros** mantiene la línea más antigua primero y sigue el final; el botón **Más antiguos primero / Más recientes primero** invierte el orden y sigue el principio, y la elección dura lo que la pestaña del navegador.
- **Caché web** filtra la tabla de instancias por tipo y por estado de caché. **Tiempos de ejecución** muestra el tiempo dedicado por petición y filtra las ejecuciones (una vez por petición, o al arrancar, en un temporizador o a través de la API).
- **Flujos de trabajo**: en la vista de lista del editor de reglas, en una página ancha, al seleccionar una regla su editor If/Then se abre en un panel lateral junto a las tarjetas (selecciónala de nuevo o pulsa `Escape` para cerrarlo). Una página más estrecha expande la tarjeta en línea, como antes.
- **Inicio**: la tabla **Detalles** del mapa lista cada país con su bandera (o código), recuento y proporción.

## Recorrido guiado

Una instalación nueva abre un panel **Primeros pasos** desde el icono del cohete en la barra superior. Enumera lo que queda por hacer, marca cada elemento por su cuenta y desaparece en cuanto todo está listo, o en cuanto lo cierras.

No se guarda nada sobre lo que has *visto*: cada elemento se vuelve a calcular a partir de la configuración en ejecución cada vez que abres el panel. Registra un servicio desde la API o desde una etiqueta de Docker, y la próxima vez que mires el elemento correspondiente ya estará marcado. A la inversa, eliminar tu último servicio hace que su elemento vuelva a aparecer.

Lo que se te muestra depende de tu rol:

| Rol | Qué ofrece el recorrido |
| --- | --- |
| Admin | Instalación, primer servicio, HTTPS, primera solicitud bloqueada, MFA, más los elementos opcionales de workflow y PRO |
| Writer | Lo mismo, sin el elemento PRO exclusivo de admin |
| Reader | Orientación en vez de tareas: dónde están el dashboard, los reports, los bans y los logs, y cómo leerlos |

Los Reader reciben una breve pista en cada una de esas cuatro páginas la primera vez que las visitan; confirmarla con **Entendido** es lo que marca el elemento correspondiente. Cualquier elemento que señale un lugar de la interfaz incluye además un botón **Muéstrame** que lo resalta en la navegación.

Los elementos opcionales — un workflow de seguridad, PRO — nunca retienen el contador: una instalación Community llega a "todo hecho" sin ellos.

!!! info "¿Lo cerraste sin querer?"
    **Perfil → Primeros pasos → Reiniciar la guía** trae de vuelta el panel. En una base de datos de solo lectura el botón está deshabilitado, ya que no se podría guardar nada.

## Novedades tras una actualización

Tras una actualización, la primera página que abres muestra un resumen de lo que cambió entre la versión que usabas antes y la que se ejecuta ahora. Se construye a partir del `CHANGELOG.md` incluido en la imagen — nada se descarga de internet, así que una instalación aislada muestra el mismo resumen que una conectada.

El resumen es por usuario y por versión: cerrarlo marca esa versión como vista solo para tu cuenta. Todo sigue disponible en **/whats-new**, accesible haciendo clic en el número de versión al pie de la barra lateral — cerrar el resumen no pierde nada.

Dos comportamientos que conviene conocer:

- **Una cuenta que nunca ha visto un resumen se marca como al día en silencio.** Activar esta función no recibe a los usuarios existentes con todo el historial; empiezas a ver resúmenes a partir de tu próxima actualización.
- **Los downgrades no muestran nada.** Ejecutar una build más antigua que la registrada no muestra ningún resumen, en vez de anunciar releases que el binario en ejecución no contiene.

En una base de datos de solo lectura no se puede guardar nada, así que el resumen vuelve a aparecer en el siguiente inicio de sesión.

## Actualizar a PRO {#upgrade-to-pro}

!!! tip "Prueba gratis de BunkerWeb PRO"
    Inicia una prueba gratuita de 30 días de BunkerWeb PRO desde el [Panel de BunkerWeb](https://panel.bunkerweb.io/store/bunkerweb-pro?language=spanish&utm_campaign=self&utm_source=doc): pide un plan y mantén **Free 30 Days Trial** como método de pago al finalizar la compra ([guía paso a paso](index.md#pro-version)).

Pega tu clave PRO en la página **PRO** de la UI (o precarga `PRO_LICENSE_KEY` para el asistente). Las actualizaciones se descargan en segundo plano por el scheduler; revisa en la UI la caducidad y los límites de servicios tras aplicarlas.

<figure markdown>
  ![PRO upgrade](assets/img/ui-pro.png){ align=center, width="700" }
  <figcaption>Información de licencia PRO</figcaption>
</figure>

## Traducciones (i18n) {#translations-i18n}

La interfaz web está disponible en varios idiomas gracias a las contribuciones de la comunidad. Las traducciones se almacenan en archivos JSON por idioma (por ejemplo `en.json`, `fr.json`, …). Para cada idioma se documenta claramente si la traducción fue realizada de forma manual o generada mediante IA, así como su estado de revisión.

### Idiomas disponibles y colaboradores

| Idioma               | Locale | Creado por                    | Revisado por             |
| -------------------- | ------ | ----------------------------- | ------------------------ |
| Árabe                | `ar`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Bengalí              | `bn`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Bretón               | `br`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Alemán               | `de`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Inglés               | `en`   | Manual (@TheophileDiot)       | Manual (@TheophileDiot)  |
| Español              | `es`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Francés              | `fr`   | Manual (@TheophileDiot)       | Manual (@TheophileDiot)  |
| Hindi                | `hi`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Italiano             | `it`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Coreano              | `ko`   | Manual (@rayshoo)             | Manual (@rayshoo)        |
| Polaco               | `pl`   | Manual (@tomkolp) vía Weblate | Manual (@tomkolp)        |
| Portugués            | `pt`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Ruso                 | `ru`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Turco                | `tr`   | Manual (@wiseweb-works)       | Manual (@wiseweb-works)  |
| Chino (Tradicional)  | `tw`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Urdu                 | `ur`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Chino (Simplificado) | `zh`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |

> 💡 Algunas traducciones pueden ser parciales. Se recomienda encarecidamente una revisión manual, especialmente para los elementos críticos de la interfaz.

### Cómo contribuir

Las contribuciones de traducción siguen el flujo estándar de contribuciones de BunkerWeb:

1. **Crear o actualizar el archivo de traducción**
   - Copia `src/ui/app/static/locales/en.json` y renómbralo con el código de tu idioma (por ejemplo `de.json`).
   - Traduce **solo los valores**; las claves no deben modificarse.

2. **Registrar el idioma**
   - Añade o actualiza la entrada del idioma en `src/ui/app/lang_config.py` (código del locale, nombre visible, bandera, nombre en inglés).
     Este archivo es la fuente única de verdad para los idiomas compatibles.

3. **Actualizar la documentación y la procedencia**
   - `src/ui/app/static/locales/README.md` → añade el nuevo idioma a la tabla de procedencia (creado por / revisado por).
   - `README.md` → actualiza la documentación general del proyecto para reflejar el nuevo idioma compatible.
   - `docs/web-ui.md` → actualiza la documentación de la interfaz web (esta sección de Traducciones).
   - `docs/*/web-ui.md` → actualiza las versiones traducidas de la documentación de la interfaz web con la misma sección de Traducciones.

4. **Abrir un pull request**
   - Indica claramente si la traducción se realizó de forma manual o con una herramienta de IA.
   - Para cambios importantes (nuevo idioma o actualizaciones grandes), se recomienda abrir primero un issue para su discusión.

Al contribuir con traducciones, ayudas a que BunkerWeb sea accesible para una audiencia internacional más amplia.
