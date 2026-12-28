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

### Flujo de integración

1. Preparar el agente de CrowdSec para ingerir los registros de BunkerWeb.
2. Configurar BunkerWeb para que consulte la API local de CrowdSec.
3. Validar el enlace mediante la API `/crowdsec/ping` o la tarjeta de CrowdSec en el panel de administración.

Las siguientes secciones desarrollan cada paso.

### Investigación y eliminación de decisiones

Abra **Páginas adicionales → CrowdSec** en la interfaz web para consultar cada conexión configurada, el servicio afectado, la conectividad con la API local y la sincronización de decisiones. La tarjeta de estado del plugin CrowdSec y las acciones **Investigar IP** de Informes y Baneos abren la misma página. Los enlaces de investigación rellenan la dirección de antemano. Seleccione la conexión cuando varios servicios o instancias utilicen CrowdSec.

Una investigación combina las decisiones actuales de CrowdSec, las alertas disponibles de CrowdSec, los informes conservados de BunkerWeb y los baneos locales de BunkerWeb. Las decisiones actuales y los datos capturados en los informes se muestran por separado. Los nuevos informes de CrowdSec conservan los identificadores de decisión, orígenes, escenarios, objetivos, medidas de remediación y fechas de caducidad disponibles después de que esas decisiones caduquen o se eliminen. Los rechazos de AppSec y los bloqueos causados por una política de gestión de fallos de AppSec tienen fuentes distintas. El historial sigue los ajustes existentes de retención de informes; los informes antiguos y los metadatos opcionales desalojados de la caché pueden no tener detalles adicionales. La consulta de alertas expone metadatos de eventos limitados, sin cuerpos de solicitud sin procesar, cookies ni cabeceras de autenticación.

Los informes locales y los baneos específicos de un servicio se limitan al ámbito del servicio de la conexión seleccionada; también se incluyen los baneos globales de BunkerWeb. Si ya no se puede determinar ese ámbito a partir de la configuración cargada en la instancia, la investigación se detiene para evitar devolver datos de otros servicios. Los informes conservados siguen siendo accesibles cuando la API local no está disponible y la configuración de la conexión sigue cargada.

La sección **Listas de permitidos de CrowdSec** muestra las listas nativas del motor, sus entradas, comentarios, fechas de caducidad y si se gestionan localmente o mediante la Consola de CrowdSec. Las investigaciones de IP comprueban el estado actual de las listas de permitidos del motor y muestran el motivo de coincidencia. Leer y comprobar estas listas requiere las credenciales de gestión descritas a continuación. Una comprobación no disponible se distingue de una IP que no figura en las listas. Las excepciones se aplican a todo el motor CrowdSec; no eliminan los baneos locales de BunkerWeb. CrowdSec 1.8.0 ofrece operaciones de lectura y comprobación mediante LAPI, mientras que las modificaciones nativas requieren `cscli` en su host o un acceso de gestión independiente a la Consola.

El ajuste existente `CROWDSEC_API_KEY` es una **clave de bouncer**: permite leer decisiones, pero no eliminarlas ni consultar alertas. Para habilitar esas operaciones, registre una máquina dedicada en el motor CrowdSec correspondiente y configure estos dos ajustes multisitio opcionales:

- `CROWDSEC_MANAGEMENT_LOGIN`: el nombre de acceso de la máquina dedicada.
- `CROWDSEC_MANAGEMENT_PASSWORD`: la contraseña de esa máquina.

Registre la máquina siguiendo el [procedimiento de autenticación de la API local](https://doc.crowdsec.net/docs/local_api/authentication/) de CrowdSec. Guarde las credenciales de forma privada. Si cualquiera de los ajustes queda vacío, las funciones de gestión no estarán disponibles. La misma configuración se aplica a motores integrados y externos: las solicitudes se envían a través de la instancia BunkerWeb seleccionada, por lo que una API local integrada puede seguir escuchando en localhost. Las solicitudes HTTPS de gestión verifican el certificado del servidor mediante la configuración de confianza TLS de BunkerWeb, independientemente del ajuste de verificación de AppSec; solo `CROWDSEC_API_SSL_VERIFY=no` desactiva esa comprobación.

**Eliminar decisión de CrowdSec** es una acción distinta de levantar un baneo de BunkerWeb. La eliminación desde la interfaz web requiere un administrador con acceso de escritura, credenciales de gestión configuradas y la confirmación de la decisión seleccionada; la API no debe estar en modo de solo lectura. Eliminar una decisión sobre un rango afecta a todo el rango. En un motor compartido, la eliminación también afecta a los demás bouncers que consumen esa decisión. El identificador, ámbito, objetivo y medida de remediación seleccionados se comprueban de nuevo antes de eliminarla; se conservan las otras decisiones y los baneos locales.

Una respuesta correcta confirma la eliminación en la API local y muestra las decisiones coincidentes restantes. Los bouncers incorporan el cambio mediante su actualización de flujo configurada o al caducar la caché del modo live; la interfaz indica que la propagación está pendiente, sin afirmar que todos los clientes ya están permitidos. Otra decisión, un baneo local, una nueva detección o una regla de AppSec pueden seguir bloqueando una solicitud. Los resultados de eliminación se registran con el actor autenticado, la conexión y la decisión seleccionadas.

La API pública ofrece las mismas operaciones:

- `GET /crowdsec`: conexiones, estado de sincronización y errores por instancia.
- `GET /crowdsec/{connection_id}/decisions`: filtrar por `ip`, `origin` o `scenario`; paginar con `offset` y `limit` (máximo 200).
- `GET /crowdsec/{connection_id}/ips/{ip}`: investigación con hasta 200 decisiones, 50 alertas y 50 informes, con totales o límites y secciones marcadas explícitamente como no disponibles.
- `GET /crowdsec/{connection_id}/alerts/{alert_id}`: detalles de alerta depurados para excluir datos sensibles.
- `GET /crowdsec/{connection_id}/allowlists`: listas de permitidos nativas, con paginación mediante `offset` y `limit`; hasta 200 entradas por lista, mostrando el número total de entradas.
- `GET /crowdsec/{connection_id}/allowlists/check?ip={ip}`: pertenencia actual a una lista de permitidos nativa y motivo de coincidencia.
- `DELETE /crowdsec/{connection_id}/decisions/{decision_id}`: incluir los valores seleccionados de `scope`, `value` y `decision_type` en el cuerpo JSON.

Utilice el identificador de conexión devuelto sin modificarlo. Incluye la identidad de la instancia, por lo que las URL localhost idénticas en distintas instancias permanecen separadas. Los administradores de la API pueden usar estas operaciones. Los usuarios delegados de la API necesitan el permiso independiente `crowdsec_read` o `crowdsec_delete` en el recurso existente `bans`, para un identificador de conexión devuelto o para `*`. Para listar conexiones con `GET /crowdsec`, se requiere el permiso para `*`. Un permiso ordinario `ban_delete` no autoriza la eliminación de decisiones de CrowdSec. No se requiere ninguna migración de base de datos.

El entorno de ejecución conserva las decisiones individuales por objetivo, de modo que eliminar una no puede borrar otro baneo sobre la misma IP o rango. Los metadatos opcionales de los informes utilizan una caché independiente de 24 MiB (`CROWDSEC_METADATA_CACHE_SIZE=24m`) y no pueden desalojar las entradas que aplican los bloqueos. Las actualizaciones del flujo utilizan un bloqueo de proceso no bloqueante en `/var/run/bunkerweb`, mantenido hasta publicar la actualización y liberado automáticamente si el worker termina.

El modo stream conserva como máximo dos ranuras de instantáneas y cambia solo cuando cabe una instantánea completa. Una recarga de nginx sin cambios conserva la instantánea y solicita diferencias. Una instantánea ausente, cambios en la configuración de decisiones, un inicio incompleto o una última sincronización correcta anterior al máximo de 300 segundos y 30 veces `CROWDSEC_UPDATE_FREQUENCY` fuerzan una instantánea completa. Los fallos generan como máximo un error por minuto y prefijo de caché, seguido de un aviso de recuperación. Si se llena la caché de decisiones, aumente `CROWDSEC_CACHE_SIZE` para albergar dos instantáneas y recargue BunkerWeb. Redimensionar la zona de decisiones durante una recarga crea una zona vacía e inicia una sincronización completa; redimensionar solo la zona de metadatos borra los metadatos opcionales.

Durante una actualización in situ desde una versión anterior, los registros heredados activos conservan su TTL original para que los workers antiguos en cierre sigan aplicándolos, aunque el nuevo tiempo de cierre sea menor. Las generaciones obsoletas se liberan antes de asignar una instantánea. Reserve espacio adicional para los registros heredados activos junto a las dos ranuras; si falla la asignación, se mantiene la protección anterior y la sincronización informa de un error. Dimensione la caché de decisiones con estas cifras, medidas con destinos IPv4 distintos sintéticos y TTL de una hora: prevea unos 1,1 KiB por decisión en régimen estable (dos ranuras de instantáneas) y unos 1,4 KiB por decisión durante una actualización mientras haya registros heredados activos, ambos redondeados al alza como margen. Por ejemplo, 100 000 decisiones necesitan unos `120m` en régimen estable y `150m` durante una actualización. Con estas cifras, el valor predeterminado `100m` permite albergar unas 90 000 decisiones en régimen estable y unas 70 000 durante una actualización. Otros tipos de destino, como IPv6 o rangos, pueden ocupar más; ajuste `CROWDSEC_CACHE_SIZE` al tamaño de su lista, idealmente antes de actualizar.

Una petición del flujo interrumpida o fallida fuerza una instantánea completa en el siguiente sondeo. También se realiza una reconciliación completa tras 3600 segundos desde la última sincronización completa correcta. Durante el arranque, las respuestas directas de la API local usan una caché separada por credenciales y política efectivas. Si falla una consulta, solo esa política suspende sus consultas durante `CROWDSEC_UPDATE_FREQUENCY`; las IP desconocidas se permiten durante la caída. Los baneos y captchas conocidos siguen aplicándose hasta su propia caducidad. Ni las respuestas de arranque ni las decisiones restauradas sustituyen una instantánea publicada más reciente.

El modo stream guarda cada instantánea completa y cada diferencia modificada en `/var/lib/bunkerweb/crowdsec-state-*.json`, con caducidades absolutas y asociaciones de servicios en `crowdsec-binding-*.json`. Los archivos sobreviven a los envíos de caché del scheduler, cambios de tamaño o política (incluida la rotación de URL o clave API), recargas de nginx y reinicios del mismo contenedor conservando su sistema de archivos. Hasta publicar una nueva instantánea, siguen aplicándose la anterior o su copia restaurada. La restauración ocurre al inicializar. Los workers comparten una revisión de la copia; un worker desactualizado vuelve a leerla en un temporizador antes de usarla durante una caída. Las escrituras también se realizan solo en temporizadores. Si no se puede leer una copia o está corrupta, también al iniciar un worker o tras una actualización interrumpida, la protección de respaldo deniega las solicitudes hasta que vuelva a ser legible o una sincronización correcta la reescriba. Las copias se guardan inmediatamente, pero un fallo durante una escritura puede hacer que se pierda la copia, incluso por un corte de energía. Una copia que pertenece a otra configuración se ignora; ambos casos se notifican con errores limitados en frecuencia. Recrear un contenedor con un sistema de archivos nuevo empieza sin decisiones; las IP desconocidas siguen permitidas si LAPI no está disponible.

### Bloqueos de CrowdSec

Por defecto, BunkerWeb consulta a CrowdSec en cada petición. Establezca `CROWDSEC_BAN_REFRESH` en una duración, por ejemplo `5m`, para convertir un bloqueo de CrowdSec en un **bloqueo CrowdSec**: un bloqueo corto de BunkerWeb, llamado concesión (*lease*), que se renueva mientras dure la decisión de CrowdSec. Las siguientes peticiones de la IP se detienen en la comprobación de bloqueos, antes de los demás plugins y antes de la consulta a CrowdSec. El bloqueo aparece en la página Bloqueos con una insignia **Concesión CrowdSec** y la acción **Investigar**. El valor por defecto `0` mantiene el comportamiento anterior y no crea ningún bloqueo.

Una concesión es un bloqueo ordinario de BunkerWeb: tiene el motivo `crowdsec`, se guarda en la misma tabla de la base de datos que cualquier otro bloqueo y la API la informa como `kind: "crowdsec_lease"`. No hay un almacén aparte que dimensionar ni cambio de esquema. La instancia que bloqueó la petición crea la concesión, y el job `sync-bans`, que se ejecuta cada minuto, la aprende en la base de datos. Una concesión nunca se restaura en una instancia tras un reinicio: la siguiente petición bloqueada la crea de nuevo.

- **Cuándo se crea una concesión:** solo cuando BunkerWeb mismo bloqueó la petición por una decisión `ban` de la API local, con `SECURITY_MODE` en `block` y una decisión que no ha caducado. Los rechazos de AppSec, las políticas de fallo y otras remediaciones, como un captcha o un desafío, nunca crean una concesión.
- **Cuánto dura:** el menor de `CROWDSEC_BAN_REFRESH` y la vida restante de la decisión de bloqueo vigente más larga, con un mínimo de un segundo. Cuando la concesión termina, la siguiente petición se comprueba de nuevo contra CrowdSec, y se crea una nueva concesión si aún se aplica alguna decisión.
- **Los bloqueos explícitos prevalecen:** una concesión nunca sustituye a un bloqueo vigente añadido a mano, desde la interfaz web, desde la API, por Bad behavior o por otro plugin, y un bloqueo de alguno de esos tipos se informa antes que una concesión para la misma IP.
- **Frescura:** cuando una decisión se elimina directamente en CrowdSec (con `cscli`, en la Console, por una actualización de lista o por una allowlist), la IP pasa como mucho tras la suma de `CROWDSEC_BAN_REFRESH`, el retraso de la caché de CrowdSec (`CROWDSEC_UPDATE_FREQUENCY` en modo stream, `CROWDSEC_CACHE_EXPIRATION` en modo live) y, cuando Redis está habilitado, hasta 30 segundos para las copias locales de las demás instancias. En modo stream, no se crea ninguna concesión nueva mientras la última sincronización correcta tenga más de dos veces `CROWDSEC_UPDATE_FREQUENCY`.
- **Ubicaciones excluidas:** cualquier `CROWDSEC_EXCLUDE_LOCATION` en un servicio desactiva los bloqueos de CrowdSec para ese servicio, porque un bloqueo también bloquearía las rutas excluidas. CrowdSec sigue comprobando cada petición allí. Lo mismo se aplica cuando el plugin excluye su propia ubicación de desafío.
- **Ámbito:** en modo multisite, una concesión se aplica solo al servicio cuya petición fue bloqueada; en modo de un solo sitio, se aplica globalmente. El servidor por defecto nunca consulta a CrowdSec, por lo que nunca crea una concesión.
- **Handshake TLS:** indique `crowdsec` en `BANS_TLS_DROP_REASONS` para cerrar la conexión de una IP que tiene una concesión al inicio del handshake TLS en lugar de servir la página 403 (véase [Descartar bloqueos durante el handshake TLS](#bans-tls-drop)).

**Desbloqueo y CrowdSec.** Eliminar un bloqueo de CrowdSec también elimina las decisiones de CrowdSec que lo respaldan, porque de lo contrario la IP volvería a bloquearse en la siguiente comprobación. La interfaz web, la API y `bwcli unban` siguen el mismo flujo:

- Requiere las credenciales de gestión (`CROWDSEC_MANAGEMENT_LOGIN` y `CROWDSEC_MANAGEMENT_PASSWORD`) para cada conexión en la que reside una decisión seleccionada. Con la API, requiere además el permiso `crowdsec_delete` en cada conexión implicada, además de `ban_delete`.
- Debe confirmar la lista de decisiones (IP o rango, tipo, origen y escenario) antes de que se elimine cualquier decisión de CrowdSec. `bwcli unban` admite `-confirm` para esto: sin él, el comando solo muestra la lista y no cambia nada, ni en CrowdSec ni en BunkerWeb. El comando solo funciona en un host con acceso a la base de datos, normalmente el host del scheduler. En otros lugares, use la interfaz web o la API.
- Si la conexión que vio el bloqueo está caída o ha desaparecido, el desbloqueo se rechaza. La concesión caduca por sí sola dentro de `CROWDSEC_BAN_REFRESH`.
- Las decisiones se eliminan primero. BunkerWeb pide después a cada conexión que atiende la IP que la actualice, retira la concesión de cada instancia y de Redis, y revoca el registro de la base de datos en último lugar. Si una decisión no se puede eliminar, las demás decisiones seleccionadas se eliminan igualmente, pero se omiten los pasos restantes y la concesión se conserva. El resultado se informa como parcial y lista las decisiones que se eliminaron y las que fallaron. La IP sigue bloqueada hasta que se eliminen las decisiones fallidas. Reintentar es seguro: una decisión que ya no existe cuenta como eliminada.
- Si una instancia está caída mientras se retira la concesión, el resultado se informa como parcial, pero el registro de la base de datos se revoca y la retirada se reproduce en esa instancia, mediante el identificador de la concesión, cuando vuelve.
- Si la concesión se renueva, o la sustituye un bloqueo explícito, mientras se ejecuta el desbloqueo, no se elimina nada y el resultado se informa como modificado. Reintente.
- Las decisiones procedentes de la Central API o de listas (los orígenes `CAPI` y `lists`) pueden volver en la siguiente actualización. Cree una allowlist de CrowdSec para una excepción permanente.
- Eliminar una decisión de rango afecta a todo el rango. Las concesiones ya creadas para otras IP de ese rango permanecen hasta que termine su duración, como mucho `CROWDSEC_BAN_REFRESH`.
- Solo se elimina la concesión. Un bloqueo explícito sobre la misma IP, en cualquier ámbito, es una fila distinta: permanece y se desbloquea por separado.

**Límites aceptados.**

- Una concesión se construye a partir de la decisión tal como estaba cuando se bloqueó la petición, por lo que una decisión eliminada en el mismo segundo todavía puede producir una concesión. Dura como mucho `CROWDSEC_BAN_REFRESH`, y nunca más de lo que le quedaba a la decisión en ese momento.
- Cuando los datos de identificación de una concesión (instancia, conexión, ámbito del servicio) superan los 1024 caracteres una vez guardados, no se crea ninguna concesión y la petición se deniega como antes. Los detalles que se conservan con una concesión se limitan a las diez primeras decisiones y a 4096 caracteres guardados; los detalles opcionales se descartan primero, nunca los datos de identificación.
- Sin Redis, cada instancia crea y conserva su propia concesión. La página Bloqueos muestra una sola vez una concesión aplicada por varias instancias, y un desbloqueo la elimina de cada una de ellas.
- Los mosaicos de estadísticas de la página Bloqueos cuentan los bloqueos guardados en la base de datos. Una concesión de menos de un minuto aparece en la tabla, desde las instancias, antes de contarse allí.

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
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
      type: appsec
    listen_addr: 0.0.0.0:7422
    source: appsec
    ```

    `appsec_configs` (plural) es una lista y añade, de modo que las configuraciones AppSec adicionales amplían `appsec-default` en lugar de reemplazarlo. El singular `appsec_config` admite un solo nombre y no puede combinarse con la clave plural: use la forma plural si piensa habilitar la detección de bots.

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
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      API_URL: "http://bw-api:8888"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Recuerde establecer una contraseña más segura para la base de datos

    services:
      bunkerweb:
        # Este es el nombre que se utilizará para identificar la instancia en el Planificador
        image: bunkerity/bunkerweb:1.7.0-alpha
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
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Asegúrese de establecer el nombre de instancia correcto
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

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        environment:
          <<: *bw-env
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-worker:
        image: bunkerity/bunkerweb-worker:1.7.0-alpha
        volumes:
          - bw-worker-storage:/data
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb"
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-jobs-broker:
        image: valkey/valkey:8-alpine
        # noeviction y appendonly: un broker que desaloja o se reinicia no debe perder los jobs en cola.
        command: ["valkey-server", "--save", "", "--appendonly", "yes", "--maxmemory", "256mb", "--maxmemory-policy", "noeviction"]
        volumes:
          - bw-jobs-broker-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe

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
      bw-worker-storage:
      bw-jobs-broker-data:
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
    appsec_configs:
      - crowdsecurity/appsec-default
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

| Ajuste                      | Valor por defecto      | Contexto  | Múltiple | Descripción                                                                                                                                   |
| --------------------------- | ---------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_CROWDSEC`              | `no`                   | multisite | no       | **Habilitar CrowdSec:** Establezca en `yes` para habilitar el bouncer de CrowdSec.                                                            |
| `CROWDSEC_API`              | `http://crowdsec:8080` | multisite    | no       | **URL de la API de CrowdSec:** La dirección del servicio de la API Local de CrowdSec.                                                         |
| `CROWDSEC_API_KEY`          |                        | multisite    | no       | **Clave de API de CrowdSec:** La clave de API para autenticarse con la API de CrowdSec, obtenida usando `cscli bouncers add`.                 |
| `CROWDSEC_API_SSL_VERIFY`           |                        | multisite | no       | **Verificación SSL de la API de CrowdSec:** Verifica el certificado TLS de la API Local de CrowdSec cuando `CROWDSEC_API` es una URL `https` (`yes` o `no`). Déjelo vacío para seguir a `CROWDSEC_APPSEC_SSL_VERIFY`. Las solicitudes de gestión (`CROWDSEC_MANAGEMENT_LOGIN`) lo verifican salvo que el valor sea `no`. El certificado debe encadenarse a una CA en la que BunkerWeb confíe.                                                                                                                                |
| `CROWDSEC_API_TLS_AUTH`             | `no`                   | multisite | no       | **Autenticación de cliente TLS:** Se autentica ante la API Local con un certificado de cliente TLS (TLS mutuo) en lugar de la clave de API. Requiere un `CROWDSEC_API` `https` y el certificado y la clave siguientes. AppSec sigue usando la clave de API.                                                                                                                                                               |
| `CROWDSEC_API_TLS_CERT_PRIORITY`    | `file`                 | multisite | no       | **Prioridad del certificado de cliente:** Origen del certificado de cliente y su clave: `file` (rutas) o `data` (base64/PEM).                                                                                                                                                                                                                                                                                             |
| `CROWDSEC_API_TLS_CERT`             |                        | multisite | no       | **Ruta del certificado de cliente:** Certificado de cliente PEM presentado a la API Local (prioridad `file`, legible por el scheduler, que lo almacena en caché y lo distribuye).                                                                                                                                                                                                                                         |
| `CROWDSEC_API_TLS_CERT_DATA`        |                        | multisite | no       | **Datos del certificado de cliente:** Certificado de cliente en base64 o PEM en texto plano (prioridad `data`).                                                                                                                                                                                                                                                                                                           |
| `CROWDSEC_API_TLS_KEY`              |                        | multisite | no       | **Ruta de la clave de cliente:** Clave privada PEM correspondiente al certificado (prioridad `file`, legible por el scheduler). La clave no debe estar cifrada.                                                                                                                                                                                                                                                           |
| `CROWDSEC_API_TLS_KEY_DATA`         |                        | multisite | no       | **Datos de la clave de cliente:** Clave privada de cliente en base64 o PEM en texto plano (prioridad `data`).                                                                                                                                                                                                                                                                                                             |
| `CROWDSEC_MODE`             | `live`                 | multisite    | no       | **Modo de Operación:** `live` (consultar la API para cada solicitud) o `stream` (almacenar en caché periódicamente todas las decisiones).     |
| `CROWDSEC_ENABLE_INTERNAL`  | `no`                   | multisite    | no       | **Tráfico Interno:** Establezca en `yes` para verificar el tráfico interno contra las decisiones de CrowdSec.                                 |
| `CROWDSEC_REQUEST_TIMEOUT`  | `1s`                   | multisite | no       | **Tiempo de Espera de la Solicitud:** Tiempo de espera en milisegundos para las solicitudes HTTP a la API Local de CrowdSec en modo `live`. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en milisegundos. |
| `CROWDSEC_STREAM_REQUEST_TIMEOUT`   | `15s`                  | multisite | no       | **Tiempo de espera de las solicitudes stream:** Tiempo de espera de las solicitudes que obtienen decisiones de la API Local en modo stream. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo son milisegundos.                                                                                                                                                                                  |
| `CROWDSEC_EXCLUDE_LOCATION` |                        | multisite    | no       | **Ubicaciones Excluidas:** Lista de ubicaciones (URI) separadas por comas para excluir de las verificaciones de CrowdSec.                     |
| `CROWDSEC_SCENARIOS_CONTAINING`     |                        | multisite | no       | **Escenarios que contienen:** Solo aplica las decisiones cuyo escenario contiene una de estas subcadenas separadas por comas (p. ej. `http-,wordpress`). La API Local hace la coincidencia. Vacío: se aplican todas las decisiones.                                                                                                                                                                                       |
| `CROWDSEC_SCENARIOS_NOT_CONTAINING` |                        | multisite | no       | **Escenarios que no contienen:** Ignora las decisiones cuyo escenario contiene una de estas subcadenas separadas por comas (p. ej. `ssh-bf`). Vacío: no se ignora ninguna.                                                                                                                                                                                                                                                |
| `CROWDSEC_CACHE_SIZE`          | `100m`                 | global    | no       | **Tamaño de caché de decisiones:** Memoria compartida entre servicios; dos instantáneas en modo stream. Megabytes enteros positivos (`m`/`M`), mínimo `1m`. Cambiar el tamaño vacía la zona; se restauran las decisiones conocidas hasta reconciliar. Las IP desconocidas consultan LAPI y se permiten si falla.                                                                                                          |
| `CROWDSEC_METADATA_CACHE_SIZE` | `24m`                  | global    | no       | **Tamaño de caché de metadatos:** Memoria compartida independiente para los metadatos opcionales de informes de todos los servicios. Número entero positivo de megabytes (`m`/`M`), mínimo `1m`. Redimensionar durante la recarga borra estos metadatos.                                                                                                                                                                  |
| `CROWDSEC_CACHE_EXPIRATION` | `1s`                   | multisite | no       | **Expiración de la Caché:** El tiempo de expiración de la caché en segundos para las decisiones de IP en modo `live`. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en segundos. |
| `CROWDSEC_UPDATE_FREQUENCY` | `10s`                  | multisite | no       | **Frecuencia de Actualización:** Con qué frecuencia (en segundos) obtener decisiones nuevas/expiradas de la API de CrowdSec en modo `stream`. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en segundos. |
| `CROWDSEC_BAN_REFRESH` | `0`                    | multisite | no       | **Renovación de bloqueo CrowdSec:** Convierte los bloqueos de CrowdSec en bloqueos cortos de BunkerWeb que se renuevan mientras dure la decisión de CrowdSec. El valor es lo máximo que dura un bloqueo antes de volver a consultar a CrowdSec. 0 lo desactiva. Un servicio con `CROWDSEC_EXCLUDE_LOCATION` nunca recibe bloqueos de CrowdSec. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en segundos. |
| `CROWDSEC_USAGE_METRICS`            | `yes`                  | multisite | no       | **Métricas de uso:** Envía métricas de uso (solicitudes comprobadas y bloqueadas, decisiones activas, versión del bouncer y sistema operativo) a la API de CrowdSec cada 15 minutos, para que aparezcan en `cscli metrics`. Establecer en `no` para no enviar nada.                                                                                                                                                       |

!!! info "Cómo compara `CROWDSEC_EXCLUDE_LOCATION`"
    Cada entrada separada por comas excluye la propia URI **y todo lo que cuelgue de ella**: `/health` omite `/health` y `/health/live`, pero no `/healthcheck` — siempre hace falta un separador antes del resto de la ruta. La exclusión es total: una petición excluida no llega ni a la Local API ni al Componente AppSec, así que no excluya una ruta que aún quiera inspeccionar. En particular, nunca excluya `/crowdsec-internal`: la detección de bots sirve desde ahí los recursos de su desafío y excluirlo lo desactiva de forma silenciosa.

#### Ajustes del Componente de Seguridad de Aplicaciones

| Ajuste                            | Valor por defecto | Contexto | Múltiple | Descripción                                                                                                                      |
| --------------------------------- | ----------------- | -------- | -------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_APPSEC_URL`             |                   | multisite   | no       | **URL de AppSec:** La URL del Componente de Seguridad de Aplicaciones de CrowdSec. Dejar vacío para deshabilitar AppSec.         |
| `CROWDSEC_APPSEC_FAILURE_ACTION`  | `passthrough`     | multisite   | no       | **Acción en Caso de Falla:** Acción a tomar cuando AppSec devuelve un error. Puede ser `passthrough` o `deny`.                   |
| `CROWDSEC_APPSEC_CONNECT_TIMEOUT` | `100ms`           | multisite | no       | **Tiempo de Espera de Conexión:** El tiempo de espera en milisegundos para conectarse al Componente AppSec. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en milisegundos. |
| `CROWDSEC_APPSEC_SEND_TIMEOUT`    | `100ms`           | multisite | no       | **Tiempo de Espera de Envío:** El tiempo de espera en milisegundos para enviar datos al Componente AppSec. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en milisegundos. |
| `CROWDSEC_APPSEC_PROCESS_TIMEOUT` | `500ms`           | multisite | no       | **Tiempo de Espera de Procesamiento:** El tiempo de espera en milisegundos para procesar la solicitud en el Componente AppSec. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en milisegundos. |
| `CROWDSEC_ALWAYS_SEND_TO_APPSEC`  | `no`              | multisite   | no       | **Enviar Siempre:** Establezca en `yes` para enviar siempre las solicitudes a AppSec, incluso si hay una decisión a nivel de IP. |
| `CROWDSEC_APPSEC_DROP_UNREADABLE_BODY` | `no`              | multisite | no       | **Descartar cuerpo ilegible:** Establezca en `yes` para denegar una solicitud cuyo cuerpo no puede leerse (gRPC, o HTTP/2+ sin `Content-Length` con lua-nginx-module 0.10.26) en lugar de enviarla a AppSec sin el cuerpo.               |
| `CROWDSEC_APPSEC_SSL_VERIFY`      | `no`              | multisite   | no       | **Verificar SSL:** Establezca en `yes` para verificar el certificado SSL del Componente AppSec.                                  |

!!! info "Sobre los Modos de Operación"
    - **Modo `live`** consulta la API de CrowdSec para cada solicitud entrante, proporcionando protección en tiempo real a costa de una mayor latencia.
    - **Modo `stream`** descarga una instantánea inicial y después consulta decisiones nuevas y eliminadas para actualizar su caché local, reduciendo la latencia con un ligero retraso en la aplicación de nuevas decisiones.

#### TLS mutuo y filtros de decisiones

- **TLS hacia la API Local:** `CROWDSEC_API_SSL_VERIFY` verifica el certificado de un `CROWDSEC_API` `https` con las CA en las que BunkerWeb confía. Vacío por defecto, sigue a `CROWDSEC_APPSEC_SSL_VERIFY` (por defecto `no`). Las solicitudes de gestión (`CROWDSEC_MANAGEMENT_LOGIN`) lo verifican salvo que el valor sea `no`. Use `yes` o `no` para decidir solo para la API Local; `no` sirve para una API Local con certificado autofirmado.
- **Certificado de cliente:** con `CROWDSEC_API_TLS_AUTH=yes` el bouncer presenta un certificado de cliente a la API Local en lugar de la clave de API. Proporcione el certificado y su clave sin cifrar como archivos legibles por el scheduler (`CROWDSEC_API_TLS_CERT`, `CROWDSEC_API_TLS_KEY`) o como datos base64/PEM (`CROWDSEC_API_TLS_CERT_DATA`, `CROWDSEC_API_TLS_KEY_DATA`); `CROWDSEC_API_TLS_CERT_PRIORITY` elige el par usado. El scheduler comprueba que ambos correspondan y los almacena en caché para las instancias. Si el par falta o no es válido, se registra el error y las solicitudes de ese servicio a la API local fallan como ante una API local inaccesible, mientras AppSec sigue comprobando: nunca recurre a la clave de API. Cambiar un ajuste de CrowdSec regenera la copia en caché. El componente AppSec sigue usando la clave de API.
- **Filtros de escenarios:** `CROWDSEC_SCENARIOS_CONTAINING` y `CROWDSEC_SCENARIOS_NOT_CONTAINING` limitan las decisiones que el bouncer obtiene (modo stream) o solicita (modo live) a aquellas cuyo escenario contiene, o no contiene, una de las subcadenas separadas por comas. Ambos están vacíos por defecto: se aplican todas las decisiones. La Local API mantiene una posición de stream por clave y dirección: los servicios que comparten una clave pero usan filtros distintos descargan todas las decisiones en cada sincronización. Asigne a cada conjunto de filtros su propia `CROWDSEC_API_KEY` para conservar las sincronizaciones incrementales.

#### Endpoints por servicio

Como los endpoints son `multisite`, los servicios de la misma instancia pueden usar componentes CrowdSec distintos, o solo algunos de ellos. Las dos funciones son independientes:

- Las **consultas de decisiones** están activas cuando `CROWDSEC_API` está establecido. Ponlo como cadena vacía para que un servicio se salte por completo la Local API.
- La **inspección AppSec** está activa cuando `CROWDSEC_APPSEC_URL` está establecido. Ponlo como cadena vacía para que un servicio se salte la inspección profunda de la solicitud.

Un servicio con `USE_CROWDSEC` en `yes` y ambas URL vacías no comprueba nada, y la instancia registra que no hay ningún endpoint definido.

!!! warning "Una sola caché de decisiones por instancia"
    Las decisiones en caché viven en una única zona de memoria compartida para toda la instancia, indexada por la Local API de la que proceden. Los servicios que apuntan a la misma `CROWDSEC_API` reutilizan las decisiones en caché de los demás, lo que mantiene la consulta barata. Los servicios que apuntan a Local API distintas nunca ven las decisiones de los demás. El dimensionamiento de esa zona es a nivel de instancia, así que una flota con muchas Local API distintas y listas de decisiones grandes comparte un único presupuesto.

!!! info "Clave de bouncer por Local API"
    `CROWDSEC_API_KEY` se resuelve por servicio como cualquier otro ajuste. Cuando los servicios apuntan a Local API distintas, dale a cada uno la clave registrada con `cscli bouncers add` en su propio host de CrowdSec; de lo contrario, las consultas se rechazan por no estar autenticadas.

### Detección de bots (CrowdSec 1.8+)

CrowdSec 1.8 añade la detección de bots al Componente AppSec. En lugar de banear directamente a un cliente sospechoso, el Componente AppSec puede responder con un **desafío**: una página autocontenida que toma la huella del navegador y le hace resolver una prueba de trabajo, cuyo resultado puntúa después el propio CrowdSec. BunkerWeb sirve esa página exactamente como CrowdSec la produjo — mismo estado, mismas cabeceras, misma cookie, sobre la URI original — y nunca reenvía la petición a su aplicación. Un cliente que falla sigue siendo denegado por la página de baneo propia de BunkerWeb, así que la experiencia de bloqueo no cambia.

La detección de bots **no está activada por defecto**: el bouncer retransmite un desafío en cuanto el motor emite uno, pero el motor solo lo emite una vez que usted instala la colección y carga su configuración.

**Activarla en un motor CrowdSec independiente**

```shell
cscli collections install crowdsecurity/appsec-bot-challenge
```

Después añada al archivo de adquisición de AppSec las configuraciones que ha instalado, junto a `appsec-default`:

```yaml
appsec_configs:
  - crowdsecurity/appsec-default
  - crowdsecurity/appsec-bot-*
labels:
  type: appsec
listen_addr: 0.0.0.0:7422
source: appsec
```

Reinicie CrowdSec y confirme los rechazos con `cscli alerts list --kind bot-detection`.

Tres paquetes listos para usar fijan el umbral de rechazo: `crowdsecurity/appsec-bot-challenge` rechaza a partir de una puntuación de 75, `crowdsecurity/appsec-bot-challenge-strict` a partir de 45 y `crowdsecurity/appsec-bot-challenge-permissive` a partir de 100. Instale el que quiera: son alternativas, no capas.

**Activarla en la imagen All-In-One**

Defina `CROWDSEC_EXTRA_COLLECTIONS` en el contenedor y reinícielo; el entrypoint instala la colección y añade sus configuraciones al archivo de adquisición de AppSec por usted:

```shell
docker run -d --name bunkerweb-aio \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_APPSEC_URL=http://127.0.0.1:7422 \
  -e CROWDSEC_EXTRA_COLLECTIONS="crowdsecurity/appsec-bot-challenge" \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

El entrypoint también deriva un `master_secret` estable para los desafíos la primera vez que se
habilita la detección de bots y lo conserva en `/var/lib/bunkerweb`, en el mismo volumen que el
resto del estado AIO. Sin él, CrowdSec genera otro en cada reinicio e invalida todas las cookies de
desafío pendientes. Monta un volumen persistente en `/data` para conservar el secreto y la
identidad de la instancia al recrear el contenedor.

!!! warning "Los clientes desafiados necesitan JavaScript y cookies"
    La página del desafío ejecuta un script y guarda su resultado en una cookie. Cualquier cliente legítimo que no tenga ambas cosas — consumidores de API, sondas de monitorización, lectores de feeds, la mayoría de herramientas de línea de comandos — no puede resolverlo y seguirá siendo desafiado. Exclúyalos o póngalos en lista de permitidos **del lado de CrowdSec** (el paquete incluye exclusiones para buscadores, monitorización, feeds, ficheros estáticos y rutas de API), no con `CROWDSEC_EXCLUDE_LOCATION`, que desactiva toda comprobación de CrowdSec para esa ruta y no solo el desafío.

!!! warning "El host de CrowdSec necesita memoria ejecutable"
    El desafío se ofusca en el servidor mediante un runtime WebAssembly que CrowdSec solo ejecuta en modo compilador: no hay alternativa interpretada. Por eso el **host donde corre CrowdSec** necesita SSE4.1 en amd64 (arm64 no tiene ese requisito) y un núcleo que permita convertir en ejecutable una zona de memoria escribible. En un host endurecido con W^X, o bajo una política restrictiva de seccomp o SELinux, CrowdSec registra `failed to create wasm runtime in compiler mode` o `the kernel likely denied an executable memory mapping` al arrancar y la detección de bots queda desactivada. Es un requisito del host del motor, no de los navegadores de sus visitantes.

!!! tip "Conserve la Content-Security-Policy de la página del desafío"
    CrowdSec siempre adjunta una Content-Security-Policy a la página del desafío, y la página la necesita para ejecutarse. BunkerWeb la conserva porque `Content-Security-Policy` figura en el valor por defecto de `KEEP_UPSTREAM_HEADERS`. Dos ajustes evitan esa lista y romperían el desafío: un `CUSTOM_HEADER` que defina usted mismo `Content-Security-Policy`, e incluirlo en `REMOVE_HEADERS`. Si usa alguno de los dos, la instancia registra un aviso al arrancar indicando el ajuste.

**Leer el veredicto de CrowdSec en la página de Informes**

Cada remediación de CrowdSec se registra como un informe, y el informe ahora nombra el veredicto en lugar de limitarse a decir `crowdsec`. La página **Informes** lo lee como una frase — *CrowdSec AppSec: bot-detection challenge*, *CrowdSec LAPI: request blocked (scenario: crowdsecurity/http-probing)* — y el detalle del informe conserva debajo los campos en bruto: `source` (`appsec` o `lapi`), `action` (`ban`, `captcha` o `challenge`), `http_status` (el estado que la remediación *declaró*, que no siempre es el servido: un baneo de LAPI no lleva ninguno y un baneo de AppSec declara 403 mientras BunkerWeb responde con `DENY_HTTP_STATUS`), además de `scenario`, `origin` y `duration` cuando la decisión viene de la API local.

Un desafío servido responde con un 200 y no con un código de bloqueo, y el filtro de informes conserva las filas 4xx, `detect` y de flujo: solo por su estado, el desafío se descartaría. Ahora el filtro conserva una remediación de CrowdSec por su **motivo**, sea cual sea el estado con el que terminó, así que el desafío sí se muestra. Con `SECURITY_MODE=detect` no se sirve nada y el veredicto nombra la remediación que *se habría* aplicado, invisible de otro modo: las líneas de alerta del propio bouncer solo se emiten en las rutas que generan una respuesta.

!!! info "El escenario solo aparece en una decisión reciente"
    Una decisión de la API local lleva su escenario únicamente en una consulta en vivo. Una vez que la remediación está en caché, la caché guarda la remediación y nada más, de modo que las siguientes peticiones del mismo cliente informan de la acción sin escenario. Los veredictos de AppSec nunca llevan uno: no proceden de una decisión.

### Remediación captcha (renderizada por el antibot de BunkerWeb)

Una decisión `captcha` de CrowdSec significa *demuestra que eres humano*, no *vete*. BunkerWeb la responde con su **propio desafío antibot** en lugar de la página captcha de CrowdSec: una sola apariencia para todos los desafíos que sirve su sitio, ningún segundo juego de claves captcha que gestionar, y los proveedores que CrowdSec no ofrece — `javascript`, `cookie`, `mcaptcha`, `capjs` — quedan disponibles también para una decisión de CrowdSec.

| Ajuste                      | Predeterminado | Contexto  | Múltiple | Descripción                                                                                                                          |
| --------------------------- | -------------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_CAPTCHA_PROVIDER` | `captcha`      | multisite | no       | **Desafío captcha:** Qué desafío antibot mostrar cuando CrowdSec pide un captcha. Póngalo en `no` para ignorar las decisiones captcha. |

Acepta los mismos valores que `USE_ANTIBOT`: `cookie`, `javascript`, `captcha`, `recaptcha`, `hcaptcha`, `turnstile`, `mcaptcha`, `capjs`. Los de terceros leen sus claves de los propios ajustes `ANTIBOT_*` del antibot, así que no hay nada que configurar dos veces.

!!! warning "El antibot debe estar activado en el servicio"
    La página de desafío solo existe en un servicio cuyo `USE_ANTIBOT` esté puesto en algo distinto de `no` (o que tenga una regla de desafío de workflow). En un servicio sin ello, una decisión `captcha` se **banea** en lugar de desafiarse, y la instancia registra una línea que nombra ambos ajustes. `USE_ANTIBOT: "cookie"` es la forma más barata de activarlo: un visitante corriente pasa en un solo viaje de ida y vuelta, mientras que a un cliente marcado por CrowdSec se le muestra el desafío de `CROWDSEC_CAPTCHA_PROVIDER`.

!!! warning "Esto cambia el comportamiento al actualizar"
    Hasta ahora BunkerWeb solo reaccionaba a las decisiones `ban`, de modo que una decisión `captcha` de su Local API nunca se recuperaba y no tenía ningún efecto. Ahora se recupera, se cachea y se respeta, y renderiza el desafío descrito arriba. Para conservar el comportamiento anterior, ponga `CROWDSEC_CAPTCHA_PROVIDER: "no"`: las decisiones captcha se ignoran entonces exactamente como antes. Tenga en cuenta que el filtro ampliado es `BOUNCING_ON_TYPE=all` y no un par `ban`+`captcha` — el bouncer solo acepta un valor —, así que una decisión de **cualquier otro** tipo que emitan sus perfiles de CrowdSec también se respeta ahora y, al ser desconocida para el bouncer, se aplica como un baneo. Y la exclusión solo restaura el comportamiento anterior **por completo si todos los servicios que comparten la misma Local API de CrowdSec la ponen**: la caché de decisiones se particiona por Local API, no por servicio (`cache_partition.lua`), así que un servicio hermano que se quede con el valor por defecto cachea la decisión captcha y el servicio que se excluye la lee y banea con ella.

!!! tip "`cookie` no prueba nada aquí"
    El proveedor `cookie` se resuelve solo, sin preguntar nada al visitante. Es un valor barato y razonable para `USE_ANTIBOT`, pero como `CROWDSEC_CAPTCHA_PROVIDER` cuesta dos redirecciones y concede un pase de toda la sesión ante una decisión que significa *demuestra que eres humano*. Prefiera `captcha`, `javascript` o `capjs`.

!!! info "CrowdSec nunca se entera de que el captcha fue resuelto"
    El desafío se resuelve contra BunkerWeb, no contra el motor, así que `cscli metrics` no cuenta ningún captcha, `CAPTCHA_EXPIRATION` no se aplica y otro bouncer sobre la misma Local API seguirá desafiando al mismo cliente. Quien guarda la respuesta es la sesión BunkerWeb del visitante: una vez resuelto, ese navegador no vuelve a ser desafiado durante toda la vida de su sesión — incluso si entre tanto llega una **nueva** decisión captcha para la misma dirección. Cualquier cliente sin esa sesión (otro navegador, otro dispositivo, un almacén de cookies vaciado) es desafiado con normalidad.

### Delegar el veredicto a un flujo de trabajo de seguridad

Un veredicto de CrowdSec puede ser respondido por sus propios **flujos de trabajo de seguridad** en lugar de por la remediación de CrowdSec: una regla con una condición *veredicto de CrowdSec* puede desafiar, redirigir o bloquear una petición marcada según sus propios términos.

| Ajuste                        | Predeterminado | Contexto  | Múltiple | Descripción                                                                                                                     |
| ----------------------------- | -------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_DEFER_TO_WORKFLOWS` | `no`           | multisite | no       | **Dejar decidir a los flujos de seguridad:** entregar el veredicto a los flujos asociados a este servicio en lugar de aplicarlo aquí. |

La condición lee dos hechos: la **fuente** del veredicto (`appsec` o `lapi`) y la **remediación** solicitada por CrowdSec (`ban` o `captcha`; un `challenge` lo sirve CrowdSec antes de que se ejecuten los workflows, por lo que no se ofrece). Una petición que CrowdSec no juzgó deja la condición indecisa, lo que nunca coincide; una petición que CrowdSec juzgó y no tuvo nada en contra la hace falsa.

!!! warning "Por defecto no se abre nada"
    Con `no` —el valor predeterminado— CrowdSec aplica su veredicto él mismo, exactamente como antes. Con `yes`, el veredicto se aplica sin cambios cuando ninguna regla coincide, y la instancia registra una línea que nombra ambos ajustes si el servicio no tiene ningún flujo asociado.

!!! info "Tres respuestas siguen viniendo de BunkerWeb mientras el veredicto espera"
    El preflight CORS (`204`), `/robots.txt` y `/security.txt` los genera BunkerWeb antes de que se ejecuten los flujos, así que un cliente marcado todavía puede recibir esos tres. Ninguno llega a su aplicación, y toda petición que sí lo haría pasa antes por la escalera de flujos.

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

    AppSec en todos los servicios públicos, consultas de decisiones solo en un subconjunto, y un servicio dejado fuera por completo. Los valores sin prefijo son la base a nivel de flota y cada servicio solo sobrescribe lo que difiere:

    ```yaml
    MULTISITE: "yes"
    SERVER_NAME: "app1.example.com app2.example.com intranet.example.com"

    # Base para todos los servicios
    USE_CROWDSEC: "yes"
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_API: "" # Sin consulta de decisiones a menos que un servicio la solicite
    CROWDSEC_API_KEY: ""

    # app1 añade la consulta de decisiones de la Local API además de AppSec
    app1.example.com_CROWDSEC_API: "http://crowdsec:8080"
    app1.example.com_CROWDSEC_API_KEY: "your-api-key-here"

    # app2 conserva solo AppSec, heredando la base vacía de CROWDSEC_API

    # intranet no se comprueba en absoluto
    intranet.example.com_USE_CROWDSEC: "no"
    ```

    Un servicio también puede apuntar a un host de CrowdSec completamente distinto, con su propia clave de bouncer:

    ```yaml
    app2.example.com_CROWDSEC_API: "http://crowdsec-dmz:8080"
    app2.example.com_CROWDSEC_API_KEY: "dmz-bouncer-key"
    app2.example.com_CROWDSEC_APPSEC_URL: "http://crowdsec-dmz:7422"
    ```

### Paso&nbsp;3 – Validar la integración

- En los registros del scheduler, busque las entradas `CrowdSec configuration successfully generated` y `CrowdSec bouncer denied request` para verificar que el complemento esté activo.
- En el lado de CrowdSec, supervise `cscli metrics show` o la CrowdSec Console para asegurarse de que las decisiones de BunkerWeb aparezcan como se espera.
- En la interfaz de BunkerWeb, abra la página del complemento CrowdSec para ver el estado de la integración.
