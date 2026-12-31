# Actualización

!!! warning "Recrear el contenedor de la interfaz sin un `/data` persistente pierde el 2FA"
    `docker compose down` y luego `up` sustituye el sistema de ficheros del contenedor `bw-ui`, y allí viven las claves que descifran cada secreto TOTP almacenado. Sin un volumen montado en `/data`, la inscripción del administrador se descarta y todos los usuarios deben inscribirse de nuevo. Compruebe **antes** de actualizar que su servicio `bw-ui` tiene uno — vea [El 2FA desaparece al recrear el contenedor](web-ui.md).

## Actualización desde 1.6.X

!!! info "Qué bases de datos 1.6 pueden actualizarse"

    Una base de datos escrita por 1.6.16, cualquiera de sus candidatas a versión (1.6.16~rc1 a 1.6.16~rc4), 1.6.17~rc1, 1.6.17~rc2, 1.6.17, 1.6.18~rc1 a 1.6.18~rc5, 1.6.18, 1.6.19~rc1, 1.6.19~rc2, 1.6.19, 1.6.20 o 1.6.21~rc1 se actualiza a 1.7 como cualquier otra base 1.6: la cadena de migraciones contiene cada una de esas revisiones, y las migraciones se ejecutan en el primer arranque. 1.6.20 es la última versión estable desde la que se puede actualizar.

### Cambios importantes {#breaking-changes}

!!! warning "`REDIS_SSL_VERIFY` ahora tiene por defecto `yes`"

    El cliente Redis/Valkey aceptaba **cualquier** certificado cuando `REDIS_SSL` estaba activado: el valor por defecto documentado para `REDIS_SSL_VERIFY` era `yes`, pero el valor por defecto real era `no`, por lo que TLS se negociaba sin verificar nunca el servidor. El código ahora coincide con la documentación.

    Esto solo te afecta si se cumplen **todas** estas condiciones: `REDIS_SSL: "yes"`, el servidor Redis o Valkey presenta un certificado autofirmado o no confiable de otro modo, y nunca has establecido `REDIS_SSL_VERIFY` explícitamente. En ese caso, la conexión falla tras la actualización.

    Confía en la CA del servidor, o restaura explícitamente el comportamiento anterior:

    ```yaml
    REDIS_SSL_VERIFY: "no"
    ```

!!! warning "`LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` ahora funciona según la documentación"

    1.6 aplicaba este ajuste al revés; quienes establecieron `no` para obtener la comprobación de la Public Suffix List deben establecer `yes` (el valor predeterminado). Con el valor predeterminado `yes`, la comprobación ahora se ejecuta realmente, por lo que ya no se solicita un certificado cuyo nombre sea un sufijo público.

!!! warning "El broker de jobs ahora es una instancia separada del datastore de la WAF"

    BunkerWeb usa Redis/Valkey para dos tareas no relacionadas, que necesitan configuraciones contradictorias:

    | Rol | Ajuste | Por qué |
    |------|---------|-----|
    | **Broker de jobs** (`CELERY_BROKER_URL`) | `maxmemory-policy noeviction` | Guarda los leases de corrección que evitan que dos workers envíen configuraciones a la vez. Son claves *con* TTL, así que cualquier política `volatile-*` puede descartarlas a mitad de vuelo. |
    | **Datastore de la WAF** (`USE_REDIS` / `REDIS_*`) | `maxmemory-policy volatile-lru` *(recomendado)* | Limita su memoria y permite la expulsión: perder contadores transitorios cuesta menos que rechazar escrituras. No es obligatorio — un Redis sin límite nunca expulsa claves y también sirve —, pero esta es la configuración habitual del almacén y la que el broker no debe tener. |

    `maxmemory-policy` es un ajuste por servidor, nunca por base de datos, así que una sola instancia no
    puede cumplir ambos roles — apuntar los dos roles a distintos números de base de datos del mismo
    servidor no los separa. Los stacks con varios contenedores ejecutan un `bw-jobs-broker` dedicado;
    la imagen AIO supervisa un broker separado en loopback, puerto `6380`, y el instalador de Linux
    puede aprovisionar un servicio `bunkerweb-broker` a partir del puerto `6380`.

    **Si actualizas con el instalador, esto se gestiona por ti.** Aprovisiona el broker, escribe
    `CELERY_BROKER_URL` en `/etc/bunkerweb/variables.env` y deja intacto un Redis de la distro sin
    tocar (sin `maxmemory` establecido, nunca se descarta nada, así que nunca estuvo roto).

    **Si actualizas con `apt`/`dnf` normal y has establecido a mano una contraseña de Redis**, te ves
    afectado y los jobs en segundo plano ya están fallando — en silencio. El worker y la API usan por
    defecto un `redis://127.0.0.1:6379/0` sin autenticar, así que un servidor protegido con contraseña
    responde `NOAUTH`: `POST /jobs/dispatch` devuelve 502 y el worker permanece `active` sin consumir
    nada. En ese estado no hay renovación de certificados, ni actualización de listas de bloqueo, ni
    backup. Compruébalo con:

    ```bash
    journalctl -u bunkerweb-worker | grep -i 'NOAUTH\|AuthenticationError'
    ```

    El mismo diagnóstico, también para contenedores, aparece en
    [Los jobs en segundo plano nunca se ejecutan](troubleshooting.md#background-jobs).

    **Comprueba que sea un broker de jobs dedicado y sin expulsión de claves antes de corregir la autenticación.**
    Si el puerto `6379` sirve un almacén WAF que expulsa claves, aprovisiona un broker separado con
    el [instalador de Linux](integrations.md#script-de-instalacion-facil) o configúralo tú mismo con
    `maxmemory-policy noeviction`. Usa la dirección y el puerto reales de ese broker. El ejemplo
    con `6379` de abajo solo se aplica a un Redis de la distribución dedicado a los jobs; añadir
    una contraseña a un almacén que expulsa claves no lo convierte en un broker seguro.

    Después, asigna al broker sus propias credenciales en `/etc/bunkerweb/variables.env` — una sola
    escritura cubre ambos componentes, porque el worker y la API leen ese archivo antes que el suyo propio:

    ```bash
    CELERY_BROKER_URL=redis://:<password>@127.0.0.1:6379/0
    ```

    ```bash
    systemctl restart bunkerweb-worker bunkerweb-api
    ```

    TLS se admite con el esquema `rediss://`. **Establece `ssl_cert_reqs` explícitamente** — una URL
    `rediss://` desnuda negocia TLS sin verificar el certificado del servidor:

    ```bash
    CELERY_BROKER_URL=rediss://:<password>@broker.example.com:6379/0?ssl_cert_reqs=required
    ```

!!! warning "El worker de Celery no estaba habilitado en algunas instalaciones"

    `bunkerweb-worker` y `bunkerweb-worker-heavy` ejecutan cada job que despacha el scheduler, en las
    colas `default` y `heavy` respectivamente — véase
    [Aislamiento de colas de workers](concepts.md#worker-queue-isolation). En instalaciones donde el
    instalador aplazó el arranque de servicios — `--redis`, una base de datos externa, CrowdSec,
    resolutores DNS personalizados, y toda instalación `--manager` — nunca se habilitaron, así que el
    stack arrancaba sano y no ejecutaba ningún job en segundo plano. El instalador ahora habilita ambas
    unidades junto al scheduler en esos casos, y ambas deben reiniciarse tras una actualización que
    afecte a su configuración. Verifica tras actualizar:

    ```bash
    systemctl is-enabled bunkerweb-worker bunkerweb-worker-heavy
    systemctl is-active bunkerweb-worker bunkerweb-worker-heavy
    ```

    Si alguna de las dos no existe o está inactiva, consulta
    [Los jobs en segundo plano nunca se ejecutan](troubleshooting.md#background-jobs).

!!! warning "Los stacks Docker, autoconf y Kubernetes necesitan tres componentes nuevos"

    Un stack 1.6 incluye `bunkerweb` y `bw-scheduler`. 1.7 también necesita una **API**, un **Worker**
    y un **broker de jobs**: `bw-api`, `bw-worker` y `bw-jobs-broker` en Compose, o `bunkerweb-api`,
    `bunkerweb-worker` y `bunkerweb-jobs-broker` en Kubernetes. El Worker ejecuta los jobs que el
    Scheduler ejecutaba en su propio proceso y el broker transporta los envíos entre ambos. Cada
    componente BunkerWeb recibe `API_URL`, `API_TOKEN` y `CELERY_BROKER_URL`, y la instancia
    `bunkerweb` incorpora un volumen `bw-instance-data` en `/data`.

    Cambiar solo las etiquetas de imagen deja un stack que indica estar sano y **no ejecuta ningún
    job en segundo plano**: no renueva certificados, no actualiza listas de bloqueo ni realiza
    backups ([cómo detectarlo](troubleshooting.md#background-jobs)). Vuelve a desplegar desde el
    stack de referencia 1.7 de tu integración: [Docker](integrations.md#docker),
    [Docker autoconf](integrations.md#docker-autoconf), [Kubernetes](integrations.md#kubernetes) o
    [Swarm](integrations.md#swarm). Todos están en
    [`misc/integrations`](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations),
    con un archivo por motor de base de datos.

    **La imagen All-In-One no está afectada**: supervisa la API y el Worker dentro del contenedor
    y transporta sus jobs mediante un Redis integrado dedicado. Basta con sustituir el contenedor
    conservando `/data`, sin añadir componentes.

!!! danger "Una ubicación con espacios en blanco, `;`, `{` o `}` se rechaza y vuelve a `/`"

    `REVERSE_PROXY_URL`, `GRPC_URL` y `REDIRECT_FROM` aceptaban cualquier valor hasta la 1.6.14; la 1.6.15 y posteriores ya rechazan los mismos valores. Rechazan
    los caracteres que permitirían salir del bloque `location` generado. Se sigue aceptando un
    prefijo `~ `, `~* `, `^~ ` o `= ` — el modificador de ubicación de NGINX —, pero ese espacio es
    el único permitido en todo el valor, incluido el final, y nunca se admiten `;`, `{` ni `}`.

    Un valor rechazado no impide generar la configuración. BunkerWeb registra una advertencia
    (`Ignoring variable REVERSE_PROXY_URL_1 : ...`) y conserva el valor predeterminado, `/` en los
    tres casos: la regla pasa a la raíz del sitio en lugar de la ruta configurada. Un caso habitual
    es una ubicación regex con un cuantificador, `^/v[0-9]{1,3}/`.

    Busca estos valores antes de actualizar en tus archivos Compose, `variables.env`, etiquetas
    de contenedor y anotaciones Kubernetes:

    ```bash
    grep -rInE '(REVERSE_PROXY_URL|GRPC_URL|REDIRECT_FROM)[A-Z_0-9]*[:=].*[;{}]' .
    ```

    Esto encuentra `;`, `{` y `}`, los casos habituales en una configuración 1.6. También se rechaza
    un espacio salvo el que separa un modificador inicial `~`, `~*`, `^~` o `=` de la ruta: revisa
    esos pocos casos manualmente.

    La búsqueda solo cubre archivos. Un valor configurado desde la interfaz o la API vive en la base
    de datos y no se revalida al generar la configuración ni al guardar un ajuste distinto: continúa
    funcionando tras la actualización y **nada te avisa**. Al modificar ese servicio hay tres comportamientos:

    - **Un payload JSON de ajustes se valida completo.** `POST`/`PATCH /services` y
      `PATCH /global_settings` comprueban **cada** clave enviada, haya cambiado o no. Por tanto,
      leer, modificar y reenviar un valor almacenado no válido provoca un `400` que indica la clave.
      Estas rutas usan claves sin prefijo: `REVERSE_PROXY_URL_1`, no
      `www.example.com_REVERSE_PROXY_URL_1`. Con `MULTISITE=no`, los tres ajustes son globales y
      la ruta afectada es `PATCH /global_settings`.
    - **Los guardados de la configuración completa comparan con la base de datos y omiten las
      claves sin cambios**: las páginas de servicios y ajustes globales, autoconf, la reconciliación
      del entorno del scheduler y `PUT /global_settings/config`. Abrir un servicio y guardarlo en
      la interfaz **no** revela el problema. Un valor de una *etiqueta* o de `variables.env` es
      distinto: autoconf y Configurator releen su fuente completa en cada ejecución, descartan el
      valor no válido con un mensaje y usan el predeterminado. Por eso importa la búsqueda anterior.
    - **Cuando la interfaz sí valida el campo**, porque lo editaste, no rechaza todo el guardado.
      Restaura ese campo al valor almacenado, muestra `Variable <key> is not valid.`, guarda el resto
      y ahora informa el propio guardado con un mensaje naranja a juego que indica cuántos valores
      se rechazaron, en lugar de un mensaje de éxito incondicional.

    Nada de esto localiza los valores almacenados. Revisa manualmente `REVERSE_PROXY_URL`, `GRPC_URL`
    y `REDIRECT_FROM` en los servicios gestionados desde la interfaz.

!!! warning "`GET /bans` ahora responde desde la base de datos"

    En 1.7 los bloqueos se guardan en la base de datos y sobreviven a los reinicios, por lo que
    `GET /bans` devuelve esa lista persistente. La respuesta anterior — los bloqueos aplicados por
    cada instancia en su memoria compartida — se conserva en `GET /bans/instances`. Una automatización
    1.6 que siga usando `GET /bans` no recibe un error, pero la respuesta significa otra cosa.
    Cambia la ruta de forma deliberada.

!!! info "`HTTP_PORT` y `HTTPS_PORT` ahora son ajustes por servicio"

    Han pasado de contexto `global` a `multisite`, así que `www.example.com_HTTPS_PORT=9443` se
    acepta donde 1.6 respondía "context of ... isn't multisite". Las configuraciones existentes se
    generan igual: un valor global sigue siendo el predeterminado de todos los servicios. Ahora
    cada servicio puede declarar su propia lista, que **sustituye** a la global para ese servicio,
    en lugar de ampliarla.

!!! warning "Swarm: `NAMESPACES` ahora también filtra las configuraciones personalizadas"

    Antes de 1.7, `NAMESPACES` filtraba la ruta de eventos del controlador de Swarm y su
    descubrimiento de servicios, pero **no** el descubrimiento de configuraciones: un objeto
    `docker config` global era recogido por cada autoconf del daemon, sin importar el namespace al
    que perteneciera. 1.7 aplica el filtro también a las configuraciones, que es lo que la
    integración de Docker ha hecho siempre. Si estableces `NAMESPACES` y tus objetos de
    configuración no llevan la etiqueta `bunkerweb.NAMESPACE`, esas configuraciones **dejan de
    aplicarse tras la actualización, sin ningún error** — un snippet personalizado con un bloque de
    permitir/denegar simplemente desaparece de la configuración generada.

    Etiqueta cada objeto de configuración que esperas que se aplique. Las configuraciones de Swarm
    son inmutables — `docker config` no tiene verbo `update` — así que cada una debe recrearse con
    un nuevo nombre y volver a asignarse con `docker service update --config-rm/--config-add`.
    Encuentra los objetos afectados antes de actualizar con:

    ```bash
    docker config ls -q | xargs -r docker config inspect --format '{{.Spec.Name}} {{.Spec.Labels}}'
    ```

!!! info "Docker Swarm vuelve a estar soportado en 1.7"

    La integración de Swarm se marcó como obsoleta en 1.6 y vuelve a estar soportada en 1.7. El
    stack publicado para 1.6 **no** arranca en 1.7: no lleva `bw-api` ni `bw-worker`, así que
    `bw-autoconf` espera indefinidamente una API que nunca se inicia y ningún job en segundo plano
    llega a ejecutarse. Vuelve a desplegar desde el [stack de referencia de 1.7](integrations.md#swarm)
    en lugar de editar el antiguo, y ten en cuenta los tres nuevos requisitos: una etiqueta de nodo
    `bw-state=true` para los servicios propietarios de volúmenes, `mode: global` en el servicio
    `bunkerweb`, y publicación de puertos con `mode: host`.

!!! warning "Las credenciales HTTP Basic en cada llamada a la API ahora cuentan contra `API_RATE_LIMIT_AUTH`"

    Una solicitud que lleva credenciales HTTP Basic ahora se contabiliza contra `API_RATE_LIMIT_AUTH` (por defecto `10r/m`) en cada ruta, en un único presupuesto por cliente, además del límite de la ruta. Un script que envía credenciales Basic en cada llamada queda limitado a `10r/m` en lugar de `100r/m` y empieza a recibir `429`.

    Aumente `API_RATE_LIMIT_AUTH`, o llame a `POST /auth` una vez y envíe el token Biscuit devuelto como token `Bearer` en las siguientes llamadas. Las solicitudes que usan el `API_TOKEN` de administrador están exentas, por lo que la interfaz web, el Scheduler y el Worker no se ven afectados. Consulte [Limitación de velocidad](api.md#rate-limiting).

!!! warning "Un inicio de sesión sin «Recordarme» termina con el navegador"

    La cookie de sesión de la interfaz web de un inicio de sesión con «Recordarme» sin marcar (y `ALWAYS_REMEMBER` en `no`) ya no lleva fecha de caducidad: el navegador la descarta al cerrarse y el usuario vuelve a iniciar sesión. La duración del lado del servidor (`SESSION_LIFETIME_HOURS`, `SESSION_ABSOLUTE_HOURS`) no cambia. Las sesiones almacenadas antes de la actualización y los inicios de sesión SSO de PRO conservan su cookie. El identificador de sesión también se renueva una vez aceptado el código TOTP o la llave de seguridad.

!!! warning "Los desafíos antibot resueltos se piden una vez más, y los veredictos de la lista blanca se reconstruyen"

    Un desafío antibot resuelto ahora queda vinculado al servicio, al proveedor y a los ajustes del verificador (dificultad de JavaScript, o credenciales y URL del proveedor) que lo emitieron. Una sesión resuelta antes de la actualización no lleva ninguno de ellos, así que cada visitante resuelve el desafío una vez más. Lo mismo ocurre después de cambiar uno de esos ajustes, o cuando un visitante presenta la sesión a otro servicio.

    Las cachés de ignorados de la lista blanca y de antibot ahora indexan por separado el nombre del servicio, el tipo de comprobación y el valor. Los veredictos almacenados antes de la actualización no se reutilizan: cada cliente se compara con las listas una vez más.

!!! warning "`WHITELIST_COUNTRY` deniega cuando falla la consulta del país"

    Con `WHITELIST_COUNTRY` definido, una solicitud cuyo país no se puede resolver (base de datos GeoIP ilegible, dirección desconocida) ahora se deniega en lugar de pasar la lista blanca, y la respuesta no se almacena en caché. Un servicio que solo usa `BLACKLIST_COUNTRY` no cambia. Compruebe que las bases de datos GeoIP se cargan (consulte el plugin [GeoIP](features.md#geoip)) antes de confiar en una lista blanca.

!!! warning "ModSecurity pasa a v3.0.19 e inspecciona en la fase de acceso"

    BunkerWeb incluye ModSecurity v3.0.19 con el conector ModSecurity-nginx v1.0.6, ambas versiones de seguridad de sus proyectos. El conector inspecciona una solicitud en la fase de acceso, después de los plugins Lua, en lugar de la fase de reescritura. Revisa estos cambios antes de confiar en reglas o locations personalizadas:

    - Un `return` en la fase de reescritura que responde directamente no se inspecciona. Una solicitud que NGINX rechaza antes de la fase de acceso se inspecciona cuando NGINX sirve un `error_page` para ella.
    - Una redirección interna (`try_files`, `index`, `X-Accel-Redirect`) se vuelve a inspeccionar, en una transacción nueva, con las reglas de su location de destino. Las reglas que heredan ambas locations se ejecutan dos veces, así que los contadores de las colecciones persistentes se actualizan dos veces y el registro de auditoría recibe dos entradas.
    - Los archivos estáticos y las respuestas en caché que sirve BunkerWeb ignoran `Range` e `If-Range` y pierden `Accept-Ranges`: el cliente recibe la respuesta completa (200 en lugar de 206). Una solicitud proxificada sin caché sigue reenviando `Range` al backend. Para una ruta que necesita rangos de bytes, consulte [Solicitudes Range](features.md#modsecurity).
    - Una subida multipart con una cabecera de parte mal formada o duplicada se rechaza con 400 (`REQBODY_ERROR`, regla 200002), y ninguna parte de ese cuerpo llega a `ARGS`, `ARGS_POST` ni `FILES`.
    - En reglas personalizadas, una exclusión por regex (`!ARGS:/re/`) elimina solo los objetivos de la colección que nombra, y las reglas de la fase 2 se ejecutan incluso con `SecRequestBodyAccess Off`: un servicio que había desactivado el acceso al cuerpo ve por primera vez el bloqueo por puntuación de anomalías de CRS (regla 949110).

    Estas dos versiones también cambian lo que pasa y lo que recibe un cliente:

    - Rechazado con un 400 (motivo `modsecurity-body` en los informes; en modo detección solo se registra y pasa):
        - XML con un subconjunto interno `DOCTYPE`, una versión distinta de `1.0` o una codificación incompatible con ASCII (Shift_JIS, Big5, GBK, UTF-7).
        - Un cuerpo `multipart/form-data` con un delimitador sin comillas que contiene caracteres como `=`, `:` o `/` (la forma de JavaMail `----=_Part_...`, ya rechazada entre comillas), una parte que a su vez es multipart (un archivo `.mht`), el delimitador en medio de una línea de una parte, un `;` después del nombre de archivo, una barra invertida en el nombre de un campo, o `filename=` dentro de un nombre de campo entre comillas (regla `9800205`).
        - JSON cuyos nombres de argumentos ocupan más de 64 KiB y más de 8 veces el cuerpo, y formularios multipart con muchos nombres de campo largos: los nombres cuentan ahora para `MODSECURITY_REQ_BODY_NO_FILES_LIMIT`.
    - Una `error_page` personalizada que apunta a una location con nombre (`@nombre`) sin `modsecurity off;` se sustituye por la página de NGINX cuando ModSecurity deniega. Si esa location sirve la página por sí misma, añade `modsecurity off;` en ella. No lo añadas en una location que envía la solicitud a un backend (`proxy_pass`): las solicitudes denegadas llegarían a ese backend. Una location de `post_action` sin `modsecurity off;` ya no recibe las solicitudes denegadas. Las páginas definidas con `ERRORS` no cambian.
    - Algunas solicitudes obtienen una puntuación mayor que antes (entidades HTML sin `;`, reglas `multiMatch`).
    - Reglas personalizadas: `SERVER_NAME` va en minúsculas y sin punto final, `REQUEST_URI` y `REQUEST_FILENAME` omiten el esquema y el host de un destino absoluto, `FULL_REQUEST` empieza por la línea de solicitud y `FILES_TMPNAMES` se indexa por el nombre del campo del formulario. Algunas formas de operador, de `SecArgumentSeparator` y de selector de colección se cargan de otra manera o dejan de cargarse.
    - Un programa externo de `@inspectFile` que no da veredicto (no arranca, su salida no se puede leer o no escribe nada) ahora cuenta como coincidencia: una regla `deny` bloquea la solicitud.
    - Con `SecParseXmlIntoArgs`, los atributos XML pasan a ser argumentos, y un cuerpo que usa una entidad con nombre de una DTD externa (como `&nbsp;` en XHTML) se rechaza con un 400.
    - Entre las directivas `modsecurity_rules` y `modsecurity_rules_file` de un mismo bloque, ahora gana el `SecRuleEngine`, `SecDefaultAction` o límite posterior. ModSecurity 3.0.17 y 3.0.18 conservaban el primer `SecRuleEngine` y el primer límite. Revisa tus propias directivas:
        - En una configuración personalizada de tipo `server-http`, tu directiva se lee antes que las reglas de BunkerWeb. Un `SecRuleEngine` o un `SecRequestBodyLimit` escrito ahí ya no prevalece sobre el valor que fija BunkerWeb: `modsecurity_rules 'SecRuleEngine Off';` ya no desactiva la inspección, así que las solicitudes que pasaban ahí ahora pueden bloquearse. Para el límite del cuerpo, usa el ajuste `MODSECURITY_SEC_REQUEST_BODY_LIMIT`. También puedes poner cualquiera de las dos directivas en una configuración personalizada de tipo `modsec`.
        - En una configuración personalizada de tipo `http` con el CRS global, tu directiva se lee después de las reglas de BunkerWeb. Un `modsecurity_rules 'SecRuleEngine Off';` ahí se ignoraba. Ahora desactiva la inspección en el servidor por defecto: las solicitudes que se bloqueaban ahí pasan.

!!! warning "OWASP CRS 4.32.0 cambia las listas de métodos y de versiones HTTP"

    OWASP CRS 4.32.0 espera cada entrada de `tx.allowed_methods` y `tx.allowed_http_versions` entre barras verticales (`|GET| |POST|`). BunkerWeb escribe la lista de métodos a partir de `ALLOWED_METHODS`, así que solo afecta a sus propias configuraciones personalizadas `modsec-crs` y `crs-plugins-before`. Una lista separada por espacios se sigue leyendo, así que no tiene que reescribir la suya. Mientras los componentes tengan versiones distintas, las peticiones se siguen inspeccionando con la configuración que BunkerWeb generó antes de la actualización. Si tiene configuraciones personalizadas de ModSecurity, actualice el programador y las instancias a la vez. La versión 3 del CRS conserva el formato antiguo.

    - `ALLOWED_METHODS` ahora tiene prioridad sobre un `tx.allowed_methods` propio, también con `USE_MODSECURITY_GLOBAL_CRS=yes`, como ya ocurría por servicio. Esto incluye una regla que cambie la lista para una sola ruta. Borre su ajuste y use `ALLOWED_METHODS`. La regla de BunkerWeb es ahora la `9800400`, así que un `SecRuleRemoveById 900200` existente ya no le afecta.
    - Si excluyó la regla `942190` para corregir un falso positivo, excluya también `942570`: parte de sus comprobaciones se movió allí.
    - Ahora se bloquean: las URL que terminan en `.lock` (regla `920440`), un User-Agent que es exactamente `useragent` (`913100`), una respuesta con el mensaje de PHP `Session object destruction failed` (`953100`), una ruta con un terminador de línea Unicode (`921290`) y la página generada por `phpinfo()` (`953130`). Para servir un archivo `.lock`, añada esta configuración personalizada `modsec-crs` (la regla `930130` ya rechazaba `yarn.lock` y `composer.lock`, y esta configuración no la elimina):

        ```apache
        SecRule REQUEST_BASENAME "@streq flake.lock" "id:1000,phase:1,pass,t:none,nolog,ctl:ruleRemoveById=920440"
        ```

!!! info "SAML PRO con sesiones en Redis"

    Un inicio de sesión en curso durante la actualización falla una vez y debe iniciarse de nuevo.

!!! warning "TLS mutuo: el Worker lee el paquete de CA de clientes y la CRL"

    El Worker lee ahora `MTLS_CA_CERTIFICATE` y `MTLS_CRL`. Valida los archivos y los distribuye a cada instancia. Lo que cambia depende de la versión desde la que actualizas:

    | Actualizas desde     | Leía los archivos         | Novedades para ti                                     |
    | -------------------- | ------------------------- | ----------------------------------------------------- |
    | 1.6.19 o 1.6.20      | el Scheduler              | Se rechaza un archivo que contenga una clave privada. |
    | 1.6.14 a 1.6.18      | el Scheduler              | Lo mismo y los nuevos valores por defecto.            |
    | 1.6.13 o anterior    | cada instancia BunkerWeb  | Lo mismo y los nuevos valores por defecto.            |

    Antes de actualizar, monta los archivos en el Worker o pasa su contenido con `MTLS_CA_CERTIFICATE_DATA` y `MTLS_CRL_DATA`. Si hay una ruta y datos, deciden `MTLS_CA_CERTIFICATE_PRIORITY` y `MTLS_CRL_PRIORITY` (`file` por defecto). Con la imagen all-in-one y los paquetes Linux, comprueba que el usuario `nginx` puede leer los archivos.

    Hasta que se haya distribuido un paquete válido, un servicio con `MTLS_VERIFY_CLIENT=on` rechaza a todos los clientes. El log del job `client-cert` nombra un archivo que no ha podido leer. Se rechaza un paquete o una CRL que contenga una clave privada: deja en esos archivos solo certificados y CRL.

    Nuevos valores por defecto:

    - Una solicitud HTTP sin cifrar a un servicio o una ruta que mTLS protege se redirige a HTTPS (`MTLS_HTTP_POLICY=redirect`). Detrás de un proxy que termina TLS y reenvía HTTP sin cifrar, esta redirección entra en bucle: define `MTLS_HTTP_POLICY=allow` en ese servicio. BunkerWeb sirve entonces esas solicitudes sin certificado de cliente, así que el proxy debe comprobar los certificados. Las rutas `MTLS_URL` siguen denegadas por HTTP sin cifrar.
    - `mtls` se ejecuta antes que `whitelist`: un cliente en la lista blanca necesita certificado donde mTLS lo exija. Si defines `PLUGINS_ORDER_ACCESS` tú mismo, pon `mtls` justo después de `ssl`.
    - Un certificado de cliente ausente o inválido ya no cuenta para los bloqueos de Bad Behavior (`MTLS_COUNT_BAD_BEHAVIOR=no`).

!!! warning "El log de acceso por defecto muestra el nombre de inicio de sesión aceptado, no el que envía el cliente"

    El `LOG_FORMAT` por defecto imprime `$bw_log_user` donde imprimía `$remote_user`. La línea conserva los mismos campos. El valor es el nombre aceptado por un plugin de inicio de sesión de BunkerWeb (auth basic, plugins de inicio de sesión PRO), o `-`. Un inicio de sesión fallido, un servicio sin autenticación y una autenticación hecha por su aplicación, por un `auth_basic` propio o por un `auth_request` externo muestran ahora `-`. Los nombres de los inicios de sesión PRO llegan ahora a tus logs de acceso, destinos syslog y flujos SIEM. Un `LOG_FORMAT` propio no cambia: mantén ahí `$remote_user` si quieres el texto que envió el cliente. Las actualizaciones desde 1.6.19 y 1.6.20 no suponen ningún cambio.

!!! info "Otros cambios de comportamiento de la línea 1.7"

    - `USE_LIMIT_REQ=no` se respeta cuando `USE_LIMIT_REQ_GLOBAL=yes`: las reglas de URL globales por defecto ya no limitan a un servicio que las desactivó. Solo sigue aplicándose el límite agregado de `USE_LIMIT_REQ_GLOBAL`.
    - `COOKIE_AUTO_SECURE_FLAG` añade `Secure` a una cookie que solo menciona «secure» en su nombre, valor, `Path` o `Domain`, y ya no duplica un atributo `SECURE` en mayúsculas.
    - `LETS_ENCRYPT_PASSTHROUGH` exime únicamente una solicitud exacta `/.well-known/acme-challenge/<token>` sin query string. Una solicitud con query string pasa por las comprobaciones de acceso habituales.
    - Un guardado cuya configuración cambió después de leer su token responde `409` y no guarda nada. Las rutas de servicios de la API (`POST`, `PATCH`, `DELETE`, `convert`) leen el token ellas mismas y hacen antes hasta tres intentos (dos reintentos); `PUT /global_settings/config` solo comprueba cuando el cliente envía `config_token`, así que un cliente que no envía ninguno no está protegido. El formulario de servicio de la interfaz web, la conversión múltiple y la eliminación múltiple leen el token al empezar la solicitud de guardado: una página abierta antes de otro guardado no se rechaza por ese motivo. Repita la llamada o el guardado. Consulte [API](api.md#api-surface-capability-map).
    - Un ID de servicio que comparte un prefijo de ajustes con otro (`app` y `app_api`) se rechaza al crearlo, al renombrar un servicio (`PATCH /services/{id}` o la interfaz web) y cuando un guardado de configuración lo añade (`PUT /global_settings/config`). Autoconf solo registra el conflicto. Una pareja que ya choca sigue pudiendo guardarse.
    - Los plugins subidos en la interfaz web ahora se conservan por inicio de sesión de administrador. Un archivo dejado en la antigua carpeta de subida compartida no se recoge: súbalo de nuevo. Abrir `/plugins` ya no vacía las subidas pendientes.
    - Una renovación forzada de Let's Encrypt sigue sirviendo el certificado actual hasta que el nuevo está instalado.
    - En la imagen all-in-one, CrowdSec arranca sin AppSec cuando `CROWDSEC_APPSEC_URL` está vacío o no es `http://127.0.0.1…` ni `http://localhost…`. La adquisición empaquetada se aparca como `/etc/crowdsec/acquis.d/appsec.yaml.bw-disabled` y se restaura cuando se define de nuevo una URL local.
    - La caché local arranca en frío una vez tras la actualización: lua-resty-mlcache 2.8.0 nombra de otro modo sus claves de memoria compartida, así que las entradas guardadas por la versión anterior no se encuentran y se reconstruyen bajo demanda.
    - Un servicio no se puede guardar con un proveedor de desafío (reCAPTCHA, hCaptcha, Turnstile, mCaptcha o Cap.js) seleccionado y sus claves ausentes: la API rechaza el guardado y la interfaz web muestra su mensaje. Un servicio cuyos ajustes antibot no cambian sigue guardándose, y una solicitud que llega a un proveedor incompleto se deniega.
    - `IGNORE_FAIL_SENDING_CONFIG=yes` vuelve a funcionar en `push-configs`, pero una ejecución que dejó fuera una instancia ya no marca el cambio como aplicado: el siguiente envío llega a la instancia omitida cuando vuelve, y solo una ejecución que alcanza a todas las instancias da el cambio por concluido. Una instancia que recibió el envío y rechaza su recarga sigue haciendo fallar la ejecución.
    - `CROWDSEC_USAGE_METRICS` vale `yes` por defecto: cada servicio con una Local API envía métricas de uso a la API de CrowdSec cada 15 minutos. Defínalo en `no` para no enviar nada.
    - Los contadores de `limit` y las cachés de veredictos de `blacklist`, `greylist` y `country` usan claves nuevas: tras la actualización los contadores vuelven a cero y cada cliente se compara de nuevo con las listas.
    - Al arrancar, el scheduler espera hasta 60 segundos a que la API indique si la base de datos es de solo lectura antes de guardar la configuración. Si no llega respuesta, se detiene con un error, de modo que una política de reinicio lo vuelve a arrancar, en lugar de omitir el guardado.
    - `POST /jobs/dispatch` requiere el permiso `job_run` sobre `*`. Un usuario de la API sin el rol de administrador y sin ese permiso recibe `403`.
    - En SQLite, MariaDB y MySQL, las fechas se guardan ahora en UTC. En los cuatro motores, las fechas de la API llevan su desfase respecto a UTC: `+00:00`, salvo que una API con otra `TZ` devuelve las fechas de instancias, historial de trabajos, archivos de caché, servicios, usuarios y códigos de inscripción en su propia zona (`+01:00` en París), para el mismo instante. Una fecha registrada antes de la actualización por un componente cuya `TZ` no era UTC sigue desplazada en esa diferencia: las fechas de creación, el historial de trabajos, las sesiones y los códigos de inscripción pendientes la conservan, mientras que los campos que se vuelven a escribir (visto por última vez, última actualización) son correctos tras la siguiente escritura. Donde todos los componentes funcionaban en UTC, ninguna fecha se desplaza. PostgreSQL ya guardaba la hora correcta y la sigue leyendo bien, sea cual sea la zona horaria del servidor de base de datos. Una base de datos PostgreSQL creada antes de la 1.6 conserva algunas marcas de tiempo sin zona horaria (caducidad y última comprobación de PRO, y marcas internas de cambios). Están en la zona horaria del servidor de base de datos, así que no cambies su parámetro `timezone` en una base así; en ella, una hora escrita durante la hora que se repite al terminar el horario de verano puede leerse una hora más tarde.
    - Una llamada a la API que se envía a todas las instancias (ping, reload, stop, ban, unban) responde ahora con un error cuando la lista de instancias está vacía o se omite una instancia, donde antes respondía con éxito. Revisa los scripts que llaman a estas rutas antes de que haya alguna instancia registrada. Consulta [API](api.md#broadcasts-to-the-instances).

!!! info "`BISCUIT_PUBLIC_KEY` y `BISCUIT_PRIVATE_KEY` también son autoritativas en la interfaz web"

    Igual que en la API, un par `BISCUIT_PUBLIC_KEY` y `BISCUIT_PRIVATE_KEY` en el entorno reemplaza los archivos de llaves almacenados por la interfaz web. Defina ambas o ninguna: una sola, o dos llaves que no corresponden entre sí, detiene la interfaz web con un error en su log. Sin ninguna definida, se siguen usando los archivos de llaves existentes. Para rotar las llaves, defina el nuevo par en la API y en la interfaz web y reinicie ambas. Todo token firmado con la llave anterior se rechaza entonces.

    Un valor de `TOTP_ENCRYPTION_KEYS` que se rechaza (ninguna llave de 43 caracteres) ahora se notifica en el log de la interfaz web. Un secreto de dos factores que las llaves actuales no pueden leer ya no bloquea los códigos de recuperación.

!!! warning "Fedora 43 deja de estar soportado, y NGINX pasa a 1.30.9"

    BunkerWeb 1.7 no incluye paquete para Fedora 43: sus repositorios no ofrecen NGINX 1.30.8 ni posterior. Pase a Fedora 44 antes de actualizar. NGINX es 1.30.9 en las imágenes y en todos los paquetes Linux. En Fedora 44 el paquete requiere el NGINX de los repositorios de Fedora. Por tanto, una actualización desde una versión anterior reemplaza NGINX y lo reinicia.

    | Versión de BunkerWeb | NGINX  | NGINX en Fedora |
    | -------------------- | ------ | --------------- |
    | 1.6.17               | 1.30.6 | 1.30.5          |
    | 1.6.18               | 1.30.7 | 1.30.6          |
    | 1.6.19               | 1.30.8 | 1.30.7          |
    | 1.6.20               | 1.30.9 | 1.30.8          |
    | 1.7.0                | 1.30.9 | 1.30.9          |

!!! warning "Paquetes Linux: comprobaciones de enlaces y marcadores de actualización movidos"

    Los scripts de servicio y los scripts de paquete ya no siguen enlaces simbólicos en `/etc/bunkerweb`, `/var/tmp/bunkerweb`, `/var/run/bunkerweb` y `/var/log/bunkerweb`. Un directorio de ejecución todavía puede ser un enlace, pero el enlace debe pertenecer a root y apuntar a un directorio que pertenezca a `nginx`: cualquier otro enlace hace que el script de servicio se niegue a arrancar y nombre el enlace. `/var/tmp/bunkerweb/tmp.env` ahora es `nginx:nginx` con modo `660`.

    Durante una actualización, un archivo env o `db.sqlite3` que sea un enlace se omite en la instantánea, con una advertencia. Los marcadores de actualización salieron de `/var/tmp` (`/var/tmp/bunkerweb_upgrade`, `/var/tmp/bunkerweb_enable_scheduler`) a `/var/backups/bunkerweb`, accesible solo para root, y los restos en `/var/tmp` se eliminan y nunca se leen.

!!! info "Nuevo valor por defecto de `DNS_RESOLVERS` para las nuevas configuraciones Linux"

    Cuando los scripts de paquete y el instalador escriben una configuración por primera vez, `DNS_RESOLVERS` ahora es `86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1` (DNS4EU y Cloudflare) en lugar de `9.9.9.9 149.112.112.112 8.8.8.8 8.8.4.4` (Quad9 y Google). Un `variables.env` existente conserva su valor. La pregunta del instalador permite elegir DNS4EU, Quad9, Cloudflare, Google o una lista personalizada. El valor por defecto `127.0.0.11` de las imágenes de contenedor no cambia.

!!! info "Cambios de comportamiento del instalador"

    - Una actualización nativa instala la versión de NGINX que exige el nuevo paquete aunque NGINX esté retenido o bloqueado por versión, comprueba que ambos paquetes se descargan antes de detener un servicio, y rechaza una versión anterior a la instalada.
    - El instalador ya no pregunta por la IP del servidor. Pase `--server-ip` (una dirección IPv4 o un nombre de host) para elegir la dirección que se muestra en las URL; no se lee del entorno.
    - Una instalación Docker reemplaza un `TOTP_ENCRYPTION_KEYS` que la interfaz web no puede usar cuando se vuelve a ejecutar en la misma versión. Los usuarios con autenticación de dos factores inician sesión una vez con un código de recuperación y vuelven a registrarse.
    - El `bw-db` incluido en un stack Docker obtiene un healthcheck y `bw-scheduler` lo espera. La primera reejecución sobre un stack generado antes recrea `bw-db` sobre su volumen de datos.
    - `.env.bak` conserva el `DATABASE_URI` y las contraseñas anteriores: protéjalo o elimínelo después de la actualización.

### Después de actualizar {#after-the-upgrade}

Nada de lo siguiente bloquea la actualización ni exige acciones para completarla, pero cambia lo
que verás con 1.7 en ejecución.

!!! warning "Cambios de comportamiento que debes comprobar"

    - **`LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES`**: Consulta la advertencia anterior para conocer el comportamiento de 1.7 y el ajuste requerido.
    - **`ALLOWED_METHODS`**: el valor predeterminado es `GET|POST|HEAD|QUERY` desde 1.6.14, y en 1.7 el servidor predeterminado también lo aplica: una `Host` desconocida o una petición por IP con cualquier otro método recibe 405. Establécelo explícitamente si vienes de 1.6.13 o anterior y necesitas la lista de métodos antigua.
    - **`KEEP_CONFIG_ON_RESTART`**: el valor predeterminado cambió de `no` a `yes`, por lo que la configuración existente se conserva al reiniciar en lugar de generar una temporal cada vez. Establécelo en `no` para mantener el comportamiento de restablecimiento de 1.6.
    - **`ANTIBOT_IGNORE_URI` y `COUNTRY_IGNORE_URI`**: 1.6 comparaba un patrón con la ruta normalizada y con la URI de la petición tal como la enviaba el cliente. 1.7 solo lo compara con la ruta normalizada, sola o unida a la cadena de consulta. Revisa los patrones escritos para la forma sin normalizar.
    - **Nombres de archivos subidos en reglas ModSecurity personalizadas** (desde 1.6.15 o anterior): las entradas de `MULTIPART_FILENAME` se indexan por el nombre del campo del formulario, así que una regla que seleccione un archivo por otra clave debe seleccionarlo por el nombre del campo (por ejemplo, `MULTIPART_FILENAME:upload`).
    - **TLS de upstream en stream**: un servicio stream con `REVERSE_PROXY_SSL_VERIFY: "yes"`, o un `REVERSE_PROXY_SSL_PROTOCOLS`/`REVERSE_PROXY_SSL_CIPHERS` no vacío, ahora habilita TLS hacia el backend (`proxy_ssl on`) incluso sin un par de certificado de cliente. Antes esos ajustes podían aceptarse mientras la conexión seguía en texto plano. Confirme que el puerto del upstream habla TLS, o elimine el ajuste para conservar un backend en texto plano.
    - **gRPC obtiene su propia identidad de upstream**: gRPC ya no lee `REVERSE_PROXY_SSL_CLIENT_*` para TLS mutuo; tiene sus propios `GRPC_SSL_CLIENT_CERT` / `GRPC_SSL_CLIENT_KEY` (o sus variantes `_DATA`), seleccionados mediante `GRPC_SSL_CLIENT_CERT_PRIORITY`. Los valores guardados de 1.6.15 de `GRPC_SSL_CERT[_DATA/_PRIORITY]` y `GRPC_SSL_KEY[_DATA]` se migran automáticamente a esos nombres (véase la nota sobre el renombrado más abajo).
    - **Los encabezados personalizados ahora reemplazan los valores generados por defecto (#3936)**: una entrada de `REVERSE_PROXY_HEADERS` o `GRPC_HEADERS` con el mismo nombre que un encabezado generado (Host, información de cliente reenviada, encabezados mTLS reenviados, `TE` de gRPC, `Upgrade`/`Connection` del reverse proxy) lo reemplaza sin distinguir mayúsculas/minúsculas en lugar de duplicarlo; un valor vacío explícito suprime ese encabezado. Revise los overrides pensados para complementar, en lugar de reemplazar, el valor generado.
    - **`underscores_in_headers` se emite una sola vez**: `REVERSE_PROXY_UNDERSCORES_IN_HEADERS` y `GRPC_UNDERSCORES_IN_HEADERS` ahora comparten una única directiva `underscores_in_headers` a nivel de servidor, renderizada por el plugin misc. Si cualquiera de las dos familias la solicita, se habilita para todo el servicio; revise las configuraciones personalizadas que emitan la misma directiva. Los servicios reverse proxy tampoco fuerzan ya la directiva a desactivada, por lo que una configuración personalizada a nivel `http` con `underscores_in_headers on;` ahora también se les aplica.
    - **Los ajustes del certificado de cliente del upstream fueron renombrados en ambas familias**: `REVERSE_PROXY_SSL_CERT[_DATA/_PRIORITY]` / `REVERSE_PROXY_SSL_KEY[_DATA]` ahora son `REVERSE_PROXY_SSL_CLIENT_CERT*` / `REVERSE_PROXY_SSL_CLIENT_KEY*`, y `GRPC_SSL_CERT[_DATA/_PRIORITY]` / `GRPC_SSL_KEY[_DATA]` ahora son `GRPC_SSL_CLIENT_CERT*` / `GRPC_SSL_CLIENT_KEY*`. Los valores globales y de servicio guardados se migran automáticamente; el renombrado es de **una sola dirección** — un downgrade controlado no tiene mapeo inverso, por lo que los valores `CLIENT_*` se eliminan en cascada.

      Los valores definidos en cualquier otro lugar — archivos Compose, `variables.env`, etiquetas de contenedor, anotaciones de Kubernetes — **no** se migran: BunkerWeb los ignora con una advertencia y el upstream deja de recibir el certificado de cliente. Renómbrelos antes de actualizar; los nombres antiguos se encuentran así:

      ```bash
      grep -rInE '(REVERSE_PROXY|GRPC)_SSL_(CERT|KEY)(_DATA|_PRIORITY)?[:=]' .
      ```
    - **Un proceso worker pesado dedicado**: `WORKER_QUEUES` ahora tiene por defecto `default`; los jobs largos se ejecutan en un segundo proceso controlado por los nuevos ajustes `WORKER_HEAVY_*`. Un override explícito `WORKER_QUEUES=default,heavy` mantiene el diseño de proceso único anterior — cámbielo a `default` para obtener aislamiento, o establezca `WORKER_HEAVY_QUEUES=` para conservar deliberadamente un solo proceso. Reinicie el contenedor worker, el contenedor All-In-One, o ambas unidades Linux `bunkerweb-worker` y `bunkerweb-worker-heavy` tras cambiar estos ajustes.
    - **`EXTERNAL_PLUGIN_URLS` ahora elimina lo que instaló**: los plugins descargados desde este ajuste llevan un nuevo método `download`, y quitar una URL desinstala los plugins que proporcionaba, junto con sus ajustes guardados, cuando todas las URL restantes se descargan. Los plugins añadidos a mano o subidos en la interfaz web nunca se eliminan. Los plugins instalados antes de la actualización se reetiquetan la primera vez que se procesa su URL; un plugin cuya URL quitó antes de actualizar no se elimina automáticamente.
    - **Las plantillas conservan sus valores de ModSecurity**: las plantillas `low`, `medium` y `high` ya no sustituyen un umbral CRS ni un nivel de paranoia que usted haya definido. Un valor de una configuración `modsec` que una plantilla ocultaba hasta ahora pasa a aplicarse: revíselo. Una plantilla creada a partir de una copia de `low`, `medium` o `high` conserva la regla que copió y sigue sobrescribiendo. Si copia las reglas nuevas de una plantilla en otra configuración, cambie sus identificadores de regla. Las reglas `900110` y `900001` de las plantillas desaparecen, y los nuevos identificadores van de `9803000` a `9803003` (`medium` ya no tiene ninguna regla): actualice cualquier `SecRuleRemoveById` que nombre los antiguos.
    - **Plantillas con `MULTISITE=no`**: las configuraciones personalizadas de `USE_TEMPLATE` ahora se aplican. `low` sube los umbrales de anomalía CRS a 6 y 5, `high` sube el nivel de paranoia de detección a 2 y `api` añade sus exclusiones CRS.
    - **Una plantilla definida en un servicio**: un servicio con su propio `USE_TEMPLATE` usa ahora los valores de la plantilla también en NGINX, cuando un ajuste global es distinto (por ejemplo `MAX_CLIENT_SIZE` o `ALLOWED_METHODS`). Su `variables.env` ya contiene esos valores antes de actualizar. Para conservar el valor global, defínalo en el servicio. Con un `USE_TEMPLATE` global, un valor que defina globalmente prevalece ahora sobre la plantilla en todo servicio sin plantilla propia, lo defina donde lo defina: revise esos valores antes de actualizar.
    - **Archivos de plantilla sin uso**: 1.6 puede guardar como configuraciones personalizadas `manual` los archivos de una plantilla que un servicio ya no usa, y 1.7 todavía importa al actualizar un archivo así que quede en `/etc/bunkerweb/configs`. Elimine a mano esos archivos y configuraciones.
    - **`SECURITY_MODE=detect` y autenticación básica**: el modo de detección ya no anula la autenticación básica. Una petición sin credenciales válidas sigue recibiendo un 401.
    - **`SEND_FILES_MIN_TIMEOUT` ya no se lee**: elimínela. El worker envía los archivos con tiempos de lectura fijos: 60 segundos para la configuración, las configuraciones personalizadas y los plugins, y para la caché 3 segundos por servicio, como mínimo 30 segundos (60 en un envío completo) y como máximo 120.
    - **`IGNORE_REGEX_CHECK` en el scheduler ahora funciona**: se aceptan los valores que la expresión regular de un ajuste rechazaba hasta ahora. Un valor erróneo puede entonces hacer fallar la comprobación de la configuración, y se mantiene la última configuración válida.
    - **CrowdSec**: en modo stream, un bloqueo se levanta ahora en cuanto se han eliminado todas las decisiones de su IP o rango. Los servicios con filtros de escenarios distintos (`CROWDSEC_SCENARIOS_CONTAINING`, `CROWDSEC_SCENARIOS_NOT_CONTAINING`) deberían usar cada uno su propia `CROWDSEC_API_KEY`: con una clave compartida, cada sincronización descarga todas las decisiones.
    - **Kubernetes con `NAMESPACES`**: el controlador ahora solo lista y observa esos namespaces. Un namespace de la lista que su cuenta de servicio no pueda leer deja el controlador en estado no saludable. No se lee nada fuera de `NAMESPACES`. Si un certificado de Gateway, o el Service de BunkerWeb (en `BUNKERWEB_NAMESPACE`), está en un namespace no listado, el certificado deja de servirse (su listener muestra `RefNotPermitted`) y no se publica ninguna dirección. Antes de actualizar, añada esos namespaces a `NAMESPACES` y dé allí su Role a la cuenta de servicio.

!!! info "Un servicio reservado `default-server` aparece en instalaciones multisitio"

    Con `MULTISITE=yes`, el bloque que responde a peticiones sin servicio coincidente — hostname
    desconocido, IP directa o `Host` no servido — es ahora una fila de servicio reservada y
    permanente. Aparece en la interfaz y en `GET /services` con `reserved: true`; no se puede
    eliminar, renombrar ni pasar a borrador y nunca cuenta para la cuota de servicios PRO. Se puede
    configurar con su propio certificado, ajustes TLS, cabeceras y páginas de error. Consulta
    [la API](api.md#api-surface-capability-map) y [la interfaz](web-ui.md#the-default-server-entry).

    Con `MULTISITE=no` no se crea esa fila y el servidor predeterminado se genera igual que en 1.6.

!!! info "El registro de instancias está disponible y es opcional"

    Una instancia puede obtener su propia credencial del plano de control canjeando un código de
    un solo uso y duración limitada, en lugar de compartir `API_TOKEN`. Nada cambia hasta
    registrarla: las instancias no registradas siguen usando `API_TOKEN` como en 1.6. Una vez
    registrada solo acepta su credencial y nunca vuelve a la compartida. Una reversión sin
    restauración destruye las credenciales almacenadas. Devuelve la instancia al `API_TOKEN`
    compartido antes de revertir, o vuelve a registrarla después. Consulta [Registro de instancias](web-ui.md#instance-enrollment) y
    [Una instancia registrada no arranca](troubleshooting.md#lost-instance-credential): si pierde
    su archivo de credencial pero conserva el resto del estado, se niega a arrancar hasta registrarse de nuevo.

!!! info "`REDIS_KEEPALIVE_POOL` ahora vale 64 por defecto (antes 10, hasta la 1.6.14)"

    `REDIS_KEEPALIVE_POOL` se aplica por worker de NGINX: las conexiones en régimen estable rondan
    `WORKER_PROCESSES x REDIS_KEEPALIVE_POOL x instancias`; el mismo ajuste también limita el pool
    Redis propio del limitador de tasa de la API. Un valor ya establecido explícitamente no se ve
    afectado — comprueba que `maxclients` de tu Redis/Valkey queda por encima de ese total antes de
    actualizar una flota grande.

!!! info "Novedades de 1.7 que conviene revisar"

    - **Reglas AND compuestas** en las tres listas de acceso: `BLACKLIST_RULE_1`, `GREYLIST_RULE_1`,
      `WHITELIST_RULE_1` y sus variantes solo coinciden si se cumple cada término
      (`country:FR AND NOT ua:GoodBot`).
    - **Un plugin GeoIP dedicado.** No requiere configuración: las bases de países y ASN siguen
      usando DB-IP Lite gratuito. Las novedades son la suscripción MaxMind (`MAXMIND_LICENSE_KEY`,
      `MAXMIND_ACCOUNT_ID`), una base de ciudades (`GEOIP_CITY`) y archivos `.mmdb` propios.
      Consulta [GeoIP](features.md#geoip).
    - **`BACKUP_ROTATION_STRATEGY`** decide *qué* backups conserva la rotación, no cuántos. El
      predeterminado `hanoi` conserva puntos antiguos a costa de reducir la densidad reciente;
      usa `fifo` para mantener la selección 1.6. `BACKUP_ROTATION` no cambia.
    - **Varias plantillas por servicio**: `USE_TEMPLATE` es una lista ordenada separada por espacios;
      una plantilla posterior sobrescribe a una anterior.
    - **Interfaz traducida en el servidor** con selector de idioma. Consulta
      [Traducciones](web-ui.md#translations-i18n).

<!-- El ancla queda fijada en #rolling-back-to-1614: está enlazada desde esta página, desde las
     cuatro traducciones y desde la documentación publicada. El título ya no nombra una versión
     para que sobreviva al próximo cambio de N-1. -->
### Reversión a una versión 1.6 {#rolling-back-to-1614}

Una reversión no es lo contrario de una actualización. Existen dos vías, y BunkerWeb te indica
cuál se aplica a tu instalación en lugar de dejarte adivinar.

**Restaurar desde una copia de seguridad** funciona siempre y es la vía admitida. Reproduce una
copia de seguridad tomada *antes* de la actualización sobre una base de datos vaciada, así que se
pierde todo lo escrito desde la actualización. Consulta [Reversión](#rollback) más abajo para el
procedimiento manual por motor de base de datos.

Antes de migrar, una reversión en el sitio muestra el nombre de su copia de seguridad previa y el comando `bwcli plugin backup restore` correspondiente. Si el comando se detiene antes de informar un resultado, ejecute esa restauración antes de arrancar nada.

Cuando falla una restauración en MariaDB o MySQL, el comando indica si la base de datos se ha repuesto. Si no, ejecute el comando `bwcli plugin backup restore` que muestra antes de arrancar BunkerWeb.

**La reversión sin restauración** solo se ofrece para las combinaciones de versión/motor que se
han medido como no destructivas, y solo en **SQLite y PostgreSQL**. En MariaDB y MySQL la
migración de 1.7 no se puede reproducir hacia atrás — se interrumpe a mitad de camino y deja un
esquema que no corresponde a ninguna de las dos versiones — así que esas instalaciones deben
restaurarse desde una copia de seguridad, sea cual sea el destino elegido.

Hay tres destinos medidos y ofrecidos:

| Destino | Cuándo usarlo |
| ------- | ------------- |
| **1.6.16** | El destino medido más reciente, y el camino más corto. |
| **1.6.15** | Medido y ofrecido, para una instalación que tenga que aterrizar ahí. |
| **1.6.14** | Sigue medida y sigue ofreciéndose, para una instalación que tenga que aterrizar ahí. Cuatro pasos de migración más que hasta 1.6.15, y uno de ellos **se niega por completo** si creaste borradores de ajustes individuales con 1.6.15~rc3 o posterior: esas filas no se pueden representar en 1.6.14. El comando de reversión lo detecta y se niega antes de cambiar nada. Activa o elimina los borradores en el editor RAW y vuelve a ejecutarlo, o revierte a 1.6.16 o 1.6.15, que los conservan. |

Las versiones anteriores a 1.6.14, así como la 1.6.17 y posteriores, no tienen una combinación medida, así que el comando solo puede pedirte que
restaures desde una copia de seguridad.

Tres comandos, en este orden:

```bash
# 1. ¿Puede esta instalación revertirse? Solo lectura: no crea ninguna base de datos ni escribe nada.
bwcli plugin backup preflight 1.6.15

# 2. Detén los escritores. Permanece en primer plano hasta que pulses Ctrl-C.
bwcli plugin backup quiesce 1.6.15

# 3. En una segunda shell, mientras el paso 2 sigue reteniendo:
bwcli plugin backup downgrade 1.6.15            # informa; no cambia nada
bwcli plugin backup downgrade 1.6.15 --execute  # pide confirmación y luego migra
```

Sustituye `1.6.15` por `1.6.16` o `1.6.14` en los tres comandos para apuntar a otra versión; la
versión debe ser la misma en cada paso, porque la pausa del paso 2 se toma para ese destino
exacto.

El paso 3 se rechaza a menos que la retención del paso 2 siga activa para esa misma versión, el
preflight que vuelve a ejecutar por su cuenta salga limpio, y el manifiesto de compatibilidad
marque la combinación como probada. Después toma su propia copia de seguridad justo antes de
migrar y la restaura si algo sale mal.

Antes de empezar, detén o bloquea con firewall todo lo que escriba directamente en la API. La
retención hace que la API *informe* a la flota de que es de solo lectura, que es lo que el
scheduler, el autoconf y la interfaz respetan; no bloquea una escritura hecha directamente a la
API por quien posea un token.

!!! danger "Lo que destruye una reversión sin restauración"
    Todos los certificados almacenados de forma centralizada, todos los recursos adjuntables
    (redirecciones, pools de upstream, workflows, grupos de recursos), todas las métricas de
    peticiones y el mapa de amenazas, todas las passkeys registradas y toda credencial de instancia
    almacenada — las instancias inscritas deberán volver a registrarse contra el `API_TOKEN` global
    después. Las preferencias de interfaz por usuario sobreviven pero pierden su significado:
    1.6.x las lee todas como disposiciones de columnas por tabla. Los bans son la única pérdida
    leve: el job `sync-bans` los reaprende de las instancias, perdiendo solo su duración restante.

    El preflight cuenta lo que tu instalación realmente contiene y rechaza una reversión sin
    restauración mientras quede algo irremplazable, así que la respuesta que obtienes trata sobre
    tus datos, no sobre la versión en abstracto.

**Fuera de la base de datos.** Las cachés de jobs y los plugins PRO se reconstruyen en la
siguiente ejecución. Las configuraciones personalizadas, el contenido de `www`, el estado de Let's
Encrypt y los archivos de copia de seguridad no cambian entre ambas versiones. Los plugins
externos que necesitan una API de 1.7 no funcionan en 1.6.x y deben eliminarse o revertirse
también.

!!! warning "Cuándo volver atrás es siempre restaurar desde una copia de seguridad"

    Sea cual sea el motor de base de datos, la comprobación previa responde *restaure desde una copia de seguridad* en lugar de ofrecer una reversión sin restauración mientras exista cualquiera de estos elementos, porque ninguna versión anterior puede leerlos:

    - los plugins instalados desde `EXTERNAL_PLUGIN_URLS`, que llevan el nuevo método `download`;
    - los archivos de plugins, las páginas de plugins o las cachés de trabajos almacenados en fragmentos: en MySQL y MariaDB cuando superan `max_allowed_packet`, y en cualquier motor en el caso poco frecuente de que su contenido empiece por los bytes que BunkerWeb usa para marcar un valor fragmentado.

    En ambos casos no se intenta ninguna conversión.

### Procedimiento

=== "Docker"

    === "Actualización sencilla con el script de instalación"

        El mismo script que crea instalaciones de Docker también actualiza un stack
        generado por él. Ejecútalo desde el directorio que contiene tu
        `docker-compose.yml` y tu `.env` (o indícalo con `--compose-dir`):

        ```bash
        LATEST_VERSION=$(curl -s https://api.github.com/repos/bunkerity/bunkerweb/releases/latest | grep -oP '"tag_name": "\K(.*)(?=")')

        # Descarga el script y su suma de verificación
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh.sha256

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
                * Recupera los secretos, los puertos del host, la lista de workers y el nombre de proyecto de Compose desde el `.env`, de modo que una actualización no puede rotar la contraseña de la base de datos, invalidar los secretos 2FA almacenados ni mover tus puertos publicados.
                * Lee la versión que realmente se está ejecutando desde el contenedor en lugar de fiarse de la etiqueta de imagen, así se detectan correctamente tanto una etiqueta móvil (`latest`, `testing`) como una actualización anterior interrumpida.
            2. Decisión de actualización
                * Ya se ejecuta la misma versión: muestra el estado del stack y termina.
                * Versión de destino más antigua: **se rechaza**. El instalador no tiene automatización de reversión propia, y arrancar el scheduler contra un paquete más antiguo con una base de datos ya migrada falla y entra en un bucle de reinicios. Consulta [Reversión a una versión 1.6](#rolling-back-to-1614) para restaurar antes la base de datos, y luego vuelve a ejecutar el instalador en la versión anterior.
                * En cualquier otro caso: pide confirmación (o continúa directamente con `-y`).
            3. Copia de seguridad previa
                * Ejecuta `bwcli plugin backup save` dentro del contenedor del scheduler y copia el archivo al host.
                * Destino: `--backup-dir`, o una ruta generada como `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Cancela la actualización si la copia falla, salvo que pases `--no-auto-backup`.
                * Se omite en los stacks `worker`, `ui` y `api`, que no tienen base de datos propia.
            4. Actualización de archivos
                * El `.env` se reescribe con la nueva etiqueta de imagen; se conserva cualquier entrada que hayas añadido a mano.
                * El `docker-compose.yml` solo se regenera si sigue coincidiendo con lo que produjo el script, así que tus ediciones locales sobreviven. Usa `--overwrite-compose` para regenerarlo de todos modos. En ambos casos se guarda una copia `.bak.<marca de tiempo>`.
            5. Aplicación y verificación
                * `docker compose pull` y después `docker compose up -d`: solo se recrean los contenedores cuya imagen ha cambiado, por lo que la interrupción es menor que con un ciclo completo de `down`/`up`.
                * Si la descarga falla no se recrea nada, se restaura la etiqueta anterior en el `.env` y el stack en ejecución queda intacto.
                * Después, el script vuelve a leer la versión del contenedor y comprueba que el scheduler no haya entrado en un bucle de reinicios, que es como se manifiesta un fallo de migración de la base de datos.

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
                1. **Actualiza el archivo Docker Compose**: cambiar la etiqueta no basta desde
                   1.6. Añade `bw-api`, `bw-worker`, `bw-jobs-broker`, las variables `API_URL`,
                   `API_TOKEN` y `CELERY_BROKER_URL` en cada componente y un volumen
                   `bw-instance-data` en `bunkerweb`; consulta los [cambios importantes](#breaking-changes).
                   Reconstruye `docker-compose.yml` desde el stack de referencia 1.7 de
                   [Docker](integrations.md#docker) o [Docker autoconf](integrations.md#docker-autoconf),
                   conservando tus ajustes, volúmenes y puertos publicados.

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

=== "All-In-One (AIO)"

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
                docker pull bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                ```

            5. **Vuelve a crear el contenedor** con las mismas opciones, reutilizando el mismo volumen `/data`, puertos y variables de entorno que antes:
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                ```

        === "Docker Compose"

            6. **Actualiza el archivo Docker Compose**: Actualiza el archivo Docker Compose para usar la nueva versión de la imagen All-In-One.
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:1.7.0-alpha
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
            La versión también se puede revisar desde la interfaz web en *Soporte*.
        - Verifica en la interfaz web que tus servicios, ajustes y configuraciones personalizadas están intactos, y que tus sitios siguen sirviéndose por HTTP/HTTPS.

=== "Linux"

    === "Actualización fácil usando el script de instalación"

        * **Inicio rápido**:

            Para empezar, descarga el script de instalación y su suma de verificación, luego verifica la integridad del script antes de ejecutarlo.

            ```bash
            LATEST_VERSION=$(curl -s https://api.github.com/repos/bunkerity/bunkerweb/releases/latest | grep -oP '"tag_name": "\K(.*)(?=")')

            # Download the script and its checksum
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh.sha256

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
            2. Decisión del escenario de actualización
                * Si la versión solicitada es igual a la instalada, se aborta (a menos que lo vuelvas a ejecutar explícitamente para ver el estado).
                * Si las versiones difieren, marca una actualización.
            3. (Opcional) Copia de seguridad automática previa a la actualización
                * Si `bwcli` y el programador están disponibles y la copia de seguridad automática está habilitada, crea una copia de seguridad a través del plugin de copia de seguridad incorporado.
                * Destino: ya sea el directorio que proporcionaste con `--backup-dir` o una ruta generada como `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Puedes deshabilitar esto con `--no-auto-backup` (la copia de seguridad manual entonces se convierte en tu responsabilidad).
            4. Detención de servicios
                * Detiene `bunkerweb`, `bunkerweb-ui` y `bunkerweb-scheduler` para garantizar una actualización consistente (coincide con las recomendaciones del procedimiento manual).
            5. Eliminación de bloqueos de paquetes
                * Elimina temporalmente `apt-mark hold` / `dnf versionlock` en `bunkerweb` y `nginx` para que se pueda instalar la versión de destino.
            6. Ejecución de la actualización
                * Instala la nueva versión del paquete de BunkerWeb. NGINX solo se reinstala cuando la versión de BunkerWeb de destino ancla una versión distinta: 1.6.13 y 1.6.14 anclan NGINX 1.30.4, 1.6.15 y 1.6.16 anclan 1.30.5, 1.6.17 ancla 1.30.6, 1.6.18 ancla 1.30.7 y 1.6.19 ancla 1.30.8, mientras que 1.7.0 exige 1.30.9. Actualizar desde cualquiera de esas versiones sube NGINX y lo reinicia.
                * Vuelve a aplicar los bloqueos/versionlocks para congelar las versiones actualizadas.
            7. Finalización y estado
                * Muestra el estado de systemd para los servicios principales y los próximos pasos.
                * Deja tu configuración y base de datos intactas: solo se actualiza el código de la aplicación y los archivos gestionados.

            Comportamientos clave / notas:

            * La actualización puede añadir `API_TOKEN`, `API_URL` y la dirección del broker de tareas (`CELERY_BROKER_URL`) a `/etc/bunkerweb/variables.env`. En un host que ejecuta el Scheduler y su API, un token definido solo en `api.env` se copia allí, junto con `API_URL` si `api.env` define su propia dirección o puerto de escucha sin TLS. El script no modifica el contenido de la base de datos.
            * Si la copia de seguridad automática falló (o se deshabilitó), aún puedes hacer una restauración manual usando la sección de Reversión a continuación.
            * El modo de actualización nunca degrada NGINX ni instala una versión distinta de la que ancla el BunkerWeb de destino: los módulos no cargan contra un NGINX que no coincide.
            * Los registros para la solución de problemas permanecen en `/var/log/bunkerweb/`.

        * **Comportamiento según el modo**:

            - El instalador reutiliza la misma lógica de selección durante la actualización: el modo manager mantiene el asistente deshabilitado, vincula la API a `0.0.0.0` y sigue exigiendo una IP para la lista blanca (proporciónala con `--manager-ip` en ejecuciones no interactivas), mientras que el modo worker continúa obligando a indicar las IP del manager.
            - Las actualizaciones del manager pueden decidir si se inicia el servicio Web UI. El servicio API siempre se ejecuta donde se ejecuta el Scheduler, que funciona a través de él, salvo que pases `--no-api` para usar una API en otro host.
            - Las opciones de CrowdSec siguen limitadas a las actualizaciones full stack, y el script continúa validando el sistema operativo y la arquitectura de CPU antes de modificar paquetes; las combinaciones no soportadas siguen requiriendo `--force`.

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
            # Actualizar a 1.7.0~alpha interactivamente (pedirá confirmación para la copia de seguridad)
            sudo ./install-bunkerweb.sh --version 1.7.0~alpha

            # Actualización no interactiva con copia de seguridad automática a un directorio personalizado
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --backup-dir /var/backups/bw-2025-01 -y

            # Actualización desatendida silenciosa (salida suprimida) – depende de la copia de seguridad automática predeterminada
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha -y -q

            # Realizar una ejecución de prueba (plan) sin aplicar cambios
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --dry-run

            # Actualizar omitiendo la copia de seguridad automática (NO recomendado)
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --no-auto-backup -y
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
                    sudo systemctl stop bunkerweb-api
                    sudo systemctl stop bunkerweb-worker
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
                        sudo apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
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
                        sudo dnf install -y --allowerasing bunkerweb-1.7.0~alpha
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
                        sudo systemctl start bunkerweb-api
                        sudo systemctl start bunkerweb-worker
                        sudo systemctl start bunkerweb-scheduler
                        sudo systemctl start bunkerweb-ui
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

=== "All-In-One (AIO)"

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
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler bunkerweb-api bunkerweb-worker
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
        sudo systemctl start bunkerweb bunkerweb-api bunkerweb-worker bunkerweb-scheduler bunkerweb-ui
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
                        image: bunkerity/bunkerweb:1.7.0-alpha
                        ...
                    bw-scheduler:
                        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
                        ...
                    bw-autoconf:
                        image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
                        ...
                    bw-ui:
                        image: bunkerity/bunkerweb-ui:1.7.0-alpha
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
                sudo systemctl stop bunkerweb-api
                sudo systemctl stop bunkerweb-worker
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
                    sudo apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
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
                    sudo dnf install -y --allowerasing bunkerweb-1.7.0~alpha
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
                    sudo systemctl start bunkerweb-api
                    sudo systemctl start bunkerweb-worker
                    sudo systemctl start bunkerweb-scheduler
                    sudo systemctl start bunkerweb-ui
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
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler bunkerweb-api bunkerweb-worker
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
        sudo systemctl start bunkerweb bunkerweb-api bunkerweb-worker bunkerweb-scheduler bunkerweb-ui
        ```

    8. **Retrocede la versión de BunkerWeb**.
        - Retrocede BunkerWeb a la versión anterior siguiendo los mismos pasos que al actualizar BunkerWeb en la [página de integración con Linux](integrations.md#linux)

## Verificar una versión

Las versiones numeradas de 1.7 incluyen atestaciones de procedencia de compilación de GitHub sin claves para los índices de imágenes de Docker Hub y GHCR, los paquetes Linux de packagecloud y el PDF, el instalador y su suma de comprobación adjuntos a la versión de GitHub. Las etiquetas flotantes de Docker no ofrecen esta garantía. Autentíquese en el registro antes de verificar una imagen.

Use GitHub CLI para verificar el archivo descargado o el digest del índice de imagen frente a la etiqueta y al commit de origen esperados. El flujo firmante es push-docker.yml para imágenes, push-packagecloud.yml para paquetes y release.yml para archivos de la versión de GitHub. Verifique el digest que desplegará; el nombre y la suma de comprobación del archivo no prueban su origen.

Los comandos siguientes son ejemplos: sustituya la versión, el digest, el nombre de archivo y el commit de origen antes de usarlos.

```bash
gh attestation verify 'oci://docker.io/bunkerity/bunkerweb@sha256:<index-digest>' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/push-docker.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'

gh attestation verify './bunkerweb_1.7.1_amd64.deb' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/push-packagecloud.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'

gh attestation verify './install-bunkerweb.sh' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'
```

Para GHCR, cambie solo el registro OCI a `ghcr.io`; conserve `push-docker.yml`. Use el mismo firmante de paquetes para los archivos RPM. Use el firmante de los archivos de la versión para el PDF y la suma de comprobación del instalador.
