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
| `MODSECURITY_SEC_AUDIT_LOG`           | `/var/log/bunkerweb/modsec_audit.log` | multisite | no       | **Ruta del Registro de Auditoría:** Ruta del archivo en el que ModSecurity escribe las entradas de auditoría. Debe ser un archivo regular: el escritor de auditoría Serial lo bloquea, algo que una tubería o flujo no puede soportar. Debe terminar en `.log`, dentro de `/var/log/bunkerweb/`.             |
| `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` | `131072`                              | multisite | no       | **Límite del Cuerpo de la Solicitud (Sin Archivos):** Tamaño máximo para los cuerpos de las solicitudes sin carga de archivos. Acepta bytes simples o sufijos legibles por humanos (`k`, `m`, `g`), por ejemplo, `131072`, `256k`, `1m`, `2g`.     |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT` | | multisite | no | **Límite del cuerpo:** Tamaño máximo que inspecciona ModSecurity, con sufijos `k`/`m`/`g`. Si se supera, aplica `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION`. Vacío lo deriva de `MAX_CLIENT_SIZE`, que NGINX impone antes de ModSecurity; un valor superior no tiene efecto. |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION` | `Reject` | multisite | no | **Acción al superar el límite:** `Reject` devuelve `403` (una petición que supere `MAX_CLIENT_SIZE` recibe antes un `413` de NGINX); `ProcessPartial` inspecciona solo la parte dentro del límite y envía el resto al backend. Sirve para cargas grandes, pero reduce la cobertura WAF de contenido no archivo, como JSON y formularios. |
| `USE_MODSECURITY_CRS_PLUGINS`         | `yes`                                 | multisite | no       | **Habilitar Complementos de CRS:** Habilite conjuntos de reglas de complementos adicionales para el Core Rule Set.                                                                                                                                 |
| `MODSECURITY_CRS_PLUGINS`             |                                       | multisite | no       | **Plugins CRS:** Lista separada por espacios de plugins que descargar e instalar (`plugin-name[/tag]` o URL). |
| `USE_MODSECURITY_GLOBAL_CRS`          | `no`                                  | global    | no       | **CRS Global:** Cuando está habilitado, aplica las reglas de CRS globalmente a nivel HTTP en lugar de por servidor.                                                                                                                                |

!!! warning "ModSecurity y el OWASP Core Rule Set"
    **Recomendamos encarecidamente mantener habilitados tanto ModSecurity como el OWASP Core Rule Set (CRS)** para proporcionar una protección robusta contra las vulnerabilidades web comunes. Aunque pueden ocurrir falsos positivos ocasionales, se pueden resolver con un poco de esfuerzo ajustando las reglas o utilizando exclusiones predefinidas.

    El equipo de CRS mantiene activamente una lista de exclusiones para aplicaciones populares como WordPress, Nextcloud, Drupal y Cpanel, lo que facilita la integración sin afectar la funcionalidad. Los beneficios de seguridad superan con creces el mínimo esfuerzo de configuración necesario para solucionar los falsos positivos.

!!! warning "Recomendación de seguridad para cargas grandes"
    ModSecurity almacena en memoria el cuerpo completo de la solicitud y no puede limitarlo para cargas de varios GB, lo que puede provocar OOM en el worker. Si — **y solo si** — una URL de proxy inverso se usa *exclusivamente* para cargas de archivos (por ejemplo, un endpoint `/upload` dedicado), establezca `REVERSE_PROXY_MODSECURITY_N: "no"` en esa URL para emitir `modsecurity off;` en su bloque `location`. No lo deshabilite en URL de uso mixto: perdería la cobertura del WAF en todo lo servido por esa ubicación.

    Para mantener protegidas las cargas después de omitir ModSecurity, combínelo con un plugin de análisis de archivos como [ClamAV](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) o [VirusTotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal); inspeccionan el archivo cargado en sí en lugar del cuerpo bruto de la solicitud.

!!! warning "Solicitudes Range"
    Mientras ModSecurity está activado, el conector ignora las cabeceras de solicitud `Range` e `If-Range` en las respuestas que BunkerWeb genera por sí mismo, archivos estáticos y respuestas en caché, y elimina `Accept-Ranges`. Estas se devuelven completas (200 en lugar de 206), de modo que un cliente no pueda elegir qué bytes de ellas se inspeccionan. Una solicitud de proxy inverso sin caché sigue llegando al backend con su cabecera `Range`, así que el backend puede responder 206 y solo esa parte puede inspeccionarse.

    Mantenga ModSecurity activado para el servicio. Si una ruta realmente necesita rangos de bytes (vídeo, descargas reanudables), desactive ModSecurity solo para esa ruta: establezca `REVERSE_PROXY_MODSECURITY_N=no` en una URL de proxy inverso dedicada a esos archivos, o añada una configuración personalizada `server-http` con una `location` para esa ruta que contenga `modsecurity off;`. Todo lo que queda fuera de esa ruta sigue inspeccionado.

### Versiones de CRS Disponibles

Seleccione una versión de CRS que se ajuste mejor a sus necesidades de seguridad:

- **`3`**: Estable [v3.3.10](https://github.com/coreruleset/coreruleset/releases/tag/v3.3.10).
- **`4`**: Estable [v4.32.0](https://github.com/coreruleset/coreruleset/releases/tag/v4.32.0) (**predeterminada**).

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

#### Actualizar las Reglas de CRS con `modsec`

Para ajustar las reglas de CRS cargadas, puede usar una configuración personalizada de tipo `modsec`. Por ejemplo, puede eliminar reglas o etiquetas específicas para ciertas rutas de solicitud:

```conf
SecRule REQUEST_FILENAME "/wp-admin/admin-ajax.php" "id:1,ctl:ruleRemoveByTag=attack-xss,ctl:ruleRemoveByTag=attack-rce"
SecRule REQUEST_FILENAME "/wp-admin/options.php" "id:2,ctl:ruleRemoveByTag=attack-xss"
SecRule REQUEST_FILENAME "^/wp-json/yoast" "id:3,ctl:ruleRemoveById=930120"
```

En este ejemplo:

- **Regla 1**: Elimina las reglas etiquetadas como `attack-xss` y `attack-rce` para las solicitudes a `/wp-admin/admin-ajax.php`.
- **Regla 2**: Elimina las reglas etiquetadas como `attack-xss` para las solicitudes a `/wp-admin/options.php`.
- **Regla 3**: Elimina una regla específica (ID `930120`) para las solicitudes que coinciden con `/wp-json/yoast`.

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

Si un complemento solicitado no se puede resolver o descargar, por ejemplo porque su nombre no está en el registro, la tarea conserva todo el conjunto instalado anteriormente y registra un error. Esto dura hasta que corrija o elimine esa entrada.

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

### Cambios que se aplican sin recarga

Los workers de NGINX en ejecución aplican sin recarga los cambios de: los ajustes de esta página, `SECURITY_MODE`, la versión y los plugins del CRS, y las configuraciones personalizadas `modsec`, `modsec-crs`, `crs-plugins-before` y `crs-plugins-after`. Cada worker construye las reglas nuevas junto a las actuales y después las intercambia. Una petición ya en curso termina con las reglas con las que empezó.

BunkerWeb se recarga en su lugar cuando:

- cambia `USE_MODSECURITY`, `USE_MODSECURITY_GLOBAL_CRS`, `DENY_HTTP_STATUS` o `MAX_CLIENT_SIZE`;
- un archivo de reglas no se puede cargar: la recarga lo rechaza y se mantiene la configuración en ejecución;
- un worker tendría demasiados conjuntos de reglas propios, por ejemplo tras un ajuste global que cambia las reglas de muchos servicios: 4 como máximo, menos con muchos `WORKER_PROCESSES`. Un conjunto de reglas con el Core Rule Set ocupa unos 30 MB en cada worker hasta la siguiente recarga;
- cambia, en esas configuraciones personalizadas o en un plugin CRS, un archivo que no es `.conf` y del que no se sabe que alguna regla lo lea, por ejemplo cuando elimina un plugin CRS que incluye un script o un archivo de datos;
- BunkerWeb no puede saber qué archivos incluyen sus reglas (un comodín en el nombre de una carpeta o fuera de las carpetas de BunkerWeb, un archivo fuera de esas carpetas, un `Include` o un archivo de datos dentro de `modsecurity_rules`), o usan `modsecurity_rules_remote`.

Un worker que NGINX inicia después de un cambio así carga las reglas nuevas antes de atender peticiones. Si no puede, responde 503 a toda petición que ModSecurity inspeccionaría hasta que pueda.

### Registros de auditoría Concurrent

| Ajuste | Predeterminado | Descripción |
| --- | --- | --- |
| `MODSECURITY_SEC_AUDIT_LOG_TYPE` | `Serial` | Modo: `Serial` (predeterminado) o `Concurrent`. |
| `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR` | | Vacío por defecto; `Concurrent` requiere un directorio de almacenamiento absoluto. |

Configure `MODSECURITY_SEC_AUDIT_LOG_TYPE=Concurrent` y `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR=/var/log/bunkerweb/audit`. BunkerWeb crea el directorio si falta en cada instancia al arrancar y antes de cada recarga, con el usuario nginx como propietario y modo `0750` (nunca accesible para otros). Un directorio que usted mismo aprovisione, por ejemplo un volumen persistente, se conserva tal cual y debe permitir escritura y acceso al worker nginx. Use un volumen persistente para conservar los registros. BunkerWeb rechaza las configuraciones inválidas antes de aplicarlas: se rechaza un arranque o una recarga que no pueda crear o usar el directorio, y la configuración en ejecución se mantiene. En modo CRS global (`USE_MODSECURITY_GLOBAL_CRS=yes`), configure ambos ajustes globalmente; los valores por servicio no seleccionan otro modo de escritura.

`MODSECURITY_SEC_AUDIT_LOG` sigue siendo un archivo `.log` normal que admite bloqueo: contiene registros completos con `Serial` y un índice de archivos por transacción con `Concurrent`. La ruta del índice y sus reglas de rotación no cambian. El operador debe gestionar el espacio, los permisos y la retención recursiva de los subdirectorios fechados. Rotar el índice no elimina los archivos de transacción. Compruebe la compatibilidad de los lectores que esperan registros Serial antes de cambiar.

Concurrent cambia cómo se almacenan los registros; no muestrea las solicitudes ni reduce los datos seleccionados por `MODSECURITY_SEC_AUDIT_LOG_PARTS`. Dimensione el almacenamiento según la tasa de solicitudes, las partes seleccionadas y el período de retención; mida el tamaño de los registros con tráfico representativo en lugar de asumir un coste fijo por solicitud bloqueada.

### Formato del registro de auditoría

| Ajuste | Predeterminado | Descripción |
| --- | --- | --- |
| `MODSECURITY_SEC_AUDIT_LOG_FORMAT` | `Native` | Formato del registro de auditoría: `Native` (predeterminado) o `JSON` (un objeto JSON por entrada). En modo CRS global, defínalo globalmente. |

`Native` no genera ninguna directiva `SecAuditLogFormat`, por lo que un `SecAuditLogFormat JSON` en su propia configuración personalizada `modsec` sigue funcionando. `JSON` escribe un objeto JSON por entrada de auditoría, que los recolectores de logs como Splunk interpretan directamente (véase [Enviar registros a Splunk](advanced.md#send-logs-to-splunk)).
