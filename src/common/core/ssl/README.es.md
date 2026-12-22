El complemento SSL proporciona capacidades robustas de cifrado SSL/TLS para sus sitios web protegidos por BunkerWeb. Este componente principal permite conexiones HTTPS seguras al configurar y optimizar protocolos criptográficos, cifrados y ajustes de seguridad relacionados para proteger los datos en tránsito entre los clientes y sus servicios web.

**Cómo funciona:**

1.  Cuando un cliente inicia una conexión HTTPS a su sitio web, BunkerWeb gestiona el handshake SSL/TLS utilizando su configuración.
2.  El complemento impone protocolos de cifrado modernos y conjuntos de cifrado sólidos, al tiempo que deshabilita las opciones vulnerables conocidas.
3.  Los parámetros de sesión SSL optimizados mejoran el rendimiento de la conexión sin sacrificar la seguridad.
4.  La presentación de certificados se configura de acuerdo con las mejores prácticas para garantizar la compatibilidad y la seguridad.

!!! success "Beneficios de Seguridad"
    - **Protección de Datos:** Cifra los datos en tránsito, previniendo la interceptación y los ataques de intermediario (man-in-the-middle).
    - **Autenticación:** Verifica la identidad de su servidor a los clientes.
    - **Integridad:** Asegura que los datos no han sido manipulados durante la transmisión.
    - **Estándares Modernos:** Configurado para cumplir con las mejores prácticas y los estándares de seguridad de la industria.

### Cómo usar

Siga estos pasos para configurar y usar la función SSL:

1.  **Configure los protocolos:** Elija qué versiones de protocolo SSL/TLS admitir utilizando el ajuste `SSL_PROTOCOLS`.
2.  **Seleccione los conjuntos de cifrado:** Especifique la fuerza del cifrado utilizando el ajuste `SSL_CIPHERS_LEVEL` o proporcione cifrados personalizados con `SSL_CIPHERS_CUSTOM`.
3.  **Configure la redirección de HTTP a HTTPS:** Configure la redirección automática utilizando los ajustes `AUTO_REDIRECT_HTTP_TO_HTTPS` o `REDIRECT_HTTP_TO_HTTPS`.

### Ajustes de Configuración

| Ajuste                        | Valor por defecto | Contexto  | Múltiple | Descripción                                                                                                                                         |
| ----------------------------- | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `REDIRECT_HTTP_TO_HTTPS`      | `no`              | multisite | no       | **Redirigir HTTP a HTTPS:** Cuando se establece en `yes`, todas las solicitudes HTTP se redirigen a HTTPS.                                          |
| `AUTO_REDIRECT_HTTP_TO_HTTPS` | `yes`             | multisite | no       | **Redirección Automática de HTTP a HTTPS:** Cuando se establece en `yes`, redirige automáticamente de HTTP a HTTPS si se detecta HTTPS.             |
| `SSL_PROTOCOLS`               | `TLSv1.2 TLSv1.3` | multisite | no       | **Protocolos SSL:** Lista de protocolos SSL/TLS a admitir, separados por espacios.                                                                  |
| `SSL_CIPHERS_LEVEL`           | `modern`          | multisite | no       | **Nivel de Cifrados SSL:** Nivel de seguridad preestablecido para los conjuntos de cifrado (`modern`, `intermediate` o `old`).                      |
| `SSL_CIPHERS_CUSTOM`          |                   | multisite | no       | **Cifrados SSL Personalizados:** Lista de conjuntos de cifrado separados por dos puntos para usar en las conexiones SSL/TLS (sobrescribe el nivel). |
| `SSL_ECDH_CURVE`              | `auto`            | multisite | no       | **Curvas ECDH SSL:** Lista separada por `:` de curvas ECDH (grupos TLS) o `auto` para selección inteligente (PQC con OpenSSL 3.5+).                 |
| `SSL_SESSION_CACHE_SIZE`      | `10m`             | multisite | no       | **Tamaño de Caché de Sesión SSL:** Tamaño de la caché de sesión SSL (ej., `10m`, `512k`). Establecer a `off` o `none` para desactivar.              |

!!! tip "Pruebas de SSL Labs"
    Después de configurar sus ajustes de SSL, utilice la [Prueba de Servidor de SSL Labs de Qualys](https://www.ssllabs.com/ssltest/) para verificar su configuración y buscar posibles problemas de seguridad. Una configuración de SSL adecuada de BunkerWeb debería obtener una calificación A+.

!!! warning "Selección de Protocolo"
    El soporte para protocolos más antiguos como SSLv3, TLSv1.0 y TLSv1.1 está deshabilitado intencionadamente por defecto debido a vulnerabilidades conocidas. Solo habilite estos protocolos si es absolutamente necesario para admitir clientes heredados y comprende las implicaciones de seguridad de hacerlo.

### Intercambio de claves poscuántico

Con el valor predeterminado `SSL_ECDH_CURVE=auto`, BunkerWeb ofrece el grupo híbrido `X25519MLKEM768` (X25519 más ML-KEM-768) antes que los grupos clásicos, siempre que el OpenSSL que genera la configuración lo acepte. Un intercambio híbrido conserva la protección de X25519 y añade una parte poscuántica, de modo que el tráfico grabado sigue protegido frente a un futuro ordenador cuántico. Solo se negocia con TLS 1.3 y solo con clientes que lo ofrecen; el resto de clientes recurre a un grupo clásico.

Cómo elige `auto`:

- Al generar la configuración, BunkerWeb pregunta al OpenSSL local, con la misma llamada que usa NGINX para aplicar `ssl_ecdh_curve`, cuáles de `X25519MLKEM768`, `X25519`, `prime256v1`, `secp384r1`, `secp521r1` y `X448` acepta, y escribe los grupos aceptados en ese orden. Un OpenSSL en modo FIPS que rechaza X25519 y X448 acaba con los grupos NIST únicamente.
- Si no se acepta ningún grupo, se escribe `prime256v1:secp384r1` y se registra una advertencia.
- Cualquier valor distinto de `auto` se escribe sin cambios.

La comprobación se ejecuta en el host que genera la configuración (el scheduler), no en el host que sirve el tráfico, y el valor generado se envía a todas las instancias. En las imágenes Docker ambos usan OpenSSL 3.5. Con los paquetes Linux, un scheduler en una distribución más reciente puede generar un grupo que una instancia en una distribución más antigua no conoce, y NGINX rechaza entonces la configuración. Mantenga el scheduler y sus instancias en la misma generación de OpenSSL, o defina `SSL_ECDH_CURVE` usted mismo.

| Destino | OpenSSL | `X25519MLKEM768` ofrecido por `auto` |
| --- | --- | --- |
| Imágenes BunkerWeb, scheduler y all-in-one (base Debian 13) | 3.5.x | Sí |
| Debian 13 | 3.5.x | Sí |
| Debian 12 | 3.0.x | No |
| Ubuntu 26.04 | 3.5.x | Sí |
| Ubuntu 24.04 | 3.0.x | No |
| Ubuntu 22.04 | 3.0.x | No |
| Fedora 44 | 3.5.x | Sí |
| RHEL 10 | 3.5.x | Sí |
| RHEL 9 | 3.5.x | Comprobar |
| RHEL 8 | 1.1.1 | No |

RHEL 9 incluye OpenSSL 3.5 desde la 9.7, pero Red Hat mantiene los grupos híbridos como opcionales en la política criptográfica del sistema (`update-crypto-policies --set DEFAULT:PQ`). Compruebe el grupo negociado como se muestra más abajo. Los paquetes Linux usan el OpenSSL del host.

!!! warning "Fijar un valor elimina el grupo híbrido"
    Un valor como `SSL_ECDH_CURVE=X25519:prime256v1:secp384r1`, habitual en las guías de endurecimiento, se escribe tal cual, así que `X25519MLKEM768` deja de ofrecerse. Para fijar su propia lista y conservar el grupo híbrido, empiécela con `X25519MLKEM768`, solo en hosts cuyo OpenSSL lo acepte.

Para comprobar qué negocia un servidor, ejecute esto desde una máquina con OpenSSL 3.5 o posterior. La línea `Negotiated TLS1.3 group: X25519MLKEM768` confirma el intercambio híbrido:

```bash
openssl s_client -connect example.com:443 -tls1_3 -groups X25519MLKEM768 </dev/null 2>&1 | grep 'Negotiated TLS1.3 group'
```

### Configuraciones de Ejemplo

=== "Seguridad Moderna (Predeterminada)"

    La configuración predeterminada que proporciona una seguridad sólida mientras mantiene la compatibilidad con los navegadores modernos:

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "Máxima Seguridad"

    Configuración enfocada en la máxima seguridad, potencialmente con compatibilidad reducida para clientes más antiguos:

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "yes"
    ```

=== "Compatibilidad Heredada"

    Configuración con mayor compatibilidad para clientes más antiguos (úsela solo si es necesario):

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "old"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "Cifrados Personalizados"

    Configuración que utiliza una especificación de cifrado personalizada:

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_CUSTOM: "ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    ```
