# Actualización

## Actualización desde 1.6.X

### Protección contra la reutilización de códigos de dos factores

Actualice todas las réplicas de la interfaz web a la vez: la protección contra la reutilización de los códigos de dos factores ahora se guarda en la base de datos compartida y solo cubre las réplicas que ejecutan esta versión. Durante la migración, un código de autenticación ya mostrado puede rechazarse durante un máximo de 33 segundos; use un código más reciente después de ese intervalo. Mantenga las claves de cifrado TOTP existentes disponibles para cada réplica de la interfaz, como se describe en [Solución de problemas de la interfaz web](troubleshooting.md#web-ui). El contador de reutilización no sustituye a esas claves. Mientras la base de datos esté en modo de solo lectura, los códigos se aceptan sin protección contra la reutilización hasta que vuelva a admitir escrituras.

### Campo de usuario del registro de acceso predeterminado

El `LOG_FORMAT` predeterminado ahora imprime `$bw_log_user` donde antes imprimía `$remote_user`. La línea mantiene los mismos campos, pero el valor cambia: aparece el nombre establecido por un plugin de inicio de sesión (autenticación básica, plugins de inicio de sesión PRO), y un nombre enviado en la cabecera `Authorization: Basic` que contenga algo que no sean letras, dígitos y `. @ + _ % -`, o que tenga más de 256 caracteres, se imprime como `-` en lugar del texto sin procesar. Un `LOG_FORMAT` personalizado no cambia. Los nombres de los inicios de sesión PRO llegan ahora a sus registros de acceso, a syslog y a los flujos SIEM. Consulte [Registros de acceso y de errores](advanced.md#access-and-error-logs).

### Cambios que pueden afectar a la actualización a 1.6.21

- Cada solicitud a la API que incluya credenciales HTTP Basic cuenta tanto para el límite de la ruta como para `API_RATE_LIMIT_AUTH` (por defecto, `10r/m`). Este segundo límite se aplica a cada cliente en el conjunto de las rutas. Si tus scripts usan autenticación Basic en cada llamada, aumenta `API_RATE_LIMIT_AUTH` o llama una vez a `POST /auth` y usa el [token Biscuit](api.md#autenticacion-y-autorizacion) recibido como token Bearer en las llamadas siguientes.
- Al iniciarse, la interfaz web sustituye sus archivos de claves por el par `BISCUIT_PUBLIC_KEY` y `BISCUIT_PRIVATE_KEY` proporcionado mediante variables de entorno o secretos de Docker, al igual que la API. La interfaz no arranca si solo se configura una clave, si alguna tiene un formato incorrecto o si las claves no forman un par. Deja ambas variables sin definir para seguir usando los archivos de claves válidos existentes.
- **ModSecurity 3.0.19 y ModSecurity-nginx 1.0.6** (versiones de seguridad de sus proyectos): el XML con un subconjunto interno `DOCTYPE`, una versión distinta de `1.0` o una codificación incompatible con ASCII, y los cuerpos multipart ambiguos (delimitador sin comillas con `=`, `:` o `/`, parte multipart anidada como un archivo `.mht`, `;` tras el nombre de archivo) ahora se rechazan con un 400. Cuando se deniega una solicitud, una `error_page` personalizada hacia una location con nombre sin `modsecurity off;` se sustituye por la página de NGINX, salvo que esa location responda con `return` o una redirección. Añada `modsecurity off;` en esa location solo si sirve la página por sí misma: con `proxy_pass`, las solicitudes denegadas llegarían a ese backend. Las reglas personalizadas ven `SERVER_NAME` en minúsculas y `FILES_TMPNAMES` por nombre de campo. Pruebe las subidas de archivos y los clientes XML tras actualizar.
    - `Range` se ignora en las respuestas estáticas y en caché (para excluir una ruta, vea [ModSecurity](features.md#modsecurity)). En las reglas personalizadas, una exclusión por expresión regular ya solo cubre su propia colección, y las reglas de fase 2 se ejecutan incluso con `SecRequestBodyAccess Off`.
    - Un programa externo de `@inspectFile` que no da veredicto (no arranca, su salida no se puede leer o no escribe nada) ahora cuenta como coincidencia: una regla `deny` bloquea la solicitud.
    - Con `SecParseXmlIntoArgs`, los atributos XML pasan a ser argumentos, y un cuerpo que usa una entidad con nombre de una DTD externa (como `&nbsp;` en XHTML) se rechaza con un 400.
    - Entre las directivas `modsecurity_rules` y `modsecurity_rules_file` de un mismo bloque, ahora gana el `SecRuleEngine`, `SecDefaultAction` o límite posterior. Hasta ahora se conservaban el primer `SecRuleEngine` y el primer límite. Revise sus propias directivas:
        - En una configuración personalizada de tipo `server-http`, su directiva se lee antes que las reglas de BunkerWeb. Un `modsecurity_rules 'SecRuleEngine Off';` ahí ya no desactiva la inspección: las solicitudes que pasaban ahí ahora pueden bloquearse. Ponga `SecRuleEngine Off` en una configuración personalizada de tipo `modsec`.
        - En una configuración personalizada de tipo `http` con el CRS global, su directiva se lee después de las reglas de BunkerWeb. Un `modsecurity_rules 'SecRuleEngine Off';` ahí se ignoraba. Ahora desactiva la inspección en el servidor por defecto: las solicitudes que se bloqueaban ahí pasan.
- **OWASP CRS 4.32.0** espera cada entrada de `tx.allowed_methods` y `tx.allowed_http_versions` entre barras verticales (`|GET| |POST|`). BunkerWeb escribe la lista de métodos a partir de `ALLOWED_METHODS`, así que solo afecta a sus propias configuraciones personalizadas `modsec-crs` y `crs-plugins-before`. Una lista separada por espacios se sigue leyendo, así que no tiene que reescribir la suya. Mientras los componentes tengan versiones distintas, las peticiones se siguen inspeccionando con la configuración que BunkerWeb generó antes de la actualización. Si tiene configuraciones personalizadas de ModSecurity, actualice el programador y las instancias a la vez. La versión 3 del CRS conserva el formato antiguo.
    - `ALLOWED_METHODS` ahora tiene prioridad sobre un `tx.allowed_methods` propio, también con `USE_MODSECURITY_GLOBAL_CRS=yes`, como ya ocurría por servicio. Borre su ajuste y use `ALLOWED_METHODS`. La regla de BunkerWeb es ahora la `9800400`, así que un `SecRuleRemoveById 900200` existente ya no le afecta.
    - Si excluyó la regla `942190` para corregir un falso positivo, excluya también `942570`: parte de sus comprobaciones se movió allí.
    - Ahora se bloquean: las URL que terminan en `.lock` (regla `920440`), un User-Agent que es exactamente `useragent` (`913100`), una respuesta con el mensaje de PHP `Session object destruction failed` (`953100`), una ruta con un terminador de línea Unicode (`921290`) y la página generada por `phpinfo()` (`953130`). Para servir un archivo `.lock`, añada esta configuración personalizada `modsec-crs` (la regla `930130` ya rechazaba `yarn.lock` y `composer.lock`, y esta configuración no la elimina):

        ```apache
        SecRule REQUEST_BASENAME "@streq flake.lock" "id:1000,phase:1,pass,t:none,nolog,ctl:ruleRemoveById=920440"
        ```

- **SAML PRO con sesiones en Redis:** un inicio de sesión en curso durante la actualización falla una vez y debe iniciarse de nuevo.

### Cambios que pueden afectar a la actualización a 1.6.19

Revisa estos puntos antes de actualizar desde 1.6.18 o una versión anterior:

- **Claves Biscuit de la API:** `BISCUIT_PRIVATE_KEY` y `BISCUIT_PUBLIC_KEY` sustituyen los archivos de claves guardados. Si los valores configurados difieren de los archivos, dejarán de funcionar los tokens emitidos antes de actualizar. Véase [Autenticación y autorización](api.md#autenticacion-y-autorizacion).
- **Archivo inicial de ACL de la API:** una entrada con `false` revoca el permiso y `"admin": false` retira el privilegio de administrador. Los valores que no sean booleanos JSON se ignoran con un aviso. La versión 1.6.18 interpretaba `"admin": "false"` como verdadero. Revisa el archivo y los permisos guardados. Véase [Permisos y ACL](api.md#permisos-y-acl).
- **mTLS y HTTP:** las solicitudes que debe proteger mTLS ahora se redirigen a HTTPS. Para recuperar el comportamiento anterior, configura `MTLS_HTTP_POLICY=allow`. Véase [Mutual TLS](features.md#mutual-tls).
- **mTLS y lista blanca:** los clientes de la lista blanca también necesitan certificado de cliente donde lo exija mTLS. Para recuperar el orden anterior, configura `PLUGINS_ORDER_ACCESS=ssl whitelist mtls`. El orden solo afecta a la comprobación de rutas en Lua; no elimina el certificado de cliente que NGINX exige en todo el servidor. Véase [Mutual TLS](features.md#mutual-tls).
- **Interfaz web y TLS de Redis:** la interfaz web ahora aplica `REDIS_SSL_VERIFY` (por defecto, `no`) a todas sus conexiones TLS con Redis. Para mantener la verificación de certificados, configura `REDIS_SSL_VERIFY=yes` antes de actualizar y comprueba que la interfaz confíe en la autoridad certificadora emisora. Véase [Redis](features.md#redis).

### Procedimiento

=== "Docker"

    === "Actualización sencilla con el script de instalación"

        El mismo script que crea instalaciones de Docker también actualiza un stack
        generado por él. Ejecútalo desde el directorio que contiene tu
        `docker-compose.yml` y tu `.env` (o indícalo con `--compose-dir`):

        ```bash
        # Descarga el script y su suma de verificación
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

        # Verifica la suma de verificación
        sha256sum -c install-bunkerweb.sh.sha256

        # Si la verificación es correcta, ejecuta el script
        chmod +x install-bunkerweb.sh
        sudo ./install-bunkerweb.sh --docker --compose-dir /path/to/your/stack
        ```

        !!! danger "Aviso de seguridad"
            **Verifica siempre la integridad del script de instalación antes de ejecutarlo.**

            Descarga el archivo de suma de verificación y usa una herramienta como `sha256sum` para confirmar que el script no ha sido alterado ni manipulado.

            Si la verificación falla, **no ejecutes el script**: puede no ser seguro.

        !!! warning "Solo para stacks creados por este script"
            La actualización reconoce un stack por la cabecera
            `generated by install-bunkerweb.sh` de su archivo `.env`. Un
            `docker-compose.yml` escrito a mano, un contenedor All-In-One o un
            despliegue en Swarm/Kubernetes no se actualizan con el script: usa la
            pestaña **Manual** para esos casos.

        * **Cómo funciona**:

            1. Detección
                * Lee el tipo de instalación (full, manager, worker, scheduler, ui, api) desde el `.env`, así que nunca tienes que volver a indicar tu topología.
                * Recupera los secretos, los puertos del host, la lista de workers y el nombre de proyecto de Compose desde el `.env`, de modo que una actualización no puede rotar la contraseña de la base de datos, invalidar los secretos 2FA almacenados ni mover tus puertos publicados. Cuando una clave se repite se usa la última asignación; se acepta un prefijo `export` opcional y los valores explícitos de la línea de comandos siguen teniendo prioridad. Las comillas, la interpolación, los escapes y cualquier otra sintaxis dotenv no admitida se rechazan antes de reescribir el archivo; usa la vía de actualización manual para esos archivos.
                * Conserva el motor de base de datos con el que se instaló la pila (una pila creada antes de la elección de `--database` se considera MariaDB). Pedir otro motor con `--database` detiene el script antes de cambiar nada, porque los datos no se migran.
                * Lee la versión que realmente se está ejecutando desde el contenedor en lugar de fiarse de la etiqueta de imagen, así se detectan correctamente tanto una etiqueta móvil ([todas las etiquetas](integrations.md#docker-image-tags): `latest`, `testing`, `1.6`, la última versión 1.6.x, que se mantiene en 1.6 cuando sale la 1.7, o `1.6-edge`, la última versión candidata o versión final 1.6.x) como una actualización anterior interrumpida.
            2. Decisión de actualización
                * Ya se ejecuta la misma versión: muestra el estado del stack y termina.
                * Versión de destino más antigua: **se rechaza**. BunkerWeb no tiene migración de reversión, por lo que el scheduler no arrancaría y entraría en un bucle de reinicios. Consulta [Reversión](#rollback) para la vía admitida.
                * En cualquier otro caso: pide confirmación (o continúa directamente con `-y`).
            3. Copia de seguridad previa
                * Ejecuta `bwcli plugin backup save` dentro del contenedor del scheduler y copia el archivo al host.
                * Destino: `--backup-dir`, o una ruta generada como `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Cancela la actualización si la copia falla, salvo que pases `--no-auto-backup`.
                * Se omite en los stacks `worker`, `ui` y `api`, que no tienen base de datos propia.
            4. Actualización de archivos
                * El `.env` se reescribe con la nueva etiqueta de imagen; se conserva cualquier entrada que hayas añadido a mano.
                * El `docker-compose.yml` solo se regenera si sigue coincidiendo con lo que produjo el script, así que tus ediciones locales sobreviven. Usa `--overwrite-compose` para regenerar un archivo normal de todos modos. Los archivos Compose enlazados simbólicamente se conservan siempre. En ambos casos se guarda una copia `.bak.<marca de tiempo>`.
            5. Aplicación y verificación
                * `docker compose pull` y después `docker compose up -d`: solo se recrean los contenedores cuya imagen ha cambiado, por lo que la interrupción es menor que con un ciclo completo de `down`/`up`.
                * Si un paso falla antes de la recreación, se restauran tanto el `.env` anterior como el `docker-compose.yml`. Una vez iniciada la recreación, el script no revierte los binarios automáticamente porque el esquema de la base de datos puede haber cambiado ya.
                * Después, el script comprueba los ID de imagen esperados, la salud de los contenedores y los cambios en los contadores de reinicio. Exige dos observaciones saludables separadas al menos diez segundos antes de informar del éxito; los reinicios históricos de un contenedor reutilizado no hacen fallar por sí solos una actualización.
                * Si los servicios no se confirman saludables dentro del tiempo de espera, el stack se deja en ejecución, no se revierte nada y el script termina con el estado 2 en lugar de informar de una actualización fallida; da más margen a un primer arranque lento con `--docker-wait-timeout N`.

        * **Opciones útiles**:

            | Opción                  | Efecto                                                                                  |
            | ----------------------- | --------------------------------------------------------------------------------------- |
            | `--compose-dir PATH`    | Directorio que contiene el stack (por defecto: el directorio actual)                    |
            | `-v, --version VERSION` | Versión de destino; la etiqueta de imagen se deriva de ella                             |
            | `--image-tag TAG`       | Etiqueta de imagen de destino directamente, en lugar de derivarla                       |
            | `--backup-dir PATH`     | Dónde guardar la copia de seguridad previa                                              |
            | `--no-auto-backup`      | Omitir la copia automática (la copia manual pasa a ser responsabilidad tuya)            |
            | `--overwrite-compose`   | Regenerar `docker-compose.yml` aunque se haya editado localmente                        |
            | `--force-type-change`   | Permitir que el stack cambie de topología (destructivo)                                 |
            | `--no-pull`             | No descargar las imágenes antes de recrear el stack                                     |
            | `--docker-wait-timeout N` | Segundos de espera hasta que el stack esté saludable (por defecto: 600)               |
            | `-y, --yes`             | Ejecución desatendida; sin esta opción, las invocaciones por tubería terminan con error |

    === "Manual"

        1.  **Hacer copia de seguridad de la base de datos**:

            - Antes de proceder con la actualización de la base de datos, asegúrate de realizar una copia de seguridad completa del estado actual de la base de datos.
            - Utiliza las herramientas adecuadas para hacer una copia de seguridad de toda la base de datos, incluyendo datos, esquemas y configuraciones.

            ```bash
            docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory <scheduler_container> bwcli plugin backup save
            ```

            ```bash
            docker cp <scheduler_container>:/path/to/backup/directory /path/to/backup/directory
            ```

        2.  **Actualizar BunkerWeb**:
            - Actualiza BunkerWeb a la última versión.
                1.  **Actualiza el archivo Docker Compose**: Actualiza el archivo Docker Compose para usar la nueva versión de la imagen de BunkerWeb.
                    ```yaml
                    services:
                        bunkerweb:
                            image: bunkerity/bunkerweb:1.6.21-rc1
                            ...
                        bw-scheduler:
                            image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
                            ...
                        bw-autoconf:
                            image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
                            ...
                        bw-ui:
                            image: bunkerity/bunkerweb-ui:1.6.21-rc1
                            ...
                    ```

                2.  **Reinicia los contenedores**: Reinicia los contenedores para aplicar los cambios.
                    ```bash
                    docker compose down
                    docker compose up -d
                    ```

        3.  **Revisa los registros**: Revisa los registros del servicio del programador para asegurarte de que la migración fue exitosa.

            ```bash
            docker compose logs <scheduler_container>
            ```

        4.  **Verifica la base de datos**: Verifica que la actualización de la base de datos fue exitosa revisando los datos y las configuraciones en el nuevo contenedor de la base de datos.

=== "Todo en uno"

    La [imagen All-In-One](integrations.md#all-in-one-aio-image) agrupa BunkerWeb, el Programador, la interfaz web y, opcionalmente, la API, Redis y CrowdSec en un **único contenedor** llamado `bunkerweb-aio` por defecto. Todo el estado persistente — base de datos SQLite, caché, configuraciones personalizadas, plugins, copias de seguridad y datos de Redis/CrowdSec — vive en el volumen `/data`, por lo que actualizar consiste en reemplazar el contenedor conservando ese volumen.

    1. **Requisitos previos**:

        - Anota el tag de la imagen que estás ejecutando actualmente y el nombre del volumen `/data` (o bind mount) para reutilizar exactamente el mismo después de la actualización.

        !!! warning "Conserva el volumen `/data`"
            **Nunca elimines el volumen `/data` durante una actualización.** Contiene la base de datos, el estado integrado de Redis y CrowdSec, tus configuraciones personalizadas y tus copias de seguridad. Reemplazar el contenedor es seguro; borrar el volumen no lo es.

        !!! tip "Bases de datos externas"
            Si ejecutas el AIO con una base de datos externa (`DATABASE_URI` apuntando a MySQL/MariaDB/PostgreSQL), el archivo SQLite bajo `/data` no se usa; asegúrate de respaldar también esa base de datos externa con tus herramientas habituales.

    2. **Hacer copia de seguridad de la base de datos**:

        - Antes de proceder con la actualización de la base de datos, asegúrate de realizar una copia de seguridad completa del estado actual de la base de datos. El Programador se ejecuta dentro del contenedor `bunkerweb-aio`, por lo que el comando de copia de seguridad se ejecuta allí directamente.

        ```bash
        docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory bunkerweb-aio bwcli plugin backup save
        ```

        ```bash
        docker cp bunkerweb-aio:/path/to/backup/directory /path/to/backup/directory
        ```

    3. **Actualizar BunkerWeb**:

        === "docker run"

            3. **Detén y elimina el contenedor actual** (se conserva el volumen `/data`):
                ```bash
                docker stop bunkerweb-aio
                docker rm bunkerweb-aio
                ```

            4. **Descarga la nueva imagen**:
                ```bash
                docker pull bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                ```

            5. **Vuelve a crear el contenedor** con las mismas opciones, reutilizando el mismo volumen `/data`, puertos y variables de entorno que antes:
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                ```

        === "Docker Compose"

            6. **Actualiza el archivo Docker Compose**: Actualiza el archivo Docker Compose para usar la nueva versión de la imagen All-In-One.
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                        ...
                ```

            7. **Reinicia el contenedor**: Reinicia el contenedor para aplicar los cambios. El volumen `/data` se vuelve a adjuntar automáticamente.
                ```bash
                docker compose down
                docker compose up -d
                ```

    4. **Revisa los registros**: Revisa los registros del contenedor para asegurarte de que la migración realizada por el Programador integrado fue exitosa.

        ```bash
        docker logs bunkerweb-aio
        ```

    5. **Verifica la actualización**:
        - Confirma que el contenedor está ejecutándose y sano:
            ```bash
            docker ps --filter name=bunkerweb-aio
            ```
            La columna `STATUS` debe mostrar `(healthy)` una vez que pasen las comprobaciones de inicio.
        - Confirma la versión en ejecución:
            ```bash
            docker exec bunkerweb-aio cat /usr/share/bunkerweb/VERSION
            ```
            La versión también se puede revisar desde la interfaz web en *Support*.
        - Verifica en la interfaz web que tus servicios, ajustes y configuraciones personalizadas están intactos, y que tus sitios siguen sirviéndose por HTTP/HTTPS.

=== "Linux"

    === "Actualización fácil usando el script de instalación"

        * **Inicio rápido**:

            Para empezar, descarga el script de instalación y su suma de verificación, luego verifica la integridad del script antes de ejecutarlo.

            ```bash
            # Download the script and its checksum
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

            # Verify the checksum
            sha256sum -c install-bunkerweb.sh.sha256

            # Si la verificación es exitosa, ejecuta el script
            chmod +x install-bunkerweb.sh
            sudo ./install-bunkerweb.sh
            ```

            !!! danger "Aviso de seguridad"
                **Siempre verifica la integridad del script de instalación antes de ejecutarlo.**

                Descarga el archivo de suma de verificación y usa una herramienta como `sha256sum` para confirmar que el script no ha sido alterado o manipulado.

                Si la verificación de la suma de verificación falla, **no ejecutes el script**—puede no ser seguro.

        !!! tip "Interfaz de actualización interactiva"
            El flujo de actualización usa la misma TUI que las instalaciones nuevas: indicaciones en línea con [gum](https://github.com/charmbracelet/gum), con respaldo en los diálogos `whiptail` y, finalmente, en indicaciones de texto plano si gum no puede obtenerse. El binario `gum` se descarga desde la [release de GitHub](https://github.com/charmbracelet/gum/releases) oficial (SHA256 fijado, verificación cosign cuando cosign está instalado) y se ejecuta desde un directorio temporal que se elimina al salir — no se instala ningún paquete del sistema y no se añade ninguna fuente apt/dnf. Pasa `--no-tui` (o establece `BW_INSTALL_TUI=no`) para saltar todos los niveles de TUI, o `--tui` para exigir una TUI operativa. Para actualizaciones totalmente desatendidas, pasa `-y` / `--yes` con los flags relevantes — las invocaciones por tubería (`curl … | bash`) salen con un error claro en lugar de aceptar silenciosamente cada valor predeterminado. **Actualizaciones aisladas (air-gapped)**: combina `--no-tui --yes` para que no se haga ninguna llamada de red para la capa de TUI.

        * **Cómo funciona**:

            El mismo script de instalación multipropósito utilizado para instalaciones nuevas también puede realizar una actualización in situ. Cuando detecta una instalación existente y una versión de destino diferente, cambia al modo de actualización y aplica el siguiente flujo de trabajo:

            1. Detección y validación
                * Detecta el SO/versión y confirma la matriz de soporte.
                * Lee la versión de BunkerWeb actualmente instalada desde `/usr/share/bunkerweb/VERSION`.
            2. Decisión de actualización
                * Si la versión solicitada ya está instalada, el script termina sin cambios. En modo interactivo ofrece mostrar el estado.
                * Si la versión solicitada es anterior, la rechaza antes de modificar paquetes, bloqueos o servicios, porque la base de datos no se revierte. Para volver a una versión anterior, restaure una copia según la sección de reversión.
                * Si la versión solicitada es posterior, inicia la actualización.
            3. Comprobación de paquetes
                * Determina las versiones de BunkerWeb y NGINX que requiere el paquete de destino.
                * Guarda y retira los bloqueos de `apt-mark hold` o `dnf versionlock` para `bunkerweb` y `nginx` para instalar las versiones requeridas.
                * Comprueba ambos paquetes mediante una operación de solo descarga. Si algún paquete no está disponible o no se puede resolver, cancela antes de detener los servicios.
            4. (Opcional) Copia de seguridad automática previa a la actualización
                * Si `bwcli` y el programador están disponibles y la copia de seguridad automática está habilitada, crea una copia de seguridad a través del plugin de copia de seguridad incorporado.
                * Destino: ya sea el directorio que proporcionaste con `--backup-dir` o una ruta generada como `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Puedes deshabilitar esto con `--no-auto-backup` (la copia de seguridad manual entonces se convierte en tu responsabilidad).
                * Si el comando de copia de seguridad falla, el script se detiene antes de reemplazar los paquetes. En modo interactivo puedes continuar sin copia. Si no se encuentra `bwcli` o no se puede crear el directorio de copia de seguridad, muestra una advertencia, omite la copia y continúa con la actualización.
            5. Parada de servicios
                * Detiene los servicios activos entre `bunkerweb`, `bunkerweb-api`, `bunkerweb-ui` y `bunkerweb-scheduler` para una actualización coherente, como en el procedimiento manual.
            6. Instalación
                * Instala el nuevo paquete de BunkerWeb y la versión de NGINX que requiere, incluso si NGINX estaba bloqueado.
                * Vuelve a bloquear los paquetes en las versiones actualizadas.
                * Reinicia los servicios que se ejecutaban antes de la actualización.
            7. Finalización y estado
                * Muestra el estado de systemd para los servicios principales y los próximos pasos.
                * Sustituye el código de la aplicación y los archivos gestionados. Tus archivos de configuración se conservan y el programador migra el esquema de la base de datos a la nueva versión cuando arranca.

            Comportamientos clave / notas:

            * El script no edita tu `/etc/bunkerweb/variables.env`, pero el programador ejecuta la migración de la base de datos (`alembic upgrade head`) cuando arranca con la nueva versión, y el esquema nunca se revierte.
            * La reversión requiere una copia de seguridad verificada previa a la actualización. Si la copia automática se omitió, falló o estaba deshabilitada, haz y comprueba una copia manual antes de actualizar, y restaura desde ella con la sección de Reversión a continuación.
            * Si falla la instalación de paquetes, el script reinicia los servicios que detuvo y restaura los bloqueos originales cuando puede verificar el estado de los paquetes. En caso contrario, conserva el estado e indica los comandos de recuperación.
            * Los registros para la solución de problemas permanecen en `/var/log/bunkerweb/`.

        * **Comportamiento según el modo**:

            - La actualización conserva el tipo de instalación. Lee la marca `/usr/share/bunkerweb/INSTALL_TYPE` y, en hosts antiguos que no la tienen, deduce el tipo a partir de las unidades de systemd. Para seleccionar el tipo, usa `--full`, `--manager`, `--worker`, `--scheduler-only`, `--ui-only` o `--api-only`. Si eliges un tipo distinto del detectado, debes añadir `--force-type-change`.
            - El instalador valida los argumentos antes de detectar la actualización. Por ejemplo, si indicas `--worker` en modo no interactivo, debes pasar también `--manager-ip`. Durante la actualización se omite la configuración de una instalación nueva y se reinician los servicios que estaban activos.

            Resumen de la reversión:

            * Usa el directorio de copia de seguridad generado (o tu copia de seguridad manual) + los pasos en la sección de Reversión para restaurar la base de datos, luego reinstala la versión anterior de la imagen/paquete y vuelve a bloquear los paquetes.

        *  **Opciones de línea de comandos**:

            Puedes realizar actualizaciones desatendidas con los mismos indicadores utilizados para la instalación. Los más relevantes para las actualizaciones:

            | Opción                  | Propósito                                                                                                                                     |
            | :---------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------- |
            | `-v, --version <X.Y.Z>` | Versión de BunkerWeb de destino a la que actualizar.                                                                                          |
            | `-y, --yes`             | No interactivo (asume la confirmación de la actualización y habilita la copia de seguridad automática a menos que se use `--no-auto-backup`). |
            | `--tui`                 | Fuerza una TUI (gum o whiptail). Aborta si ninguna puede instalarse.                                                                          |
            | `--no-tui`              | Salta todos los niveles de TUI y usa indicaciones de texto plano. Equivale a `BW_INSTALL_TUI=no`.                                             |
            | `--backup-dir <RUTA>`   | Destino para la copia de seguridad automática previa a la actualización. Se crea si no existe.                                                |
            | `--no-auto-backup`      | Omitir la copia de seguridad automática (NO recomendado). Debes tener una copia de seguridad manual.                                          |
            | `-q, --quiet`           | Suprimir la salida (combinar con registro / monitoreo).                                                                                       |
            | `-f, --force`           | Continuar en una versión de SO no compatible.                                                                                                 |
            | `--dry-run`             | Mostrar el entorno detectado, las acciones previstas y luego salir sin cambiar nada.                                                          |

            Ejemplos:

            ```bash
            # Actualizar a 1.6.21~rc1 interactivamente (pedirá confirmación para la copia de seguridad)
            sudo ./install-bunkerweb.sh --version 1.6.21~rc1

            # Actualización no interactiva con copia de seguridad automática a un directorio personalizado
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --backup-dir /var/backups/bw-2025-01 -y

            # Actualización desatendida silenciosa (salida suprimida) – depende de la copia de seguridad automática predeterminada
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 -y -q

            # Realizar una ejecución de prueba (plan) sin aplicar cambios
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --dry-run

            # Actualizar omitiendo la copia de seguridad automática (NO recomendado)
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --no-auto-backup -y
            ```

            !!! warning "Omitir copias de seguridad"
                Usar `--no-auto-backup` sin tener una copia de seguridad manual verificada puede resultar en una pérdida de datos irreversible si la actualización encuentra problemas. Siempre mantén al menos una copia de seguridad reciente y probada.

    === "Manual"

        1. **Hacer copia de seguridad de la base de datos**:

            - Antes de proceder con la actualización de la base de datos, asegúrate de realizar una copia de seguridad completa del estado actual de la base de datos.
            - Utiliza las herramientas adecuadas para hacer una copia de seguridad de toda la base de datos, incluyendo datos, esquemas y configuraciones.

            ??? warning "Información para usuarios de Red Hat Enterprise Linux (RHEL) 8.10"
                Si estás usando **RHEL 8.10** y planeas usar una **base de datos externa**, necesitarás instalar el paquete `mysql-community-client` para asegurar que el comando `mysqldump` esté disponible. Puedes instalar el paquete ejecutando los siguientes comandos:

                === "MySQL/MariaDB"

                    1. **Instalar el paquete de configuración del repositorio de MySQL**

                        ```bash
                        sudo dnf install https://dev.mysql.com/get/mysql80-community-release-el8-9.noarch.rpm
                        ```

                    2. **Habilitar el repositorio de MySQL**

                        ```bash
                        sudo dnf config-manager --enable mysql80-community
                        ```

                    3. **Instalar el cliente de MySQL**

                        ```bash
                        sudo dnf install mysql-community-client
                        ```

                === "PostgreSQL"

                    4. **Instalar el paquete de configuración del repositorio de PostgreSQL**

                        ```bash
                        dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
                        ```

                    5. **Instalar el cliente de PostgreSQL**

                        ```bash
                        dnf install postgresql<version>
                        ```

            ```bash
            BACKUP_DIRECTORY=/path/to/backup/directory bwcli plugin backup save
            ```

        1. **Actualizar BunkerWeb**:
            - Actualiza BunkerWeb a la última versión.

                1. **Detener los servicios**:
                    ```bash
                    sudo systemctl stop bunkerweb
                    sudo systemctl stop bunkerweb-ui
                    sudo systemctl stop bunkerweb-scheduler
                    ```

                2. **Actualizar BunkerWeb**:

                    === "Debian/Ubuntu"

                        Primero, si has mantenido previamente el paquete de BunkerWeb, desmárcalo:

                        Puedes imprimir una lista de paquetes mantenidos con `apt-mark showhold`

                        ```shell
                        sudo apt-mark unhold bunkerweb nginx
                        ```

                        Luego, puedes actualizar el paquete de BunkerWeb:

                        ```shell
                        sudo apt update && \
                        sudo apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
                        ```

                        Para evitar que el paquete de BunkerWeb se actualice al ejecutar `apt upgrade`, puedes usar el siguiente comando:

                        ```shell
                        sudo apt-mark hold bunkerweb nginx
                        ```

                        Más detalles en la [página de integración con Linux](integrations.md#__tabbed_1_1).

                    === "Fedora/RedHat"

                        Primero, si has mantenido previamente el paquete de BunkerWeb, desmárcalo:

                        Puedes imprimir una lista de paquetes mantenidos con `dnf versionlock list`

                        ```shell
                        sudo dnf versionlock delete package bunkerweb && \
                        sudo dnf versionlock delete package nginx
                        ```

                        Luego, puedes actualizar el paquete de BunkerWeb:

                        ```shell
                        sudo dnf makecache && \
                        sudo dnf install -y --allowerasing bunkerweb-1.6.21~rc1
                        ```

                        Para evitar que el paquete de BunkerWeb se actualice al ejecutar `dnf upgrade`, puedes usar el siguiente comando:

                        ```shell
                        sudo dnf versionlock add bunkerweb && \
                        sudo dnf versionlock add nginx
                        ```

                        Más detalles en la [página de integración con Linux](integrations.md#__tabbed_1_3).

                3. **Iniciar los servicios**:
                        ```bash
                        sudo systemctl start bunkerweb
                        sudo systemctl start bunkerweb-ui
                        sudo systemctl start bunkerweb-scheduler
                        ```
                        O reinicia el sistema:
                        ```bash
                        sudo reboot
                        ```


        3. **Revisa los registros**: Revisa los registros del servicio del programador para asegurarte de que la migración fue exitosa.

            ```bash
            journalctl -u bunkerweb --no-pager
            ```

        4. **Verifica la base de datos**: Verifica que la actualización de la base de datos fue exitosa revisando los datos y las configuraciones en el nuevo contenedor de la base de datos.
### Reversión {#rollback}

!!! failure "En caso de problemas"

    Si encuentras algún problema durante la actualización, puedes volver a la versión anterior de la base de datos restaurando la copia de seguridad tomada en el [paso 1](#__tabbed_1_1).

    Obtén soporte y más información:

    - [Solicitar soporte profesional](https://panel.bunkerweb.io/?utm_source=doc&utm_campaign=self)
    - [Crear un issue en GitHub](https://github.com/bunkerity/bunkerweb/issues)
    - [Unirse al servidor de Discord de BunkerWeb](https://discord.bunkerity.com)

=== "Docker"

    1. **Extrae la copia de seguridad si está comprimida**.

        Primero extrae el archivo zip de la copia de seguridad:

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2. **Restaura la copia de seguridad**.

        === "SQLite"

            1. **Elimina el archivo de la base de datos existente.**

                ```bash
                docker exec -u 0 -i <scheduler_container> rm -f /var/lib/bunkerweb/db.sqlite3
                ```

            2. **Restaura la copia de seguridad.**

                ```bash
                docker exec -i <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
                ```

            3. **Corrige los permisos.**

                ```bash
                docker exec -u 0 -i <scheduler_container> chown root:nginx /var/lib/bunkerweb/db.sqlite3
                docker exec -u 0 -i <scheduler_container> chmod 770 /var/lib/bunkerweb/db.sqlite3
                ```

            4. **Detén la pila.**

                ```bash
                docker compose down
                ```

        === "MySQL/MariaDB"

            1. **Restaura la copia de seguridad.**

                ```bash
                docker exec -e MYSQL_PWD=<your_password> -i <database_container> mysql -u <username> <database_name> < /path/to/backup/directory/backup.sql
                ```

            2. **Detén la pila.**

                ```bash
                docker compose down
                ```

        === "PostgreSQL"

            1. **Elimina la base de datos existente.**

                ```bash
                docker exec -i <database_container> dropdb -U <username> --force <database_name>
                ```

            2. **Vuelve a crear la base de datos.**

                ```bash
                docker exec -i <database_container> createdb -U <username> <database_name>
                ```

            3. **Restaura la copia de seguridad.**

                ```bash
                docker exec -i <database_container> psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

            4. **Detén la pila.**

                ```bash
                docker compose down
                ```

    3. **Retrocede la versión de BunkerWeb**.

        ```yaml
        services:
            bunkerweb:
                image: bunkerity/bunkerweb:<old_version>
                ...
            bw-scheduler:
                image: bunkerity/bunkerweb-scheduler:<old_version>
                ...
            bw-autoconf:
                image: bunkerity/bunkerweb-autoconf:<old_version>
                ...
            bw-ui:
                image: bunkerity/bunkerweb-ui:<old_version>
                ...
        ```

    4. **Inicia los contenedores**.

        ```bash
        docker compose up -d
        ```

=== "Todo en uno"

    El Programador se ejecuta dentro del contenedor `bunkerweb-aio`, por lo que los comandos de restauración se ejecutan allí directamente. El volumen `/data` (base de datos, configuraciones, plugins, copias de seguridad) se conserva durante todo el proceso; solo se revierte la imagen del contenedor.

    !!! tip "Bases de datos externas"
        Si ejecutas el AIO con una base de datos externa (`DATABASE_URI` apuntando a MySQL/MariaDB/PostgreSQL), el archivo SQLite bajo `/data` no se usa. Restaura esa base de datos externa con tus herramientas habituales — o con los comandos MySQL/MariaDB/PostgreSQL mostrados en la pestaña **Docker**, apuntando a tu host de base de datos — y omite los pasos SQLite siguientes.

    1. **Extrae la copia de seguridad si está comprimida**.

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2. **Restaura la copia de seguridad** (SQLite integrado):

        1. **Elimina el archivo de base de datos existente.**

            ```bash
            docker exec -u 0 -i bunkerweb-aio rm -f /var/lib/bunkerweb/db.sqlite3
            ```

        2. **Restaura la copia de seguridad.**

            ```bash
            docker exec -i bunkerweb-aio sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            ```

        3. **Corrige los permisos.**

            ```bash
            docker exec -u 0 -i bunkerweb-aio chown root:nginx /var/lib/bunkerweb/db.sqlite3
            docker exec -u 0 -i bunkerweb-aio chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

    3. **Revierte la imagen**, reutilizando el mismo volumen `/data`:

        === "docker run"

            3. **Detén y elimina el contenedor actual** (se conserva el volumen `/data`):
                ```bash
                docker stop bunkerweb-aio
                docker rm bunkerweb-aio
                ```

            4. **Descarga la imagen anterior**:
                ```bash
                docker pull bunkerity/bunkerweb-all-in-one:<old_version>
                ```

            5. **Vuelve a crear el contenedor** con las mismas opciones, puertos y el mismo volumen `/data` que antes:
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:<old_version>
                ```

        === "Docker Compose"

            6. **Actualiza el archivo Docker Compose** para usar la imagen All-In-One anterior:
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:<old_version>
                        ...
                ```

            7. **Reinicia el contenedor**. El volumen `/data` se vuelve a adjuntar automáticamente:
                ```bash
                docker compose down
                docker compose up -d
                ```

=== "Linux"

    4. **Extrae la copia de seguridad si está comprimida**.

        Primero extrae el archivo zip de la copia de seguridad:

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    5. **Detén los servicios**.

        ```bash
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    6. **Restaura la copia de seguridad**.

        === "SQLite"

            ```bash
            sudo rm -f /var/lib/bunkerweb/db.sqlite3
            sudo sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            sudo chown root:nginx /var/lib/bunkerweb/db.sqlite3
            sudo chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

        === "MySQL/MariaDB"

            ```bash
            mysql -u <username> -p <database_name> < /path/to/backup/directory/backup.sql
            ```

        === "PostgreSQL"

            1. **Elimina la base de datos existente.**

                ```bash
                dropdb -U <username> --force <database_name>
                ```

            2. **Vuelve a crear la base de datos.**

                ```bash
                createdb -U <username> <database_name>
                ```

            3. **Restaura la copia de seguridad.**

                ```bash
                psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

    7. **Inicia los servicios**.

        ```bash
        sudo systemctl start bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    8. **Retrocede la versión de BunkerWeb**.
        - Retrocede BunkerWeb a la versión anterior siguiendo los mismos pasos que al actualizar BunkerWeb en la [página de integración con Linux](integrations.md#linux)

## Actualización desde 1.5.X

### ¿Qué ha cambiado?

#### Programador

A diferencia de las versiones 1.5.X, el servicio del Programador **ya no utiliza el *proxy del socket de Docker* para obtener las instancias de BunkerWeb**. En su lugar, utiliza la nueva variable de entorno `BUNKERWEB_INSTANCES`.

!!! info "Sobre la variable de entorno `BUNKERWEB_INSTANCES`"

    Esta nueva variable es una lista de instancias de BunkerWeb separadas por espacios en este formato: `http://bunkerweb:5000 bunkerweb1:5000 bunkerweb2:5000 ...`. El programador utilizará entonces esta lista para obtener la configuración de las instancias y enviarles la configuración.

    * El prefijo `http://` es opcional.
    * El puerto es opcional y por defecto es el valor de la variable de entorno `API_HTTP_PORT`.
    * El valor predeterminado de la variable de entorno `BUNKERWEB_INSTANCES` es `127.0.0.1`.

En otras palabras, el nuevo sistema es totalmente agnóstico y genérico: el programador se encarga de gestionar una lista de instancias de BunkerWeb y no necesita preocuparse por el entorno.

!!! tip "Integraciones Autoconf/Kubernetes/Swarm"

    Si estás utilizando las integraciones `Autoconf`, `Kubernetes` o `Swarm`, puedes establecer la variable de entorno `BUNKERWEB_INSTANCES` en una cadena vacía (para que no intente enviar la configuración a la predeterminada que es `127.0.0.1`).

    **Las instancias serán obtenidas automáticamente por el controlador**. También puedes añadir instancias personalizadas a la lista que pueden no ser recogidas por el controlador.

Desde la versión `1.6`, el Programador también tiene un nuevo [sistema de comprobación de estado integrado](concepts.md), que comprobará la salud de las instancias. Si una instancia deja de estar saludable, el programador dejará de enviarle la configuración. Si la instancia vuelve a estar saludable, el programador comenzará a enviarle la configuración de nuevo.

#### Contenedor de BunkerWeb

Otro cambio importante es que las **configuraciones** que antes se declaraban en el contenedor de BunkerWeb **ahora se declaran en el programador**. Esto significa que tendrás que mover tus configuraciones del contenedor de BunkerWeb al contenedor del Programador.

Aunque las configuraciones se declaran ahora en el contenedor del Programador, **todavía necesitarás declarar las configuraciones obligatorias relacionadas con la API en el contenedor de BunkerWeb**, como la configuración `API_WHITELIST_IP`, que se utiliza para incluir en la lista blanca la dirección IP del Programador, para que pueda enviar la configuración a la instancia. Si usas `API_TOKEN`, también debes establecerlo en el contenedor de BunkerWeb (y reflejarlo en el Programador) para permitir las llamadas a la API autenticadas.

!!! warning "Configuraciones del contenedor de BunkerWeb"

    Cada configuración relacionada con la API que declares en el contenedor de BunkerWeb **tiene que ser reflejada en el contenedor del Programador** para que siga funcionando, ya que la configuración será sobrescrita por la configuración generada por el Programador.

#### Valores predeterminados y nuevas configuraciones

Hicimos nuestro mejor esfuerzo para no cambiar el valor predeterminado, pero hemos añadido muchas otras configuraciones. Se recomienda encarecidamente leer las secciones de [ajuste de seguridad](advanced.md#security-tuning) y [configuraciones](features.md) de la documentación.

!!! warning "`MODSECURITY_CRS_PLUGIN_URLS` se renombró a `MODSECURITY_CRS_PLUGINS`"

    Si configuró `MODSECURITY_CRS_PLUGIN_URLS` y actualizó a 1.6 con PostgreSQL, MariaDB o MySQL antes de la 1.6.18, el valor almacenado se perdió. Compruebe `MODSECURITY_CRS_PLUGINS` y vuelva a configurarlo si está vacío. Desde la 1.6.18, los valores se conservan al actualizar.

#### Plantillas

Hemos añadido una nueva característica llamada **plantillas**. Las plantillas proporcionan un enfoque estructurado y estandarizado para definir configuraciones y configuraciones personalizadas, consulta la sección [conceptos/plantillas](concepts.md#templates) para obtener más información.

#### Espacios de nombres de Autoconf

Hemos añadido una característica de **espacio de nombres** a las integraciones de autoconfiguración. Los espacios de nombres te permiten agrupar tus instancias y aplicarles configuraciones solo a ellas. Consulta las siguientes secciones según tu Integración para obtener más información:

- [Autoconf/espacios de nombres](integrations.md#namespaces)
- [Kubernetes/espacios de nombres](integrations.md#namespaces_1)
- [Swarm/espacios de nombres](integrations.md#namespaces_2)

### Procedimiento

1.  **Hacer copia de seguridad de la base de datos**:
      - Antes de proceder con la actualización de la base de datos, asegúrate de realizar una copia de seguridad completa del estado actual de la base de datos.
      - Utiliza las herramientas adecuadas para hacer una copia de seguridad de toda la base de datos, incluyendo datos, esquemas y configuraciones.

    === "1.5.7 y posteriores"

        === "Docker"

            ```bash
            docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory <scheduler_container> bwcli plugin backup save
            ```

            ```bash
            docker cp <scheduler_container>:/path/to/backup/directory /path/to/backup/directory
            ```

        === "Linux"

            ??? warning "Información para usuarios de Red Hat Enterprise Linux (RHEL) 8.10"
                Si estás usando **RHEL 8.10** y planeas usar una **base de datos externa**, necesitarás instalar el paquete `mysql-community-client` para asegurar que el comando `mysqldump` esté disponible. Puedes instalar el paquete ejecutando los siguientes comandos:

                === "MySQL/MariaDB"

                    1. **Instalar el paquete de configuración del repositorio de MySQL**

                        ```bash
                        sudo dnf install https://dev.mysql.com/get/mysql80-community-release-el8-9.noarch.rpm
                        ```

                    2. **Habilitar el repositorio de MySQL**

                        ```bash
                        sudo dnf config-manager --enable mysql80-community
                        ```

                    3. **Instalar el cliente de MySQL**

                        ```bash
                        sudo dnf install mysql-community-client
                        ```

                === "PostgreSQL"

                    4. **Instalar el paquete de configuración del repositorio de PostgreSQL**

                        ```bash
                        dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
                        ```

                    5. **Instalar el cliente de PostgreSQL**

                        ```bash
                        dnf install postgresql<version>
                        ```

            ```bash
            BACKUP_DIRECTORY=/path/to/backup/directory bwcli plugin backup save
            ```

    === "1.5.6 y anteriores"

        === "SQLite"

            === "Docker"

                Primero necesitamos instalar el paquete `sqlite` en el contenedor.

                ```bash
                docker exec -u 0 -it <scheduler_container> apk add sqlite
                ```

                Luego, haz una copia de seguridad de la base de datos.

                ```bash
                docker exec -it <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 ".dump" > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                sqlite3 /var/lib/bunkerweb/db.sqlite3 ".dump" > /path/to/backup/directory/backup.sql
                ```

        === "MariaDB"

            === "Docker"

                ```bash
                docker exec -it -e MYSQL_PWD=<database_password> <database_container> mariadb-dump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                MYSQL_PWD=<database_password> mariadb-dump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

        === "MySQL"

            === "Docker"

                ```bash
                docker exec -it -e MYSQL_PWD=<database_password> <database_container> mysqldump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                MYSQL_PWD=<database_password> mysqldump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

        === "PostgreSQL"

            === "Docker"

                ```bash
                docker exec -it -e PGPASSWORD=<database_password> <database_container> pg_dump -U <username> -d <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                PGPASSWORD=<database_password> pg_dump -U <username> -d <database_name> > /path/to/backup/directory/backup.sql
                ```

2.  **Actualizar BunkerWeb**:
      - Actualiza BunkerWeb a la última versión.

        === "Docker"

            1.  **Actualiza el archivo Docker Compose**: Actualiza el archivo Docker Compose para usar la nueva versión de la imagen de BunkerWeb.
                ```yaml
                services:
                    bunkerweb:
                        image: bunkerity/bunkerweb:1.6.21-rc1
                        ...
                    bw-scheduler:
                        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
                        ...
                    bw-autoconf:
                        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
                        ...
                    bw-ui:
                        image: bunkerity/bunkerweb-ui:1.6.21-rc1
                        ...
                ```

            2.  **Reinicia los contenedores**: Reinicia los contenedores para aplicar los cambios.
                ```bash
                docker compose down
                docker compose up -d
                ```

        === "Linux"

            3.  **Detén los servicios**:
                ```bash
                sudo systemctl stop bunkerweb
                sudo systemctl stop bunkerweb-ui
                sudo systemctl stop bunkerweb-scheduler
                ```

            4.  **Actualiza BunkerWeb**:

                === "Debian/Ubuntu"

                    Primero, si has mantenido previamente el paquete de BunkerWeb, desmárcalo:

                    Puedes imprimir una lista de paquetes mantenidos con `apt-mark showhold`

                    ```shell
                    sudo apt-mark unhold bunkerweb nginx
                    ```

                    Luego, puedes actualizar el paquete de BunkerWeb:

                    ```shell
                    sudo apt update && \
                    sudo apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
                    ```

                    Para evitar que el paquete de BunkerWeb se actualice al ejecutar `apt upgrade`, puedes usar el siguiente comando:

                    ```shell
                    sudo apt-mark hold bunkerweb nginx
                    ```

                    Más detalles en la [página de integración con Linux](integrations.md#__tabbed_1_1).

                === "Fedora/RedHat"

                    Primero, si has mantenido previamente el paquete de BunkerWeb, desmárcalo:

                    Puedes imprimir una lista de paquetes mantenidos con `dnf versionlock list`

                    ```shell
                    sudo dnf versionlock delete package bunkerweb && \
                    sudo dnf versionlock delete package nginx
                    ```

                    Luego, puedes actualizar el paquete de BunkerWeb:

                    ```shell
                    sudo dnf makecache && \
                    sudo dnf install -y --allowerasing bunkerweb-1.6.21~rc1
                    ```

                    Para evitar que el paquete de BunkerWeb se actualice al ejecutar `dnf upgrade`, puedes usar el siguiente comando:

                    ```shell
                    sudo dnf versionlock add bunkerweb && \
                    sudo dnf versionlock add nginx
                    ```

                    Más detalles en la [página de integración con Linux](integrations.md#__tabbed_1_3).

            5.  **Inicia los servicios**:
                    ```bash
                    sudo systemctl start bunkerweb
                    sudo systemctl start bunkerweb-ui
                    sudo systemctl start bunkerweb-scheduler
                    ```
                    O reinicia el sistema:
                    ```bash
                    sudo reboot
                    ```


3.  **Revisa los registros**: Revisa los registros del servicio del programador para asegurarte de que la migración fue exitosa.

    === "Docker"

        ```bash
        docker compose logs <scheduler_container>
        ```

    === "Linux"

        ```bash
        journalctl -u bunkerweb --no-pager
        ```

4.  **Verifica la base de datos**: Verifica que la actualización de la base de datos fue exitosa revisando los datos y las configuraciones en el nuevo contenedor de la base de datos.

### Reversión

!!! failure "En caso de problemas"

    Si encuentras algún problema durante la actualización, puedes volver a la versión anterior de la base de datos restaurando la copia de seguridad tomada en el [paso 1](#__tabbed_1_1).

    Obtén soporte y más información:

    - [Solicitar soporte profesional](https://panel.bunkerweb.io/?utm_source=doc&utm_campaign=self)
    - [Crear un issue en GitHub](https://github.com/bunkerity/bunkerweb/issues)
    - [Unirse al servidor de Discord de BunkerWeb](https://discord.bunkerity.com)

=== "Docker"

    1. **Extrae la copia de seguridad si está comprimida**.

        Primero extrae el archivo zip de la copia de seguridad:

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2. **Restaura la copia de seguridad**.

        === "SQLite"

            1. **Elimina el archivo de la base de datos existente.**

                ```bash
                docker exec -u 0 -i <scheduler_container> rm -f /var/lib/bunkerweb/db.sqlite3
                ```

            2. **Restaura la copia de seguridad.**

                ```bash
                docker exec -i <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
                ```

            3. **Corrige los permisos.**

                ```bash
                docker exec -u 0 -i <scheduler_container> chown root:nginx /var/lib/bunkerweb/db.sqlite3
                docker exec -u 0 -i <scheduler_container> chmod 770 /var/lib/bunkerweb/db.sqlite3
                ```

            4. **Detén la pila.**

                ```bash
                docker compose down
                ```

        === "MySQL/MariaDB"

            1. **Restaura la copia de seguridad.**

                ```bash
                docker exec -e MYSQL_PWD=<your_password> -i <database_container> mysql -u <username> <database_name> < /path/to/backup/directory/backup.sql
                ```

            2. **Detén la pila.**

                ```bash
                docker compose down
                ```

        === "PostgreSQL"

            1. **Elimina la base de datos existente.**

                ```bash
                docker exec -i <database_container> dropdb -U <username> --force <database_name>
                ```

            2. **Vuelve a crear la base de datos.**

                ```bash
                docker exec -i <database_container> createdb -U <username> <database_name>
                ```

            3. **Restaura la copia de seguridad.**

                ```bash
                docker exec -i <database_container> psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

            4. **Detén la pila.**

                ```bash
                docker compose down
                ```

    3. **Retrocede la versión de BunkerWeb**.

        ```yaml
        services:
            bunkerweb:
                image: bunkerity/bunkerweb:<old_version>
                ...
            bw-scheduler:
                image: bunkerity/bunkerweb-scheduler:<old_version>
                ...
            bw-autoconf:
                image: bunkerity/bunkerweb-autoconf:<old_version>
                ...
            bw-ui:
                image: bunkerity/bunkerweb-ui:<old_version>
                ...
        ```

    4. **Inicia los contenedores**.

        ```bash
        docker compose up -d
        ```

=== "Linux"

    4. **Extrae la copia de seguridad si está comprimida**.

        Primero extrae el archivo zip de la copia de seguridad:

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    5. **Detén los servicios**.

        ```bash
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    6. **Restaura la copia de seguridad**.

        === "SQLite"

            ```bash
            sudo rm -f /var/lib/bunkerweb/db.sqlite3
            sudo sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            sudo chown root:nginx /var/lib/bunkerweb/db.sqlite3
            sudo chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

        === "MySQL/MariaDB"

            ```bash
            mysql -u <username> -p <database_name> < /path/to/backup/directory/backup.sql
            ```

        === "PostgreSQL"

            1. **Elimina la base de datos existente.**

                ```bash
                dropdb -U <username> --force <database_name>
                ```

            2. **Vuelve a crear la base de datos.**

                ```bash
                createdb -U <username> <database_name>
                ```

            3. **Restaura la copia de seguridad.**

                ```bash
                psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

    7. **Inicia los servicios**.

        ```bash
        sudo systemctl start bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    8. **Retrocede la versión de BunkerWeb**.
        - Retrocede BunkerWeb a la versión anterior siguiendo los mismos pasos que al actualizar BunkerWeb en la [página de integración con Linux](integrations.md#linux)

## Verificar una versión

Compruebe lo que descarga antes de instalar o actualizar. Una versión está firmada en tres niveles:

- la etiqueta de Git está firmada con la clave GPG de un responsable de publicación, y el workflow de publicación se niega a construir una etiqueta que GitHub no pueda verificar;
- las imágenes de contenedor y los paquetes de Linux llevan una atestación firmada de procedencia de la compilación, creada por el propio workflow de publicación;
- la release de GitHub lista la suma de comprobación SHA-256 de cada paquete.

Las atestaciones no usan claves: se basan en [Sigstore](https://www.sigstore.dev/) y en la identidad del workflow de GitHub Actions, por lo que no existe ninguna clave de firma privada. El verificador comprueba que el artefacto fue construido por `.github/workflows/release.yml` de `bunkerity/bunkerweb`, para la etiqueta de la versión y a partir del commit etiquetado.

!!! info "Las atestaciones comienzan con la versión 1.6.18 rc2"
    Las versiones anteriores solo tienen una etiqueta firmada. Los comandos siguientes requieren la [GitHub CLI](https://cli.github.com/) 2.68 o posterior, con la sesión iniciada mediante `gh auth login`.

Los comandos comparten dos variables. Defínalas con la versión que desea verificar:

```bash
VERSION=1.6.21~rc1
TAG="v${VERSION//\~/-}"
```

### Firma de la etiqueta

Las claves públicas de los responsables de publicación están publicadas en sus cuentas de GitHub. Es normal que GPG avise de que la clave no está certificada: compare en su lugar la huella que muestra con las dos que aparecen abajo.

```bash
curl -fsSL https://github.com/TheophileDiot.gpg | gpg --import
curl -fsSL https://github.com/fl0ppy-d1sk.gpg | gpg --import

git init -q bunkerweb-verify && cd bunkerweb-verify
git fetch --depth 1 https://github.com/bunkerity/bunkerweb.git tag "$TAG"
git verify-tag "$TAG"
```

La salida debe contener `Good signature` y la huella de la clave primaria de quien creó la etiqueta: `4821 439D 531B 030E 5DCC  F1F7 7C44 E4D7 7426 28F8` para Théophile Diot, `BBB2 5DF4 31F9 C568 D56C  748D D34B 4FF9 11F7 40D1` para Florian Pitance.

### Imágenes de contenedor

La atestación pertenece al digest del índice de la imagen, por lo que es la misma en Docker Hub, en GitHub Container Registry y en el espejo de GitLab. Muestre el digest de la imagen que descargó y verifíquelo:

```bash
docker buildx imagetools inspect "bunkerity/bunkerweb:${TAG#v}" --format '{{json .Manifest.Digest}}'

gh attestation verify "oci://docker.io/bunkerity/bunkerweb:${TAG#v}" \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref "refs/tags/$TAG"
```

`Verification succeeded!` significa que el workflow de publicación firmó el digest para esta etiqueta. El comando falla si la imagen no tiene atestación o si la firmó otro workflow u otro repositorio. Cambie el nombre de la imagen para comprobar `bunkerweb-scheduler`, `bunkerweb-autoconf`, `bunkerweb-ui`, `bunkerweb-api` o `bunkerweb-all-in-one`, y use `ghcr.io/bunkerity/...` o `registry.gitlab.com/bunkerity/bunkerweb/...` para los otros registros. Use `oci://docker.io/bunkerity/bunkerweb@sha256:<digest>` para verificar exactamente la imagen que ejecuta.

### Paquetes de Linux

Los paquetes se publican en packagecloud. Descargue el archivo `.deb` o `.rpm` que va a instalar y verifíquelo:

```bash
gh attestation verify ./bunkerweb_${VERSION}-1_amd64.deb \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref "refs/tags/$TAG"
```

La release también lista la suma de comprobación SHA-256 de cada paquete en `release-manifest.json`. Compruebe el manifiesto con su propia suma de comprobación y después el paquete con el manifiesto, eligiendo la entrada de su distribución (`ubuntu`, `ubuntu-noble`, `ubuntu-jammy`, `debian-bookworm`, `debian-trixie`, `fedora-44`, `fedora-45`, `rhel-8`, `rhel-9` o `rhel-10`) y de su plataforma (`linux/amd64` o `linux/arm64`):

```bash
curl -fsSL -O "https://github.com/bunkerity/bunkerweb/releases/download/${TAG}/release-manifest.json" \
  -O "https://github.com/bunkerity/bunkerweb/releases/download/${TAG}/release-manifest.json.sha256"
sha256sum -c release-manifest.json.sha256

jq -r '.packages[] | select(.distro == "debian-bookworm" and .platform == "linux/amd64") | "\(.sha256)  \(.filename)"' release-manifest.json | sha256sum -c
```

Ejecute el último comando en el directorio que contiene el paquete. El manifiesto solo lista sumas de comprobación: la atestación es lo que demuestra quién construyó el paquete.

La release de GitHub incluye también `bunkerweb-${TAG#v}.intoto.jsonl`, los bundles de atestaciones de cada imagen y cada paquete. `gh attestation verify <archivo> --bundle bunkerweb-${TAG#v}.intoto.jsonl --repo bunkerity/bunkerweb` verifica un paquete descargado con ese archivo, sin obtener su atestación de GitHub.
