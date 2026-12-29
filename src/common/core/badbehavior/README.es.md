El complemento de Mal Comportamiento protege su sitio web al detectar y bloquear automáticamente las direcciones IP que generan demasiados errores o códigos de estado HTTP "malos" dentro de un período de tiempo específico. Esto ayuda a defenderse contra ataques de fuerza bruta, raspadores web, escáneres de vulnerabilidades y otras actividades maliciosas que podrían generar numerosas respuestas de error.

Los atacantes a menudo generan códigos de estado HTTP "sospechosos" al sondear o explotar vulnerabilidades, códigos que un usuario típico es poco probable que active en un período de tiempo determinado. Al detectar este comportamiento, BunkerWeb puede bloquear automáticamente la dirección IP infractora, obligando al atacante a usar una nueva dirección IP para continuar sus intentos.

**Cómo funciona:**

1.  El complemento supervisa las respuestas HTTP de su sitio.
2.  Cuando un visitante recibe un código de estado HTTP "malo" (como 400, 401, 403, 404, etc.), el contador para esa dirección IP se incrementa.
3.  En modo de bloqueo, la respuesta que alcanza el umbral activa el veto. Con `BAD_BEHAVIOR_THRESHOLD=10`, se activa en la décima respuesta contabilizada para la misma IP dentro del período de recuento.
4.  Las IP bloqueadas pueden ser bloqueadas a nivel de servicio (solo para el sitio específico) o globalmente (en todos los sitios), dependiendo de su configuración.
5.  Los bloqueos expiran automáticamente después de la duración de bloqueo configurada, o permanecen permanentes si se configuran con `0`.

!!! success "Beneficios clave"

    1.  **Protección automática:** Detecta y bloquea clientes potencialmente maliciosos sin requerir intervención manual.
    2.  **Reglas personalizables:** Ajuste con precisión lo que constituye un "mal comportamiento" según sus necesidades específicas.
    3.  **Conservación de recursos:** Evita que los actores maliciosos consuman recursos del servidor con repetidas solicitudes no válidas.
    4.  **Ámbito flexible:** Elija si los bloqueos deben aplicarse solo al servicio actual o globalmente a todos los servicios.
    5.  **Control de la duración del bloqueo:** Establezca bloqueos temporales que expiran automáticamente después de la duración configurada, o bloqueos permanentes que permanecen hasta que se eliminan manualmente.

### Cómo usar

Siga estos pasos para configurar y utilizar la función de Mal Comportamiento:

1.  **Habilite la función:** La función de Mal Comportamiento está habilitada por defecto. Si es necesario, puede controlarla con la configuración `USE_BAD_BEHAVIOR`.
2.  **Configure los códigos de estado:** Defina qué códigos de estado HTTP deben considerarse "malos" utilizando la configuración `BAD_BEHAVIOR_STATUS_CODES`.
3.  **Establezca los valores de umbral:** Determine cuántas respuestas "malas" deben desencadenar un bloqueo utilizando la configuración `BAD_BEHAVIOR_THRESHOLD`.
4.  **Configure los períodos de tiempo:** Especifique la duración para contar las respuestas malas y la duración del bloqueo utilizando las configuraciones `BAD_BEHAVIOR_COUNT_TIME` y `BAD_BEHAVIOR_BAN_TIME`.
5.  **Elija el ámbito del bloqueo:** Decida si los bloqueos deben aplicarse solo al servicio actual o globalmente a todos los servicios utilizando la configuración `BAD_BEHAVIOR_BAN_SCOPE`. Cuando el tráfico llega al servidor predeterminado (nombre de servidor `_`), los bloqueos siempre son globales para que la IP quede bloqueada en todas partes.

!!! tip "Modo Stream"
    En **modo stream**, solo el código de estado `444` se considera "malo" y activará este comportamiento.

### Ajustes de configuración

| Ajuste                      | Valor por defecto             | Contexto  | Múltiple | Descripción                                                                                                                                                                                                                           |
| --------------------------- | ----------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BAD_BEHAVIOR`          | `yes`                         | multisite | no       | **Habilitar Mal Comportamiento:** Establezca en `yes` para habilitar la función de detección y bloqueo de mal comportamiento.                                                                                                         |
| `BAD_BEHAVIOR_STATUS_CODES` | `400 401 403 404 405 429 444` | multisite | no       | **Códigos de estado malos:** Lista de códigos de estado HTTP que se contarán como comportamiento "malo" cuando se devuelvan a un cliente.                                                                                             |
| `BAD_BEHAVIOR_THRESHOLD`    | `10`                          | multisite | no       | Número de respuestas contabilizadas para una IP dentro del período de recuento que activa el veto.                                                                                                                                    |
| `BAD_BEHAVIOR_COUNT_TIME`   | `1m`                          | multisite | no       | **Período de conteo:** La ventana de tiempo (en segundos) durante la cual se cuentan los códigos de estado malos para alcanzar el umbral. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en segundos. |
| `BAD_BEHAVIOR_BAN_TIME`     | `1d`                          | multisite | no       | **Duración del bloqueo:** Cuánto tiempo (en segundos) permanecerá bloqueada una IP al alcanzar el umbral. El valor por defecto es de 24 horas (86400 segundos). Establezca en `0` para bloqueos permanentes que nunca expiran. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en segundos.        |
| `BAD_BEHAVIOR_BAN_SCOPE`    | `service`                     | global    | no       | **Ámbito del bloqueo:** Determina si los bloqueos se aplican solo al servicio actual (`service`) o a todos los servicios (`global`). En el servidor predeterminado (`_`), los bloqueos son siempre globales.                                                              |
| `BAD_BEHAVIOR_REPORT_MAX_EVENTS` | `100` | multisite | no | Número máximo de eventos recientes conservados como evidencia del bloqueo en los informes, también limitado por `BAD_BEHAVIOR_THRESHOLD`. Rango: de `1` a `10000`. |
| `BAD_BEHAVIOR_REPORT_MAX_STRING_SIZE` | `512` | multisite | no | Máximo de bytes por URL o método en la evidencia del informe, incluido el marcador `...`. Rango: de `4` a `65536`. |
| `BAD_BEHAVIOR_IGNORE_IP` | | multisite | no | **IP ignoradas:** IPs/CIDRs separados por espacios cuyas respuestas "malas" en este servicio no provocan un bloqueo. Se siguen contando, y las demás comprobaciones se mantienen. |

La evidencia del bloqueo conserva los eventos coincidentes más recientes. Estos límites solo afectan a la evidencia copiada en cada informe, sin cambiar los bloqueos ni `MAX_LRU_HISTORY`. Las cadenas UTF-8 se truncan sin dividir caracteres. Aumentar cualquiera de los límites incrementa el almacenamiento de los informes. El total de solicitudes sigue siendo el contador real del bloqueo, aunque se conserven menos eventos.

!!! info "IP ignoradas"
    Use `BAD_BEHAVIOR_IGNORE_IP` cuando muchos usuarios comparten una dirección, como una oficina detrás de NAT. A diferencia de la lista blanca, mantiene activas todas las demás comprobaciones de seguridad. No levanta un bloqueo ya existente.

    Con `BAD_BEHAVIOR_BAN_SCOPE=global`, los errores en un servicio que no ignora la IP aún pueden bloquearla en todas partes. Los bloqueos del servidor predeterminado solo siguen el valor global. Defina `BAD_BEHAVIOR_IGNORE_IP` globalmente para cubrir ambos casos. Un servicio con su propia lista la usa en lugar de la global, así que repita la IP en ella.

!!! warning "Falsos positivos"
    Tenga cuidado al establecer el umbral y el tiempo de conteo. Establecer estos valores demasiado bajos puede bloquear inadvertidamente a usuarios legítimos que encuentren errores mientras navegan por su sitio.

!!! tip "Ajuste de su configuración"
    Comience con configuraciones conservadoras (umbral más alto, tiempo de bloqueo más corto) y ajústelas según sus necesidades específicas y patrones de tráfico. Supervise sus registros para asegurarse de que los usuarios legítimos no sean bloqueados por error.

### Configuraciones de ejemplo

=== "Configuración por defecto"

    La configuración por defecto proporciona un enfoque equilibrado adecuado para la mayoría de los sitios web:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "86400"
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "Configuración estricta"

    Para aplicaciones de alta seguridad donde se desea ser más agresivo al bloquear amenazas potenciales:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444 500 502 503"
    BAD_BEHAVIOR_THRESHOLD: "5"
    BAD_BEHAVIOR_COUNT_TIME: "120"
    BAD_BEHAVIOR_BAN_TIME: "604800"  # 7 días
    BAD_BEHAVIOR_BAN_SCOPE: "global" # Bloquear en todos los servicios
    ```

=== "Configuración permisiva"

    Para sitios con alto tráfico legítimo donde se desea evitar falsos positivos:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "401 403 429"  # Solo contar no autorizados, prohibidos y con límite de velocidad
    BAD_BEHAVIOR_THRESHOLD: "20"
    BAD_BEHAVIOR_COUNT_TIME: "30"
    BAD_BEHAVIOR_BAN_TIME: "3600"  # 1 hora
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "Configuración de bloqueo permanente"

    Para escenarios donde desea que los atacantes detectados sean bloqueados permanentemente hasta que se desbloqueen manualmente:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "0"  # Bloqueo permanente (nunca expira)
    BAD_BEHAVIOR_BAN_SCOPE: "global" # Bloquear en todos los servicios
    ```
