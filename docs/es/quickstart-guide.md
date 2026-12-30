# Guía de inicio rápido

!!! info "Requisitos previos"

    Esperamos que ya estés familiarizado con los [conceptos básicos](concepts.md) y que hayas seguido las [instrucciones de integración](integrations.md) para tu entorno.

    Esta guía de inicio rápido asume que BunkerWeb es accesible desde Internet y que has configurado al menos dos dominios: uno para la interfaz de usuario web y otro para tu servicio web.

    **Requisitos del sistema**

    Las especificaciones mínimas recomendadas para BunkerWeb son una máquina con 2 (v)CPUs y 8 GB de RAM. Ten en cuenta que esto debería ser suficiente para entornos de prueba o configuraciones con muy pocos servicios.

    Para entornos de producción con muchos servicios que proteger, recomendamos al menos 4 (v)CPUs y 16 GB de RAM. Los recursos deben ajustarse en función de tu caso de uso, el tráfico de red y los posibles ataques DDoS que puedas enfrentar.

    Se recomienda encarecidamente habilitar la carga global de las reglas CRS (estableciendo el parámetro `USE_MODSECURITY_GLOBAL_CRS` en `yes`) si te encuentras en entornos con RAM limitada o en producción con muchos servicios. Puedes encontrar más detalles en la sección de [usos avanzados](advanced.md#running-many-services-in-production) de la documentación.

Esta guía de inicio rápido te ayudará a instalar rápidamente BunkerWeb y a proteger un servicio web utilizando la interfaz de usuario web.

Proteger las aplicaciones web existentes que ya son accesibles con el protocolo HTTP(S) es el objetivo principal de BunkerWeb: actuará como un [proxy inverso](https://es.wikipedia.org/wiki/Proxy_inverso) clásico con características de seguridad adicionales.

Consulta la [carpeta de ejemplos](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/examples) del repositorio para obtener ejemplos del mundo real.

## Usar un agente de IA

### Habilidades de BunkerWeb en skills.sh

Si utilizas un agente de programación con IA, instala la [habilidad oficial de BunkerWeb en skills.sh](https://skills.sh/bunkerity/bunkerweb-skills/bunkerweb) para obtener ayuda con el despliegue y la configuración. Sigue las [instrucciones de instalación](https://github.com/bunkerity/bunkerweb-skills#installation) de tu agente.

### Documentación de BunkerWeb con Context7

También puedes conectar tu agente a [Context7](https://context7.com/docs) para consultar la [documentación de BunkerWeb](https://context7.com/bunkerity/bunkerweb) durante la configuración. Incluye tu versión de BunkerWeb y la integración en tu consulta para que el agente utilice los ajustes y ejemplos adecuados.

Ejemplo de consulta:

```text
Ayúdame a configurar BunkerWeb <versión> con <integración> para proteger mi aplicación. use context7
```

## Configuración básica

!!! warning "La página de configuración está abierta hasta que exista un administrador"

    Mientras no exista una cuenta de administrador, la primera persona que envíe el formulario de `/setup` se convierte en administradora, sin iniciar sesión. Restringe el acceso al servidor (firewall, red privada) antes de iniciar BunkerWeb y hasta que hayas terminado el asistente. También puedes definir `ADMIN_USERNAME` y `ADMIN_PASSWORD` a la vez antes del primer arranque de la interfaz web: en el contenedor `bw-ui`, en el contenedor All-In-One o en `/etc/bunkerweb/ui.env` en Linux (el paquete arranca la interfaz web durante la instalación, así que crea el archivo antes). El asistente pide entonces iniciar sesión con esas credenciales antes de crear el servicio.
    {: #protect-the-setup-wizard }

=== "Todo en uno"

    Para desplegar el contenedor todo en uno, ejecuta el siguiente comando:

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

    * 8080/tcp para HTTP
    * 8443/tcp para HTTPS
    * 8443/udp para QUIC
    * 7000/tcp para el acceso a la interfaz de usuario web sin BunkerWeb delante (no recomendado para producción)

    La imagen Todo en Uno viene con varios servicios integrados, que se pueden controlar mediante variables de entorno. Consulta la [sección de la imagen Todo en Uno (AIO)](integrations.md#all-in-one-aio-image) de la página de integraciones para más detalles.

=== "Linux"

    Usa el script de instalación fácil para configurar BunkerWeb en las distribuciones de Linux compatibles. Instala y configura automáticamente NGINX, añade el repositorio de BunkerWeb y configura los servicios necesarios.

    ```bash
    # Download the script and its checksum
    curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.7.0-alpha/install-bunkerweb.sh
    curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.7.0-alpha/install-bunkerweb.sh.sha256

    # Verify the checksum
    sha256sum -c install-bunkerweb.sh.sha256

    # Si la comprobación es exitosa, ejecuta el script
    chmod +x install-bunkerweb.sh
    sudo ./install-bunkerweb.sh
    ```

    !!! danger "Aviso de seguridad"
        Verifica siempre la integridad del script con la suma de comprobación proporcionada antes de ejecutarlo.

    #### Aspectos destacados del Easy Install

    - Detecta tu distribución de Linux y la arquitectura de CPU por adelantado y avisa si estás fuera de la matriz soportada antes de aplicar cambios.
    - Las indicaciones interactivas usan una TUI en línea mediante [gum](https://github.com/charmbracelet/gum) — menús con flechas y cursor `❯`, campos de contraseña enmascarados. En la primera ejecución interactiva, el script descarga el binario `gum` oficial desde la [release de GitHub](https://github.com/charmbracelet/gum/releases) (SHA256 fijado, verificación de firma cosign cuando cosign está instalado), lo ejecuta desde un directorio temporal y elimina ese directorio al salir — **no se instala ningún paquete del sistema, no se añade ninguna fuente apt/dnf, no queda ningún binario**. Si gum no puede obtenerse, el instalador usa un `whiptail` ya instalado en el sistema; si ninguno está disponible, usa indicaciones de texto plano.
    - Dos flags controlan la TUI: `--no-tui` (o `BW_INSTALL_TUI=no`) salta todos los niveles de TUI y usa indicaciones de texto plano; `--tui` exige una TUI operativa y aborta si gum no puede descargarse y no hay ningún whiptail existente disponible.
    - Cuando el instalador se ejecuta como tubería (`curl … | bash`) o stdin no es un TTY, sale con un error claro en lugar de aceptar silenciosamente cada valor por defecto. Usa `--yes` junto con los flags `--*` / variables de entorno `*_INPUT` apropiados para instalaciones no interactivas.
    - El flujo interactivo permite elegir el perfil de instalación (Full Stack, Manager, Worker, etc.); el modo Manager vincula el listener de la API interna a `0.0.0.0`, deshabilita el asistente y solicita la IP a incluir en la lista blanca (proporciónala con `--manager-ip` en ejecuciones no interactivas), mientras que el modo Worker exige las IP del Manager para su lista blanca.
    - Las instalaciones de tipo Manager pueden decidir si el servicio Web UI debe iniciarse, aunque el asistente permanezca deshabilitado.
    - El resumen indica si el servicio FastAPI se ejecutará. Siempre lo hace donde se ejecuta el Scheduler, que funciona a través de él, salvo que pases `--no-api` para usar una API en otro host.
    - CrowdSec se ofrece de forma interactiva solo en instalaciones Full Stack. En la CLI, `--crowdsec` y `--crowdsec-appsec` son válidos para Full Stack y Manager; los modos Worker, Scheduler-only, UI-only y API-only los rechazan.

    Para métodos de instalación avanzados (gestor de paquetes, tipos de instalación, indicadores no interactivos, integración con CrowdSec, etc.), consulta la [Integración con Linux](integrations.md#linux).

=== "Docker"

    Aquí está el archivo docker compose completo que puedes usar; ten en cuenta que más adelante conectaremos el servicio web a la red `bw-services`:

    ```yaml
    x-bw-env: &bw-env
      # We use an anchor to avoid repeating the same settings for every service
      API_URL: "http://bw-api:8888"
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database

    services:
      bunkerweb:
        # This is the name that will be used to identify the instance in the Scheduler
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # For QUIC / HTTP3 support
        environment:
          <<: *bw-env # We use the anchor to avoid repeating the same settings for all services
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Make sure to set the correct IP range so the scheduler can send the configuration to the instance
        volumes:
          - bw-instance-data:/data # Needed to detect a lost credential after enrolling this instance, see Instances in the web UI documentation
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Make sure to set the correct instance name
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Make sure to set the correct IP range so the scheduler can send the configuration to the instance
          SERVER_NAME: ""
          MULTISITE: "yes"
          UI_HOST: "http://bw-ui:7000" # Change it if needed
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        restart: "unless-stopped"
        environment:
          <<: *bw-env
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
          # recreations, and treat it and its backups as secret.
          - bw-worker-storage:/data
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb"
        networks:
          - bw-universe
          - bw-db

      bw-jobs-broker:
        image: valkey/valkey:8-alpine
        # noeviction on purpose: a broker that evicts under memory pressure drops queued
        # jobs on the floor, and nothing upstream would notice.
        # appendonly on purpose: a broker restart must not vaporise queued jobs.
        # AOF, not RDB ("--save" stays empty) -- a 60s RDB loss window on a job queue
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

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.7.0-alpha
        environment:
          <<: *bw-env
        volumes:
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

      redis: # Redis service for the persistence of reports/bans/stats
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
      bw-worker-storage:
      bw-jobs-broker-data:
      redis-data:
      bw-ui-data:
      bw-instance-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # Make sure to set the correct IP range so the scheduler can send the configuration to the instance
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

    !!! info "El volumen `bw-ui-data` no es opcional"
        Contiene las claves que descifran los secretos TOTP almacenados. Sin él, el 2FA se pierde en la siguiente recreación del contenedor — vea [El 2FA desaparece al recrear el contenedor](web-ui.md).

    !!! warning "Defina su propio token de API"
        `API_TOKEN` es el secreto con el que cada componente se autentica ante la API. El ejemplo no incluye ninguno: `BW_API_TOKEN` es obligatorio, así que Compose se niega a iniciar la pila hasta que exporte su propio valor aleatorio, por ejemplo `export BW_API_TOKEN="$(openssl rand -hex 32)"`. No lo suba al control de versiones (Compose también lo lee de un archivo `.env` junto al archivo Compose).

    !!! warning "Conserve el volumen `bw-worker-storage` y trátelo como secreto"
        Para cada instancia, el worker guarda una copia de recuperación de la última configuración que esa instancia aceptó, y la restituye cuando la instancia rechaza una recarga o un envío falla a medias. Las copias contienen la configuración de cada servicio, claves privadas incluidas. Conserve el volumen entre recreaciones y trátelo, junto con sus copias de seguridad, como secreto.

        **Cuándo un reinicio no es seguro.** NGINX sigue sirviendo desde memoria su última configuración aceptada, pero el disco de la instancia puede contener archivos que nunca aceptó, y un reinicio con el valor por defecto de `KEEP_CONFIG_ON_RESTART` carga lo que hay en disco. Es el caso tras:

        - una recarga rechazada en una instancia de la que el worker no tiene copia de recuperación (primera instalación, volumen del worker perdido o recreado vacío, o primera ejecución tras una actualización desde una versión que no la guardaba): no se restituye nada. El worker registra `This worker holds no recovery copy of <instance>` antes del envío;
        - un envío que falló a mitad de camino cuando la restitución no pudo llegar a la instancia: `Left with an incomplete tree after the failed push: <instance>`;
        - una restitución, tras una recarga rechazada, que a su vez falló: `Failover restore failed for <instance>; marking them as failover`;
        - un worker que fue terminado en mitad de un envío (falta de memoria, una parada del contenedor que supera su plazo de gracia): no puede restituir nada ni registrar el fallo, de modo que las instancias ya alcanzadas conservan los archivos a medio enviar hasta que la siguiente ejecución del envío entregue el cambio o las restaure;
        - un envío de caché iniciado por una tarea (por ejemplo, una renovación de certificado) cuya recarga fue rechazada o nunca confirmada en una instancia. El disco de la instancia solo vuelve a su última caché aceptada si el worker registró `Put the last accepted cache back on <instance>: its reload was not confirmed`. Si registró en su lugar una línea de fallo, como `Could not put the last accepted cache back on <instance>` o `<instance> reads this worker's own cache directory` (la restitución nunca se hace en una instancia que esté en el propio host del worker, como en all-in-one o Linux, ni en una cuyo nombre el worker no pueda resolver), la caché rechazada sigue en el disco de esa instancia y un reinicio la carga. Lo mismo ocurre cuando el worker no tiene copia de recuperación de la instancia, cuando la copia no contiene caché o cuando la restitución lanzó un error: cada caso registra su propia línea, y la caché rechazada permanece hasta el siguiente envío. Lo mismo vale para cada instancia nombrada después de `their disk holds a cache no reload confirmed`, que el worker registra cuando pierde su bloqueo de recarga tras enviar la caché: no se solicitó ninguna recarga.

        En cada caso la ejecución falla (o no termina), el cambio no se confirma y sigue pendiente, y la instancia puede aparecer como failover en la página de instancias. Esa marca desaparece en cuanto la instancia responde a una comprobación de salud: guíese por las líneas del registro, no por la marca.

        **Qué hacer.** No reinicie todavía esa instancia. Guarde de nuevo y espere a `Push and reload completed successfully` (o `Push completed successfully, applied without a reload`) en el registro del worker: el disco de la instancia contiene entonces exactamente lo que aceptó, y solo entonces es seguro reiniciar. El worker construye su copia de recuperación en un paso aparte que se ejecuta después de esa línea, y ese paso puede fallar. Si el registro del worker muestra `Could not keep the confirmed state` justo después, el guardado tuvo éxito y reiniciar sigue siendo seguro, pero el worker no tiene copia de recuperación de esa instancia: la próxima recarga rechazada no tendrá nada que restituir (el primer caso de arriba) hasta que un guardado posterior termine sin esa advertencia.

        **BunkerWeb restaura por sí mismo las copias que faltan.** Una entrega fallida o no confirmada puede dejar instancias sin una copia de recuperación utilizable. El worker pide entonces un envío completo: 1 minuto después, y luego tras 5 y tras 15 minutos más, hasta que las copias vuelvan a ser utilizables. Si tres intentos no las restauran, registra `stays without a recovery copy`, y una recarga rechazada no tiene nada que restituir en esas instancias hasta que un envío tenga éxito. Mientras hay un envío en curso, una instancia rechaza las recargas enviadas a través de su API (ver más abajo); tampoco la recargues de otra forma durante un envío (`systemctl reload bunkerweb`, un `HUP` al contenedor).

        **Copia de seguridad conservada en la instancia.** Cuando el error de un envío dice `swap failed and the restore failed too`, la instancia conserva como máximo dos copias por destino: `/var/tmp/bunkerweb/backup_<name>.first` (la más antigua) y `/var/tmp/bunkerweb/backup_<name>.last` (la última). Copia lo que necesites y después bórralas: pueden contener claves privadas. Si el error dice `until a push succeeds`, o el registro de la instancia dice `an earlier push to <path> never finished` (un worker de NGINX se detuvo en mitad de un envío), el contenido anterior a ese envío está en `/var/tmp/bunkerweb/backup_<name>.unfinished`. El siguiente envío a esa carpeta que tenga éxito lo elimina, así que cópialo antes si lo necesitas. También puede contener claves privadas.

        **Recarga rechazada durante un envío.** Desde el primer archivo de un envío hasta que ese envío lo ha recargado, una instancia rechaza las demás recargas y la API responde `409` con `a configuration push is running, try again`. La configuración no tiene ningún problema: vuelve a enviar la petición cuando termine el envío. Si el worker se detuvo o perdió la red durante el envío, la instancia vuelve a aceptar recargas 5 minutos después del último archivo recibido.

=== "Docker autoconf"

    Aquí está el archivo docker compose completo que puedes usar; ten en cuenta que más adelante conectaremos el servicio web a la red `bw-services`:

    ```yaml
    x-ui-env: &bw-ui-env
      # We anchor the environment variables to avoid duplication
      AUTOCONF_MODE: "yes"
      API_URL: "http://bw-api:8888"
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # For QUIC / HTTP3 support
        labels:
          - "bunkerweb.INSTANCE=yes" # We set the instance label to allow the autoconf to detect the instance
        environment:
          <<: *bw-ui-env
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
        volumes:
          - bw-instance-data:/data # Needed to detect a lost credential after enrolling this instance, see Instances in the web UI documentation
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-ui-env
          BUNKERWEB_INSTANCES: ""
          SERVER_NAME: ""
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
          MULTISITE: "yes"
          UI_HOST: "http://bw-ui:7000" # Change it if needed
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
        depends_on:
          - bw-docker
        environment:
          <<: *bw-ui-env
          DOCKER_HOST: "tcp://bw-docker:2375"
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-docker
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        restart: "unless-stopped"
        environment:
          <<: *bw-ui-env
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
          # recreations, and treat it and its backups as secret.
          - bw-worker-storage:/data
        environment:
          <<: *bw-ui-env
        networks:
          - bw-universe
          - bw-db

      bw-jobs-broker:
        image: valkey/valkey:8-alpine
        # noeviction on purpose: a broker that evicts under memory pressure drops queued
        # jobs on the floor, and nothing upstream would notice.
        # appendonly on purpose: a broker restart must not vaporise queued jobs.
        # AOF, not RDB ("--save" stays empty) -- a 60s RDB loss window on a job queue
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

      bw-docker:
        image: tecnativa/docker-socket-proxy:nightly
        volumes:
          - /var/run/docker.sock:/var/run/docker.sock:ro
        environment:
          CONTAINERS: "1"
          LOG_LEVEL: "warning"
        networks:
          - bw-docker

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.7.0-alpha
        environment:
          <<: *bw-ui-env
          TOTP_ENCRYPTION_KEYS: "mysecret" # Remember to set a stronger secret key (see the Prerequisites section)
        volumes:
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

      redis: # Redis service for the persistence of reports/bans/stats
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
      bw-worker-storage:
      bw-jobs-broker-data:
      redis-data:
      bw-ui-data:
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

    !!! warning "Defina su propio token de API y conserve el volumen del worker"
        Igual que en la pestaña Docker, exporte su propio `BW_API_TOKEN` (`export BW_API_TOKEN="$(openssl rand -hex 32)"`) antes de iniciar la pila y conserve el volumen `bw-worker-storage` entre recreaciones: contiene la copia de recuperación de cada instancia, claves privadas incluidas, así que trátelo, junto con sus copias de seguridad, como secreto. El límite que se aplica cuando un worker no tiene copia de recuperación se describe bajo la pestaña Docker.

=== "Kubernetes"

    La forma recomendada de instalar Kubernetes es usar el chart de Helm disponible en `https://repo.bunkerweb.io/charts`:

    ```shell
    helm repo add bunkerweb https://repo.bunkerweb.io/charts
    ```

    Luego puedes usar el chart de helm `bunkerweb` de ese repositorio:

    ```shell
    helm install mybw bunkerweb/bunkerweb --namespace bunkerweb --create-namespace
    ```

    Una vez instalado, puedes obtener la dirección IP del `LoadBalancer` para configurar tus dominios:

    ```shell
    kubectl -n bunkerweb get svc mybw-bunkerweb-external -o=jsonpath='{.status.loadBalancer.ingress[0].ip}'
    ```

=== "Swarm"

    Docker Swarm vuelve a ser compatible en 1.7. La pila de referencia — con los servicios de API, Worker y el broker de jobs que necesita un despliegue Swarm, además de los requisitos de etiquetado de nodos, `mode: global` y `mode: host` que solo tiene Swarm — vive en la [sección de integración de Swarm](integrations.md#swarm), no aquí: no encaja en el formato breve de esta página de inicio rápido, y duplicarla en dos sitios haría que divergieran. Despliégala con `docker stack deploy`, no con `docker compose up`.

## Completa el asistente de configuración {#complete-the-setup-wizard}

!!! tip "Accediendo al asistente de configuración"

    Puedes acceder al asistente de configuración navegando a la URI `https://tu-fqdn-o-direccion-ip/setup` de tu servidor.

### Crea una cuenta de administrador

Deberías ver una página de configuración como esta:
<figure markdown>
  ![Página de inicio del Asistente de configuración](assets/img/ui-wizard-step1.png){ align=center }
  <figcaption>Página de inicio del Asistente de configuración</figcaption>
</figure>

Una vez en la página de configuración, puedes introducir el **nombre de usuario, correo electrónico y contraseña del administrador** y hacer clic en el botón "Siguiente".

### Configura el Proxy Inverso, HTTPS y otros ajustes avanzados

=== "Configuración básica"

    El siguiente paso te pedirá que introduzcas el **nombre del servidor** (dominio/FQDN) que utilizará la interfaz de usuario web.

    También puedes optar por habilitar [Let's Encrypt](features.md#lets-encrypt)

    <figure markdown>
      ![Asistente de configuración paso 2](assets/img/ui-wizard-step2.png){ align=center }
      <figcaption>Asistente de configuración paso 2</figcaption>
    </figure>

=== "Configuración avanzada"

    El siguiente paso te pedirá que introduzcas el **nombre del servidor** (dominio/FQDN) que utilizará la interfaz de usuario web.

    También puedes optar por habilitar [Let's Encrypt](features.md#lets-encrypt).

    Si expandes la sección **Avanzado**, también puedes configurar las siguientes opciones:

    * **Proxy Inverso**: Ajusta la configuración del Proxy Inverso para tu interfaz de administrador (p. ej., si quieres usar una ruta).
    * [**IP Real**](features.md#real-ip): Configura los ajustes de IP Real para identificar correctamente la dirección IP del cliente (p. ej., si estás detrás de un balanceador de carga o un CDN).
    * [**Certificado Personalizado**](features.md#custom-ssl-certificate): Sube un certificado TLS personalizado si no quieres usar Let's Encrypt.

    <figure markdown>
      ![Asistente de configuración paso 2](assets/img/ui-wizard-step2-advanced.png){ align=center }
      <figcaption>Asistente de configuración paso 2 (avanzado)</figcaption>
    </figure>

### Activación PRO

Si tienes una licencia PRO, puedes activarla introduciendo tu clave de licencia en el paso **Actualizar a PRO**. Esto habilitará las características PRO de BunkerWeb.

<figure markdown>
  ![Paso PRO del Asistente de configuración](assets/img/ui-wizard-step3.png){ align=center }
  <figcaption>Paso PRO del Asistente de configuración</figcaption>
</figure>

### Resumen de tu configuración

El último paso te dará un resumen de la configuración que has introducido. Puedes hacer clic en el botón **Completar configuración** para completar la configuración.

<figure markdown>
  ![Paso final del Asistente de configuración](assets/img/ui-wizard-step4.png){ align=center }
  <figcaption>Paso final del Asistente de configuración</figcaption>
</figure>


## Accediendo a la interfaz web

Ahora puedes acceder a la interfaz web navegando al dominio que configuraste en el paso anterior y a la URI si la cambiaste (el valor predeterminado es `https://tu-dominio/`).

<figure markdown>
  ![Página de inicio de sesión de la interfaz web](assets/img/ui-login.png){ align=center }
  <figcaption>Página de inicio de sesión de la interfaz web</figcaption>
</figure>

Ahora puedes iniciar sesión con la cuenta de administrador que creaste durante el asistente de configuración.

<figure markdown>
  ![Inicio de la interfaz web](assets/img/ui-home.png){ align=center }
  <figcaption>Inicio de la interfaz web</figcaption>
</figure>

## Creando un nuevo servicio

=== "Interfaz de usuario web"

    Puedes crear un nuevo servicio navegando a la sección **Servicios** de la interfaz web y haciendo clic en el botón **Nuevo servicio**.

    El botón abre una página de cuatro pasos:

    1. **Servicio**: introduce el **Nombre del Servidor** (uno o varios dominios separados por espacios; el primero da nombre al servicio). También puedes elegir un **Upstream** existente, al que se reenvían las peticiones en `/` (créalo antes en **Configurar → Servidores de origen**), y **Redirecciones**.
    2. **Plantillas**: haz clic en **Añadir una capa** por cada plantilla que quieras aplicar, o deja la lista vacía.
    3. **Certificado**: elige **Existente**, **Automático** (Let's Encrypt o ZeroSSL), **Subir** o **Ninguno**.
    4. **Revisión**: revisa el servicio y haz clic en **Crear borrador**.

    El nuevo borrador se abre en su página de servicio. Si no elegiste un upstream, indica a dónde van las peticiones en uno de los modos siguientes. Después haz clic en **Poner en línea** y confirma.

    !!! tip "Servicio en borrador"

        Un servicio nuevo siempre se crea como borrador: no recibe tráfico hasta que lo pones en línea, así que puedes volver a él más tarde. **Pasar a borrador**, en la página del servicio, lo vuelve a dejar fuera de línea.

    !!! info "La entrada fija `Servidor por defecto`"

        Con `MULTISITE=yes`, la primera fila de la lista no es uno de tus servicios: es el reservado **Servidor por defecto**, que responde a las solicitudes que no coinciden con ningún servicio configurado. Ábrelo para establecer el certificado, TLS, cabeceras y páginas de error que utiliza. No ofrece eliminación, clonación ni borrador — consulta [Configurar el servidor por defecto](features.md#miscellaneous). Con `MULTISITE=no` esta fila no existe, y la lista comienza con tus propios servicios.

    === "Modo fácil"

        Este modo muestra los pasos de las plantillas del servicio de uno en uno. Está disponible cuando una plantilla del servicio tiene pasos.

        <figure markdown>
          ![Creación de servicio en modo fácil en la interfaz web](assets/img/ui-create-service-easy.png){ align=center }
          <figcaption>Creación de servicio en modo fácil en la interfaz web</figcaption>
        </figure>

        * Rellena los campos y muévete entre los pasos con los botones **Siguiente** y **Anterior**.
        * Cuando termines, haz clic en el botón **Guardar y aplicar** para guardar la configuración.

    === "Modo Componer"

        Este modo, el predeterminado, lista los plugins para que puedas activarlos o desactivarlos.

        <figure markdown>
          ![Creación de servicio en modo Componer en la interfaz web](assets/img/ui-create-service-advanced.png){ align=center }
          <figcaption>Creación de servicio en modo Componer en la interfaz web</figcaption>
        </figure>

        * Para abrir los ajustes de un plugin, haz clic en la flecha al final de su fila. Por ejemplo, el plugin **Proxy inverso** define el backend de tu aplicación.
        * Cada configuración tiene una pequeña pieza de información que te ayudará a entender lo que hace.
        * Cuando termines, haz clic en el botón **Guardar y aplicar** para guardar la configuración.

    === "Modo sin procesar"

        En este modo, puedes introducir la configuración directamente como si editaras el archivo `variables.env`.

        <figure markdown>
          ![Creación de servicio en modo Sin procesar en la interfaz web](assets/img/ui-create-service-raw.png){ align=center }
          <figcaption>Creación de servicio en modo Sin procesar en la interfaz web</figcaption>
        </figure>

        * Una vez que hayas terminado de configurar el servicio, haz clic en el botón **Guardar** para guardar la configuración.

    🚀 Cuando el servicio esté en línea y la configuración aplicada, BunkerWeb lo sirve.

    <figure markdown>
      ![Página de servicios de la interfaz web](assets/img/ui-services.png){ align=center }
      <figcaption>Página de servicios de la interfaz web</figcaption>
    </figure>

    Si deseas editar el servicio, puedes hacer clic en el nombre del servicio o en el botón **Configurar el servicio** de su fila.

=== "Todo en uno"

    Cuando se utiliza la imagen Todo en Uno, los nuevos servicios se configuran añadiendo variables de entorno al comando `docker run` para el contenedor `bunkerweb-aio`. Si el contenedor ya está en ejecución, debes detenerlo y eliminarlo, y luego volver a ejecutarlo con las variables de entorno actualizadas.

    Supongamos que quieres proteger una aplicación `myapp` (que se ejecuta en otro contenedor y es accesible como `http://myapp:8080` desde BunkerWeb) y hacerla disponible en `www.example.com`. Añadirías o modificarías las siguientes variables de entorno en tu comando `docker run`:

    ```shell
    # Primero, detén y elimina el contenedor existente si está en ejecución:
    # docker stop bunkerweb-aio
    # docker rm bunkerweb-aio

    # Luego, vuelve a ejecutar el contenedor bunkerweb-aio con variables de entorno adicionales/actualizadas:
    docker run -d \
      --name bunkerweb-aio \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
      # --- Añade/modifica estas variables de entorno para tu nuevo servicio ---
      -e MULTISITE=yes \
      -e SERVER_NAME="www.example.com" \
      -e "www.example.com_USE_REVERSE_PROXY=yes" \
      -e "www.example.com_REVERSE_PROXY_HOST=http://myapp:8080" \
      -e "www.example.com_REVERSE_PROXY_URL=/" \
      # --- Incluye cualquier otra variable de entorno existente para la UI, Redis, CrowdSec, etc. ---
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    Tu contenedor de aplicación (`myapp`) y el contenedor `bunkerweb-aio` deben estar en la misma red de Docker para que BunkerWeb pueda alcanzarlo usando el nombre de host `myapp`.

    **Ejemplo de configuración de red:**
    ```shell
    # 1. Crea una red de Docker personalizada (si aún no lo has hecho):
    docker network create my-app-network

    # 2. Ejecuta tu contenedor de aplicación en esta red:
    docker run -d --name myapp --network my-app-network tu-imagen-de-aplicacion

    # 3. Añade --network my-app-network al comando docker run de bunkerweb-aio:
    docker run -d \
      --name bunkerweb-aio \
      --network my-app-network \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
    #   ... (todas las demás variables de entorno relevantes como se muestra en el ejemplo principal anterior) ...
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    Asegúrate de reemplazar `myapp` con el nombre o IP real de tu contenedor de aplicación y `http://myapp:8080` con su dirección y puerto correctos.

=== "Archivo variables.env de Linux"

    Asumimos que has seguido la [Configuración básica](#__tabbed_1_2) y que la integración con Linux está funcionando en tu máquina.

    Puedes crear un nuevo servicio editando el archivo `variables.env` ubicado en el directorio `/etc/bunkerweb/`.

    ```shell
    nano /etc/bunkerweb/variables.env
    ```

    Luego puedes añadir la siguiente configuración:

    ```shell
    SERVER_NAME=www.example.com
    MULTISITE=yes
    www.example.com_USE_REVERSE_PROXY=yes
    www.example.com_REVERSE_PROXY_URL=/
    www.example.com_REVERSE_PROXY_HOST=http://myapp:8080
    ```

    Luego puedes recargar el servicio `bunkerweb-scheduler` para aplicar los cambios.

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

=== "Docker"

    Asumimos que has seguido la [Configuración básica](#__tabbed_1_3) y que la integración con Docker está funcionando en tu máquina.

    Debes tener una red llamada `bw-services` para que puedas conectar tu aplicación existente y configurar BunkerWeb:

    ```yaml
    services:
      myapp:
          image: bunkerity/bunkerweb-hello:v1.0
          networks:
            - bw-services

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

    Después de eso, puedes añadir manualmente el servicio en el archivo docker compose que creaste en el paso anterior:

    ```yaml
    ...

    services:
      ...
      bw-scheduler:
        ...
        environment:
          ...
          SERVER_NAME: "www.example.com" # Cuando usas la integración con Docker, puedes establecer la configuración directamente en el programador, asegúrate de establecer el nombre de dominio correcto
          MULTISITE: "yes" # Habilita el modo multisitio para que puedas añadir múltiples servicios
          www.example.com_USE_REVERSE_PROXY: "yes"
          www.example.com_REVERSE_PROXY_URL: "/"
          www.example.com_REVERSE_PROXY_HOST: "http://myapp:8080"
          ...
    ```

    Luego puedes reiniciar el servicio `bw-scheduler` para aplicar los cambios.

    ```shell
    docker compose down bw-scheduler && docker compose up -d bw-scheduler
    ```

=== "Etiquetas de Docker autoconf"

    Asumimos que has seguido la [Configuración básica](#__tabbed_1_4) y que la integración de autoconfiguración de Docker está funcionando en tu máquina.

    Debes tener una red llamada `bw-services` para que puedas conectar tu aplicación existente y configurar BunkerWeb con etiquetas:

    ```yaml
    services:
      myapp:
          image: bunkerity/bunkerweb-hello:v1.0
          networks:
            - bw-services
          labels:
            - "bunkerweb.SERVER_NAME=www.example.com"
            - "bunkerweb.USE_REVERSE_PROXY=yes"
            - "bunkerweb.REVERSE_PROXY_URL=/"
            - "bunkerweb.REVERSE_PROXY_HOST=http://myapp:8080"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

    Hacer esto creará automáticamente un nuevo servicio con las etiquetas proporcionadas como configuración.

=== "Anotaciones de Kubernetes"

    Asumimos que has seguido la [Configuración básica](#__tabbed_1_5) y que la pila de Kubernetes está funcionando en tu clúster.

    Supongamos que tienes un Despliegue típico con un Servicio para acceder a la aplicación web desde dentro del clúster:

    ```yaml
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: app
      labels:
        app: app
    spec:
      replicas: 1
      selector:
        matchLabels:
          app: app
      template:
        metadata:
          labels:
            app: app
        spec:
          containers:
          - name: app
            image: bunkerity/bunkerweb-hello:v1.0
            ports:
            - containerPort: 8080
    ---
    apiVersion: v1
    kind: Service
    metadata:
      name: svc-app
    spec:
      selector:
        app: app
      ports:
        - protocol: TCP
          port: 80
          targetPort: 8080
    ```

    Aquí está la definición de Ingress correspondiente para servir y proteger la aplicación web:

    ```yaml
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: ingress
      annotations:
        bunkerweb.io/DUMMY_SETTING: "value"
    spec:
      rules:
        - host: www.example.com
          http:
            paths:
              - path: /
                pathType: Prefix
                backend:
                  service:
                  name: svc-app
                  port:
                    number: 80
    ```

=== "Etiquetas de Swarm"

    Asumimos que has seguido la [Configuración básica](#__tabbed_1_5) y que la pila de Swarm está funcionando en tu clúster y conectada a una red llamada `bw-services` para que puedas conectar tu aplicación existente y configurar BunkerWeb con etiquetas:

    ```yaml
    services:
      myapp:
        image: bunkerity/bunkerweb-hello:v1.0
        networks:
          - bw-services
        deploy:
          placement:
            constraints:
              - "node.role==worker"
          labels:
          - "bunkerweb.SERVER_NAME=www.example.com"
          - "bunkerweb.USE_REVERSE_PROXY=yes"
          - "bunkerweb.REVERSE_PROXY_URL=/"
          - "bunkerweb.REVERSE_PROXY_HOST=http://myapp:8080"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

## Para saber más

¡Felicidades! Acabas de instalar BunkerWeb y de asegurar tu primer servicio web. Ten en cuenta que BunkerWeb ofrece mucho más, tanto en términos de seguridad como de integraciones con otros sistemas y soluciones. Aquí tienes una lista de recursos y acciones que pueden ayudarte a seguir profundizando en el conocimiento de la solución:

- Únete a la comunidad de Bunker: [Discord](https://discord.com/invite/fTf46FmtyD), [LinkedIn](https://www.linkedin.com/company/bunkerity/), [GitHub](https://github.com/bunkerity), [X (Anteriormente Twitter)](https://x.com/bunkerity)
- Echa un vistazo al [blog oficial](https://www.bunkerweb.io/blog?utm_campaign=self&utm_source=doc)
- Explora [casos de uso avanzados](advanced.md) en la documentación
- [Ponte en contacto con nosotros](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc) para discutir las necesidades de tu organización
