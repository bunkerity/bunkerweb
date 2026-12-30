# Plugins

BunkerWeb viene con un sistema de plugins que permite añadir fácilmente nuevas características. Una vez que un plugin está instalado, puedes gestionarlo usando configuraciones adicionales definidas por el plugin.

## Plugins oficiales

Aquí está la lista de plugins "oficiales" que mantenemos (consulta el repositorio [bunkerweb-plugins](https://github.com/bunkerity/bunkerweb-plugins) para más información):

| Nombre | Versión | Descripción | Enlace |
| :---: | :---: | :--- | :---: |
| **Authentik** | 1.13 | Proteja sus servicios web con la autenticación delegada de Authentik (auth_request) para el inicio de sesión único (SSO). | [bunkerweb-plugins/authentik](https://github.com/bunkerity/bunkerweb-plugins/tree/main/authentik) |
| **ClamAV** | 1.13 | Escanea automáticamente los archivos subidos con el motor antivirus ClamAV y deniega la solicitud cuando un archivo es detectado como malicioso. | [bunkerweb-plugins/clamav](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) |
| **Cloudflare** | 1.13 | Configure las IP de confianza de Cloudflare, gestione los certificados Origin CA y sincronice los baneos de BunkerWeb con una lista de IP de Cloudflare. | [bunkerweb-plugins/cloudflare](https://github.com/bunkerity/bunkerweb-plugins/tree/main/cloudflare) |
| **Coraza** | 1.13 | Inspecciona las solicitudes usando el WAF de Coraza (alternativa a ModSecurity). | [bunkerweb-plugins/coraza](https://github.com/bunkerity/bunkerweb-plugins/tree/main/coraza) |
| **Discord** | 1.13 | Envía notificaciones de seguridad a un canal de Discord usando un Webhook. | [bunkerweb-plugins/discord](https://github.com/bunkerity/bunkerweb-plugins/tree/main/discord) |
| **Matrix** | 1.13 | Envía notificaciones de seguridad a una sala de Matrix usando la API de Matrix. | [bunkerweb-plugins/matrix](https://github.com/bunkerity/bunkerweb-plugins/tree/main/matrix) |
| **open-appsec** | 1.13 | Inspecciona las solicitudes con el WAF de aprendizaje automático open-appsec mediante un agente sidecar y deniega lo que este bloquea. | [bunkerweb-plugins/openappsec](https://github.com/bunkerity/bunkerweb-plugins/tree/main/openappsec) |
| **SentinelOne** | 1.13 | Comprueba los hashes de los archivos subidos y las IP de los clientes con la API de SentinelOne y deniega las solicitudes según la reputación del hash o los indicadores de inteligencia de amenazas. | [bunkerweb-plugins/sentinelone](https://github.com/bunkerity/bunkerweb-plugins/tree/main/sentinelone) |
| **Slack** | 1.13 | Envía notificaciones de seguridad a un canal de Slack usando un Webhook. | [bunkerweb-plugins/slack](https://github.com/bunkerity/bunkerweb-plugins/tree/main/slack) |
| **SysWarden** | 1.13 | Sincroniza los baneos de BunkerWeb con SysWarden para el bloqueo con nftables a nivel de kernel e importa las listas de bloqueo y las listas blancas de SysWarden. | [bunkerweb-plugins/syswarden](https://github.com/bunkerity/bunkerweb-plugins/tree/main/syswarden) |
| **VirusTotal** | 1.13 | Comprueba los hashes de los archivos subidos y las IP de los clientes con la API de VirusTotal y deniega las solicitudes cuando se superan los umbrales de reputación configurados. | [bunkerweb-plugins/virustotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal) |
| **WebHook** | 1.13 | Envía notificaciones de seguridad a un punto final HTTP personalizado usando un Webhook. | [bunkerweb-plugins/webhook](https://github.com/bunkerity/bunkerweb-plugins/tree/main/webhook) |

## Gestión desde la UI web y catálogo comunitario

La página **Plugins** separa la instalación de la activación:

- Los plugins externos, de UI y PRO pueden activarse o desactivarse sin eliminar su paquete almacenado. El programador omite los plugins desactivados de los directorios de plugins materializados y los restaura desde la base de datos cuando vuelves a activarlos.
- Los plugins principales forman parte de la imagen de BunkerWeb y no pueden desactivarse en la capa de instalación. Usa los ajustes globales del plugin cuando exponga un interruptor de activación.
- Un plugin puede incluir `icon.svg`, `icon.png`, `logo.svg` o `logo.png` en la raíz de su carpeta. BunkerWeb detecta estos nombres en ese orden y sirve como máximo 512 KiB a través del endpoint de icono autenticado. La UI web recurre a un icono integrado cuando no existe ningún archivo compatible.

El catálogo comunitario lista los últimos lanzamientos de dos repositorios fijos de GitHub: [`bunkerity/bunkerweb-plugins`](https://github.com/bunkerity/bunkerweb-plugins) y [`bunkerity/bunkerweb-templates`](https://github.com/bunkerity/bunkerweb-templates). Los propios repositorios son el catálogo. No existe un manifiesto ni un productor separado. BunkerWeb lee el `plugin.json` o `template.json` de cada elemento desde el archivo del release, aplica la comprobación de compatibilidad del plugin e instala solo el elemento seleccionado a través de la ruta de subida existente.

Una versión de plugin sin entrada de compatibilidad para su propia línea, o cuya versión más reciente listada es anterior a la versión de BunkerWeb realmente en ejecución, sigue siendo instalable — este es el caso habitual justo después de una nueva versión de BunkerWeb, antes de que el repositorio del plugin haya publicado una entrada correspondiente. Una versión inferior a todas las listadas sigue siendo rechazada, al igual que un intento de instalación cuando la versión de BunkerWeb en ejecución no puede analizarse en sí misma.

Un plugin ya instalado desde el catálogo muestra una acción **Actualizar** en cuanto se lista una versión más reciente, y una acción **Eliminar**. Actualizar reemplaza el plugin instalado — incluso uno subido manualmente — por la versión del catálogo, y descarta los ajustes que el nuevo `plugin.json` ya no declara. Un plugin instalado de otra forma (un plugin principal o PRO, o una subida externa manual que comparte el mismo id) no es tocado por el catálogo; actualízalo o elimínalo desde donde realmente se instaló. Las plantillas se comportan igual en la página **Plantillas**, con una acción **Actualizar** que previsualiza lo que cambió — ajustes, pasos y configuraciones — antes de aplicarlo.

Establece la variable de entorno de la UI web `USE_PLUGIN_CATALOG=no` para deshabilitar las solicitudes al catálogo, ocultar ambas secciones del catálogo y rechazar las instalaciones desde el catálogo. `off`, `false` y `0` también lo deshabilitan. Este interruptor no elimina nada ya instalado. Un listado en caché de más de 24 horas sigue siendo visible pero no puede instalar nada hasta que una actualización tenga éxito.

!!! warning "Modelo de confianza del catálogo"
    HTTPS hacia GitHub y una lista blanca exacta de repositorios protegen la ruta de descarga. En el momento de la actualización, BunkerWeb registra el digest SHA-256 del archivo del release; en el momento de la instalación, vuelve a obtener la etiqueta fijada y rechaza el elemento si el digest ha cambiado. Esta comprobación demuestra que los bytes instalados coinciden con los bytes que se listaron. No demuestra quién los creó. El acceso de escritura a los dos repositorios `bunkerity` es la raíz de confianza, y un publicador de repositorio hostil sigue siendo de confianza. La firma Ed25519 se ha aplazado deliberadamente.

## Cómo usar un plugin

### Automático

Si quieres instalar rápidamente plugins externos, puedes usar la configuración `EXTERNAL_PLUGIN_URLS`. Acepta una lista de URLs separadas por espacios, cada una apuntando a un archivo comprimido (formato zip) que contiene uno o más plugins.

Puedes usar el siguiente valor si quieres instalar automáticamente los plugins oficiales: `EXTERNAL_PLUGIN_URLS=https://github.com/bunkerity/bunkerweb-plugins/archive/refs/tags/v1.13.zip`

Cada URL puede ser `https://`, `file:///` para un archivo ya presente en el sistema de archivos del programador (instalaciones air-gapped), o simplemente `http://`. El simple `http://` está obsoleto: registra una advertencia y se rechazará en BunkerWeb 1.7.0. Una descarga está limitada a 50 MiB. Para fijar una URL a un contenido conocido, añade el digest SHA-256 del archivo como fragmento:

```
EXTERNAL_PLUGIN_URLS=https://github.com/bunkerity/bunkerweb-plugins/archive/refs/tags/v1.13.zip#sha256=<64 hexadecimal digits>
```

El fragmento nunca se envía al servidor. Si los bytes descargados no coinciden con el digest, no se instala nada desde esa URL y el trabajo falla. Calcula el digest con `sha256sum` sobre una copia de confianza.

Eliminar una URL de `EXTERNAL_PLUGIN_URLS` no desinstala sus plugins. Elimínalos desde la página **Plugins** o con `DELETE /plugins/{id}` en la API.

Las plantillas de servicio usan el mismo mecanismo, con `EXTERNAL_TEMPLATE_URLS`. Cada URL es una plantilla: un paquete JSON `bunkerweb-template/1` (el formato que exporta la página **Plantillas**), o un `.zip` o `.tar.gz` que contiene `<id>/template.json` y su carpeta `<id>/configs/`, que es la estructura del repositorio [`bunkerity/bunkerweb-templates`](https://github.com/bunkerity/bunkerweb-templates). Las reglas son más estrictas que para los plugins:

- solo se aceptan `https://` y `file:///`, nunca `http://` simple;
- una descarga está limitada a 1 MiB, y el anclaje `#sha256=` funciona de la misma manera;
- una plantilla que hace referencia a un ajuste que esta versión de BunkerWeb no tiene es rechazada por completo;
- las plantillas instaladas de esta forma son de solo lectura en la UI web, y el trabajo nunca sobrescribe una plantilla creada en la UI web, a través de la API, o por un plugin;
- eliminar una URL borra su plantilla, a menos que un servicio o los ajustes globales aún la usen. En ese caso, la plantilla se conserva, se registra una advertencia, y se elimina en cuanto nada la use;
- si alguna URL falla al descargarse durante una ejecución, no se elimina ninguna plantilla durante esa ejecución.

### Manual

El primer paso es instalar el plugin colocando sus archivos dentro de la carpeta de datos `plugins` correspondiente. El procedimiento depende de tu integración:

!!! warning "Instala un plugin manual antes de que arranque el scheduler"
    Un directorio de plugin copiado en `/data/plugins` (`/etc/bunkerweb/plugins` en Linux) mientras el scheduler está en ejecución se conserva, pero no se instala hasta que el scheduler vuelve a arrancar: la carpeta se analiza al arrancar. Para usar un plugin de inmediato, instálalo mediante la interfaz web o la API. En Linux y en la imagen todo en uno, no modifiques a mano la carpeta de un plugin instalado mientras el scheduler está en ejecución: el plugin almacenado puede sustituirla. Solo se mueve una copia a `/var/lib/bunkerweb/replaced-plugins` cuando es el worker quien hace la sustitución, no cuando la hace el scheduler, por ejemplo después de instalar o actualizar otro plugin.

!!! info "Los plugins manuales no válidos se omiten, no se eliminan"
    Un plugin manual cuyo `plugin.json` no se puede leer o no supera la validación no se instala: el scheduler registra el motivo, deja los archivos intactos en el disco y sigue funcionando. Un plugin que declara una clave de ajuste, o un `id` de ajuste, que ya usa un plugin del núcleo o un plugin ya registrado se rechaza de la misma manera, y el mensaje nombra ambos plugins; un plugin registrado conserva siempre sus ajustes. Corrija el problema indicado: el plugin se vuelve a comprobar la próxima vez que el scheduler examine la carpeta de plugins.

=== "Docker"

    Cuando se utiliza la [integración de Docker](integrations.md#docker), los plugins deben colocarse en el volumen montado en `/data/plugins` en el contenedor del programador.

    Lo primero que hay que hacer es crear la carpeta de plugins:

    ```shell
    mkdir -p ./bw-data/plugins
    ```

    Luego, puedes colocar los plugins de tu elección en esa carpeta:

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* ./bw-data/plugins
    ```

    ??? warning "Usar una carpeta local para datos persistentes"
        El programador se ejecuta como un **usuario sin privilegios con UID 101 y GID 101** dentro del contenedor. La razón detrás de esto es la seguridad: en caso de que se explote una vulnerabilidad, el atacante no tendrá privilegios completos de root (UID/GID 0).
        Pero hay una desventaja: si usas una **carpeta local para los datos persistentes**, necesitarás **establecer los permisos correctos** para que el usuario sin privilegios pueda escribir datos en ella. Algo como esto debería funcionar:

        ```shell
        mkdir bw-data && \
        chown root:101 bw-data && \
        chmod 770 bw-data
        ```

        Alternativamente, si la carpeta ya existe:

        ```shell
        chown -R root:101 bw-data && \
        chmod -R 770 bw-data
        ```

        Si estás utilizando [Docker en modo sin raíz](https://docs.docker.com/engine/security/rootless) o [podman](https://podman.io/), los UID y GID en el contenedor se mapearán a diferentes en el host. Primero necesitarás verificar tu subuid y subgid iniciales:

        ```shell
        grep ^$(whoami): /etc/subuid && \
        grep ^$(whoami): /etc/subgid
        ```

        Por ejemplo, si tienes un valor de **100000**, el UID/GID mapeado será **100100** (100000 + 100):

        ```shell
        mkdir bw-data && \
        sudo chgrp 100100 bw-data && \
        chmod 770 bw-data
        ```

        O si la carpeta ya existe:

        ```shell
        sudo chgrp -R 100100 bw-data && \
        chmod -R 770 bw-data
        ```

    Luego puedes montar el volumen al iniciar tu pila de Docker:

    ```yaml
    services:
    ...
      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        volumes:
          - ./bw-data:/data
    ...
    ```

=== "Docker autoconf"

    Cuando se utiliza la [integración de Docker autoconf](integrations.md#docker-autoconf), los plugins deben colocarse en el volumen montado en `/data/plugins` en el contenedor del programador.


    Lo primero que hay que hacer es crear la carpeta de plugins:

    ```shell
    mkdir -p ./bw-data/plugins
    ```

    Luego, puedes colocar los plugins de tu elección en esa carpeta:

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* ./bw-data/plugins
    ```

    Debido a que el programador se ejecuta como un usuario sin privilegios con UID y GID 101, necesitarás editar los permisos:

    ```shell
    chown -R 101:101 ./bw-data
    ```

    Luego puedes montar el volumen al iniciar tu pila de Docker:

    ```yaml
    services:
    ...
      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        volumes:
          - ./bw-data:/data
    ...
    ```

=== "Swarm"

    Cuando se utiliza la [integración de Swarm](integrations.md#swarm), los plugins deben colocarse en el volumen montado en `/data/plugins` en el contenedor del programador.

    !!! info "Volumen de Swarm"
        La configuración de un volumen de Swarm que persistirá cuando el servicio del programador se ejecute en diferentes nodos no se cubre en esta documentación. Asumiremos que tienes una carpeta compartida montada en `/shared` en todos los nodos.

    Lo primero que hay que hacer es crear la carpeta de plugins:

    ```shell
    mkdir -p /shared/bw-plugins
    ```

    Luego, puedes colocar los plugins de tu elección en esa carpeta:

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* /shared/bw-plugins
    ```

    Debido a que el programador se ejecuta como un usuario sin privilegios con UID y GID 101, necesitarás editar los permisos:

    ```shell
    chown -R 101:101 /shared/bw-plugins
    ```

    Luego puedes montar el volumen al iniciar tu pila de Swarm:

    ```yaml
    services:
    ...
      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        volumes:
          - /shared/bw-plugins:/data/plugins
    ...
    ```

=== "Kubernetes"

    Cuando se utiliza la [integración de Kubernetes](integrations.md#kubernetes), los plugins deben colocarse en el volumen montado en `/data/plugins` en el contenedor del programador.

    Lo primero que hay que hacer es declarar una [PersistentVolumeClaim](https://kubernetes.io/docs/concepts/storage/persistent-volumes/) que contendrá los datos de nuestros plugins:

    ```yaml
    apiVersion: v1
    kind: PersistentVolumeClaim
    metadata:
      name: pvc-bunkerweb-plugins
    spec:
      accessModes:
        - ReadWriteOnce
    resources:
      requests:
        storage: 5Gi
    ```

    Ahora puedes añadir el montaje del volumen y un contenedor de inicialización para aprovisionar automáticamente el volumen:

    ```yaml
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: bunkerweb-scheduler
    spec:
      replicas: 1
      strategy:
        type: Recreate
      selector:
        matchLabels:
          app: bunkerweb-scheduler
      template:
        metadata:
          labels:
            app: bunkerweb-scheduler
        spec:
          serviceAccountName: sa-bunkerweb
          containers:
            - name: bunkerweb-scheduler
              image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
              imagePullPolicy: Always
              env:
                - name: KUBERNETES_MODE
                  value: "yes"
                - name: "DATABASE_URI"
                  value: "mariadb+pymysql://bunkerweb:changeme@svc-bunkerweb-db:3306/db"
                - name: API_URL
                  value: "http://svc-bunkerweb-api.default.svc.cluster.local:8888"
                - name: API_TOKEN
                  # Sustitúyalo por su propio secreto, el mismo para la API, el worker y todos los clientes
                  value: "changeme"
                - name: CELERY_BROKER_URL
                  value: "redis://svc-bunkerweb-jobs-broker.default.svc.cluster.local:6379/0"
              volumeMounts:
                - mountPath: "/data/plugins"
                  name: vol-plugins
          initContainers:
            - name: bunkerweb-scheduler-init
              image: alpine/git
              command: ["/bin/sh", "-c"]
              args: ["git clone https://github.com/bunkerity/bunkerweb-plugins /data/plugins && chown -R 101:101 /data/plugins"]
              volumeMounts:
                - mountPath: "/data/plugins"
                  name: vol-plugins
          volumes:
            - name: vol-plugins
              persistentVolumeClaim:
                claimName: pvc-bunkerweb-plugins
    ```

=== "Linux"

    Cuando se utiliza la [integración de Linux](integrations.md#linux), los plugins deben escribirse en la carpeta `/etc/bunkerweb/plugins`:

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* /etc/bunkerweb/plugins && \
    chown -R nginx:nginx /etc/bunkerweb/plugins
    ```

## Escribir un plugin

### Estructura

!!! tip "Plugins existentes"

    Si la documentación no es suficiente, puedes echar un vistazo al código fuente existente de los [plugins oficiales](https://github.com/bunkerity/bunkerweb-plugins) y los [plugins del núcleo](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/src/common/core) (ya incluidos en BunkerWeb, pero técnicamente son plugins).

Así es como se ve la estructura de un plugin:
```
plugin /
    confs / conf_type / conf_name.conf
    ui / actions.py
         hooks.py
         template.html
         blueprints / <blueprint_file(s)>
              templates / <blueprint_template(s)>
    jobs / my-job.py
    bwcli / my-command.py
    templates / my-template.json
          my-template / configs / conf_type / conf_name.conf
    plugin.lua
    plugin.json
```

- **conf_name.conf**: Añade [configuraciones personalizadas de NGINX](advanced.md#custom-configurations) (como plantillas de Jinja2).

- **actions.py**: Script para ejecutar en el servidor Flask. Este script se ejecuta en un contexto de Flask, dándote acceso a librerías y utilidades como `jinja2` y `requests`.

- **hooks.py**: Archivo Python personalizado que contiene los hooks de Flask y que se ejecutará cuando se cargue el plugin.

- **template.html**: Página del plugin personalizada a la que se accede a través de la UI.

- **carpeta blueprints (dentro de ui)**:
  Esta carpeta se utiliza para sobrescribir los blueprints de Flask existentes o crear nuevos. Dentro, puedes incluir archivos de blueprint y una subcarpeta opcional **templates** para las plantillas específicas del blueprint.

- **archivo py de trabajos**: Archivos Python personalizados ejecutados como trabajos por el programador.

- **carpeta bwcli**: Archivos Python (o ejecutables) que amplían la CLI `bwcli` mediante comandos personalizados.

- **my-template.json**: Añade [plantillas personalizadas](concepts.md#templates) para sobrescribir los valores predeterminados de las configuraciones y aplicar configuraciones personalizadas fácilmente.

- **plugin.lua**: Código ejecutado en NGINX usando el [módulo LUA de NGINX](https://github.com/openresty/lua-nginx-module).

- **plugin.json**: Metadatos, configuraciones y definiciones de trabajos para tu plugin.

### Empezando

El primer paso es crear una carpeta que contendrá el plugin:

```shell
mkdir myplugin && \
cd myplugin
```

### Metadatos

Un archivo llamado **plugin.json** y escrito en la raíz de la carpeta del plugin debe contener metadatos sobre el plugin. Aquí hay un ejemplo:

```json
{
  "id": "myplugin",
  "name": "My Plugin",
  "description": "Just an example plugin.",
  "version": "1.0",
  "stream": "partial",
  "settings": {
    "DUMMY_SETTING": {
      "context": "multisite",
      "default": "1234",
      "help": "Here is the help of the setting.",
      "id": "dummy-id",
      "label": "Dummy setting",
      "regex": "^.*$",
      "type": "text"
    }
  },
  "jobs": [
    {
      "name": "my-job",
      "file": "my-job.py",
      "every": "hour"
    }
  ]
}
```

Aquí están los detalles de los campos:

|     Campo     | Obligatorio |  Tipo  | Descripción                                                                                                                                    |
| :-----------: | :---------: | :----: | :--------------------------------------------------------------------------------------------------------------------------------------------- |
|     `id`      |     sí      | cadena | ID interno para el plugin: debe ser único entre otros plugins (incluidos los del "núcleo") y contener solo caracteres en minúscula.            |
|    `name`     |     sí      | cadena | Nombre de tu plugin.                                                                                                                           |
| `description` |     sí      | cadena | Descripción de tu plugin.                                                                                                                      |
|   `version`   |     sí      | cadena | Versión de tu plugin.                                                                                                                          |
|   `stream`    |     sí      | cadena | Información sobre el soporte de stream: `no`, `yes` o `partial`.                                                                               |
|  `settings`   |     sí      |  dict  | Lista de las configuraciones de tu plugin.                                                                                                     |
|    `jobs`     |     no      | lista  | Lista de los trabajos de tu plugin.                                                                                                            |
|    `bwcli`    |     no      |  dict  | Mapea los nombres de los comandos de la CLI a los archivos almacenados en el directorio `bwcli` del plugin para exponer los plugins de la CLI. |
| `extensions`  |     no      |  dict  | Extensiones opcionales del plano de control: rutas de API, tablas de base de datos, compilador de configuración y declaraciones. Ver [Extensiones](#extensions). |

### Orden de ejecución

Un plugin puede declarar dónde quiere situarse dentro de una fase. La clave es opcional; todo lo que sigue es una indicación, no una garantía.

```json
{
  "id": "myplugin",
  "order": {
    "ssl_certificate": { "after": ["certificates"] },
    "access": { "before": ["antibot"] }
  }
}
```

- Los nombres de fase son `init`, `init_worker`, `set`, `rewrite`, `access`, `content`, `ssl_client_hello`, `ssl_client_hello_default`, `ssl_certificate`, `ssl_certificate_default`, `header`, `log`, `preread`, `log_stream`, `log_default`, `timer` e `init_workers`. `headers` se acepta como alias de `header`, igual que en `order.json`.
- `before` / `after` son listas de ids de plugin. Un plugin no disponible, o que no implementa la fase, se ignora con una advertencia en el log de errores de BunkerWeb. Se nombran como máximo cinco de esos ids por plugin y por fase; el resto se resume en una única línea `… more unknown order id(s) for phase <phase>`, de modo que una lista larga no pueda inundar el log.
- Las declaraciones mutuamente contradictorias (un ciclo) se descartan con una advertencia: las declaraciones de los plugins del ciclo se omiten y el orden se recalcula teniendo en cuenta las restricciones de todos los demás plugins; solo si ese reintento también falla se conserva el orden predeterminado. Un bloque `order` malformado también se advierte y se descarta; el plugin sigue cargándose. La comprobación es todo-o-nada e idéntica en el generador de configuración y en el runtime: una sola entrada inválida — un valor que no es una cadena, un id que no coincide con `[A-Za-z0-9_.-]{1,64}` o `"*"`, un nombre de fase desconocido, una clave desconocida junto a `before`/`after`, un `before`/`after` que no es una lista — descarta **toda la clave `order`**, incluidas las fases que estaban bien formadas. Corrige la entrada indicada y el resto de la declaración vuelve a aplicarse. Una lista `before`/`after` vacía, un objeto de fase vacío y un `order` vacío se aceptan todos y significan "sin restricción".
- `before` / `after` pueden contener el comodín `"*"`, que designa a cualquier otro plugin que implemente esta fase y que no esté él mismo restringido respecto a mí. `"before": ["*"]` coloca un plugin por delante de cualquier plugin que no se fije a sí mismo, y `"after": ["*"]` lo coloca al final. Los plugins que comparten el mismo comodín conservan su orden de lista predeterminado; un id de plugin explícito prevalece sobre el comodín de otro plugin.

Tras la inicialización, el `plugins_order` calculado queda sellado: declare `order` en el manifiesto en lugar de intentar cambiarlo desde el código del plugin.

**Prioridad dentro de una fase**, de mayor a menor:

1. la configuración `PLUGINS_ORDER_<PHASE>` del operador (global o por servicio);
2. las restricciones `order` declaradas, resueltas mediante una ordenación estable;
3. los plugins PRO alfabéticamente, luego los plugins externos alfabéticamente, luego los plugins principales según `order.json`, y por último los plugins principales restantes alfabéticamente.

Cada configuración tiene los siguientes campos (la clave es el ID de las configuraciones utilizadas en una configuración):

|   Campo    | Obligatorio |  Tipo  | Descripción                                                                        |
| :--------: | :---------: | :----: | :--------------------------------------------------------------------------------- |
| `context`  |     sí      | cadena | Contexto de la configuración: `multisite` o `global`.                              |
| `default`  |     sí      | cadena | El valor predeterminado de la configuración.                                       |
|   `help`   |     sí      | cadena | Texto de ayuda sobre el plugin (mostrado en la interfaz de usuario web).           |
|    `id`    |     sí      | cadena | ID interno utilizado por la interfaz de usuario web para los elementos HTML.       |
|  `label`   |     sí      | cadena | Etiqueta mostrada por la interfaz de usuario web.                                  |
|  `regex`   |     sí      | cadena | La expresión regular utilizada para validar el valor proporcionado por el usuario. |
|   `type`   |     sí      | cadena | El tipo del campo: `text`, `check`, `select` o `password`.                         |
| `multiple` |     no      | cadena | ID único para agrupar múltiples configuraciones con números como sufijo.           |
|  `select`  |     no      | lista  | Lista de posibles valores de cadena cuando `type` es `select`.                     |

Cada trabajo tiene los siguientes campos:

|  Campo  | Obligatorio |  Tipo  | Descripción                                                                                                                                            |
| :-----: | :---------: | :----: | :----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `name`  |     sí      | cadena | Nombre del trabajo.                                                                                                                                    |
| `file`  |     sí      | cadena | Nombre del archivo dentro de la carpeta de trabajos.                                                                                                   |
| `every` |     sí      | cadena | Frecuencia de programación del trabajo: `minute`, `hour`, `day`, `week` u `once` (sin frecuencia, solo una vez antes de (re)generar la configuración). |
| `reload` | no | bool | Si un cambio de este job debe activar un reload de las instancias de BunkerWeb. Por defecto `false`. |
| `async` | no | bool | Si el job se dirige a la cola `heavy`. Por defecto se ejecutan procesos default/heavy separados; véase [Aislamiento de colas de workers](concepts.md#worker-queue-isolation). Por defecto `false`. |
| `regenerate` | no | bool | Si un cambio de este job requiere que la configuración de NGINX se **renderice de nuevo**, no solo se envíe. Por defecto `false`. |

Los trabajos pesados principales son `backup-data`, `bunkernet-register`, `bunkernet-data`, `push-configs`, `certbot-new`, `certbot-renew`, `download-plugins`, `download-crs-plugins` y `download-pro-plugins`; el enrutamiento sigue el indicador `async` del manifiesto, no el nombre del trabajo.

!!! info "Un manifiesto rechazado se rechaza en todas partes"

    Un `plugin.json` que incumple alguno de los límites siguientes es rechazado tanto por el
    generador de configuración (Python) como por el runtime de NGINX (Lua): se elimina de la
    configuración generada y nunca se carga, ordena ni ejecuta. El rechazo se registra como un
    `ERROR` que nombra el id del plugin, el archivo, el campo que falla y el límite.

    Los límites de longitud se miden en **bytes UTF-8**, no en caracteres. `id`, `version` y el
    `id` de la configuración son exclusivamente ASCII, por lo que el recuento de bytes y de
    caracteres siempre coincide para esos campos.

    | Campo | Límite |
    | :---: | :--- |
    | `id` | solo letras ASCII, dígitos, `.`, `_`, `-`, 1-64 bytes |
    | `name` | máx. 128 bytes |
    | `description` | máx. 256 bytes |
    | `version` | debe coincidir con `\d+\.\d+(\.\d+)?` (solo dígitos ASCII) |
    | `stream` | uno de `yes`, `no`, `partial` |
    | `id` de la configuración | solo letras ASCII mayúsculas, dígitos, `_`, 1-256 bytes |
    | `context` de la configuración | uno de `global`, `multisite` |
    | `default` de la configuración | máx. 4096 bytes |
    | `help` de la configuración | máx. 512 bytes |
    | `label` de la configuración | máx. 256 bytes |
    | `regex` de la configuración | máx. 1024 bytes |
    | `type` de la configuración | uno de `password`, `text`, `number`, `file`, `check`, `select`, `multiselect`, `multivalue`, `size`, `duration` |

    `extensions` se valida solo en el lado de Python: el runtime de NGINX nunca lo lee. Los campos
    de trabajo (`jobs[]`) también son exclusivos de Python porque es el Worker quien los despacha.

### Extensiones {#extensions}

El objeto opcional `extensions` permite a un plugin extender el plano de control, no solo el runtime de NGINX. Contiene las claves siguientes; cualquier otra clave se ignora. Un manifiesto cuyo `extensions` no contenga ninguna de `api`, `db`, `config`, `activation` o `certificate_source` es rechazado.

```json
{
  "id": "myplugin",
  "extensions": {
    "api": { "module": "api/router.py", "prefix": "/myplugin" },
    "db": { "models": "db/models.py", "methods": "db/methods.py", "table_prefix": "bw_myplugin_" },
    "activation": { "USE_MYPLUGIN": "no" }
  }
}
```

| Clave | Carga código del plugin | Propósito |
| --- | :---: | --- |
| `api` | sí | Añade rutas a la [API](api.md), montadas en `/<id del plugin>`. |
| `db` | sí | Añade tablas a la base de datos central, y opcionalmente métodos de consulta. |
| `config` | sí | Compila los documentos almacenados en ajustes y un archivo de datos en cada generación de configuración. |
| `activation` | no | Indica a la UI web qué ajustes activan el plugin para un servicio. |
| `certificate_source` | no | Registra el plugin como propietario de certificados en el inventario de certificados. |
| `downgrade` | no | Declara las versiones de BunkerWeb que soporta el plugin, para la comprobación de downgrade. |

Las rutas de módulo (`module`, `models`, `methods`) deben ser archivos `.py` dentro de la carpeta del plugin, expresados como una ruta relativa sin `..`.

!!! warning "El código de extensión se ejecuta dentro del plano de control"
    `api`, `db` y `config` ejecutan el Python del plugin dentro de la API, el programador y los workers. Los plugins principales y PRO son de confianza. Las extensiones `api`, `db` y `config` de un plugin externo se omiten, con una advertencia que nombra el plugin, a menos que `PLUGIN_API_EXTENSIONS_ALLOW_EXTERNAL=yes` esté establecido en esos componentes. Aun así, los plugins PRO y externos solo se cargan cuando sus archivos en disco coinciden con el checksum guardado al instalar el plugin; una discrepancia o un registro faltante rechaza la extensión antes de que se importe ninguno de sus códigos. `activation`, `certificate_source` y `downgrade` no cargan código y se leen para todos los plugins.

#### `api`

El archivo nombrado por `module` debe exponer `router = APIRouter(...)` (FastAPI). La API lo descubre al iniciar y lo monta en `/<id del plugin>`; `prefix` es opcional y, si está presente, debe ser igual a `/<id del plugin>`. El guardián de autenticación y el limitador de tasa se inyectan al montar el router, de modo que cada ruta del plugin requiere un token válido y cuenta para el límite de tasa sin que el plugin declare ninguno de los dos. Un plugin cuyo prefijo colisiona con una ruta ya existente (una del núcleo como `/instances`, u otro plugin) no se monta, y la API registra `Refusing to mount plugin <id>: prefix /<id> collides with an existing router`. Un plugin cuya importación falla se registra y se deja fuera; el resto de la API sigue funcionando.

Los plugins principales `bunkernet`, `customcert`, `letsencrypt`, `selfsigned` y `workflows` usan este mecanismo, por lo que sus rutas aparecen bajo su propio prefijo en el [mapa de capacidades](api.md#api-surface-capability-map).

#### `db`

`models` nombra un módulo que declara tablas SQLAlchemy sobre el `Base` compartido; `methods` nombra opcionalmente un módulo con un mixin de base de datos. Las tablas deben nombrarse con el prefijo `bw_<id del plugin>_`, con `-` y `.` del id sustituidos por `_`. El prefijo se calcula a partir del id: `table_prefix` es opcional y, si está presente, debe ser igual a él, y un módulo que registre una tabla fuera de él es rechazado. Dos plugins cuyos ids colapsan al mismo prefijo (`a-b` y `a_b`) son rechazados ambos.

#### `config`

`module` debe exponer `compile_config(db, config, logger)`, que se llama una vez por cada generación de configuración y devuelve `{"variables": {...}, "data": {...}}`. `variables` se fusiona en los ajustes que ven las plantillas. Cada valor debe ser una cadena, y cada nombre debe empezar con el id del plugin en mayúsculas (con `-` y `.` sustituidos por `_`) seguido de `_`; un nombre que coincide con un ajuste existente debe ser uno que el propio plugin declare. `data`, cuando está presente, se escribe como JSON en `/var/cache/bunkerweb/<id del plugin>/config.json` y se envía a las instancias junto con el resto de la caché de trabajos. Cada compilador se ejecuta antes de que se escriba nada, y cualquier error aborta toda la generación: las instancias siguen sirviendo su última configuración válida.

#### `activation`

Ya sea `"always"`, para un plugin que siempre se aplica y no tiene interruptor, o un mapa de los propios ajustes del plugin a su valor inactivo, como `{"USE_LIMIT_REQ": "no", "USE_LIMIT_CONN": "no"}`. El plugin cuenta como activo en un servicio cuando cualquier ajuste listado difiere de su valor inactivo; la UI web usa esto para mostrar y alternar plugins por servicio. Un mapa que nombra un ajuste que el plugin no declara se ignora en su totalidad, y la UI recurre a buscar un ajuste `USE_<ID DEL PLUGIN>`.

#### `certificate_source`

`{"label": "Let's Encrypt", "renews": true}` declara que el plugin puede poseer certificados en el inventario centralizado de certificados. `label` es el nombre mostrado para la fuente (el nombre del plugin por defecto) y `renews` indica si la fuente renueva sus propios certificados (`false` por defecto). Las fuentes declaradas se añaden a las integradas `letsencrypt`, `customcert` y `selfsigned`; juntas forman la lista devuelta por `GET /certificates/sources`, y un certificado solo puede crearse, refrescarse o filtrarse con una fuente de esa lista. La lista se lee en cada llamada, así que una fuente recién instalada se acepta sin reiniciar nada. La declaración no otorga ningún acceso por sí misma: el plugin sigue escribiendo certificados a través de sus propias rutas de API o trabajos protegidos.

#### `downgrade`

`{"min_version": "1.7.0", "max_version": "1.7.9"}` indica las versiones de BunkerWeb con las que funciona un plugin que no es del núcleo (PRO, externo o instalado desde la UI); ambos límites son opcionales. La comprobación de downgrade del plugin `backup` lo usa: un plugin cuyo rango excluye la versión objetivo, o un plugin no principal sin ningún bloque `downgrade`, limita el downgrade a una restauración. Los plugins principales no lo necesitan. Como un bloque `downgrade` por sí solo no satisface la regla anterior, decláralo junto a al menos una de las otras claves.

Las traducciones de plugins no son una clave `extensions`: ver [Traducciones de plugins](#plugin-translations).

### Comandos de CLI

Los plugins pueden extender la herramienta `bwcli` con comandos personalizados que se ejecutan bajo `bwcli plugin <plugin_id> ...`:

1. Agregue un directorio `bwcli` en su plugin y coloque un archivo por comando (por ejemplo, `bwcli/list.py`). La CLI agrega la ruta del plugin a `sys.path` antes de ejecutar el archivo.
2. Declare los comandos en la sección opcional `bwcli` de `plugin.json`, mapeando cada nombre de comando a su nombre de archivo ejecutable.

```json
{
  "bwcli": {
    "list": "list.py",
    "save": "save.py"
  }
}
```

El planificador expone automáticamente los comandos declarados una vez que se instala el plugin. Los plugins principales, como `backup` en `src/common/core/backup`, siguen el mismo patrón.

### Configuraciones

Puedes añadir configuraciones personalizadas de NGINX añadiendo una carpeta llamada **confs** con contenido similar a las [configuraciones personalizadas](advanced.md#custom-configurations). Cada subcarpeta dentro de **confs** contendrá plantillas de [jinja2](https://jinja.palletsprojects.com) que se generarán y cargarán en el contexto correspondiente (`http`, `server-http`, `default-server-http`, `stream`, `server-stream`, `modsec`, `modsec-crs`, `crs-plugins-before` y `crs-plugins-after`).

Aquí hay un ejemplo para un archivo de plantilla de configuración dentro de la carpeta **confs/server-http** llamado **example.conf**:

```nginx
location /setting {
  default_type 'text/plain';
    content_by_lua_block {
        ngx.say('{{ DUMMY_SETTING }}')
    }
}
```

`{{ DUMMY_SETTING }}` será reemplazado por el valor de `DUMMY_SETTING` elegido por el usuario del plugin.

### Plantillas

Consulta la [documentación de plantillas](concepts.md#templates) para obtener más información.

### LUA

#### Script principal

Internamente, BunkerWeb utiliza el [módulo LUA de NGINX](https://github.com/openresty/lua-nginx-module) para ejecutar código dentro de NGINX. Los plugins que necesiten ejecutar código deben proporcionar un archivo lua en el directorio raíz de la carpeta del plugin utilizando el valor `id` de **plugin.json** como su nombre. Aquí hay un ejemplo llamado **myplugin.lua**:

```lua
local class     = require "middleclass"
local plugin    = require "bunkerweb.plugin"
local utils     = require "bunkerweb.utils"


local myplugin = class("myplugin", plugin)


function myplugin:initialize(ctx)
    plugin.initialize(self, "myplugin", ctx)
    self.dummy = "dummy"
end

function myplugin:init()
    self.logger:log(ngx.NOTICE, "init called")
    return self:ret(true, "success")
end

function myplugin:set()
    self.logger:log(ngx.NOTICE, "set called")
    return self:ret(true, "success")
end

function myplugin:access()
    self.logger:log(ngx.NOTICE, "access called")
    return self:ret(true, "success")
end

function myplugin:log()
    self.logger:log(ngx.NOTICE, "log called")
    return self:ret(true, "success")
end

function myplugin:log_default()
    self.logger:log(ngx.NOTICE, "log_default called")
    return self:ret(true, "success")
end

function myplugin:preread()
    self.logger:log(ngx.NOTICE, "preread called")
    return self:ret(true, "success")
end

function myplugin:log_stream()
    self.logger:log(ngx.NOTICE, "log_stream called")
    return self:ret(true, "success")
end

return myplugin
```

Las funciones declaradas se llaman automáticamente durante contextos específicos. Aquí están los detalles de cada función:

|    Función    |                                          Contexto                                           | Descripción                                                                                                                                                                         | Valor de retorno                                                                                                                                                                                                                                                                                                                                                                              |
| :-----------: | :-----------------------------------------------------------------------------------------: | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
|    `init`     |          [init_by_lua](https://github.com/openresty/lua-nginx-module#init_by_lua)           | Se llama cuando NGINX acaba de iniciarse o recibió una orden de recarga. El caso de uso típico es preparar cualquier dato que será utilizado por tu plugin.                         | `ret`, `msg`<ul><li>`ret` (booleano): true si no hay error, de lo contrario false</li><li>`msg` (cadena): mensaje de éxito o error</li></ul>                                                                                                                                                                                                                                                  |
|     `set`     |           [set_by_lua](https://github.com/openresty/lua-nginx-module#set_by_lua)            | Se llama antes de cada solicitud recibida por el servidor. El caso de uso típico es para computar antes de la fase de acceso.                                                       | `ret`, `msg`<ul><li>`ret` (booleano): true si no hay error, de lo contrario false</li><li>`msg` (cadena): mensaje de éxito o error</li></ul>                                                                                                                                                                                                                                                  |
|   `access`    |        [access_by_lua](https://github.com/openresty/lua-nginx-module#access_by_lua)         | Se llama en cada solicitud recibida por el servidor. El caso de uso típico es hacer las comprobaciones de seguridad aquí y denegar la solicitud si es necesario.                    | `ret`, `msg`,`status`,`redirect`<ul><li>`ret` (booleano): true si no hay error, de lo contrario false</li><li>`msg` (cadena): mensaje de éxito o error</li><li>`status` (número): interrumpe el proceso actual y devuelve el [estado HTTP](https://github.com/openresty/lua-nginx-module#http-status-constants)</li><li>`redirect` (URL): si se establece, redirigirá a la URL dada</li></ul> |
|     `log`     |           [log_by_lua](https://github.com/openresty/lua-nginx-module#log_by_lua)            | Se llama cuando una solicitud ha terminado (y antes de que se registre en los registros de acceso). El caso de uso típico es hacer estadísticas o calcular contadores, por ejemplo. | `ret`, `msg`<ul><li>`ret` (booleano): true si no hay error, de lo contrario false</li><li>`msg` (cadena): mensaje de éxito o error</li></ul>                                                                                                                                                                                                                                                  |
| `log_default` |           [log_by_lua](https://github.com/openresty/lua-nginx-module#log_by_lua)            | Igual que `log` pero solo se llama en el servidor predeterminado.                                                                                                                   | `ret`, `msg`<ul><li>`ret` (booleano): true si no hay error, de lo contrario false</li><li>`msg` (cadena): mensaje de éxito o error</li></ul>                                                                                                                                                                                                                                                  |
|   `preread`   | [preread_by_lua](https://github.com/openresty/stream-lua-nginx-module#preread_by_lua_block) | Similar a la función `access` pero para el modo stream.                                                                                                                             | `ret`, `msg`,`status`<ul><li>`ret` (booleano): true si no hay error, de lo contrario false</li><li>`msg` (cadena): mensaje de éxito o error</li><li>`status` (número): interrumpe el proceso actual y devuelve el [estado](https://github.com/openresty/lua-nginx-module#http-status-constants)</li></ul>                                                                                     |
| `log_stream`  |     [log_by_lua](https://github.com/openresty/stream-lua-nginx-module#log_by_lua_block)     | Similar a la función `log` pero para el modo stream.                                                                                                                                | `ret`, `msg`<ul><li>`ret` (booleano): true si no hay error, de lo contrario false</li><li>`msg` (cadena): mensaje de éxito o error</li></ul>                                                                                                                                                                                                                                                  |

**Hook TLS ClientHello.** Un plugin también puede ver cada handshake TLS antes de que se elija el certificado, tanto en el servidor predeterminado como en cada servicio, exportando desde su módulo Lua principal una función a nivel de módulo (no un método, para que no se cree un objeto de plugin por handshake):

```lua
-- en myplugin/myplugin.lua
function myplugin.client_hello(hello)
    -- hello (solo lectura): service (nil en el servidor predeterminado), ip (nil si se desconoce la dirección del cliente), raw y family
    -- (dirección binaria del par de ngx.ssl.raw_client_addr()), quic, proxy_protocol, real_ip, trusted, peer_trusted
    return nil -- or "drop" / "detect" and a reason
end
```

Devuelva `"drop"` para abortar el handshake, `"detect"` para solo registrar que se descartaría, o nada para dejarlo pasar. Un error o cualquier otro valor deja pasar el handshake. La función se ejecuta exactamente una vez por handshake y **no debe ceder (yield)**: sin Redis, sin cosocket, sin `ngx.var`, sin `resty.lock`, sin sleep. Las llamadas a diccionarios compartidos y `ngx.timer.at(0, ...)` están permitidas. El orden de los plugins que la exportan sigue `PLUGINS_ORDER_SSL_CLIENT_HELLO`. Un plugin que exporta `client_hello` no se invoca a través de su método `ssl_client_hello_default` en el servidor predeterminado. Los plugins pueden detectar la compatibilidad con `require("bunkerweb.tlsdrop").CLIENT_HELLO_PLUGIN_HOOK == 1`. `hello.peer_trusted` es verdadero cuando el par del socket coincide con las redes de confianza de la IP real del protocolo PROXY, incluso cuando la dirección de la cabecera PROXY es igual a la propia dirección del par; es falso cuando no hay configurada ninguna lista de confianza. `hello.ip` y `hello.trusted` no cambian.

Un plugin que banea desde el ClientHello puede pasar `{ if_absent = true }` como último argumento de `utils.add_ban`: el baneo solo se escribe si no existe ninguno para esa dirección y ese ámbito, en el diccionario compartido y en Redis, y un baneo existente nunca se reemplaza ni se prolonga. El primer resultado es entonces `"added"`, `"exists"` o `"error"` (seguido de un mensaje) en lugar de un booleano. Los plugins pueden detectar la compatibilidad con `utils.ADD_BAN_IF_ABSENT == 1`.

#### Librerías

Todas las directivas del [módulo LUA de NGINX](https://github.com/openresty/lua-nginx-module) y del [módulo LUA de stream de NGINX](https://github.com/openresty/stream-lua-nginx-module) están disponibles. Además de eso, puedes usar las librerías LUA incluidas en BunkerWeb: consulta [este script](https://github.com/bunkerity/bunkerweb/blobsrc/deps/clone.sh) para la lista completa.

Si necesitas librerías adicionales, puedes ponerlas en la carpeta raíz del plugin y acceder a ellas prefijándolas con el ID de tu plugin. Aquí hay un ejemplo de archivo llamado **mylibrary.lua**:

```lua
local _M = {}

_M.dummy = function ()
	return "dummy"
end

return _M
```

Y aquí está cómo puedes usarla desde el archivo **myplugin.lua**:

```lua
local mylibrary = require "myplugin.mylibrary"

...

mylibrary.dummy()

...
```

#### Ayudantes

Algunos módulos de ayudantes proporcionan ayudantes comunes y útiles:

- `self.variables`: permite acceder y almacenar los atributos de los plugins
- `self.logger`: imprime registros
- `bunkerweb.utils`: varias funciones útiles
- `bunkerweb.datastore`: accede a los datos compartidos globales en una instancia (almacén de clave/valor)
- `bunkerweb.clusterstore`: accede a un almacén de datos Redis compartido entre las instancias de BunkerWeb (almacén de clave/valor)

Para acceder a las funciones, primero necesitas **requerir** los módulos:

```lua
local utils       = require "bunkerweb.utils"
local datastore   = require "bunkerweb.datastore"
local clustestore = require "bunkerweb.clustertore"
```

Recuperar el valor de una configuración:

```lua
local myvar = self.variables["DUMMY_SETTING"]
if not myvar then
    self.logger:log(ngx.ERR, "can't retrieve setting DUMMY_SETTING")
else
    self.logger:log(ngx.NOTICE, "DUMMY_SETTING = " .. value)
end
```

Almacenar algo en la caché local:

```lua
local ok, err = self.datastore:set("plugin_myplugin_something", "somevalue")
if not ok then
    self.logger:log(ngx.ERR, "can't save plugin_myplugin_something into datastore : " .. err)
else
    self.logger:log(ngx.NOTICE, "successfully saved plugin_myplugin_something into datastore")
end
```

Comprobar si una dirección IP es global:

```lua
local ret, err = utils.ip_is_global(ngx.ctx.bw.remote_addr)
if ret == nil then
    self.logger:log(ngx.ERR, "error while checking if IP " .. ngx.ctx.bw.remote_addr .. " is global or not : " .. err)
elseif not ret then
    self.logger:log(ngx.NOTICE, "IP " .. ngx.ctx.bw.remote_addr .. " is not global")
else
    self.logger:log(ngx.NOTICE, "IP " .. ngx.ctx.bw.remote_addr .. " is global")
end
```

!!! tip "Más ejemplos"

    Si quieres ver la lista completa de funciones disponibles, puedes echar un vistazo a los archivos presentes en el [directorio lua](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/src/bw/lua/bunkerweb) del repositorio.

#### Aplicar ajustes sin recarga {#applying-settings-without-a-reload}

BunkerWeb puede [aplicar un cambio de ajustes o de archivos de jobs sin recargar NGINX](concepts.md#applying-a-change), cuando el plugin lo admite. Un plugin que no declara nada no necesita cambios: sus ajustes y los nuevos archivos de sus jobs recargan NGINX, así que nada queda obsoleto (vea los límites al final de esta sección).

Para admitirlo, defina `hot_apply` en la clase del plugin. Tras un cambio, cada worker en ejecución vuelve a llamar a `init()` desde un temporizador, con los nuevos ajustes, y después pasa a usarlos.

```lua
local class = require "middleclass"
local plugin = require "bunkerweb.plugin"
local utils = require "bunkerweb.utils"

local myplugin = class("myplugin", plugin)

-- init() puede ejecutarse de nuevo, con ajustes nuevos, en un worker en marcha
myplugin.hot_apply = {}

function myplugin:initialize(ctx)
    plugin.initialize(self, "myplugin", ctx)
end

function myplugin:init()
    local variables, err = utils.get_multiple_variables({ "MYPLUGIN_GREETING" })
    if not variables then
        return self:ret(false, err)
    end
    local greetings = {}
    for scope, settings in pairs(variables) do
        greetings[scope] = settings["MYPLUGIN_GREETING"]
    end
    -- Almacén del worker (último argumento). Se escribe siempre, aunque esté vacío.
    local ok, set_err = self.internalstore:set("plugin_myplugin_greetings", greetings, nil, true)
    if not ok then
        return self:ret(false, set_err)
    end
    return self:ret(true, "greetings loaded")
end

function myplugin:access()
    local greetings, err = self.internalstore:get("plugin_myplugin_greetings", true)
    if not greetings then
        return self:ret(false, err)
    end
    local greeting = greetings[self.ctx.bw.server_name] or greetings["global"]
    self.logger:log(ngx.NOTICE, tostring(greeting))
    return self:ret(true, "success")
end

return myplugin
```

| Campo | Significado |
| --- | --- |
| `reload = { SETTING = true }` | Ajustes de su plugin que todavía necesitan una recarga, por ejemplo uno que conserva un objeto creado una vez por worker. Para un ajuste `multiple`, indique el nombre sin el número. |
| `with = { SETTING = true }` | Ajustes globales, o de otro plugin, por los que `init()` debe ejecutarse de nuevo. Las lecturas de `init()` se registran, así que solo hace falta para un ajuste que lee únicamente en algunas configuraciones. |
| `cache = true` | `init()` lee los archivos de `/var/cache/bunkerweb/<plugin_id>/`: los archivos nuevos ahí vuelven a ejecutar `init()` en lugar de recargar. Defínalo solo si ningún otro plugin lee esos archivos al arrancar y ninguna directiva de NGINX los carga. |

Como `init()` se ejecuta entonces en un temporizador de un worker en servicio:

- no tiene `self.ctx` ni cosockets (ninguna llamada Redis, DNS o HTTP), y no debe escribir en un diccionario compartido (`set()` sin `true` como último argumento);
- guarde lo que construye a partir de los ajustes en el almacén del worker, no en una variable de módulo;
- escriba cada entrada cada vez, aunque esté vacía: una entrada que no se escribe conserva su valor anterior. No borre ni vacíe entradas del almacén del worker, las peticiones en curso aún las leen;
- si falla, BunkerWeb recarga NGINX en su lugar.

`init_worker()` e `init_workers()` no se ejecutan de nuevo. Cuando algo que preparan depende de un ajuste, incluya ese ajuste en `reload` o añada un método `swapped()`. Se ejecuta en cada worker justo después del cambio, cuando ha cambiado un ajuste del plugin, un ajuste que lee su `init()` o sus archivos de caché, y devuelve `self:ret(...)` como los demás métodos. Tampoco tiene cosockets: use `ngx.timer.at(0, ...)` para las llamadas de red. Los nuevos ajustes ya están en uso en ese momento, así que un fallo solo se registra.

BunkerWeb registra los ajustes que cada plugin lee al arrancar, de modo que un plugin no puede perderse el cambio de un ajuste global o de otro plugin. Si lo leyó `init()`, `init()` se ejecuta de nuevo cuando el plugin declara `hot_apply`, y si no, NGINX se recarga. Si se leyó en el momento del `require` o por `init_worker()`/`init_workers()`, NGINX se recarga salvo que el plugin tenga `swapped()`. En ese caso, lea el ajuste también en `init()`, para que `swapped()` se llame por él.

BunkerWeb no puede ver lo siguiente. Evítelo, o un cambio puede dejar valores antiguos en uso, con o sin `hot_apply`:

- un plugin que lee `variables.env` por su cuenta;
- un valor leído durante una petición o un temporizador y guardado en una variable de módulo;
- archivos de caché de otro plugin leídos al arrancar;
- un ajuste leído desde un hilo ligero que lanza `init()`.

### Trabajos

BunkerWeb utiliza un programador de trabajos interno para tareas periódicas como renovar certificados con certbot, descargar listas negras, descargar archivos MMDB, ... Puedes añadir tareas de tu elección colocándolas dentro de una subcarpeta llamada **jobs** y listándolas en el archivo de metadatos **plugin.json**. No olvides añadir los permisos de ejecución para todos para evitar cualquier problema cuando un usuario clone e instale tu plugin.

El código de salida de un job es un protocolo: `sys.exit(1)` significa "algo cambió", lo que envía el directorio de caché del job (`/var/cache/bunkerweb/<plugin_id>/`) a las instancias y les pide que lo apliquen, lo que recarga NGINX salvo que el plugin declare [`cache = true`](#applying-settings-without-a-reload). `sys.exit(0)` significa que el job tuvo éxito y no cambió nada; `sys.exit(3)` significa que el job cambió algo pero la ejecución falló (por ejemplo una renovación que funcionó para algunos certificados y falló para otros): la ejecución se registra como fallida, pero el directorio de caché se envía igualmente y la recarga se pide igualmente; cualquier otro código es un fallo. Devolver un valor en lugar de salir no hace nada — los valores de retorno se descartan y se registran como `0`.

Enviar la caché es suficiente mientras las instancias lean sus archivos en **tiempo de ejecución**. Si una de sus plantillas `confs/` *lee* lo que el job escribió — incrustando una lista descargada, o comprobando un certificado en caché con `is_file()` — entonces no basta: la configuración que las instancias recargan es la que se renderizó antes de que su job se ejecutara, y no menciona el nuevo material. Declare `"regenerate": true` en ese job y BunkerWeb renderiza la configuración de nuevo, la envía y recarga. Cuesta un renderizado completo más un despacho extra de los jobs de su plugin, así que actívelo solo cuando una plantilla realmente lea la caché, y asegúrese de que el job salga con `0` cuando no tenga nada nuevo que escribir.

El flag se activa en **cada** salida `1`. Si su job quiere un renderizado bajo una condición más estrecha — sale con `1` para que se envíen archivos nuevos, pero solo algunas de esas ejecuciones cambian lo que emitiría una plantilla — deje el flag desactivado y pida usted mismo el renderizado, bajo su propia condición: `JOB.db.checked_changes(["config"], plugins_changes=["<your plugin id>"], value=True)`. No haga ambas cosas; declarar el flag *y* llamarlo a mano renderiza dos veces. El job `modsecurity/download-crs-plugins` incluido es el ejemplo trabajado.

!!! warning "Las claves desconocidas se rechazan"
    Las entradas de job aceptan `name`, `file`, `every`, `reload`, `async` y `regenerate`, y nada más. Una clave mal escrita (`"regenrate"`) hace que todo el plugin falle la validación y sea ignorado, nombrando la clave incorrecta en los registros — deliberadamente, para que una errata no pueda desactivar silenciosamente un flag.

#### Entradas sensibles de la caché de jobs {#sensitive-job-cache-entries}

Un job que guarda un secreto en la caché (una clave propia de la instalación, un token, credenciales) marca la entrada como sensible mediante su nombre almacenado:

- El nombre es exactamente `secret` o termina en `.secret` (por ejemplo `token.secret`). La comparación distingue mayúsculas y minúsculas: `SECRET` y `token.SECRET` son nombres normales.
- Se ignora un `.tgz` final, así que un directorio guardado con `cache_dir` es sensible cuando su propio nombre sigue la regla: `state.secret` se almacena como `folder:<ruta>/state.secret.tgz`. Solo cuenta el último componente de la ruta: `folder:<ruta>/secret/other.tgz` es una entrada normal.

La lectura de una entrada sensible queda entonces restringida:

- **API**: `GET /cache/{service}/{plugin}/{job}/{file}` devuelve `403` salvo que quien llama se haya autenticado con HTTP Basic como administrador de la API o con el `API_TOKEN`. Un token Biscuit se rechaza incluso si se emitió para un administrador. `GET /cache?with_data=true` omite `data` y `printable` de esas entradas y conserva los metadatos (nombre, checksum, última actualización). `DELETE` no cambia.
- **Interfaz web**: ver y descargar devuelven `403` salvo que el usuario sea superadministrador (el indicador `admin`, no un rol asignado). La página de caché sigue listando la entrada.

La restricción se aplica a la lectura a través de la API y de la interfaz web. No cifra los bytes almacenados, no oculta el nombre ni el checksum y no cambia cómo el scheduler restaura el archivo. Las entradas que ya se llaman `secret` o `*.secret`, y las entradas del core que guardan claves privadas o credenciales con nombres fijos (claves privadas de certificados, las credenciales y el archivo de Let's Encrypt, las claves de cliente mTLS hacia el upstream, la configuración de CrowdSec y el archivo de copia de seguridad de failover, que agrupa toda la caché de los jobs), quedan restringidas sin renombrar nada.

Para apoyarse en la restricción, detéctala en tiempo de ejecución, porque un core anterior sirve cualquier entrada a cualquier llamada de la API con un Biscuit `cache_read`:

```python
try:
    from common_utils import SENSITIVE_JOB_CACHE_SUPPORTED  # type: ignore
except ImportError:
    SENSITIVE_JOB_CACHE_SUPPORTED = False
```

### Página del plugin {#plugin-page}

Todo lo relacionado con la interfaz de usuario web se encuentra dentro de la subcarpeta **ui**, como vimos en la [sección de estructura anterior.](#estructura).

#### Requisitos previos

Cuando quieras crear una página de plugin, necesitas dos archivos:

- **template.html** que será accesible con un **GET /plugins/<*id_plugin*>**.

- **actions.py** donde puedes añadir algo de scripting y lógica con un **POST /plugins/<*id_plugin*>**. Ten en cuenta que este archivo **necesita una función con el mismo nombre que el plugin** para funcionar. Este archivo es necesario incluso si la función está vacía.

#### Ejemplo básico

!!! info "Plantilla de Jinja 2"
    El archivo **template.html** es una plantilla de Jinja2, por favor consulta la [documentación de Jinja2](https://jinja.palletsprojects.com) si es necesario.

Podemos dejar de lado el archivo **actions.py** y empezar a **usar solo la plantilla en una situación GET**. La plantilla puede acceder al contexto y las librerías de la aplicación, por lo que puedes usar Jinja, request o las utilidades de Flask.

Por ejemplo, puedes obtener los argumentos de la solicitud en tu plantilla de esta manera:

```html
<p>request args : {{ request.args.get() }}.</p>
```

#### Actions.py

!!! warning "Token CSRF"

    Ten en cuenta que cada envío de formulario está protegido mediante un token CSRF, necesitarás incluir el siguiente fragmento en tus formularios:
    ```html
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
    ```

Puedes potenciar tu página de plugin con scripting adicional con el archivo **actions.py** al enviar un **POST /plugins/<*id_plugin*>**.

Tienes dos funciones por defecto en **actions.py**:

**Función pre_render**

Esto te permite recuperar datos cuando haces un **GET** de la plantilla, y usar los datos con la variable pre_render disponible en Jinja para mostrar contenido de forma más dinámica.

```python
def pre_render(**kwargs)
  return <pre_render_data>
```

BunkerWeb te enviará este tipo de respuesta:


```python
return jsonify({"status": "ok|ko", "code" : XXX, "data": <pre_render_data>}), 200
```

**Función <*id_plugin*>**

Esto te permite recuperar datos cuando haces un **POST** desde el punto final de la plantilla, que debe usarse en AJAX.

```python
def myplugin(**kwargs)
  return <plugin_id_data>
```

BunkerWeb te enviará este tipo de respuesta:

```python
return jsonify({"message": "ok", "data": <plugin_id_data>}), 200
```

**A qué puedes acceder desde action.py**

Aquí están los argumentos que se pasan y a los que se accede en las funciones de action.py:

```python
function(app=app, db=db, api_client=api_client, bw_instances_utils=bw_instances_utils, args=args, data=data)
```

`db` es el manejador retirado y lanza `RetiredDBError` si se usa; utilice `api_client` en su lugar.

!!! info "Librerías de Python disponibles"

    La interfaz de usuario web de BunkerWeb incluye un conjunto de librerías de Python preinstaladas que puedes usar en el archivo `actions.py` de tu plugin u otros scripts relacionados con la interfaz de usuario. Estas están disponibles de serie sin necesidad de instalaciones adicionales.

    Aquí está la lista completa de librerías incluidas:

    - **bcrypt** - Librería para el hashing de contraseñas
    - **biscuit-python** - Tokens de autenticación Biscuit
    - **certbot** - Cliente ACME para Let's Encrypt
    - **Flask** - Framework web
    - **Flask-Login** - Gestión de sesiones de usuario
    - **Flask-Session[cachelib]** - Almacenamiento de sesiones del lado del servidor
    - **Flask-WTF** - Manejo de formularios y protección CSRF
    - **gunicorn[gthread]** - Servidor HTTP WSGI
    - **pillow** - Procesamiento de imágenes
    - **psutil** - Utilidades del sistema y de procesos
    - **python_dateutil** - Utilidades de fecha y hora
    - **qrcode** - Generación de códigos QR
    - **regex** - Expresiones regulares avanzadas
    - **urllib3** - Cliente HTTP
    - **user_agents** - Análisis de agentes de usuario

    !!! tip "Uso de librerías en tu plugin"
        Para importar y usar estas librerías en tu archivo `actions.py`, simplemente usa la declaración estándar de `import` de Python. Por ejemplo:

        ```python
        from flask import request
        import bcrypt
        ```

    ??? warning "Librerías externas"
        Si necesitas librerías que no están en la lista anterior, instálalas dentro de la carpeta `ui` de tu plugin e impórtalas usando la directiva clásica de `import`. Asegúrate de la compatibilidad con el entorno existente para evitar conflictos.

**Algunos ejemplos**

- Recuperar datos enviados de un formulario

```python
from flask import request

def myplugin(**kwargs) :
	my_form_value = request.form["my_form_input"]
  return my_form_value
```

- Acceder a la configuración de la aplicación

**action.py**
```python
from flask import request

def pre_render(**kwargs) :
	config = kwargs['app'].config["CONFIG"].get_config(methods=False)
  return config
```

**plantilla**
```html
<!-- metadatos + configuración -->
<div>{{ pre_render }}</div>
```

### Hooks.py

Esta documentación describe los ganchos de ciclo de vida utilizados para gestionar diferentes etapas de una solicitud dentro de la aplicación. Cada gancho está asociado a una fase específica.

=== "before_request"
    Estos ganchos se ejecutan **antes** de procesar una solicitud entrante. Se utilizan normalmente para tareas de preprocesamiento como autenticación, validación o registro.

    Si el gancho devuelve un objeto de respuesta, Flask omitirá el manejo de la solicitud y devolverá la respuesta directamente. Esto puede ser útil para cortocircuitar el pipeline de procesamiento de la solicitud.

    Si un gancho lanza una excepción, o los ganchos de un plugin no se pueden cargar, la interfaz web responde 500 en todas las páginas, incluida la página de plugins, mientras que los archivos estáticos se siguen sirviendo. Para recuperarse, corrija o elimine los archivos del plugin en disco y reinicie la interfaz (o envíe HUP al proceso maestro de gunicorn), o elimine el plugin mediante la API.

    **Ejemplo:**

    ```python
    from flask import request, Response

    def before_request():
        print("Before-request: Validating request...", flush=True)
        # Realizar autenticación, validación o registro aquí
        if not is_valid_request(request): # Estamos en el contexto de la aplicación
            return Response("Invalid request!", status=400)

    def is_valid_request(request):
        # Lógica de validación ficticia
        return "user" in request
    ```
=== "after_request"
    Estos ganchos se ejecutan **después** de que la solicitud ha sido procesada. Son ideales para tareas de postprocesamiento como limpieza, registro adicional o modificación de la respuesta antes de que se envíe de vuelta.

    Reciben el objeto de respuesta como argumento y pueden modificarlo antes de devolverlo. El primer gancho after_request que devuelva una respuesta se utilizará como la respuesta final.

    **Ejemplo:**

    ```python
    from flask import request

    def after_request(response):
        print("After-request: Logging response...", flush=True)
        # Realizar registro, limpieza o modificaciones de la respuesta aquí
        log_response(response)
        return response

    def log_response(response):
        # Lógica de registro ficticia
        print("Response logged:", response, flush=True)
    ```
=== "teardown_request"
    Estos ganchos se invocan cuando el contexto de la solicitud se está desmontando. Estos ganchos se utilizan para liberar recursos o manejar errores que ocurrieron durante el ciclo de vida de la solicitud.

    **Ejemplo:**

    ```python
    def teardown_request(error=None):
        print("Teardown-request: Cleaning up resources...", flush=True)
        # Realizar limpieza, liberar recursos o manejar errores aquí
        if error:
            handle_error(error)
        cleanup_resources()

    def handle_error(error):
        # Lógica de manejo de errores ficticia
        print("Error encountered:", error, flush=True)

    def cleanup_resources():
        # Lógica de limpieza de recursos ficticia
        print("Resources have been cleaned up.", flush=True)
    ```
=== "context_processor"
    Estos ganchos se utilizan para inyectar contexto adicional en las plantillas o vistas. Enriquecen el contexto de tiempo de ejecución pasando datos comunes (como información del usuario o configuraciones) a las plantillas.

    Si un procesador de contexto devuelve un diccionario, las claves y los valores se añadirán al contexto para todas las plantillas. Esto te permite compartir datos entre múltiples vistas o plantillas.

    **Ejemplo:**

    ```python
    def context_processor() -> dict:
        print("Context-processor: Injecting context data...", flush=True)
        # Devolver un diccionario que contenga datos de contexto para las plantillas/vistas
        return {
            "current_user": "John Doe",
            "app_version": "1.0.0",
            "feature_flags": {"new_ui": True}
        }
    ```

Este diseño de ganchos de ciclo de vida proporciona un enfoque modular y sistemático para gestionar diversos aspectos del ciclo de vida de una solicitud:

- **Modularidad:** Cada gancho es responsable de una fase distinta, asegurando que las responsabilidades estén separadas.
- **Mantenibilidad:** Los desarrolladores pueden añadir, modificar o eliminar fácilmente implementaciones de ganchos sin afectar otras partes del ciclo de vida de la solicitud.
- **Extensibilidad:** El marco es flexible, lo que permite añadir ganchos adicionales o mejoras a medida que evolucionan los requisitos de la aplicación.

Al definir claramente las responsabilidades de cada gancho y sus prefijos de registro asociados, el sistema asegura que cada etapa del procesamiento de la solicitud sea transparente y manejable.

### Blueprints

En Flask, los **blueprints** sirven como una forma modular de organizar componentes relacionados —como vistas, plantillas y archivos estáticos— dentro de tu aplicación. Te permiten agrupar la funcionalidad de manera lógica y se pueden usar para crear nuevas secciones de tu aplicación o sobrescribir las existentes.

#### Crear un Blueprint

Para definir un blueprint, creas una instancia de la clase `Blueprint`, especificando su nombre y la ruta de importación. Luego, defines las rutas y vistas asociadas a este blueprint.

**Ejemplo: Definir un nuevo Blueprint**

```python
from os.path import dirname
from flask import Blueprint, render_template

# Definir el blueprint
my_blueprint = Blueprint('my_blueprint', __name__, template_folder=dirname(__file__) + '/templates') # La carpeta de plantillas se establece para evitar conflictos con el blueprint original

# Definir una ruta dentro del blueprint
@my_blueprint.route('/my_blueprint')
def my_blueprint_page():
    return render_template('my_blueprint.html')
```


En este ejemplo, se crea un blueprint llamado `my_blueprint` y se define una ruta `/my_blueprint` dentro de él.

#### Sobrescribir un Blueprint existente

Los blueprints también pueden sobrescribir los existentes para modificar o ampliar la funcionalidad. Para hacer esto, asegúrate de que el nuevo blueprint tenga el mismo nombre que el que estás sobrescribiendo y regístralo después del original.

**Ejemplo: Sobrescribir un Blueprint existente**

```python
from os.path import dirname
from flask import Flask, Blueprint

# Blueprint original
instances = Blueprint('instances', __name__, template_folder=dirname(__file__) + '/templates') # La carpeta de plantillas se establece para evitar conflictos con el blueprint original

@instances.route('/instances')
def override_instances():
    return "My new instances page"
```

En este escenario, al acceder a la URL `/instances` se mostrará "Mi nueva página de instancias" porque el blueprint `instances`, registrado en último lugar, sobrescribe el blueprint `instances` original.

!!! warning "Sobre la sobrescritura"
    Ten cuidado al sobrescribir los blueprints existentes, ya que puede afectar el comportamiento de la aplicación. Asegúrate de que los cambios se alineen con los requisitos de la aplicación y no introduzcan efectos secundarios inesperados.

    Todas las rutas existentes se eliminarán del blueprint original, por lo que necesitarás volver a implementarlas si es necesario.

#### Convenciones de nomenclatura

!!! danger "Importante"
    Asegúrate de que el nombre del blueprint coincida con el nombre de la variable del blueprint, de lo contrario no se considerará un blueprint válido y no se registrará.

Para la coherencia y la claridad, es aconsejable seguir estas convenciones de nomenclatura:

- **Nombres de Blueprint**: Usa nombres cortos, todo en minúsculas. Se pueden usar guiones bajos para mejorar la legibilidad, por ejemplo, `user_auth`.

- **Nombres de archivo**: Haz que el nombre del archivo coincida con el nombre del blueprint, asegurándote de que esté todo en minúsculas con guiones bajos según sea necesario, por ejemplo, `user_auth.py`.

Esta práctica se alinea con las convenciones de nomenclatura de módulos de Python y ayuda a mantener una estructura de proyecto clara.

**Ejemplo: Nomenclatura de Blueprint y archivo**

```
plugin /
    ui / blueprints / user_auth.py
                      templates / user_auth.html
```

En esta estructura, `user_auth.py` contiene el blueprint `user_auth`, y `user_auth.html` es la plantilla asociada, cumpliendo con las convenciones de nomenclatura recomendadas.

### Traducciones de plugins {#plugin-translations}

Un plugin puede incluir su propio catálogo de traducción y hacer que se combine en la UI de administración, tanto en el navegador (`t()`) como en el servidor (`_()` en una plantilla Jinja). No se necesita ninguna declaración en `plugin.json` ni ningún paso de build. La URL del catálogo servida al navegador lleva una huella de archivo, de modo que las cachés del navegador se actualizan automáticamente cada vez que cambia el catálogo de un plugin instalado.

Se admiten tres disposiciones, comprobadas en este orden:

1. `locales/<lang>.json` en la raíz del plugin, la única disposición disponible para un plugin sin UI.
2. `ui/blueprints/static/locales/<lang>.json` para un plugin con un blueprint de Flask.
3. `ui/static/locales/<lang>.json` para una página simple `ui/template.html`.

Un plugin puede incluir la disposición raíz y una disposición `ui/` a la vez — la raíz para los metadatos de `plugin.json` / `template.json` (ver más abajo), la de `ui/` para las cadenas de página — y ambas se combinan: la disposición raíz prevalece en las claves `meta`, `settings` y `templates`, la disposición `ui/` prevalece en cualquier otra clave, y una clave que solo aporta un lado pasa sin cambios. Incluir solo una disposición sigue funcionando exactamente igual que antes; coloca allí también tus cadenas de página si no tienes motivo para separarlas.

`en.json` es el fallback obligatorio; cualquier otro archivo de idioma es opcional. Toda clave de nivel superior de tu catálogo DEBE ser tu id de plugin, por ejemplo `{"my_plugin": {"title": "..."}}`. Cualquier otra clave de nivel superior se rechaza por completo — no se fusiona, no solo la hoja en colisión — con una única advertencia que nombra tu plugin y la(s) clave(s) implicada(s); esto es lo que impide que el catálogo de un plugin reclame o eclipse el espacio de nombres de otro plugin (o del núcleo). Dentro de tu propio espacio de nombres, una hoja que colisiona con un valor existente (del núcleo, o de un plugin cargado antes con exactamente tu mismo id de plugin) se descarta con una advertencia; una hoja nueva bajo tu propio espacio de nombres siempre se fusiona. Un id de plugin que contiene un `.` no puede tener un catálogo alcanzable (tanto `_()` como `t()` dividen la clave de búsqueda por `.`) y se rechaza por completo, con una advertencia.

El `_()` del servidor no puede interpolar marcadores `{{var}}` como sí hace el `t()` del navegador. Use `t()` en el navegador para cadenas que requieran sustitución.

#### Traducir los metadatos del plugin

El mismo catálogo puede traducir el texto de tu `plugin.json` y de las plantillas que incluya tu plugin. Pon estas claves bajo tu id de plugin:

| Clave | Traduce |
| --- | --- |
| `<id>.meta.name`, `<id>.meta.description` | `name` y `description` en `plugin.json` |
| `<id>.settings.<SETTING>.label`, `<id>.settings.<SETTING>.help` | el `label` y el `help` de un ajuste |
| `<id>.templates.<template>.name` | el `name` de `templates/<template>.json` |
| `<id>.templates.<template>.steps.<n>.title`, `<id>.templates.<template>.steps.<n>.subtitle` | un paso de plantilla, numerado desde 0 |

El texto en inglés permanece en `plugin.json` y `templates/*.json`: no necesitas un `en.json` para estas claves. Cada cadena recurre por separado a su propio `en.json` si tiene la clave, y luego al texto de `plugin.json`. Un catálogo parcial nunca muestra una clave sin traducir. Genera un esqueleto con el texto en inglés con:

```shell
python3 misc/dev/i18n/plugin_meta_keys.py path/to/my_plugin > path/to/my_plugin/locales/fr.json
```

Estas claves se resuelven solo en el servidor. No se envían al navegador con `t()`, por lo que no están disponibles para tu JavaScript.

Los widgets devueltos por tu `pre_render()` (ver [Página del plugin](#plugin-page)) también se pueden traducir. Añade `title_i18n` y `subtitle_i18n` junto a `title` y `subtitle`, con una clave relativa a tu id de plugin. Por ejemplo, `"title_i18n": "widgets.status.title"` lee `<id>.widgets.status.title`. `title` y `subtitle` siguen siendo el fallback.

Los plugins principales incluyen estos catálogos en `src/common/core/<id>/locales/`, y una prueba unitaria mantiene cada idioma en paridad con el manifiesto. Los ajustes de `src/common/settings.json` no tienen carpeta de plugin, por lo que se traducen en los catálogos principales bajo `general.settings.<SETTING>.label` y `.help`.

### Superficie compatible de plugins UI

La UI web no tiene ninguna conexión a la base de datos. El código UI de un plugin accede a la API central mediante **`PLUGIN_API`**:

```python
from app.dependencies import PLUGIN_API


def my_page():
    return PLUGIN_API.get_services(with_drafts=True)
```

`ui/actions.py` la recibe como `api_client`:

```python
def pre_render(**kwargs):
    return {"services": kwargs["api_client"].get_services(with_drafts=True)}
```

Estos métodos son la promesa de compatibilidad entre versiones menores; el resto de métodos del cliente UI son internos. `PLUGIN_API` no es un límite de seguridad: el código del plugin se ejecuta en el proceso de la UI, así que instale solo plugins de confianza.

| Método | Qué devuelve |
| --- | --- |
| `get_global_settings(full=False, methods=False, with_drafts=False, filtered_settings=None, global_only=True)` | La configuración como un dict plano. |
| `get_plugins(type="all", with_data=False, only_enabled=False, with_settings=True)` | Los plugins instalados y su esquema de ajustes. |
| `get_services(with_drafts=True)` / `get_service(service_id, full=False, methods=True, with_drafts=True)` | Los servicios o la configuración de un servicio. |
| `get_configs(service=None, type=None, with_drafts=True, with_data=False)` / `get_config_item(service, type, name, with_data=True)` | Las configuraciones personalizadas. |
| `create_config(**kwargs)` / `update_config(service, type, name, body=None, **kwargs)` / `delete_config(service, type, name)` | Las escrituras de configuraciones personalizadas. |
| `get_cache_files(service=None, plugin=None, job_name=None, with_data=False)` / `get_cache_file(service, plugin, job, filename, download=False)` | Las entradas de caché de los trabajos. |
| `get_jobs()` / `get_last_job_run(name)` | Los trabajos registrados y su última ejecución. |
| `readonly` | `True` cuando la base de datos está en solo lectura. |

En todas las integraciones, los plugins de la interfaz web pueden llamar a las rutas de la API de los plugins PRO y externos autorizados mediante `PLUGIN_API.call_extension`.

Tras verificar la identidad del usuario, un plugin puede iniciar su sesión con `PLUGIN_LOGIN.sign_in(username)`. El bloqueo del nombre de usuario o de la dirección IP por contraseñas incorrectas no impide este inicio de sesión. El contador de intentos fallidos no cambia. Si la operación tiene éxito, redirija al usuario, ya que la sesión surte efecto en la siguiente solicitud. La página TOTP sigue comprobando el bloqueo y exige el segundo factor si está habilitado.

Los ajustes no se escriben a través de `PLUGIN_API`: use `BW_CONFIG.edit_global_conf()` o `BW_CONFIG.edit_service()`, que los validan primero.

**Migración desde la 1.6.** `app.dependencies.DB` está retirado; usarlo lanza un `RuntimeError` que nombra al plugin. Reemplace `DB.get_config(...)` por `PLUGIN_API.get_global_settings(...)` o `PLUGIN_API.get_service(...)`, las llamadas de configuración personalizada por los métodos `get_config*` / de escritura de configuración correspondientes, las llamadas de caché de trabajos por `get_cache_files(..., with_data=True)`, y `kwargs["db"]` en `ui/actions.py` por `kwargs["api_client"]`. `DB._db_session()` no tiene reemplazo: la UI no tiene sesión de base de datos. `DB` es falsy, así que reemplace `if DB is not None:` por `if DB:` antes de acceder a él.
