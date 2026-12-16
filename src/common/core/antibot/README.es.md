Los atacantes suelen utilizar herramientas automatizadas (bots) para intentar explotar su sitio web. Para protegerse contra esto, BunkerWeb incluye una función "Antibot" que desafía a los usuarios a demostrar que son humanos. Si un usuario completa con éxito el desafío, se le concede acceso a su sitio web. Esta función está desactivada por defecto.

**Cómo funciona:**

1.  Cuando un usuario visita su sitio, BunkerWeb comprueba si ya ha superado el desafío antibot.
2.  Si no, el usuario es redirigido a una página de desafío.
3.  El usuario debe completar el desafío (por ejemplo, resolver un CAPTCHA, ejecutar JavaScript).
4.  Si el desafío tiene éxito, el usuario es redirigido de nuevo a la página que intentaba visitar originalmente y puede navegar por su sitio web con normalidad.

### Cómo usar

Siga estos pasos para habilitar y configurar la función Antibot:

1.  **Elija un tipo de desafío:** Decida qué tipo de desafío antibot usar (p. ej., [captcha](#__tabbed_3_3), [hcaptcha](#__tabbed_3_5), [capjs](#__tabbed_3_8), [javascript](#__tabbed_3_2)).
2.  **Habilite la función:** Establezca la configuración `USE_ANTIBOT` en el tipo de desafío elegido en su configuración de BunkerWeb.
3.  **Configure los ajustes:** Ajuste las otras configuraciones `ANTIBOT_*` según sea necesario. Para reCAPTCHA, hCaptcha y Turnstile, cree una cuenta con el servicio respectivo y obtenga claves de API. Para mCaptcha y Cap.js, puede autoalojar el proveedor o usar un servicio alojado y luego configurar la clave de sitio y la clave secreta requeridas.
4.  **Importante:** Asegúrese de que el `ANTIBOT_URI` sea una URL única en su sitio que no esté en uso.

!!! important "Acerca de la configuración `ANTIBOT_URI`"
    Asegúrese de que el `ANTIBOT_URI` sea una URL única en su sitio que no esté en uso.

!!! warning "Configuración de sesión en entornos de clúster"
    La función antibot utiliza cookies para rastrear si un usuario ha completado el desafío. Si está ejecutando BunkerWeb en un entorno de clúster (múltiples instancias de BunkerWeb), **debe** configurar la gestión de sesiones correctamente. Esto implica establecer las configuraciones `SESSIONS_SECRET` y `SESSIONS_NAME` con los **mismos valores** en todas las instancias de BunkerWeb. Si no lo hace, es posible que a los usuarios se les pida repetidamente que completen el desafío antibot. Puede encontrar más información sobre la configuración de sesiones [aquí](#sessions).

### Configuraciones comunes

Las siguientes configuraciones son compartidas por todos los mecanismos de desafío:

| Configuración          | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                                                                                            |
| ---------------------- | ----------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTIBOT_URI`          | `/challenge`      | multisite | no       | **URL del desafío:** La URL a la que se redirigirá a los usuarios para completar el desafío. Asegúrese de que esta URL no se utilice para nada más en su sitio.        |
| `ANTIBOT_TIME_RESOLVE` | `1m`              | multisite | no       | **Límite de tiempo del desafío:** El tiempo máximo (en segundos) que un usuario tiene para completar el desafío. Después de este tiempo, se generará un nuevo desafío. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en segundos. |
| `ANTIBOT_TIME_VALID`   | `1d`              | multisite | no       | **Validez del desafío:** Cuánto tiempo (en segundos) es válido un desafío completado. Después de este tiempo, los usuarios tendrán que resolver un nuevo desafío. Acepta un sufijo de tiempo (ms, s, m, h, d, w, M, y); un número sin sufijo se interpreta en segundos. |
| `ANTIBOT_SUCCESS_URI`  |                   | multisite | no       | **URL de redirección tras el éxito:** Una URL fija a la que redirigir a los usuarios después de que resuelvan correctamente el desafío, en lugar de la página que solicitaron originalmente. Déjelo vacío para devolver a los usuarios a su destino original.      |

### Excluir tráfico de los desafíos

BunkerWeb le permite especificar ciertos usuarios, IP o solicitudes que deben omitir por completo el desafío antibot. Esto es útil para incluir en la lista blanca servicios de confianza, redes internas o páginas específicas que siempre deben ser accesibles sin desafío:

| Configuración                 | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                                                                                                                           |
| ----------------------------- | ----------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTIBOT_IGNORE_URI`          |                   | multisite | no       | **URL excluidas:** Lista de patrones regex de URI separados por espacios que deben omitir el desafío. Los patrones se comprueban contra la ruta normalizada, sola o seguida de `?` y la query string. |
| `ANTIBOT_INCLUDE_URI`          |                   | multisite | no       | **URL incluidas:** Patrones PCRE separados por espacios para las únicas URI que reciben el desafío. Vacío significa todas las URI. Se compara la ruta normalizada, sola o con `?` y query string. `ANTIBOT_IGNORE_URI` tiene prioridad. |
| `ANTIBOT_IGNORE_IP`           |                   | multisite | no       | **IP excluidas:** Lista de direcciones IP o rangos CIDR separados por espacios que deben omitir el desafío.                                                                                           |
| `ANTIBOT_IGNORE_RDNS`         |                   | multisite | no       | **DNS inverso excluido:** Lista de sufijos de DNS inverso separados por espacios que deben omitir el desafío.                                                                                         |
| `ANTIBOT_RDNS_GLOBAL`         | `yes`             | multisite | no       | **Solo IP globales:** Si se establece en `yes`, solo realiza comprobaciones de DNS inverso en direcciones IP públicas.                                                                                |
| `ANTIBOT_IGNORE_ASN`          |                   | multisite | no       | **ASN excluidos:** Lista de números de ASN separados por espacios que deben omitir el desafío.                                                                                                        |
| `ANTIBOT_IGNORE_USER_AGENT`   |                   | multisite | no       | **User-Agents excluidos:** Lista de patrones regex de User-Agent separados por espacios que deben omitir el desafío.                                                                                  |
| `ANTIBOT_IGNORE_HEADER_NAME`  |                   | multisite | sí       | **Nombre de cabecera:** Nombre de una cabecera de petición que hace que la petición omitir el desafío antibot. Pares numerados: `_NAME_1` va con `_VALUE_1`.                                          |
| `ANTIBOT_IGNORE_HEADER_VALUE` |                   | multisite | sí       | **Valor de cabecera:** Expresión regular PCRE que debe coincidir con el valor de la cabecera. Déjelo vacío para comprobar solo su presencia.                                                          |
| `ANTIBOT_IGNORE_COUNTRY`      |                   | multisite | no       | **Países excluidos:** Lista de códigos de país ISO 3166-1 alfa-2 separados por espacios que deben omitir el desafío.                                                                                  |
| `ANTIBOT_ONLY_COUNTRY`        |                   | multisite | no       | **Países con desafío obligatorio:** Lista de códigos de país ISO 3166-1 alfa-2 que deben resolver el desafío. El resto se omite.                                                                      |

!!! warning "Una regla de cabecera es un secreto compartido"
    Cualquier cliente puede enviar una cabecera, así que una regla de cabecera es un token portador, no un control de red. Sírvala solo por HTTPS, ancle la expresión regular con `^` y `$` (la búsqueda no está anclada por defecto, así que `abc` también coincide con `xabcx`) y rote el valor. Si BunkerWeb está detrás de un proxy, ese proxy debe sobrescribir cualquier copia de la cabecera enviada por el cliente. Estas reglas son solo para HTTP: un servicio de stream no lleva cabeceras de petición, así que allí no coincide nada.

!!! note "Comportamiento de la configuración basada en países"
      - Cuando se configuran `ANTIBOT_IGNORE_COUNTRY` y `ANTIBOT_ONLY_COUNTRY`, la lista de exclusiones tiene prioridad: los países presentes en ambas listas omiten el desafío.
      - Las direcciones IP privadas o desconocidas omiten el desafío cuando `ANTIBOT_ONLY_COUNTRY` está configurado, porque no se puede determinar un código de país.

!!! tip "Compartir el estado del desafío entre subdominios"
    El estado de antibot (incluidos `turnstile`, `hcaptcha`, `recaptcha`, `mcaptcha`, `captcha`, `javascript` y `cookie`) se conserva en la [cookie de sesión](#sessions) de BunkerWeb. De forma predeterminada, esa cookie queda limitada al host exacto que la emitió, por lo que un usuario que resuelva el desafío en `a.example.com` tendrá que resolverlo de nuevo en `b.example.com`. Para resolver el desafío una sola vez para todos los subdominios hermanos del mismo dominio registrable, configure [`SESSIONS_DOMAIN`](#sessions) con el dominio padre (por ejemplo `example.com`) **en cada servidor relevante**. `SESSIONS_DOMAIN` es un ajuste multisite: configúrelo por servidor para que los tenants no relacionados alojados en la misma instancia de BunkerWeb nunca reciban un atributo `Domain` compartido entre tenants.

!!! warning "Ancle los patrones de exclusión al inicio de la ruta"
    `ANTIBOT_IGNORE_URI` se evalúa dos veces: contra la ruta normalizada y luego contra esa ruta unida a `?` y la query string enviada por el cliente. Un patrón sin ancla al inicio, como `\.css$` o `/static/`, puede coincidir dentro de una query manipulada (`/login?a=x.css`, `/login?next=/static/`) y eludir el desafío. Empiece el patrón con `^` e impida que pase del final de la ruta con `[^?]*`: `^/static/` o `^[^?]*\.css$`.

**Ejemplos:**

- `ANTIBOT_INCLUDE_URI=^/search(/|$) ^/login(/|$)`
  Aplica el desafío solo a `/search`, `/login` y sus subrutas; una lista vacía abarca todas las URI. Los patrones no están anclados, por lo que `^/search` solo también coincide con `/searchengine`.

- `ANTIBOT_IGNORE_URI: "^/api/ ^/webhook/ ^/assets/"`
  Esto excluirá del desafío antibot todas las URI que comiencen con `/api/`, `/webhook/` o `/assets/`.
- `ANTIBOT_IGNORE_URI: "^/index[.]php[?]a=b&c=d$"`
  Esto excluirá del desafío antibot la solicitud exacta `/index.php?a=b&c=d`.
- `ANTIBOT_IGNORE_IP: "192.168.1.0/24 10.0.0.1"`
  Esto excluirá del desafío antibot la red interna `192.168.1.0/24` y la IP específica `10.0.0.1`.
- `ANTIBOT_IGNORE_RDNS: ".googlebot.com .bingbot.com"`
  Esto excluirá del desafío antibot las solicitudes de hosts con DNS inverso que terminen en `googlebot.com` o `bingbot.com`.

!!! info "DNS inverso con confirmación directa (FCrDNS)"
    Los sufijos de `ANTIBOT_IGNORE_RDNS` se confirman de forma directa: el nombre de host PTR coincidente se resuelve de nuevo a una IP y el desafío solo se omite cuando coincide con la IP del cliente. Un PTR que no puede confirmarse de forma directa se trata como una posible suplantación y el desafío se sigue aplicando. Esto evita que un atacante que controla su propio registro PTR lo configure con un sufijo ignorado (por ejemplo `.googlebot.com`) para omitir el desafío.

- `ANTIBOT_IGNORE_ASN: "15169 8075"`
  Esto excluirá del desafío antibot las solicitudes de los ASN 15169 (Google) y 8075 (Microsoft).
- `ANTIBOT_IGNORE_USER_AGENT: "^Mozilla.+Chrome.+Safari"`
  Esto excluirá del desafío antibot las solicitudes con User-Agents que coincidan con el patrón regex especificado.

- `ANTIBOT_IGNORE_COUNTRY: "US CA"`
  Esto omitirá el desafío antibot para visitantes ubicados en Estados Unidos o Canadá.

- `ANTIBOT_ONLY_COUNTRY: "CN RU"`
  Esto solo desafiará a los visitantes de China o Rusia. Las solicitudes de otros países (o rangos IP privados) omitirán el desafío.

### Mecanismos de desafío compatibles

=== "Cookie"

    El desafío de Cookie es un mecanismo ligero que se basa en establecer una cookie en el navegador del usuario. Cuando un usuario accede al sitio, el servidor envía una cookie al cliente. En solicitudes posteriores, el servidor comprueba la presencia de esta cookie para verificar que el usuario es legítimo. Este método es simple y eficaz para la protección básica contra bots sin requerir interacción adicional del usuario.

    **Cómo funciona:**

    1.  El servidor genera una cookie única y la envía al cliente.
    2.  El cliente debe devolver la cookie en las solicitudes posteriores.
    3.  Si la cookie falta o no es válida, el usuario es redirigido a la página del desafío.

    **Ajustes de configuración:**

    | Configuración | Valor por defecto | Contexto  | Múltiple | Descripción                                                                        |
    | ------------- | ----------------- | --------- | -------- | ---------------------------------------------------------------------------------- |
    | `USE_ANTIBOT` | `no`              | multisite | no       | **Habilitar Antibot:** Establezca en `cookie` para habilitar el desafío de Cookie. |

    Consulte los [Ajustes comunes](#configuraciones-comunes) para opciones de configuración adicionales.

=== "JavaScript"

    El desafío de JavaScript requiere que el cliente resuelva una tarea computacional usando JavaScript. Este mecanismo asegura que el cliente tenga JavaScript habilitado y pueda ejecutar el código requerido, lo cual está típicamente fuera de la capacidad de la mayoría de los bots.

    **Cómo funciona:**

    1.  El servidor envía un script de JavaScript al cliente.
    2.  El script realiza una tarea computacional (p. ej., hashing) y envía el resultado de vuelta al servidor.
    3.  El servidor verifica el resultado para confirmar la legitimidad del cliente.

    **Características principales:**

    *   El desafío genera dinámicamente una tarea única para cada cliente.
    *   La tarea computacional implica hashing con condiciones específicas (p. ej., encontrar un hash con un prefijo determinado).

    El coste del desafío se fija con `ANTIBOT_JAVASCRIPT_DIFFICULTY`, en bits ceros iniciales (16 a 28, por defecto 16); cada bit adicional duplica el tiempo medio de resolución. Si usa páginas de desafío JavaScript personalizadas PRO, regenérelas antes de subir este ajuste por encima del valor por defecto, o seguirán demostrando la dificultad antigua y más baja y serán rechazadas.

    **Ajustes de configuración:**

    | Configuración                       | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                |
    | ------------------------------------ | ----------------- | --------- | -------- | ------------------------------------------------------------------------------------------ |
    | `USE_ANTIBOT`                        | `no`              | multisite | no       | **Habilitar Antibot:** Establezca en `javascript` para habilitar el desafío de JavaScript. |
    | `ANTIBOT_JAVASCRIPT_DIFFICULTY`      | `16`               | multisite | no       | **Dificultad JavaScript:** Dificultad de prueba de trabajo en bits ceros iniciales (16 a 28). |

    Consulte los [Ajustes comunes](#configuraciones-comunes) para opciones de configuración adicionales.

=== "Captcha"

    El desafío de Captcha es un mecanismo casero que genera desafíos basados en imágenes alojados completamente dentro de su entorno de BunkerWeb. Pone a prueba la capacidad de los usuarios para reconocer e interpretar caracteres aleatorios, asegurando que los bots automatizados sean bloqueados eficazmente sin depender de servicios externos.

    **Cómo funciona:**

    1.  El servidor genera una imagen CAPTCHA que contiene caracteres aleatorios.
    2.  El usuario debe introducir los caracteres que se muestran en la imagen en un campo de texto.
    3.  El servidor valida la entrada del usuario con el CAPTCHA generado.

    **Características principales:**

    *   Totalmente autoalojado, eliminando la necesidad de API de terceros.
    *   Los desafíos generados dinámicamente aseguran la unicidad para cada sesión de usuario.
    *   Utiliza un conjunto de caracteres personalizable para la generación de CAPTCHA.

    **Caracteres admitidos:**

    El sistema CAPTCHA admite los siguientes tipos de caracteres:

    *   **Letras:** Todas las letras minúsculas (a-z) y mayúsculas (A-Z)
    *   **Números:** 2, 3, 4, 5, 6, 7, 8, 9 (excluye 0 y 1 para evitar confusiones)
    *   **Caracteres especiales:** ```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„```

    Para tener el conjunto completo de caracteres admitidos, consulte el [mapa de caracteres de la fuente](https://www.dafont.com/moms-typewriter.charmap?back=theme) utilizada para el CAPTCHA.

    **Ajustes de configuración:**

    | Configuración              | Valor por defecto                                      | Contexto  | Múltiple | Descripción                                                                                                                                                                                                                               |
    | -------------------------- | ------------------------------------------------------ | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                                                   | multisite | no       | **Habilitar Antibot:** Establezca en `captcha` para habilitar el desafío de Captcha.                                                                                                                                                      |
    | `ANTIBOT_CAPTCHA_ALPHABET` | `abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ` | multisite | no       | **Alfabeto del Captcha:** Una cadena de caracteres para usar en la generación del CAPTCHA. Caracteres admitidos: todas las letras (a-z, A-Z), números 2-9 (excluye 0 y 1) y caracteres especiales: ``+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„`` |

    Consulte los [Ajustes comunes](#configuraciones-comunes) para opciones de configuración adicionales.

=== "reCAPTCHA"

    Cuando está habilitado, reCAPTCHA se ejecuta en segundo plano (v3) para asignar una puntuación basada en el comportamiento del usuario. Una puntuación inferior al umbral configurado solicitará una verificación adicional o bloqueará la solicitud. Para los desafíos visibles (v2), los usuarios deben interactuar con el widget de reCAPTCHA antes de continuar.

    Ahora hay dos formas de integrar reCAPTCHA:
    *   La versión clásica (claves de sitio/secretas, punto final de verificación v2/v3)
    *   La nueva versión que utiliza Google Cloud (ID del proyecto + clave de API). La versión clásica sigue disponible y se puede activar con `ANTIBOT_RECAPTCHA_CLASSIC`.

    Para la versión clásica, obtenga sus claves de sitio y secretas en la [consola de administración de Google reCAPTCHA](https://www.google.com/recaptcha/admin).
    Para la nueva versión, cree una clave de reCAPTCHA en su proyecto de Google Cloud y use el ID del proyecto y una clave de API (consulte la [consola de reCAPTCHA de Google Cloud](https://console.cloud.google.com/security/recaptcha)). Todavía se requiere una clave de sitio.

    **Ajustes de configuración:**

    | Configuración                  | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                                                |
    | ------------------------------ | ----------------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                  | `no`              | multisite | no       | Habilitar antibot; establezca en `recaptcha` para habilitar reCAPTCHA.                                                     |
    | `ANTIBOT_RECAPTCHA_CLASSIC`    | `yes`             | multisite | no       | Usar reCAPTCHA clásico. Establezca en `no` para usar la nueva versión basada en Google Cloud.                              |
    | `ANTIBOT_RECAPTCHA_SITEKEY`    |                   | multisite | no       | Clave de sitio de reCAPTCHA. Requerida para las versiones clásica y nueva.                                                 |
    | `ANTIBOT_RECAPTCHA_SECRET`     |                   | multisite | no       | Clave secreta de reCAPTCHA. Requerida solo para la versión clásica.                                                        |
    | `ANTIBOT_RECAPTCHA_PROJECT_ID` |                   | multisite | no       | ID del proyecto de Google Cloud. Requerido solo para la nueva versión.                                                     |
    | `ANTIBOT_RECAPTCHA_API_KEY`    |                   | multisite | no       | Clave de API de Google Cloud utilizada para llamar a la API de reCAPTCHA Enterprise. Requerida solo para la nueva versión. |
    | `ANTIBOT_RECAPTCHA_JA3`        |                   | multisite | no       | Huella digital JA3 TLS opcional para incluir en las evaluaciones de Enterprise.                                            |
    | `ANTIBOT_RECAPTCHA_JA4`        |                   | multisite | no       | Huella digital JA4 TLS opcional para incluir en las evaluaciones de Enterprise.                                            |
    | `ANTIBOT_RECAPTCHA_SCORE`      | `0.7`             | multisite | no       | Puntuación mínima requerida para pasar (se aplica tanto a la v3 clásica como a la nueva versión).                          |

    Consulte los [Ajustes comunes](#configuraciones-comunes) para opciones de configuración adicionales.

=== "hCaptcha"

    Cuando está habilitado, hCaptcha proporciona una alternativa eficaz a reCAPTCHA al verificar las interacciones del usuario sin depender de un mecanismo de puntuación. Desafía a los usuarios con una prueba simple e interactiva para confirmar su legitimidad.

    Para integrar hCaptcha con BunkerWeb, debe obtener las credenciales necesarias del panel de hCaptcha en [hCaptcha](https://www.hcaptcha.com). Estas credenciales incluyen una clave de sitio y una clave secreta.

    **Ajustes de configuración:**

    | Configuración              | Valor por defecto | Contexto  | Múltiple | Descripción                                                                             |
    | -------------------------- | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`              | multisite | no       | **Habilitar Antibot:** Establezca en `hcaptcha` para habilitar el desafío de hCaptcha.  |
    | `ANTIBOT_HCAPTCHA_SITEKEY` |                   | multisite | no       | **Clave del sitio de hCaptcha:** Su clave de sitio de hCaptcha (obtenerla de hCaptcha). |
    | `ANTIBOT_HCAPTCHA_SECRET`  |                   | multisite | no       | **Clave secreta de hCaptcha:** Su clave secreta de hCaptcha (obtenerla de hCaptcha).    |

    Consulte los [Ajustes comunes](#configuraciones-comunes) para opciones de configuración adicionales.

=== "Turnstile"

    Turnstile es un mecanismo de desafío moderno y respetuoso con la privacidad que aprovecha la tecnología de Cloudflare para detectar y bloquear el tráfico automatizado. Valida las interacciones del usuario de manera fluida y en segundo plano, reduciendo la fricción para los usuarios legítimos y desalentando eficazmente a los bots.

    Para integrar Turnstile con BunkerWeb, asegúrese de obtener las credenciales necesarias de [Cloudflare Turnstile](https://www.cloudflare.com/turnstile).

    **Ajustes de configuración:**

    | Configuración               | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                 |
    | --------------------------- | ----------------- | --------- | -------- | ------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`               | `no`              | multisite | no       | **Habilitar Antibot:** Establezca en `turnstile` para habilitar el desafío Turnstile.       |
    | `ANTIBOT_TURNSTILE_SITEKEY` |                   | multisite | no       | **Clave del sitio de Turnstile:** Su clave de sitio de Turnstile (obtenerla de Cloudflare). |
    | `ANTIBOT_TURNSTILE_SECRET`  |                   | multisite | no       | **Clave secreta de Turnstile:** Su clave secreta de Turnstile (obtenerla de Cloudflare).    |

    Consulte los [Ajustes comunes](#configuraciones-comunes) para opciones de configuración adicionales.

=== "mCaptcha"

    mCaptcha es un mecanismo de desafío CAPTCHA alternativo que verifica la legitimidad de los usuarios presentando una prueba interactiva similar a otras soluciones antibot. Cuando está habilitado, desafía a los usuarios con un CAPTCHA proporcionado por mCaptcha, asegurando que solo los usuarios genuinos omitan las comprobaciones de seguridad automatizadas.

    mCaptcha está diseñado pensando en la privacidad. Es totalmente compatible con el GDPR, lo que garantiza que todos los datos del usuario involucrados en el proceso de desafío cumplan con estrictos estándares de protección de datos. Además, mCaptcha ofrece la flexibilidad de ser autoalojado, lo que permite a las organizaciones mantener un control total sobre sus datos e infraestructura. Esta capacidad de autoalojamiento no solo mejora la privacidad, sino que también optimiza el rendimiento y la personalización para adaptarse a las necesidades específicas de implementación.

    Para integrar mCaptcha con BunkerWeb, debe obtener las credenciales necesarias de la plataforma [mCaptcha](https://mcaptcha.org/) o de su propio proveedor. Estas credenciales incluyen una clave de sitio y una clave secreta para la verificación.

    **Ajustes de configuración:**

    | Configuración              | Valor por defecto           | Contexto  | Múltiple | Descripción                                                                             |
    | -------------------------- | --------------------------- | --------- | -------- | --------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                        | multisite | no       | **Habilitar Antibot:** Establezca en `mcaptcha` para habilitar el desafío mCaptcha.     |
    | `ANTIBOT_MCAPTCHA_SITEKEY` |                             | multisite | no       | **Clave del sitio de mCaptcha:** Su clave de sitio de mCaptcha (obtenerla de mCaptcha). |
    | `ANTIBOT_MCAPTCHA_SECRET`  |                             | multisite | no       | **Clave secreta de mCaptcha:** Su clave secreta de mCaptcha (obtenerla de mCaptcha).    |
    | `ANTIBOT_MCAPTCHA_URL`     | `https://demo.mcaptcha.org` | multisite | no       | **Dominio de mCaptcha:** El dominio a utilizar para el desafío mCaptcha.                |

    Consulte los [Ajustes comunes](#configuraciones-comunes) para opciones de configuración adicionales.

=== "Cap.js"

    [Cap.js](https://capjs.js.org/) es un CAPTCHA de prueba de trabajo autoalojado, de código abierto y respetuoso con la privacidad. En lugar de delegar la verificación en un servicio de terceros, usted ejecuta el servidor Cap.js y BunkerWeb verifica los tokens contra ese servidor.

    Use la URL frontend para el endpoint visible desde el navegador que sirve el widget. Si BunkerWeb puede llegar al servidor Cap.js mediante una dirección interna, establezca la URL backend en ese endpoint interno; de lo contrario, déjela vacía y BunkerWeb usará la URL frontend para `/siteverify`.

    **Ajustes de configuración:**

    | Configuración                | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                                                       |
    | ---------------------------- | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                | `no`              | multisite | no       | **Habilitar Antibot:** Establezca en `capjs` para habilitar el desafío de Cap.js.                                                  |
    | `ANTIBOT_CAPJS_FRONTEND_URL` |                   | multisite | no       | **URL frontend de Cap.js:** URL visible para el navegador del servidor Cap.js que sirve el widget.                                 |
    | `ANTIBOT_CAPJS_BACKEND_URL`  |                   | multisite | no       | **URL backend de Cap.js:** URL interna opcional que BunkerWeb usa para `/siteverify`; si está vacía, usa la URL frontend.          |
    | `ANTIBOT_CAPJS_SITEKEY`      |                   | multisite | no       | **Clave del sitio de Cap.js:** La clave de sitio para el desafío de Cap.js.                                                        |
    | `ANTIBOT_CAPJS_SECRET`       |                   | multisite | no       | **Clave secreta de Cap.js:** La clave secreta que BunkerWeb usa para verificar los tokens de Cap.js.                               |

    !!! note "Requisitos operativos"
        - Use HTTPS para `ANTIBOT_CAPJS_FRONTEND_URL` en producción. El worker del navegador requiere `crypto.subtle` en un contexto seguro, y HTTPS evita cambios MITM en el widget.
        - Configure CORS en la clave de sitio de Cap.js para permitir el origen protegido.
        - Defina `ANTIBOT_CAPJS_FRONTEND_URL` y `ANTIBOT_CAPJS_BACKEND_URL` solo como orígenes: esquema, host y puerto opcional, sin ruta.
        - Use el widget de Cap.js **0.1.48 o posterior**. BunkerWeb sirve una CSP estricta basada en nonce; los widgets anteriores rompen los desafíos de instrumentación porque el `<script>` inline del iframe `srcdoc` aislado no propaga el nonce. Si autoaloja `tiago2/cap`, fije una etiqueta reciente (p. ej. `tiago2/cap:3.1.2` o posterior) o establezca `WIDGET_VERSION` en `0.1.48` o posterior.
        - Los **desafíos de instrumentación** de Cap.js (activados por defecto) ejecutan JavaScript proporcionado por el servidor mediante `eval`, que un nonce no puede autorizar. BunkerWeb ejecuta el widget en un iframe aislado del mismo origen que incluye el `'unsafe-eval'` necesario, de modo que la página de desafío principal mantiene una CSP estricta y sin `eval` — sin configuración necesaria.

    Consulte los [Ajustes comunes](#configuraciones-comunes) para opciones de configuración adicionales.

=== "ALTCHA"

    ALTCHA añade un desafío de prueba de trabajo. Aloje el widget y el endpoint de desafíos en un origen HTTPS propio, como `https://altcha.example.com`, y ejecute un verificador bajo su control. Sirva `dist/altcha.js` del [paquete npm oficial `altcha@2.2.4`](https://www.npmjs.com/package/altcha/v/2.2.4) sin modificar, como módulo de JavaScript en `/assets/altcha.min.js`. El marco comprueba su integridad. Sirva los desafíos SHA v1 estándar en `GET /v1/challenge?apiKey=<sitekey>` y omita las opciones de `X-Altcha-Config`. Autorice el origen HTTPS del sitio protegido en la política CORS tanto del módulo como del endpoint de desafíos. Excluya los desafíos y sus páginas de las cachés compartidas del proxy inverso o CDN.

    Use un nombre de host DNS para el origen HTTPS del navegador y para cada verificador HTTPS. Deje `ANTIBOT_ALTCHA_BACKEND_URL` vacía para usar el frontend para la verificación. Un verificador HTTP privado puede usar una dirección IP.

    | Configuración                 | Valor por defecto | Contexto  | Múltiple | Descripción                                                           |
    | ----------------------------- | ----------------- | --------- | -------- | --------------------------------------------------------------------- |
    | `USE_ANTIBOT`                 | `no`              | multisite | no       | Seleccione `altcha` para activar este desafío.                        |
    | `ANTIBOT_ALTCHA_FRONTEND_URL` |                   | multisite | no       | Origen HTTPS del widget y del endpoint de desafíos.                   |
    | `ANTIBOT_ALTCHA_BACKEND_URL`  |                   | multisite | no       | Origen interno del verificador. Si está vacío, usa el origen público. |
    | `ANTIBOT_ALTCHA_SITEKEY`      |                   | multisite | no       | Clave de sitio pública que se envía al endpoint de desafíos.          |
    | `ANTIBOT_ALTCHA_SECRET`       |                   | multisite | no       | Secreto del servidor obligatorio para solicitar la verificación.      |

    Use orígenes para ambas URL. Cada origen consta de un esquema, un host y un puerto opcional. Reserve el endpoint de verificación para BunkerWeb, incluso si comparte el origen público. El widget se ejecuta en un marco aislado en el sitio protegido.

    El formulario envía `altcha` y `next` a BunkerWeb. BunkerWeb realiza `POST /v1/verify/signature` con los campos JSON `"payload"` (el valor de `altcha` del formulario) y `"secret"`. Solo acepta HTTP 200 con un objeto JSON que contenga `"verified": true` y una cadena `"apiKey"` igual a la clave de sitio configurada. El verificador debe validar la prueba y su vínculo con el sitio, comprobar la caducidad y consumir cada prueba una sola vez de forma atómica entre todas sus réplicas.

    El widget y el SDK de código abierto de ALTCHA son gratuitos y se pueden usar con un verificador propio que implemente este contrato v1. Sentinel es un producto de pago aparte que se aloja en infraestructura propia. Compruebe que la versión exacta de Sentinel cumple el contrato antes de desplegarla. [Licencias y comparación de productos de ALTCHA](https://altcha.org/docs/open-source-vs-paid/)

    **Helm con Ingress de Kubernetes**

    Para un servicio `app.example.com` que BunkerWeb ya haya detectado, configure primero el secreto. En el espacio de nombres del scheduler, cree un Secret llamado `altcha-app` con la clave `secret`. Haga referencia a él en estos valores de Helm. El prefijo `app.example.com_` limita el ajuste a ese servicio.

    ```yaml
    scheduler:
      extraEnvs:
        - name: app.example.com_ANTIBOT_ALTCHA_SECRET
          valueFrom:
            secretKeyRef:
              name: altcha-app
              key: secret
    ```

    Añada estas anotaciones al Ingress existente. Asigne a cada servicio su propia clave de sitio y el secreto correspondiente. Defina aquí los orígenes y la clave de sitio. El secreto se mantiene en la referencia anterior.

    ```yaml
    metadata:
      annotations:
        bunkerweb.io/USE_ANTIBOT: "altcha"
        bunkerweb.io/ANTIBOT_ALTCHA_FRONTEND_URL: "https://altcha.example.com"
        bunkerweb.io/ANTIBOT_ALTCHA_BACKEND_URL: "https://altcha-verifier.example.com"
        bunkerweb.io/ANTIBOT_ALTCHA_SITEKEY: "app-site-key"
    ```

    Para revertir el cambio, restaure el valor anterior de `USE_ANTIBOT` y sus ajustes en el Ingress. Espere a que BunkerWeb aplique el cambio y compruebe un desafío con el proveedor anterior. Luego elimine los ajustes de ALTCHA sin uso y la referencia al Secret.

### Configuraciones de ejemplo

=== "Desafío de Cookie"

    Configuración de ejemplo para habilitar el desafío de Cookie:

    ```yaml
    USE_ANTIBOT: "cookie"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Desafío de JavaScript"

    Configuración de ejemplo para habilitar el desafío de JavaScript:

    ```yaml
    USE_ANTIBOT: "javascript"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Desafío de Captcha"

    Configuración de ejemplo para habilitar el desafío de Captcha:

    ```yaml
    USE_ANTIBOT: "captcha"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ANTIBOT_CAPTCHA_ALPHABET: "23456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ```

    Nota: El ejemplo anterior utiliza los números del 2 al 9 y todas las letras, que son los caracteres más utilizados para los desafíos CAPTCHA. Puede personalizar el alfabeto para incluir caracteres especiales según sea necesario.

=== "reCAPTCHA Clásico"

    Configuración de ejemplo para el reCAPTCHA clásico (claves de sitio/secretas):

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "yes"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "reCAPTCHA (nuevo)"

    Configuración de ejemplo para el nuevo reCAPTCHA basado en Google Cloud (ID del proyecto + clave de API):

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "no"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_PROJECT_ID: "your-gcp-project-id"
    ANTIBOT_RECAPTCHA_API_KEY: "your-gcp-api-key"
    # Huellas dactilares opcionales para mejorar las evaluaciones de Enterprise
    # ANTIBOT_RECAPTCHA_JA3: "<ja3-fingerprint>"
    # ANTIBOT_RECAPTCHA_JA4: "<ja4-fingerprint>"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Desafío de hCaptcha"

    Configuración de ejemplo para habilitar el desafío de hCaptcha:

    ```yaml
    USE_ANTIBOT: "hcaptcha"
    ANTIBOT_HCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_HCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Desafío de Turnstile"

    Configuración de ejemplo para habilitar el desafío de Turnstile:

    ```yaml
    USE_ANTIBOT: "turnstile"
    ANTIBOT_TURNSTILE_SITEKEY: "your-site-key"
    ANTIBOT_TURNSTILE_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Desafío de mCaptcha"

    Configuración de ejemplo para habilitar el desafío de mCaptcha:

    ```yaml
    USE_ANTIBOT: "mcaptcha"
    ANTIBOT_MCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_MCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_MCAPTCHA_URL: "https://demo.mcaptcha.org"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Desafío de Cap.js"

    Configuración de ejemplo para habilitar el desafío de Cap.js:

    ```yaml
    USE_ANTIBOT: "capjs"
    ANTIBOT_CAPJS_FRONTEND_URL: "https://cap.example.com"
    ANTIBOT_CAPJS_BACKEND_URL: "http://cap-server:3000"
    ANTIBOT_CAPJS_SITEKEY: "your-site-key"
    ANTIBOT_CAPJS_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```
