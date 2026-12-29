<figure markdown>
  ![Descripción general](assets/img/crowdsec.svg){ align=center, width="600" }
</figure>

El complemento CrowdSec integra BunkerWeb con el motor de seguridad CrowdSec, proporcionando una capa adicional de protección contra diversas ciberamenazas. Este complemento actúa como un bouncer de [CrowdSec](https://crowdsec.net/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs), denegando solicitudes basadas en decisiones de la API de CrowdSec.

CrowdSec es un motor de seguridad moderno y de código abierto que detecta y bloquea direcciones IP maliciosas basándose en el análisis de comportamiento y la inteligencia colectiva de su comunidad. También puede configurar [escenarios](https://docs.crowdsec.net/docs/concepts?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios) para prohibir automáticamente direcciones IP basadas en comportamiento sospechoso, beneficiándose de una lista negra de origen colectivo.

**Cómo funciona:**

1.  El motor de CrowdSec analiza los registros y detecta actividades sospechosas en su infraestructura.
2.  Cuando se detecta una actividad maliciosa, CrowdSec crea una decisión para bloquear la dirección IP infractora.
3.  BunkerWeb, actuando como un bouncer, consulta la API local de CrowdSec para obtener decisiones sobre las solicitudes entrantes.
4.  Si la dirección IP de un cliente tiene una decisión de bloqueo activa, BunkerWeb deniega el acceso a los servicios protegidos.
5.  Opcionalmente, el Componente de Seguridad de Aplicaciones puede realizar una inspección profunda de las solicitudes para una mayor seguridad.

!!! success "Beneficios clave"

      1. **Seguridad impulsada por la comunidad:** Benefíciese de la inteligencia de amenazas compartida en toda la comunidad de usuarios de CrowdSec.
      2. **Análisis de comportamiento:** Detecte ataques sofisticados basados en patrones de comportamiento, no solo en firmas.
      3. **Integración ligera:** Impacto mínimo en el rendimiento de su instancia de BunkerWeb.
      4. **Protección multinivel:** Combine la defensa perimetral (bloqueo de IP) con la seguridad de aplicaciones para una protección en profundidad.

### Requisitos previos

- Una API local de CrowdSec a la que BunkerWeb pueda acceder (normalmente el agente que se ejecuta en el mismo host o dentro de la misma red Docker).
- Acceso a los registros de acceso de BunkerWeb (`/var/log/bunkerweb/access.log` de forma predeterminada) para que el agente de CrowdSec pueda analizar las solicitudes.
- Acceso a `cscli` en el host de CrowdSec para registrar la clave del bouncer de BunkerWeb.

!!! warning "Inicio explícito en el contenedor todo en uno"
    El agente CrowdSec integrado solo se inicia si el contenedor todo en uno recibe la variable de entorno sin prefijo `USE_CROWDSEC=yes` y una `CROWDSEC_API` local (por defecto, `http://127.0.0.1:8000`). Activar CrowdSec solo para un servicio no inicia el agente integrado. Para una API local externa, inicie y configure el agente por separado.

### Flujo de integración

1. Preparar el agente de CrowdSec para ingerir los registros de BunkerWeb.
2. Configurar BunkerWeb para que consulte la API local de CrowdSec.
3. Validar el enlace mediante la API `/crowdsec/ping` o la tarjeta de CrowdSec en el panel de administración.

    Esta comprobación realiza una solicitud de lectura autenticada a cada API local configurada. Falla si una API es inaccesible, rechaza las credenciales, devuelve una respuesta no válida o si no se pudo cargar el bouncer de un servicio. Para los servicios que solo usan AppSec, confirma la carga de la configuración; no comprueba la conexión ni la inspección AppSec.

Las siguientes secciones desarrollan cada paso.

### Investigación y eliminación de decisiones

Abra **Páginas adicionales → CrowdSec** en la interfaz web para consultar cada conexión configurada, el servicio afectado, la conectividad con la API local y la sincronización de decisiones. La tarjeta de estado del plugin CrowdSec y las acciones **Investigar IP** de Informes y Baneos abren la misma página. Los enlaces de investigación rellenan la dirección de antemano. Seleccione la conexión cuando varios servicios o instancias utilicen CrowdSec.

Una investigación combina las decisiones actuales de CrowdSec, las alertas disponibles de CrowdSec, los informes conservados de BunkerWeb y los baneos locales de BunkerWeb. Las decisiones actuales y los datos capturados en los informes se muestran por separado. Los nuevos informes de CrowdSec conservan los identificadores de decisión, orígenes, escenarios, objetivos, medidas de remediación y fechas de caducidad disponibles después de que esas decisiones caduquen o se eliminen. Los rechazos de AppSec y los bloqueos causados por una política de gestión de fallos de AppSec tienen fuentes distintas. El historial sigue los ajustes existentes de retención de informes; los informes antiguos y los metadatos opcionales desalojados de la caché pueden no tener detalles adicionales. La consulta de alertas expone metadatos de eventos limitados, sin cuerpos de solicitud sin procesar, cookies ni cabeceras de autenticación.

Los informes locales y los baneos específicos de un servicio se limitan al ámbito del servicio de la conexión seleccionada; también se incluyen los baneos globales de BunkerWeb. Si ya no se puede determinar ese ámbito a partir de la configuración cargada en la instancia, la investigación se detiene para evitar devolver datos de otros servicios. Los informes conservados siguen siendo accesibles cuando la API local no está disponible y la configuración de la conexión sigue cargada.

La sección **Listas de permitidos de CrowdSec** muestra las listas nativas del motor, sus entradas, comentarios, fechas de caducidad y si se gestionan localmente o mediante la Consola de CrowdSec. Las investigaciones de IP comprueban el estado actual de las listas de permitidos del motor y muestran el motivo de coincidencia. Leer y comprobar estas listas requiere las credenciales de gestión descritas a continuación. Una comprobación no disponible se distingue de una IP que no figura en las listas. Las excepciones se aplican a todo el motor CrowdSec; no eliminan los baneos locales de BunkerWeb. CrowdSec 1.8.0 ofrece operaciones de lectura y comprobación mediante LAPI, mientras que las modificaciones nativas requieren `cscli` en su host o un acceso de gestión independiente a la Consola.

El ajuste existente `CROWDSEC_API_KEY` es una **clave de bouncer**: permite leer decisiones, pero no eliminarlas ni consultar alertas. Para habilitar esas operaciones, registre una máquina dedicada en el motor CrowdSec correspondiente y configure estos dos ajustes multisitio opcionales:

- `CROWDSEC_MANAGEMENT_LOGIN`: el nombre de acceso de la máquina dedicada.
- `CROWDSEC_MANAGEMENT_PASSWORD`: la contraseña de esa máquina.

Registre la máquina siguiendo el [procedimiento de autenticación de la API local](https://doc.crowdsec.net/docs/local_api/authentication/) de CrowdSec. Guarde las credenciales de forma privada. Si cualquiera de los ajustes queda vacío, las funciones de gestión no estarán disponibles. La misma configuración se aplica a motores integrados y externos: las solicitudes se envían a través de la instancia BunkerWeb seleccionada, por lo que una API local integrada puede seguir escuchando en localhost. Las solicitudes HTTPS de gestión verifican el certificado del servidor mediante la configuración de confianza TLS de BunkerWeb, independientemente del ajuste de verificación de AppSec.

**Eliminar decisión de CrowdSec** es una acción distinta de levantar un baneo de BunkerWeb. La eliminación desde la interfaz web requiere un administrador con acceso de escritura, credenciales de gestión configuradas, una base de datos de la interfaz con permiso de escritura y la confirmación de la decisión seleccionada. Eliminar una decisión sobre un rango afecta a todo el rango. En un motor compartido, la eliminación también afecta a los demás bouncers que consumen esa decisión. El identificador, ámbito, objetivo y medida de remediación seleccionados se comprueban de nuevo antes de eliminarla; se conservan las otras decisiones y los baneos locales.

Una respuesta correcta confirma la eliminación en la API local y muestra las decisiones coincidentes restantes. Los bouncers incorporan el cambio mediante su actualización de flujo configurada o al caducar la caché del modo live; la interfaz indica que la propagación está pendiente, sin afirmar que todos los clientes ya están permitidos. Otra decisión, un baneo local, una nueva detección o una regla de AppSec pueden seguir bloqueando una solicitud. Los resultados de eliminación se registran con el actor autenticado, la conexión y la decisión seleccionadas.

La API pública ofrece las mismas operaciones:

- `GET /crowdsec`: conexiones, estado de sincronización y errores por instancia.
- `GET /crowdsec/{connection_id}/decisions`: filtrar por `ip`, `origin` o `scenario`; paginar con `offset` y `limit` (máximo 200).
- `GET /crowdsec/{connection_id}/ips/{ip}`: investigación con hasta 200 decisiones, 50 alertas y 50 informes, con totales o límites y secciones marcadas explícitamente como no disponibles.
- `GET /crowdsec/{connection_id}/alerts/{alert_id}`: detalles de alerta depurados para excluir datos sensibles.
- `GET /crowdsec/{connection_id}/allowlists`: listas de permitidos nativas, con paginación mediante `offset` y `limit`; hasta 200 entradas por lista, mostrando el número total de entradas.
- `GET /crowdsec/{connection_id}/allowlists/check?ip={ip}`: pertenencia actual a una lista de permitidos nativa y motivo de coincidencia.
- `DELETE /crowdsec/{connection_id}/decisions/{decision_id}`: incluir los valores seleccionados de `scope`, `value` y `decision_type` en el cuerpo JSON.

Utilice el identificador de conexión devuelto sin modificarlo. Incluye la identidad de la instancia, por lo que las URL localhost idénticas en distintas instancias permanecen separadas. Los administradores de la API pueden usar estas operaciones. Los usuarios delegados de la API necesitan el permiso independiente `crowdsec_read` o `crowdsec_delete` en el recurso existente `bans`, para un identificador de conexión devuelto o para `*`. Un permiso ordinario `ban_delete` no autoriza la eliminación de decisiones de CrowdSec. No se requiere ninguna migración de base de datos.

El entorno de ejecución conserva las decisiones individuales por objetivo, de modo que eliminar una no puede borrar otro baneo sobre la misma IP o rango. Los metadatos opcionales de los informes utilizan una caché independiente de 24 MiB (`CROWDSEC_METADATA_CACHE_SIZE=24m`) y no pueden desalojar las entradas que aplican los bloqueos. Las actualizaciones del flujo utilizan un bloqueo de proceso no bloqueante en `/var/run/bunkerweb`, mantenido hasta publicar la actualización y liberado automáticamente si el worker termina.

El modo stream conserva como máximo dos ranuras de instantáneas y cambia solo cuando cabe una instantánea completa. Una recarga de nginx sin cambios conserva la instantánea y solicita diferencias. Una instantánea ausente, cambios en la configuración de decisiones, un inicio incompleto o una última sincronización correcta anterior al máximo de 300 segundos y 30 veces `CROWDSEC_UPDATE_FREQUENCY` fuerzan una instantánea completa. Los fallos generan como máximo un error por minuto y prefijo de caché, seguido de un aviso de recuperación. Si se llena la caché de decisiones, aumente `CROWDSEC_CACHE_SIZE` para albergar dos instantáneas y recargue BunkerWeb. Redimensionar la zona de decisiones durante una recarga crea una zona vacía e inicia una sincronización completa; redimensionar solo la zona de metadatos borra los metadatos opcionales.

Durante una actualización in situ desde una versión anterior, los registros heredados activos conservan su TTL original para que los workers antiguos en cierre sigan aplicándolos, aunque el nuevo tiempo de cierre sea menor. Las generaciones obsoletas se liberan antes de asignar una instantánea. Reserve espacio adicional para los registros heredados activos junto a las dos ranuras; si falla la asignación, se mantiene la protección anterior y la sincronización informa de un error. Dimensione la caché de decisiones con estas cifras, medidas con destinos IPv4 distintos sintéticos y TTL de una hora: prevea unos 1,1 KiB por decisión en régimen estable (dos ranuras de instantáneas) y unos 1,4 KiB por decisión durante una actualización mientras haya registros heredados activos, ambos redondeados al alza como margen. Por ejemplo, 100 000 decisiones necesitan unos `120m` en régimen estable y `150m` durante una actualización. Con estas cifras, el valor predeterminado `100m` permite albergar unas 90 000 decisiones en régimen estable y unas 70 000 durante una actualización. Otros tipos de destino, como IPv6 o rangos, pueden ocupar más; ajuste `CROWDSEC_CACHE_SIZE` al tamaño de su lista, idealmente antes de actualizar.

Una petición del flujo interrumpida o fallida fuerza una instantánea completa en el siguiente sondeo. También se realiza una reconciliación completa tras 3600 segundos desde la última sincronización completa correcta. Durante el arranque, las respuestas directas de la API local usan una caché separada por credenciales y política efectivas. Si falla una consulta, solo esa política suspende sus consultas durante `CROWDSEC_UPDATE_FREQUENCY`; las IP desconocidas se permiten durante la caída. Los baneos y captchas conocidos siguen aplicándose hasta su propia caducidad. Ni las respuestas de arranque ni las decisiones restauradas sustituyen una instantánea publicada más reciente.

El modo stream guarda cada instantánea completa y cada diferencia modificada en `/var/lib/bunkerweb/crowdsec-state-*.json`, con caducidades absolutas y asociaciones de servicios en `crowdsec-binding-*.json`. Los archivos sobreviven a los envíos de caché del scheduler, cambios de tamaño o política (incluida la rotación de URL o clave API), recargas de nginx y reinicios del mismo contenedor conservando su sistema de archivos. Hasta publicar una nueva instantánea, siguen aplicándose la anterior o su copia restaurada. La restauración ocurre al inicializar. Los workers comparten una revisión de la copia; un worker desactualizado vuelve a leerla en un temporizador antes de usarla durante una caída. Las escrituras también se realizan solo en temporizadores. Si no se puede leer una copia o está corrupta, también al iniciar un worker o tras una actualización interrumpida, la protección de respaldo deniega las solicitudes hasta que vuelva a ser legible o una sincronización correcta la reescriba. Las copias se guardan inmediatamente, pero un fallo durante una escritura puede hacer que se pierda la copia, incluso por un corte de energía. Una copia que pertenece a otra configuración se ignora; ambos casos se notifican con errores limitados en frecuencia. Recrear un contenedor con un sistema de archivos nuevo empieza sin decisiones; las IP desconocidas siguen permitidas si LAPI no está disponible.

### Baneos de CrowdSec

Por defecto, BunkerWeb consulta a CrowdSec en cada solicitud. Establezca `CROWDSEC_BAN_REFRESH` con una duración, por ejemplo `5m`, para convertir un bloqueo de CrowdSec en un **baneo de CrowdSec**: un baneo corto de BunkerWeb que se renueva mientras dura la decisión de CrowdSec. Las solicitudes posteriores de la IP se detienen en la comprobación de baneos, antes de los demás plugins y antes de la consulta a CrowdSec. El baneo aparece en la página de Baneos como una fila propia, con la acción **Investigar IP**. El valor por defecto `0` mantiene el comportamiento anterior y no crea ningún baneo.

- **Cuándo se crea un baneo:** solo cuando BunkerWeb bloqueó la solicitud por una decisión `ban` de la API local, con `SECURITY_MODE` en `block` y una decisión que no ha caducado. Los rechazos de AppSec y otras remediaciones, como un captcha, nunca crean un baneo.
- **Cuánto dura:** el menor valor entre `CROWDSEC_BAN_REFRESH` y la vida restante de la decisión. Cuando el baneo termina, la siguiente solicitud se comprueba de nuevo con CrowdSec, y se crea un baneo nuevo si la decisión sigue vigente.
- **Actualización:** cuando una decisión se elimina directamente en CrowdSec (con `cscli`, en la Console, mediante una actualización de listas o mediante una lista de permitidos), la IP queda libre como máximo tras la suma de `CROWDSEC_BAN_REFRESH`, el retraso de la caché de CrowdSec (`CROWDSEC_UPDATE_FREQUENCY` en modo stream, `CROWDSEC_CACHE_EXPIRATION` en modo live) y, si Redis está activado, hasta 30 segundos para las copias locales de las demás instancias. En modo stream no se crea ningún baneo nuevo mientras la última sincronización correcta tenga más del doble de `CROWDSEC_UPDATE_FREQUENCY`.
- **Ubicaciones excluidas:** cualquier `CROWDSEC_EXCLUDE_LOCATION` en un servicio desactiva los baneos de CrowdSec para ese servicio, porque un baneo bloquearía también las rutas excluidas. CrowdSec sigue comprobando cada solicitud allí. Lo mismo ocurre cuando el plugin excluye su propia ubicación de desafío.
- **Alcance:** un baneo creado desde la conexión de CrowdSec propia de un servicio se aplica solo a ese servicio, y uno creado desde una conexión global se aplica a todos los servicios. Un baneo global de CrowdSec también se aplica a los servicios TCP/UDP, pero solo con Redis activado, mediante una copia local que dura como máximo 30 segundos. Sin Redis, los servicios TCP/UDP nunca ven los baneos de CrowdSec.
- **Memoria:** los baneos usan la zona de memoria compartida `bans_meta`, que siempre se declara con un tamaño de 10 MiB. Su memoria solo se utiliza cuando se define `CROWDSEC_BAN_REFRESH` o `BANS_TLS_DROP_REASONS`.

**Desbanear y CrowdSec.** Eliminar un baneo de CrowdSec elimina también las decisiones de CrowdSec que lo originan, porque de lo contrario la IP volvería a ser baneada en la siguiente comprobación. La interfaz web, la API y `bwcli unban` siguen el mismo flujo:

- Requiere las credenciales de gestión (`CROWDSEC_MANAGEMENT_LOGIN` y `CROWDSEC_MANAGEMENT_PASSWORD`) de cada conexión donde exista una decisión seleccionada. Con la API, además de `ban_delete`, se necesita el permiso `crowdsec_delete` en cada conexión implicada.
- Debe confirmar la lista de decisiones (IP o rango, tipo, origen y escenario) antes de eliminar cualquier decisión de CrowdSec. `bwcli unban` usa `-confirm` para ello: sin esta opción, el comando solo muestra la lista y no cambia nada en CrowdSec. El baneo explícito de la misma IP no forma parte de esa confirmación: `bwcli unban` lo elimina primero, antes de la vista previa y también sin `-confirm`. El comando solo funciona en un host con acceso a la base de datos, normalmente el host del scheduler. En otro caso, use la interfaz web o la API.
- Si la instancia que vio el bloqueo no está disponible, el desbaneo se rechaza. El baneo caduca por sí solo dentro de `CROWDSEC_BAN_REFRESH`.
- Si no se puede eliminar una decisión, las demás decisiones seleccionadas se eliminan de todos modos, pero se omiten los pasos restantes y el baneo de BunkerWeb se conserva. El resultado se informa como parcial y enumera las decisiones eliminadas y las que fallaron. La IP sigue bloqueada hasta que se eliminen las decisiones fallidas. Si algunas conexiones de CrowdSec no se pueden comprobar, el desbaneo continúa igualmente en las conexiones que respondieron: se eliminan sus decisiones y se retira el baneo de BunkerWeb en las instancias disponibles. El resultado se notifica entonces como parcial e indica lo que no se pudo comprobar, y la IP puede seguir bloqueada por esas conexiones hasta que terminen sus decisiones. Reintentar es seguro.
- Las decisiones procedentes de la Central API o de listas (los orígenes `CAPI` y `lists`) pueden volver en la siguiente actualización. Cree una lista de permitidos de CrowdSec para una excepción permanente.
- Eliminar la decisión de un rango afecta a todo el rango. Los baneos de CrowdSec ya creados para otras IP de ese rango permanecen hasta que termina su duración, como máximo `CROWDSEC_BAN_REFRESH`.
- Un baneo de CrowdSec y un baneo explícito de la misma IP son dos filas separadas, y cada una se elimina por su cuenta. La duración de un baneo de CrowdSec no se puede editar.

### Paso&nbsp;1 – Preparar CrowdSec para ingerir los registros de BunkerWeb

=== "Docker"
    **Archivo de adquisición**

    Necesitará ejecutar una instancia de CrowdSec y configurarla para analizar los registros de BunkerWeb. Utilice el valor dedicado `bunkerweb` para el parámetro `type` en su archivo de adquisición (suponiendo que los registros de BunkerWeb se almacenan tal cual sin datos adicionales):

    ```yaml
    filenames:
      - /var/log/bunkerweb.log
    labels:
      type: bunkerweb
    ```

    Si la colección no aparece dentro del contenedor de CrowdSec, ejecuta `docker exec -it <crowdsec-container> cscli hub update` y luego reinicia ese contenedor (`docker restart <crowdsec-container>`) para que los nuevos recursos estén disponibles. Sustituye `<crowdsec-container>` por el nombre de tu contenedor CrowdSec.

    **Componente de Seguridad de Aplicaciones (*opcional*)**

    CrowdSec también proporciona un [Componente de Seguridad de Aplicaciones](https://docs.crowdsec.net/docs/appsec/intro?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) que se puede usar para proteger su aplicación frente a ataques. Si desea utilizarlo, debe crear otro archivo de adquisición para el Componente AppSec:

    ```yaml
    appsec_config: crowdsecurity/appsec-default
    labels:
      type: appsec
    listen_addr: 0.0.0.0:7422
    source: appsec
    ```

    **Syslog**

    ```syslog
    @version: 4.10

    source s_net {
        udp(
            ip("0.0.0.0")
        );
    };

    template t_imp {
        template("$MSG\n");
        template_escape(no);
    };

    destination d_file {
        file("/var/log/bunkerweb.log" template(t_imp) logrotate(enable(yes), size(100MB), rotations(7)));
    };

    log {
        source(s_net);
        destination(d_file);
    };
    ```

    **Docker Compose**

    ```yaml
    x-bw-env: &bw-env
      # Usamos un ancla para evitar repetir la misma configuración para ambos servicios
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Asegúrese de establecer el rango de IP correcto para que el planificador pueda enviar la configuración a la instancia

    services:
      bunkerweb:
        # Este es el nombre que se utilizará para identificar la instancia en el Planificador
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Para soporte de QUIC / HTTP3
        environment:
          <<: *bw-env # Usamos el ancla para evitar repetir la misma configuración para todos los servicios
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services
        logging:
          driver: syslog # Enviar registros a syslog
          options:
            syslog-address: "udp://10.20.30.254:514" # La dirección IP del servicio syslog

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Asegúrese de establecer el nombre de instancia correcto
          DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Recuerde establecer una contraseña más segura para la base de datos
          SERVER_NAME: ""
          MULTISITE: "yes"
          USE_CROWDSEC: "yes"
          CROWDSEC_API: "http://crowdsec:8080" # Esta es la dirección de la API del contenedor de CrowdSec en la misma red
          CROWDSEC_APPSEC_URL: "http://crowdsec:7422" # Comente si no desea usar el Componente AppSec
          CROWDSEC_API_KEY: "s3cr3tb0unc3rk3y" # Recuerde establecer una clave más segura para el bouncer
        volumes:
          - bw-storage:/data # Se utiliza para persistir la caché y otros datos como las copias de seguridad
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-db:
        image: mariadb:11
        # Establecemos el tamaño máximo de paquete permitido para evitar problemas con consultas grandes
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Recuerde establecer una contraseña más segura para la base de datos
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      crowdsec:
        image: crowdsecurity/crowdsec:v1.8.0 # Use la última versión pero siempre fije la versión para una mejor estabilidad/seguridad
        volumes:
          - cs-data:/var/lib/crowdsec/data # Para persistir los datos de CrowdSec
          - bw-logs:/var/log:ro # Los registros de BunkerWeb para que CrowdSec los analice
          - ./acquis.yaml:/etc/crowdsec/acquis.yaml # El archivo de adquisición para los registros de BunkerWeb
          - ./appsec.yaml:/etc/crowdsec/acquis.d/appsec.yaml # Comente si no desea usar el Componente AppSec
        environment:
          BOUNCER_KEY_bunkerweb: "s3cr3tb0unc3rk3y" # Recuerde establecer una clave más segura para el bouncer
          COLLECTIONS: "bunkerity/bunkerweb crowdsecurity/appsec-virtual-patching crowdsecurity/appsec-generic-rules"
          #   COLLECTIONS: "bunkerity/bunkerweb" # Si no desea usar el Componente AppSec, use esta línea en su lugar
        networks:
          - bw-universe

      syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # Vincular a puertos bajos
          - NET_BROADCAST  # Enviar difusiones
          - NET_RAW  # Usar sockets sin procesar
          - DAC_READ_SEARCH  # Leer archivos omitiendo permisos
          - DAC_OVERRIDE  # Anular permisos de archivo
          - CHOWN  # Cambiar propietario
          - SYSLOG  # Escribir en registros del sistema
        volumes:
          - bw-logs:/var/log/bunkerweb # Este es el volumen utilizado para almacenar los registros
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # Este es el archivo de configuración de syslog-ng
        networks:
            bw-universe:
              ipv4_address: 10.20.30.254

    volumes:
      bw-data:
      bw-storage:
      bw-logs:
      cs-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # Asegúrese de establecer el rango de IP correcto para que el planificador pueda enviar la configuración a la instancia
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Linux"

    Necesita instalar CrowdSec y configurarlo para analizar los registros de BunkerWeb. Siga la [documentación oficial](https://doc.crowdsec.net/docs/getting_started/install_crowdsec?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios).

    Para permitir que CrowdSec analice los registros de BunkerWeb, agregue las siguientes líneas a su archivo de adquisición ubicado en `/etc/crowdsec/acquis.yaml`:

    ```yaml
    filenames:
      - /var/log/bunkerweb/access.log
      - /var/log/bunkerweb/error.log
      - /var/log/bunkerweb/modsec_audit.log
    labels:
        type: bunkerweb
    ```

    Actualiza el hub de CrowdSec e instala la colección de BunkerWeb:

    ```shell
    sudo cscli hub update
    sudo cscli collections install bunkerity/bunkerweb
    ```

    Ahora, agregue su bouncer personalizado a la API de CrowdSec usando la herramienta `cscli`:

    ```shell
    sudo cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6
    ```

    !!! warning "Clave de API"
        Guarde la clave generada por el comando `cscli`; la necesitará más tarde.

    Luego reinicie el servicio de CrowdSec:

    ```shell
    sudo systemctl restart crowdsec
    ```

    **Componente de Seguridad de Aplicaciones (*opcional*)**

    Si desea usar el Componente AppSec, debe crear otro archivo de adquisición para él ubicado en `/etc/crowdsec/acquis.d/appsec.yaml`:

    ```yaml
    appsec_config: crowdsecurity/appsec-default
    labels:
        type: appsec
    listen_addr: 127.0.0.1:7422
    source: appsec
    ```

    También necesitará instalar las colecciones del Componente AppSec:

    ```shell
    sudo cscli collections install crowdsecurity/appsec-virtual-patching
    sudo cscli collections install crowdsecurity/appsec-generic-rules
    ```

    Finalmente, reinicie el servicio de CrowdSec:

    ```shell
    sudo systemctl restart crowdsec
    ```

    **Ajustes**

    Configure el complemento agregando los siguientes ajustes a su archivo de configuración de BunkerWeb:

    ```env
    USE_CROWDSEC=yes
    CROWDSEC_API=http://127.0.0.1:8080
    CROWDSEC_API_KEY=<La clave proporcionada por cscli>
    # Comente si no desea usar el Componente AppSec
    CROWDSEC_APPSEC_URL=http://127.0.0.1:7422
    ```

    Finalmente, recargue el servicio de BunkerWeb:

    ```shell
    sudo systemctl reload bunkerweb
    ```

=== "Todo en uno"

    La imagen Docker Todo en Uno (AIO) de BunkerWeb viene con CrowdSec totalmente integrado. No necesita configurar una instancia de CrowdSec separada ni configurar manualmente los archivos de adquisición para los registros de BunkerWeb cuando usa el agente interno de CrowdSec.

    Consulte la [documentación de integración de la Imagen Todo en Uno (AIO)](integrations.md#crowdsec-integration).

### Paso&nbsp;2 – Configurar los ajustes de BunkerWeb

Aplica las siguientes variables de entorno (o valores del scheduler) para que la instancia de BunkerWeb pueda comunicarse con la API local de CrowdSec. Como mínimo necesitas `USE_CROWDSEC`, `CROWDSEC_API` y `CROWDSEC_API_KEY` con una clave válida creada mediante `cscli bouncers add`.

Los ajustes de conexión son `multisite`: un valor sin prefijo se aplica a todos los servicios y un prefijo de nombre de servidor lo sustituye para ese servicio. `CROWDSEC_CACHE_SIZE` y `CROWDSEC_METADATA_CACHE_SIZE` son `global`; configúrelos sin prefijo de servidor.

| Ajuste                              | Valor por defecto      | Contexto  | Múltiple | Descripción                                                                                                                                                                                                                                                                                                                                                                                                               |
| ----------------------------------- | ---------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_CROWDSEC`                      | `no`                   | multisite | no       | **Habilitar CrowdSec:** Establezca en `yes` para habilitar el bouncer de CrowdSec.                                                                                                                                                                                                                                                                                                                                        |
| `CROWDSEC_API`                      | `http://crowdsec:8080` | multisite | no       | **URL de la API de CrowdSec:** La dirección del servicio de la API Local de CrowdSec.                                                                                                                                                                                                                                                                                                                                     |
| `CROWDSEC_API_KEY`                  |                        | multisite | no       | **Clave de API de CrowdSec:** La clave de API para autenticarse con la API de CrowdSec, obtenida usando `cscli bouncers add`.                                                                                                                                                                                                                                                                                             |
| `CROWDSEC_API_SSL_VERIFY`           |                        | multisite | no       | **Verificación SSL de la API de CrowdSec:** Verifica el certificado TLS de la API Local de CrowdSec cuando `CROWDSEC_API` es una URL `https` (`yes` o `no`). Déjelo vacío para seguir a `CROWDSEC_APPSEC_SSL_VERIFY`. Las peticiones de gestión (decisiones, alertas, allowlists, desbaneo) siguen verificando en ese caso; solo `no` lo desactiva. El certificado debe encadenarse a una CA en la que BunkerWeb confíe.  |
| `CROWDSEC_API_TLS_AUTH`             | `no`                   | multisite | no       | **Autenticación de cliente TLS:** Se autentica ante la API Local con un certificado de cliente TLS (TLS mutuo) en lugar de la clave de API. Requiere un `CROWDSEC_API` `https` y el certificado y la clave siguientes. AppSec sigue usando la clave de API.                                                                                                                                                               |
| `CROWDSEC_API_TLS_CERT_PRIORITY`    | `file`                 | multisite | no       | **Prioridad del certificado de cliente:** Origen del certificado de cliente y su clave: `file` (rutas) o `data` (base64/PEM).                                                                                                                                                                                                                                                                                             |
| `CROWDSEC_API_TLS_CERT`             |                        | multisite | no       | **Ruta del certificado de cliente:** Certificado de cliente PEM presentado a la API Local (prioridad `file`, legible por el scheduler, que lo almacena en caché y lo distribuye).                                                                                                                                                                                                                                         |
| `CROWDSEC_API_TLS_CERT_DATA`        |                        | multisite | no       | **Datos del certificado de cliente:** Certificado de cliente en base64 o PEM en texto plano (prioridad `data`).                                                                                                                                                                                                                                                                                                           |
| `CROWDSEC_API_TLS_KEY`              |                        | multisite | no       | **Ruta de la clave de cliente:** Clave privada PEM correspondiente al certificado (prioridad `file`, legible por el scheduler). La clave no debe estar cifrada.                                                                                                                                                                                                                                                           |
| `CROWDSEC_API_TLS_KEY_DATA`         |                        | multisite | no       | **Datos de la clave de cliente:** Clave privada de cliente en base64 o PEM en texto plano (prioridad `data`).                                                                                                                                                                                                                                                                                                             |
| `CROWDSEC_MANAGEMENT_LOGIN`         |                        | multisite | no       | Nombre de usuario de la máquina dedicada de CrowdSec para investigar alertas y eliminar decisiones.                                                                                                                                                                                                                                                                                                                       |
| `CROWDSEC_MANAGEMENT_PASSWORD`      |                        | multisite | no       | Contraseña de esa máquina. Deje ambos campos vacíos para que el bouncer tenga acceso de solo lectura.                                                                                                                                                                                                                                                                                                                     |
| `CROWDSEC_MODE`                     | `live`                 | multisite | no       | **Modo de Operación:** `live` (consultar la API para cada solicitud) o `stream` (almacenar en caché periódicamente todas las decisiones).                                                                                                                                                                                                                                                                                 |
| `CROWDSEC_ENABLE_INTERNAL`          | `no`                   | multisite | no       | **Tráfico Interno:** Establezca en `yes` para verificar el tráfico interno contra las decisiones de CrowdSec.                                                                                                                                                                                                                                                                                                             |
| `CROWDSEC_REQUEST_TIMEOUT`          | `1s`                   | multisite | no       | **Tiempo de Espera de la Solicitud:** Tiempo de espera en milisegundos para las solicitudes HTTP a la API Local de CrowdSec en modo `live`. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en milisegundos.                                                                                                                                                                     |
| `CROWDSEC_STREAM_REQUEST_TIMEOUT`   | `15s`                  | multisite | no       | **Tiempo de espera de las solicitudes stream:** Tiempo de espera de las solicitudes que obtienen decisiones de la API Local en modo stream. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo son milisegundos.                                                                                                                                                                                  |
| `CROWDSEC_EXCLUDE_LOCATION`         |                        | multisite | no       | **Ubicaciones Excluidas:** Lista de ubicaciones (URI) separadas por comas para excluir de las verificaciones de CrowdSec.                                                                                                                                                                                                                                                                                                 |
| `CROWDSEC_SCENARIOS_CONTAINING`     |                        | multisite | no       | **Escenarios que contienen:** Solo aplica las decisiones cuyo escenario contiene una de estas subcadenas separadas por comas (p. ej. `http-,wordpress`). La API Local hace la coincidencia. Vacío: se aplican todas las decisiones.                                                                                                                                                                                       |
| `CROWDSEC_SCENARIOS_NOT_CONTAINING` |                        | multisite | no       | **Escenarios que no contienen:** Ignora las decisiones cuyo escenario contiene una de estas subcadenas separadas por comas (p. ej. `ssh-bf`). Vacío: no se ignora ninguna.                                                                                                                                                                                                                                                |
| `CROWDSEC_CACHE_SIZE`               | `100m`                 | global    | no       | **Tamaño de caché de decisiones:** Memoria compartida entre servicios; dos instantáneas en modo stream. Megabytes enteros positivos (`m`/`M`), mínimo `1m`. Cambiar el tamaño vacía la zona; se restauran las decisiones conocidas hasta reconciliar. Las IP desconocidas consultan LAPI y se permiten si falla.                                                                                                          |
| `CROWDSEC_METADATA_CACHE_SIZE`      | `24m`                  | global    | no       | **Tamaño de caché de metadatos:** Memoria compartida independiente para los metadatos opcionales de informes de todos los servicios. Número entero positivo de megabytes (`m`/`M`), mínimo `1m`. Redimensionar durante la recarga borra estos metadatos.                                                                                                                                                                  |
| `CROWDSEC_CACHE_EXPIRATION`         | `1s`                   | multisite | no       | **Expiración de la Caché:** El tiempo de expiración de la caché en segundos para las decisiones de IP en modo `live`. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en segundos.                                                                                                                                                                                               |
| `CROWDSEC_UPDATE_FREQUENCY`         | `10s`                  | multisite | no       | **Frecuencia de Actualización:** Con qué frecuencia (en segundos) obtener decisiones nuevas/expiradas de la API de CrowdSec en modo `stream`. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en segundos.                                                                                                                                                                       |
| `CROWDSEC_BAN_REFRESH`              | `0`                    | multisite | no       | **Renovación de baneos:** Convierte los bloqueos de CrowdSec en baneos cortos de BunkerWeb que se renuevan mientras dura la decisión de CrowdSec. El valor es lo máximo que dura un baneo antes de volver a consultar a CrowdSec. `0` lo desactiva. Un servicio con `CROWDSEC_EXCLUDE_LOCATION` nunca recibe baneos de CrowdSec. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo son segundos. |
| `CROWDSEC_USAGE_METRICS`            | `yes`                  | multisite | no       | **Métricas de uso:** Envía métricas de uso (solicitudes comprobadas y bloqueadas, decisiones activas, versión del bouncer y sistema operativo) a la API de CrowdSec cada 15 minutos, para que aparezcan en `cscli metrics`. Establecer en `no` para no enviar nada.                                                                                                                                                       |

#### Ajustes del Componente de Seguridad de Aplicaciones

| Ajuste                                 | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                                                                                                                                                              |
| -------------------------------------- | ----------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_APPSEC_URL`                  |                   | multisite | no       | **URL de AppSec:** La URL del Componente de Seguridad de Aplicaciones de CrowdSec. Dejar vacío para deshabilitar AppSec.                                                                                                                 |
| `CROWDSEC_APPSEC_FAILURE_ACTION`       | `passthrough`     | multisite | no       | **Acción en Caso de Falla:** Acción a tomar cuando AppSec devuelve un error. Puede ser `passthrough` o `deny`.                                                                                                                           |
| `CROWDSEC_APPSEC_CONNECT_TIMEOUT`      | `100ms`           | multisite | no       | **Tiempo de Espera de Conexión:** El tiempo de espera en milisegundos para conectarse al Componente AppSec. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en milisegundos.                    |
| `CROWDSEC_APPSEC_SEND_TIMEOUT`         | `100ms`           | multisite | no       | **Tiempo de Espera de Envío:** El tiempo de espera en milisegundos para enviar datos al Componente AppSec. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en milisegundos.                     |
| `CROWDSEC_APPSEC_PROCESS_TIMEOUT`      | `500ms`           | multisite | no       | **Tiempo de Espera de Procesamiento:** El tiempo de espera en milisegundos para procesar la solicitud en el Componente AppSec. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en milisegundos. |
| `CROWDSEC_ALWAYS_SEND_TO_APPSEC`       | `no`              | multisite | no       | **Enviar Siempre:** Establezca en `yes` para enviar siempre las solicitudes a AppSec, incluso si hay una decisión a nivel de IP.                                                                                                         |
| `CROWDSEC_APPSEC_DROP_UNREADABLE_BODY` | `no`              | multisite | no       | **Descartar cuerpo ilegible:** Establezca en `yes` para denegar una solicitud cuyo cuerpo no puede leerse (gRPC, o HTTP/2+ sin `Content-Length` con lua-nginx-module 0.10.26) en lugar de enviarla a AppSec sin el cuerpo.               |
| `CROWDSEC_APPSEC_SSL_VERIFY`           | `no`              | multisite | no       | **Verificar SSL:** Establezca en `yes` para verificar el certificado SSL del Componente AppSec.                                                                                                                                          |

!!! info "Sobre los Modos de Operación"
    - **Modo `live`** consulta la API de CrowdSec para cada solicitud entrante, proporcionando protección en tiempo real a costa de una mayor latencia.
    - **Modo `stream`** descarga una instantánea inicial y después consulta decisiones nuevas y eliminadas para actualizar su caché local, reduciendo la latencia con un ligero retraso en la aplicación de nuevas decisiones.

#### TLS mutuo y filtros de decisiones

- **TLS hacia la API Local:** `CROWDSEC_API_SSL_VERIFY` verifica el certificado de un `CROWDSEC_API` `https` con las CA en las que BunkerWeb confía. Vacío por defecto, sigue a `CROWDSEC_APPSEC_SSL_VERIFY` (por defecto `no`). Use `yes` o `no` para decidir solo para la API Local; `no` sirve para una API Local con certificado autofirmado. Las peticiones de gestión de la interfaz web y de la API (decisiones, alertas, allowlists, desbaneo) verifican el certificado salvo que este ajuste sea `no`, diga lo que diga `CROWDSEC_APPSEC_SSL_VERIFY`.
- **Certificado de cliente:** con `CROWDSEC_API_TLS_AUTH=yes` el bouncer presenta un certificado de cliente a la API Local en lugar de la clave de API. Proporcione el certificado y su clave sin cifrar como archivos legibles por el scheduler (`CROWDSEC_API_TLS_CERT`, `CROWDSEC_API_TLS_KEY`) o como datos base64/PEM (`CROWDSEC_API_TLS_CERT_DATA`, `CROWDSEC_API_TLS_KEY_DATA`); `CROWDSEC_API_TLS_CERT_PRIORITY` elige el par usado. El scheduler comprueba que ambos correspondan y los almacena en caché para las instancias. Si el par falta o no es válido, se registra el error y las solicitudes de ese servicio a la API local fallan como ante una API local inaccesible, mientras AppSec sigue comprobando: nunca recurre a la clave de API. Cambiar un ajuste de CrowdSec regenera la copia en caché. El componente AppSec sigue usando la clave de API.
- **Filtros de escenarios:** `CROWDSEC_SCENARIOS_CONTAINING` y `CROWDSEC_SCENARIOS_NOT_CONTAINING` limitan las decisiones que el bouncer obtiene (modo stream) o solicita (modo live) a aquellas cuyo escenario contiene, o no contiene, una de las subcadenas separadas por comas. Ambos están vacíos por defecto: se aplican todas las decisiones. En modo stream, asigne a cada servicio que use filtros distintos su propio `CROWDSEC_API_KEY`: la API Local envía una decisión nueva una sola vez por clave de bouncer, por lo que los servicios que comparten una clave se perderían algunas.

#### Endpoints por servicio

Como los endpoints son `multisite`, los servicios de la misma instancia pueden usar diferentes componentes de CrowdSec, o solo algunos de ellos. Las dos funciones son independientes:

- **Las consultas de decisiones** están activas cuando `CROWDSEC_API` está definido. Establézcalo en una cadena vacía para que un servicio omita por completo la Local API.
- **La inspección de AppSec** está activa cuando `CROWDSEC_APPSEC_URL` está definido. Establézcalo en una cadena vacía para que un servicio omita la inspección profunda de solicitudes.

Un servicio con `USE_CROWDSEC` en `yes` y ambas URL vacías no verifica nada, y la instancia registra que no se ha definido ningún endpoint.

!!! warning "Una caché de decisiones por instancia"
    Las decisiones en caché residen en una única zona de memoria compartida para toda la instancia, indexada por la Local API de la que provienen. Los servicios que apuntan a la misma `CROWDSEC_API` reutilizan las decisiones en caché entre sí, lo que mantiene la consulta económica. Los servicios que apuntan a Local API distintas nunca ven las decisiones de los demás. El tamaño de esa zona es a nivel de instancia, por lo que una flota con muchas Local API distintas y listas de decisiones grandes comparte un mismo presupuesto.

!!! info "Clave de bouncer por Local API"
    `CROWDSEC_API_KEY` se resuelve por servicio como cualquier otro ajuste. Cuando los servicios apuntan a Local API distintas, asigne a cada uno la clave registrada con `cscli bouncers add` en su propio host de CrowdSec; de lo contrario, las consultas se rechazarán por no estar autenticadas.

### Configuraciones de Ejemplo

=== "Configuración Básica"

    Esta es una configuración simple para cuando CrowdSec se ejecuta en el mismo host:

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "tu-clave-de-api-aqui"
    CROWDSEC_MODE: "live"
    ```

=== "Configuración Avanzada con AppSec"

    Una configuración más completa que incluye el Componente de Seguridad de Aplicaciones:

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "tu-clave-de-api-aqui"
    CROWDSEC_MODE: "stream"
    CROWDSEC_UPDATE_FREQUENCY: "30"
    CROWDSEC_EXCLUDE_LOCATION: "/health,/metrics"

    # Configuración de AppSec
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_APPSEC_FAILURE_ACTION: "deny"
    CROWDSEC_ALWAYS_SEND_TO_APPSEC: "yes"
    CROWDSEC_APPSEC_SSL_VERIFY: "yes"
    ```

=== "Configuración por servicio"

    AppSec en cada servicio público, consultas de decisiones en un subconjunto, y un servicio completamente excluido. Los valores sin prefijo son la línea base para toda la flota, y cada servicio solo sobrescribe lo que difiere:

    ```yaml
    MULTISITE: "yes"
    SERVER_NAME: "app1.example.com app2.example.com intranet.example.com"

    # Línea base para cada servicio
    USE_CROWDSEC: "yes"
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_API: "" # Sin consulta de decisiones salvo que un servicio la solicite
    CROWDSEC_API_KEY: ""

    # app1 añade la consulta de decisiones de la Local API además de AppSec
    app1.example.com_CROWDSEC_API: "http://crowdsec:8080"
    app1.example.com_CROWDSEC_API_KEY: "your-api-key-here"

    # app2 mantiene solo AppSec, heredando la línea base vacía de CROWDSEC_API

    # intranet no se verifica en absoluto
    intranet.example.com_USE_CROWDSEC: "no"
    ```

    Un servicio también puede apuntar a un host de CrowdSec completamente distinto, con su propia clave de bouncer:

    ```yaml
    app2.example.com_CROWDSEC_API: "http://crowdsec-dmz:8080"
    app2.example.com_CROWDSEC_API_KEY: "dmz-bouncer-key"
    app2.example.com_CROWDSEC_APPSEC_URL: "http://crowdsec-dmz:7422"
    ```

### Paso&nbsp;3 – Validar la integración

- Busque `CrowdSec configuration successfully generated` en el registro del planificador y `CrowdSec bouncer denied request` en el de la instancia de BunkerWeb.
- Al arrancar, el registro de la instancia indica cuántos bouncers se han inicializado y a cuántos servicios atienden. Los servicios con la misma configuración comparten un bouncer.
- En el lado de CrowdSec, supervise `cscli metrics show` o la CrowdSec Console para asegurarse de que las decisiones de BunkerWeb aparezcan como se espera.
- En la interfaz de BunkerWeb, abra la página del complemento CrowdSec para ver el estado de la integración.
