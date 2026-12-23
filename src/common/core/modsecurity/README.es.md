El complemento ModSecurity integra el potente Firewall de Aplicaciones Web (WAF) [ModSecurity](https://modsecurity.org) en BunkerWeb. Esta integración ofrece una protección robusta contra una amplia gama de ataques web al aprovechar el [OWASP Core Rule Set (CRS)](https://coreruleset.org) para detectar y bloquear amenazas como la inyección de SQL, el cross-site scripting (XSS), la inclusión de archivos locales y más.

**Cómo funciona:**

1.  Cuando se recibe una solicitud, ModSecurity la evalúa con el conjunto de reglas activo.
2.  El OWASP Core Rule Set inspecciona las cabeceras, las cookies, los parámetros de la URL y el contenido del cuerpo.
3.  Cada violación detectada contribuye a una puntuación de anomalía general.
4.  Si esta puntuación excede el umbral configurado, la solicitud se bloquea.
5.  Se crean registros detallados para ayudar a diagnosticar qué reglas se activaron y por qué.

!!! success "Beneficios clave"

      1. **Protección estándar de la industria:** Utiliza el firewall de código abierto ModSecurity, ampliamente utilizado.
      2. **OWASP Core Rule Set:** Emplea reglas mantenidas por la comunidad que cubren el OWASP Top Ten y más.
      3. **Niveles de seguridad configurables:** Ajuste los niveles de paranoia para equilibrar la seguridad con los posibles falsos positivos.
      4. **Registro detallado:** Proporciona registros de auditoría exhaustivos para el análisis de ataques.
      5. **Soporte de complementos:** Amplíe la protección con complementos CRS opcionales adaptados a sus aplicaciones.

### Cómo usar

Siga estos pasos para configurar y usar ModSecurity:

1.  **Habilite la función:** ModSecurity está habilitado por defecto. Esto se puede controlar usando el ajuste `USE_MODSECURITY`.
2.  **Seleccione una versión de CRS:** Elija una versión del OWASP Core Rule Set (v3 o v4).
3.  **Añada complementos:** Opcionalmente, active los complementos de CRS para mejorar la cobertura de las reglas.
4.  **Supervise y ajuste:** Utilice los registros y la [interfaz de usuario web](web-ui.md) para identificar falsos positivos y ajustar la configuración.

### Ajustes de Configuración

| Ajuste                                | Valor por defecto                     | Contexto  | Múltiple | Descripción                                                                                                                                                                                                                                        |
| ------------------------------------- | ------------------------------------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MODSECURITY`                     | `yes`                                 | multisite | no       | **Habilitar ModSecurity:** Active la protección del Firewall de Aplicaciones Web ModSecurity.                                                                                                                                                      |
| `USE_MODSECURITY_CRS`                 | `yes`                                 | multisite | no       | **Usar Core Rule Set:** Habilite el OWASP Core Rule Set para ModSecurity.                                                                                                                                                                          |
| `MODSECURITY_CRS_VERSION`             | `4`                                   | multisite | no       | **Versión de CRS:** La versión del OWASP Core Rule Set a utilizar. Opciones: `3` o `4`. Nota: `nightly` está obsoleto y utiliza v4 por defecto.                                                                                                    |
| `MODSECURITY_SEC_RULE_ENGINE`         | `On`                                  | multisite | no       | **Motor de Reglas:** Controle si se aplican las reglas. Opciones: `On`, `DetectionOnly` u `Off`.                                                                                                                                                   |
| `MODSECURITY_SEC_AUDIT_ENGINE`        | `RelevantOnly`                        | multisite | no       | **Motor de Auditoría:** Controle cómo funciona el registro de auditoría. Opciones: `On`, `Off` o `RelevantOnly`.                                                                                                                                   |
| `MODSECURITY_SEC_AUDIT_LOG_PARTS`     | `BCFH`                                | multisite | no       | **Partes del Registro de Auditoría:** Qué partes de las solicitudes/respuestas incluir en los registros de auditoría.                                                                                                                              |
| `MODSECURITY_SEC_AUDIT_LOG`           | `/var/log/bunkerweb/modsec_audit.log` | multisite | no       | **Ruta del Registro de Auditoría:** Ruta del archivo en el que ModSecurity escribe las entradas de auditoría. Debe ser un archivo regular: el escritor de auditoría Serial lo bloquea, algo que una tubería o flujo no puede soportar. La ruta debe terminar en `.log`. La rotación mediante esa extensión solo se aplica donde logrotate está instalado (los paquetes de Linux y la imagen All-In-One); en Docker, Swarm y Kubernetes, un nombre distinto del predeterminado no se transmite ni se rota, y crece sin límite dentro del contenedor, porque solo `modsec_audit.log` está enlazado al streaming de logs del contenedor.             |
| `MODSECURITY_SEC_AUDIT_LOG_TYPE` | `Serial` | multisite | no | Modo: `Serial` (predeterminado) o `Concurrent`. |
| `MODSECURITY_SEC_AUDIT_LOG_FORMAT` | `Native` | multisite | no | Formato del registro de auditoría: `Native` (predeterminado) o `JSON` (un objeto JSON por entrada). En modo CRS global, defínalo globalmente. |
| `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR` |  | multisite | no | Vacío por defecto; `Concurrent` requiere un directorio de almacenamiento absoluto. |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT` | | multisite | no | Tamaño máximo del cuerpo inspeccionado, en bytes o con sufijos `k`/`m`/`g`. Vacío: se deriva de `MAX_CLIENT_SIZE`, que NGINX aplica primero. `REVERSE_PROXY_MAX_CLIENT_SIZE` sustituye el valor para su location. `0` elimina el límite y puede agotar la memoria. |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION` | `Reject` | multisite | no | `Reject` devuelve HTTP 413 por encima del límite de inspección. `ProcessPartial` inspecciona solo la parte dentro del límite y reenvía el cuerpo completo, reduciendo la cobertura WAF. El límite independiente sin archivos sigue aplicándose. |
| `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` | `131072`                              | multisite | no       | **Límite del Cuerpo de la Solicitud (Sin Archivos):** Tamaño máximo para los cuerpos de las solicitudes sin carga de archivos. Acepta bytes simples o sufijos legibles por humanos (`k`, `m`, `g`), por ejemplo, `131072`, `256k`, `1m`, `2g`.     |
| `USE_MODSECURITY_CRS_PLUGINS`         | `yes`                                 | multisite | no       | **Habilitar Complementos de CRS:** Habilite conjuntos de reglas de complementos adicionales para el Core Rule Set.                                                                                                                                 |
| `MODSECURITY_CRS_PLUGINS`             |                                       | multisite | no       | **Lista de Complementos de CRS:** Lista de complementos separados por espacios para descargar e instalar (`nombre-plugin[/etiqueta]` o URL).                                                                                                       |
| `USE_MODSECURITY_GLOBAL_CRS`          | `no`                                  | global    | no       | **CRS Global:** Cuando está habilitado, aplica las reglas de CRS globalmente a nivel HTTP en lugar de por servidor.                                                                                                                                |

!!! warning "ModSecurity y el OWASP Core Rule Set"
    **Recomendamos encarecidamente mantener habilitados tanto ModSecurity como el OWASP Core Rule Set (CRS)** para proporcionar una protección robusta contra las vulnerabilidades web comunes. Aunque pueden ocurrir falsos positivos ocasionales, se pueden resolver con un poco de esfuerzo ajustando las reglas o utilizando exclusiones predefinidas.

    El equipo de CRS mantiene activamente una lista de exclusiones para aplicaciones populares como WordPress, Nextcloud, Drupal y Cpanel, lo que facilita la integración sin afectar la funcionalidad. Los beneficios de seguridad superan con creces el mínimo esfuerzo de configuración necesario para solucionar los falsos positivos.

!!! warning "Recomendación de seguridad para cargas grandes"
    ModSecurity almacena en memoria el cuerpo completo de la solicitud y no puede limitarlo para cargas de varios GB, lo que puede provocar OOM en el worker. Si — **y solo si** — una URL de proxy inverso se usa *exclusivamente* para cargas de archivos (por ejemplo, un endpoint `/upload` dedicado), establezca `REVERSE_PROXY_MODSECURITY_N: "no"` en esa URL para emitir `modsecurity off;` en su bloque `location`. No lo deshabilite en URL de uso mixto: perdería la cobertura del WAF en todo lo servido por esa ubicación.

    Para mantener protegidas las cargas después de omitir ModSecurity, combínelo con un plugin de análisis de archivos como [ClamAV](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) o [VirusTotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal); inspeccionan el archivo cargado en sí en lugar del cuerpo bruto de la solicitud.

!!! warning "Bloqueos del cuerpo de respuesta y respuestas comprimidas"
    Si una regla de bloqueo del cuerpo de respuesta se activa después de enviar las cabeceras, el cliente puede recibir el estado original (como `200`) seguido de un error de cuerpo incompleto o de transferencia fragmentada, en lugar de una respuesta `403` completa. Esto puede ocurrir con la compresión gzip, Brotli o zstd aplicada por BunkerWeb. Desde `1.6.18`, Brotli sigue el comportamiento ya existente de gzip. Consulte los registros de auditoría y errores de ModSecurity para identificar la regla activada y ajuste los falsos positivos confirmados con exclusiones de alcance limitado.

!!! warning "Cuerpos de respuesta comprimidos por el upstream"
    CRS v4 no inspecciona cuerpos de respuesta ya comprimidos por el upstream (`gzip`, `br` o `zstd`). BunkerWeb no los descomprime para inspeccionarlos. Cuando necesite inspeccionar el cuerpo de respuesta, configure el upstream para devolver contenido sin comprimir. Para solicitarlo a un upstream que respete esta cabecera, elimine `Accept-Encoding` de la solicitud reenviada solo en el servicio y la ubicación afectados:

    ```yaml
    REVERSE_PROXY_HOST_1: "http://app:8080"
    REVERSE_PROXY_URL_1: "/reports/"
    REVERSE_PROXY_HEADERS_1: 'Accept-Encoding ""'
    ```

    Sustituya el host y la ruta por sus valores y adapte el sufijo a la ubicación de proxy inverso deseada. Si esa ubicación ya tiene entradas en `REVERSE_PROXY_HEADERS_1`, consérvelas y añada `;Accept-Encoding ""`. Use este ajuste en lugar de un `proxy_set_header` a nivel de servidor, que queda sobrescrito por las cabeceras generadas en la ubicación.

    Compruebe que el upstream devuelve realmente una respuesta sin comprimir; si sigue comprimiendo, desactive la compresión de esa ruta en el upstream. Esto aumenta el uso de ancho de banda entre el upstream y BunkerWeb. BunkerWeb puede seguir comprimiendo la respuesta para el cliente después de la inspección; siguen aplicándose los tipos MIME y los límites de tamaño configurados para inspeccionar el cuerpo de respuesta.

!!! warning "Solicitudes Range"
    Mientras ModSecurity está activado, el conector ignora las cabeceras de solicitud `Range` e `If-Range` en las respuestas que BunkerWeb genera por sí mismo, archivos estáticos y respuestas en caché, y elimina `Accept-Ranges`. Estas se devuelven completas (200 en lugar de 206), de modo que un cliente no pueda elegir qué bytes de ellas se inspeccionan. Una solicitud de proxy inverso sin caché sigue llegando al backend con su cabecera `Range`, así que el backend puede responder 206 y solo esa parte puede inspeccionarse.

    Mantenga ModSecurity activado para el servicio. Si una ruta realmente necesita rangos de bytes (vídeo, descargas reanudables), desactive ModSecurity solo para esa ruta: establezca `REVERSE_PROXY_MODSECURITY_N=no` en una URL de proxy inverso dedicada a esos archivos, o añada una configuración personalizada `server-http` con una `location` para esa ruta que contenga `modsecurity off;`. Todo lo que queda fuera de esa ruta sigue inspeccionado.

### Versiones de CRS Disponibles

Seleccione una versión de CRS que se ajuste mejor a sus necesidades de seguridad:

- **`3`**: Estable [v3.3.10](https://github.com/coreruleset/coreruleset/releases/tag/v3.3.10).
- **`4`**: Estable [v4.30.0](https://github.com/coreruleset/coreruleset/releases/tag/v4.30.0) (**predeterminada**).

!!! warning "Compilación Nocturna Obsoleta"
    La opción `nightly` para `MODSECURITY_CRS_VERSION` está obsoleta ya que el proyecto OWASP Core Rule Set ha descontinuado las versiones nocturnas. Si su configuración aún utiliza `nightly`, se usará CRS v4 en su lugar. Por favor, actualice su configuración para usar `MODSECURITY_CRS_VERSION=4`.

!!! tip "Niveles de Paranoia"
    El OWASP Core Rule Set utiliza "niveles de paranoia" (PL) para controlar la rigurosidad de las reglas:

    -   **PL1 (predeterminado):** Protección básica con mínimos falsos positivos
    -   **PL2:** Seguridad más estricta con una coincidencia de patrones más rigurosa
    -   **PL3:** Seguridad mejorada con una validación más estricta
    -   **PL4:** Máxima seguridad con reglas muy estrictas (puede causar muchos falsos positivos)

    Puede establecer el nivel de paranoia agregando un archivo de configuración personalizado en `/etc/bunkerweb/configs/modsec-crs/`.

### Configuraciones Personalizadas {#custom-configurations}

El ajuste de ModSecurity y el OWASP Core Rule Set (CRS) se puede lograr a través de configuraciones personalizadas. Estas configuraciones le permiten personalizar el comportamiento en etapas específicas del procesamiento de las reglas de seguridad:

- **`modsec-crs`**: Se aplica **antes** de que se cargue el OWASP Core Rule Set.
- **`modsec`**: Se aplica **después** de que se haya cargado el OWASP Core Rule Set. También se utiliza si el CRS no se carga en absoluto.
- **`crs-plugins-before`**: Se aplica **antes** de que se carguen los complementos de CRS.
- **`crs-plugins-after`**: Se aplica **después** de que se hayan cargado los complementos de CRS.

Esta estructura proporciona flexibilidad, permitiéndole ajustar la configuración de ModSecurity y CRS para adaptarse a las necesidades específicas de su aplicación mientras mantiene un flujo de configuración claro.

#### Agregar Exclusiones de CRS con `modsec-crs`

Puede usar una configuración personalizada de tipo `modsec-crs` para agregar exclusiones para casos de uso específicos, como habilitar exclusiones predefinidas para WordPress:

```conf
SecAction \
 "id:900130,\
  phase:1,\
  nolog,\
  pass,\
  t:none,\
  setvar:tx.crs_exclusions_wordpress=1"
```

En este ejemplo:

- La acción se ejecuta en la **Fase 1** (temprano en el ciclo de vida de la solicitud).
- Habilita las exclusiones de CRS específicas de WordPress estableciendo la variable `tx.crs_exclusions_wordpress`.

#### Actualizar las Reglas de CRS con `modsec-crs`

Para ajustar las reglas de CRS cargadas, puede usar una configuración personalizada de tipo `modsec-crs`. Por ejemplo, puede eliminar reglas o etiquetas específicas para ciertas rutas de solicitud. Una acción `ctl:ruleRemove*` solo afecta a las reglas que se ejecutan después de ella, por lo que las reglas siguientes se ejecutan en `phase:1` y la configuración se carga antes del CRS:

```conf
SecRule REQUEST_FILENAME "/wp-admin/admin-ajax.php" "id:1,phase:1,pass,t:none,nolog,ctl:ruleRemoveByTag=attack-xss,ctl:ruleRemoveByTag=attack-rce"
SecRule REQUEST_FILENAME "/wp-admin/options.php" "id:2,phase:1,pass,t:none,nolog,ctl:ruleRemoveByTag=attack-xss"
SecRule REQUEST_FILENAME "^/wp-json/yoast" "id:3,phase:1,pass,t:none,nolog,ctl:ruleRemoveById=930120"
```

En este ejemplo:

- **Regla 1**: Elimina las reglas etiquetadas como `attack-xss` y `attack-rce` para las solicitudes a `/wp-admin/admin-ajax.php`.
- **Regla 2**: Elimina las reglas etiquetadas como `attack-xss` para las solicitudes a `/wp-admin/options.php`.
- **Regla 3**: Elimina una regla específica (ID `930120`) para las solicitudes que coinciden con `/wp-json/yoast`.

Las directivas `SecRuleRemoveById`, `SecRuleRemoveByTag`, `SecRuleUpdateTargetById` y `SecRuleUpdateTargetByTag`, que se aplican al cargar la configuración, van en una configuración personalizada de tipo `modsec` (después del CRS).

!!! info "Orden de ejecución"
    El orden de ejecución de ModSecurity en BunkerWeb es el siguiente, asegurando una progresión clara y lógica de la aplicación de reglas:

    1.  **Configuración de OWASP CRS**: Configuración base para el OWASP Core Rule Set.
    2.  **Configuración de Complementos Personalizados (`crs-plugins-before`)**: Ajustes específicos de los complementos, aplicados antes de cualquier regla de CRS.
    3.  **Reglas de Complementos Personalizados (Antes de las Reglas de CRS) (`crs-plugins-before`)**: Reglas personalizadas para los complementos ejecutadas antes de las reglas de CRS.
    4.  **Configuración de Complementos Descargados**: Configuración para los complementos descargados externamente.
    5.  **Reglas de Complementos Descargados (Antes de las Reglas de CRS)**: Reglas para los complementos descargados ejecutadas antes de las reglas de CRS.
    6.  **Reglas de CRS Personalizadas (`modsec-crs`)**: Reglas definidas por el usuario aplicadas antes de cargar las reglas de CRS.
    7.  **Reglas de OWASP CRS**: El conjunto principal de reglas de seguridad proporcionado por OWASP.
    8.  **Reglas de Complementos Personalizados (Después de las Reglas de CRS) (`crs-plugins-after`)**: Reglas de complementos personalizadas ejecutadas después de las reglas de CRS.
    9.  **Reglas de Complementos Descargados (Después de las Reglas de CRS)**: Reglas para los complementos descargados ejecutadas después de las reglas de CRS.
    10. **Reglas Personalizadas (`modsec`)**: Reglas definidas por el usuario aplicadas después de todas las reglas de CRS y de los complementos.

    **Notas Clave**:

    -   Las personalizaciones **pre-CRS** (`crs-plugins-before`, `modsec-crs`) le permiten definir excepciones o reglas preparatorias antes de que se carguen las reglas principales de CRS.
    -   Las personalizaciones **post-CRS** (`crs-plugins-after`, `modsec`) son ideales para anular o ampliar las reglas después de que se hayan aplicado las reglas de CRS y de los complementos.
    -   Esta estructura proporciona la máxima flexibilidad, permitiendo un control preciso sobre la ejecución y personalización de las reglas mientras se mantiene una sólida línea de base de seguridad.

### Complementos de OWASP CRS

El OWASP Core Rule Set también admite una gama de **complementos** diseñados para ampliar su funcionalidad y mejorar la compatibilidad con aplicaciones o entornos específicos. Estos complementos pueden ayudar a ajustar el CRS para su uso con plataformas populares como WordPress, Nextcloud y Drupal, o incluso con configuraciones personalizadas. Para obtener más información y una lista de los complementos disponibles, consulte el [registro de complementos de OWASP CRS](https://github.com/coreruleset/plugin-registry).

!!! tip "Descarga de complementos"
    El ajuste `MODSECURITY_CRS_PLUGINS` le permite descargar e instalar complementos para ampliar la funcionalidad del OWASP Core Rule Set (CRS). Este ajuste acepta una lista de nombres de complementos con etiquetas o URL opcionales, lo que facilita la integración de funciones de seguridad adicionales adaptadas a sus necesidades específicas.

    Aquí hay una lista no exhaustiva de valores aceptados para el ajuste `MODSECURITY_CRS_PLUGINS`:

    *   `fake-bot` - Descargar la última versión del complemento.
    *   `wordpress-rule-exclusions/v1.0.0` - Descargar la versión 1.0.0 del complemento.
    *   `https://github.com/coreruleset/dos-protection-plugin-modsecurity/archive/refs/heads/main.zip` - Descargar el complemento directamente desde la URL.

!!! warning "Falsos Positivos"
    Una configuración de seguridad más alta puede bloquear el tráfico legítimo. Comience con la configuración predeterminada y supervise los registros antes de aumentar los niveles de seguridad. Esté preparado para agregar reglas de exclusión para las necesidades específicas de su aplicación.

### Configuraciones de Ejemplo

=== "Configuración Básica"

    Una configuración estándar con ModSecurity y CRS v4 habilitados:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    ```

=== "Modo de Solo Detección"

    Configuración para monitorear amenazas potenciales sin bloquear:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "DetectionOnly"
    MODSECURITY_SEC_AUDIT_ENGINE: "On"
    MODSECURITY_SEC_AUDIT_LOG_PARTS: "BCEFHJK"
    ```

=== "Configuración Avanzada con Complementos"

    Configuración con CRS v4 y complementos habilitados para protección adicional:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    USE_MODSECURITY_CRS_PLUGINS: "yes"
    MODSECURITY_CRS_PLUGINS: "wordpress-rule-exclusions fake-bot"
    MODSECURITY_REQ_BODY_NO_FILES_LIMIT: "262144"
    ```

=== "Configuración Heredada"

    Configuración que utiliza CRS v3 para compatibilidad con configuraciones más antiguas:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "3"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    ```

=== "ModSecurity Global"

    Configuración que aplica ModSecurity globalmente a todas las conexiones HTTP:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    USE_MODSECURITY_GLOBAL_CRS: "yes"
    ```

!!! note "Valores de tamaño legibles por humanos"
    Para los ajustes de tamaño como `MODSECURITY_REQ_BODY_NO_FILES_LIMIT`, se admiten los sufijos `k`, `m` y `g` (sin distinción entre mayúsculas y minúsculas) y representan kibibytes, mebibytes y gibibytes (múltiplos de 1024). Ejemplos: `256k` = 262144, `1m` = 1048576, `2g` = 2147483648.

### Registros de auditoría Concurrent

| Ajuste | Predeterminado | Descripción |
| --- | --- | --- |
| `MODSECURITY_SEC_AUDIT_LOG_TYPE` | `Serial` | Modo: `Serial` (predeterminado) o `Concurrent`. |
| `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR` | | Vacío por defecto; `Concurrent` requiere un directorio de almacenamiento absoluto. |

Configure `MODSECURITY_SEC_AUDIT_LOG_TYPE=Concurrent` y `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR=/var/log/bunkerweb/audit`. Cree previamente ese directorio en cada instancia de BunkerWeb con permisos de escritura y acceso para el worker nginx. Use un volumen persistente para conservar los registros. BunkerWeb rechaza las configuraciones inválidas antes de aplicarlas; no crea el directorio. En modo CRS global (`USE_MODSECURITY_GLOBAL_CRS=yes`), configure ambos ajustes globalmente; los valores por servicio no seleccionan otro modo de escritura.

`MODSECURITY_SEC_AUDIT_LOG` sigue siendo un archivo `.log` normal que admite bloqueo: contiene registros completos con `Serial` y un índice de archivos por transacción con `Concurrent`. La ruta del índice y sus reglas de rotación no cambian. El operador debe gestionar el espacio, los permisos y la retención recursiva de los subdirectorios fechados. Rotar el índice no elimina los archivos de transacción. Compruebe la compatibilidad de los lectores que esperan registros Serial antes de cambiar.

Concurrent cambia cómo se almacenan los registros; no muestrea las solicitudes ni reduce los datos seleccionados por `MODSECURITY_SEC_AUDIT_LOG_PARTS`. Dimensione el almacenamiento según la tasa de solicitudes, las partes seleccionadas y el período de retención; mida el tamaño de los registros con tráfico representativo en lugar de asumir un coste fijo por solicitud bloqueada.
