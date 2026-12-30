# Plug-ins

BunkerWeb est livré avec un système de plugins permettant d'ajouter facilement de nouvelles fonctionnalités. Une fois qu'un plugin est installé, vous pouvez le gérer à l'aide de paramètres supplémentaires définis par le plugin.

## Plugins officiels

Voici la liste des plugins "officiels" que nous maintenons (voir le dépôt [bunkerweb-plugins](https://github.com/bunkerity/bunkerweb-plugins) pour plus d'informations) :

|       Nom       | Version | Description                                                                                                                                               |                                                Lien                                                 |
| :-------------: | :-----: | :-------------------------------------------------------------------------------------------------------------------------------------------------------- | :-------------------------------------------------------------------------------------------------: |
| **Authentik** | 1.13 | Protégez vos services web avec l'authentification déléguée Authentik (auth_request) pour l'authentification unique (SSO). | [bunkerweb-plugins/authentik](https://github.com/bunkerity/bunkerweb-plugins/tree/main/authentik) |
| **ClamAV** | 1.13 | Analyse automatiquement les fichiers téléchargés avec le moteur antivirus ClamAV et rejette la demande lorsqu'un fichier est détecté comme malveillant. | [bunkerweb-plugins/clamav](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) |
| **Cloudflare** | 1.13 | Configurez les IP de confiance de Cloudflare, gérez les certificats Origin CA et synchronisez les bannissements BunkerWeb vers une liste d'IP Cloudflare. | [bunkerweb-plugins/cloudflare](https://github.com/bunkerity/bunkerweb-plugins/tree/main/cloudflare) |
| **Coraza** | 1.13 | Inspectez les requêtes à l'aide du WAF Coraza (alternative à ModSecurity). | [bunkerweb-plugins/coraza](https://github.com/bunkerity/bunkerweb-plugins/tree/main/coraza) |
| **Discord** | 1.13 | Envoyez des notifications de sécurité à un canal Discord à l'aide d'un Webhook. | [bunkerweb-plugins/discord](https://github.com/bunkerity/bunkerweb-plugins/tree/main/discord) |
| **Matrix** | 1.13 | Envoyez des notifications de sécurité à un salon Matrix à l'aide de l'API Matrix. | [bunkerweb-plugins/matrix](https://github.com/bunkerity/bunkerweb-plugins/tree/main/matrix) |
| **open-appsec** | 1.13 | Inspectez les requêtes avec le WAF à apprentissage automatique open-appsec via un agent sidecar et rejetez ce qu'il bloque. | [bunkerweb-plugins/openappsec](https://github.com/bunkerity/bunkerweb-plugins/tree/main/openappsec) |
| **SentinelOne** | 1.13 | Vérifiez les empreintes des fichiers téléchargés et les IP des clients avec l'API SentinelOne et rejetez les requêtes selon la réputation de l'empreinte ou les indicateurs de renseignement sur les menaces. | [bunkerweb-plugins/sentinelone](https://github.com/bunkerity/bunkerweb-plugins/tree/main/sentinelone) |
| **Slack** | 1.13 | Envoyez des notifications de sécurité à un canal Slack à l'aide d'un Webhook. | [bunkerweb-plugins/slack](https://github.com/bunkerity/bunkerweb-plugins/tree/main/slack) |
| **SysWarden** | 1.13 | Synchronisez les bannissements BunkerWeb vers SysWarden pour un blocage nftables au niveau du noyau et importez les listes de blocage et les listes blanches de SysWarden. | [bunkerweb-plugins/syswarden](https://github.com/bunkerity/bunkerweb-plugins/tree/main/syswarden) |
| **VirusTotal** | 1.13 | Vérifiez les empreintes des fichiers téléchargés et les IP des clients avec l'API VirusTotal et rejetez les requêtes lorsque les seuils de réputation configurés sont dépassés. | [bunkerweb-plugins/virustotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal) |
| **WebHook** | 1.13 | Envoyez des notifications de sécurité à un point de terminaison HTTP personnalisé à l'aide d'un Webhook. | [bunkerweb-plugins/webhook](https://github.com/bunkerity/bunkerweb-plugins/tree/main/webhook) |

## Gestion depuis l'UI web et catalogue communautaire

La page **Plugins** sépare l'installation de l'activation :

- Les plugins externes, UI et PRO peuvent être activés ou désactivés sans supprimer leur paquet stocké. Le planificateur omet les plugins désactivés des répertoires de plugins matérialisés, puis les restaure depuis la base de données lorsque vous les réactivez.
- Les plugins cœur font partie de l'image BunkerWeb et ne peuvent pas être désactivés au niveau de l'installation. Utilisez les paramètres globaux du plugin lorsqu'il expose un interrupteur d'activation.
- Un plugin peut fournir `icon.svg`, `icon.png`, `logo.svg` ou `logo.png` à la racine de son dossier. BunkerWeb détecte ces noms dans cet ordre et sert au maximum 512 Kio via le point de terminaison d'icône authentifié. L'UI web se rabat sur une icône intégrée lorsqu'aucun fichier pris en charge n'existe.

Le catalogue communautaire liste les dernières versions publiées depuis deux dépôts GitHub fixes : [`bunkerity/bunkerweb-plugins`](https://github.com/bunkerity/bunkerweb-plugins) et [`bunkerity/bunkerweb-templates`](https://github.com/bunkerity/bunkerweb-templates). Les dépôts eux-mêmes constituent le catalogue. Il n'existe pas de manifeste ni de producteur séparé. BunkerWeb lit le `plugin.json` ou le `template.json` de chaque élément depuis l'archive de la version publiée, applique le filtre de compatibilité des plugins, et n'installe que l'élément sélectionné via le chemin d'upload existant.

Une version de plugin sans entrée de compatibilité pour sa propre ligne, ou dont la version la plus récente listée est antérieure à la version de BunkerWeb réellement exécutée, reste installable — c'est le cas courant juste après une nouvelle version de BunkerWeb, avant que le dépôt du plugin n'ait publié une entrée correspondante. Une version inférieure à toutes celles listées reste refusée, tout comme une tentative d'installation lorsque la version de BunkerWeb en cours d'exécution ne peut pas elle-même être analysée.

Un plugin déjà installé depuis le catalogue affiche une action **Mettre à jour** dès qu'une version plus récente est listée, ainsi qu'une action **Supprimer**. La mise à jour remplace le plugin installé — même s'il a été téléversé manuellement — par la version du catalogue, et supprime les paramètres que le nouveau `plugin.json` ne déclare plus. Un plugin installé d'une autre manière (un plugin cœur ou PRO, ou un téléversement externe manuel partageant le même identifiant) n'est pas touché par le catalogue ; mettez-le à jour ou supprimez-le depuis l'endroit où il a réellement été installé. Les modèles se comportent de la même manière sur la page **Modèles**, avec une action **Mettre à jour** qui prévisualise ce qui a changé — paramètres, étapes et configurations — avant de l'appliquer.

Définissez la variable d'environnement de l'UI web `USE_PLUGIN_CATALOG=no` pour désactiver les requêtes vers le catalogue, masquer les deux sections du catalogue et refuser les installations depuis le catalogue. `off`, `false` et `0` la désactivent également. Cet interrupteur ne supprime rien de ce qui est déjà installé. Un listing en cache vieux de plus de 24 heures reste visible mais ne peut rien installer tant qu'une actualisation n'a pas réussi.

!!! warning "Modèle de confiance du catalogue"
    HTTPS vers GitHub et une liste blanche exacte de dépôts protègent le chemin de téléchargement. Au moment de l'actualisation, BunkerWeb enregistre l'empreinte SHA-256 de l'archive de la version publiée ; au moment de l'installation, il récupère à nouveau le tag épinglé et rejette l'élément si l'empreinte a changé. Cette vérification prouve que les octets installés correspondent aux octets qui avaient été listés. Elle ne prouve pas qui en est l'auteur. L'accès en écriture aux deux dépôts `bunkerity` est la racine de confiance, et un éditeur de dépôt malveillant reste digne de confiance. La signature Ed25519 est délibérément différée.

## Comment utiliser un plugin

### Automatique

Si vous souhaitez installer rapidement des plugins externes, vous pouvez utiliser ce `EXTERNAL_PLUGIN_URLS` paramètre. Il prend une liste d'URL séparées par des espaces, chacune pointant vers une archive compressée (format zip) contenant un ou plusieurs plugins.

Vous pouvez utiliser la valeur suivante si vous souhaitez installer automatiquement les plugins officiels : `EXTERNAL_PLUGIN_URLS=https://github.com/bunkerity/bunkerweb-plugins/archive/refs/tags/v1.13.zip`

Chaque URL peut être en `https://`, en `file:///` pour une archive déjà présente sur le système de fichiers du planificateur (installations en air-gap), ou en simple `http://`. Le simple `http://` est déprécié : il journalise un avertissement et sera refusé dans BunkerWeb 1.7.0. Un téléchargement est limité à 50 Mio. Pour épingler une URL à un contenu connu, ajoutez l'empreinte SHA-256 de l'archive sous forme de fragment :

```
EXTERNAL_PLUGIN_URLS=https://github.com/bunkerity/bunkerweb-plugins/archive/refs/tags/v1.13.zip#sha256=<64 chiffres hexadécimaux>
```

Le fragment n'est jamais envoyé au serveur. Si les octets téléchargés ne correspondent pas à l'empreinte, rien n'est installé depuis cette URL et la tâche échoue. Calculez l'empreinte avec `sha256sum` sur une copie de confiance.

Supprimer une URL de `EXTERNAL_PLUGIN_URLS` ne désinstalle pas ses plugins. Supprimez-les depuis la page **Plugins** ou avec `DELETE /plugins/{id}` sur l'API.

Les modèles de service disposent du même mécanisme, avec `EXTERNAL_TEMPLATE_URLS`. Chaque URL correspond à un modèle : un paquet JSON `bunkerweb-template/1` (le format que la page **Modèles** exporte), ou une archive `.zip` ou `.tar.gz` contenant `<id>/template.json` et son dossier `<id>/configs/`, qui est la structure du dépôt [`bunkerity/bunkerweb-templates`](https://github.com/bunkerity/bunkerweb-templates). Les règles sont plus strictes que pour les plugins :

- seuls `https://` et `file:///` sont acceptés, jamais le simple `http://` ;
- un téléchargement est limité à 1 Mio, et l'épinglage `#sha256=` fonctionne de la même manière ;
- un modèle qui fait référence à un paramètre que cette version de BunkerWeb ne possède pas est refusé dans son intégralité ;
- les modèles installés de cette manière sont en lecture seule dans l'UI web, et la tâche n'écrase jamais un modèle créé dans l'UI web, via l'API, ou par un plugin ;
- la suppression d'une URL supprime son modèle, sauf si un service ou les paramètres globaux l'utilisent encore. Dans ce cas, le modèle est conservé, un avertissement est journalisé, et il est supprimé dès que plus rien ne l'utilise ;
- si une URL échoue à se télécharger pendant une exécution, aucun modèle n'est supprimé pendant cette exécution.

### Manuelle

La première étape consiste à installer le plugin en plaçant ses fichiers dans le dossier de données correspondant `plugins` . La procédure dépend de votre intégration :

!!! warning "Installer un plugin manuel avant le démarrage du scheduler"
    Un répertoire de plugin copié dans `/data/plugins` (`/etc/bunkerweb/plugins` sous Linux) pendant que le scheduler fonctionne est conservé, mais il n'est installé qu'au prochain démarrage du scheduler : le dossier est analysé au démarrage. Pour utiliser un plugin tout de suite, installez-le via l'interface web ou l'API. Sous Linux et dans l'image tout-en-un, ne modifiez pas à la main le dossier d'un plugin installé pendant que le scheduler fonctionne : le plugin enregistré peut le remplacer. Une copie n'est déplacée dans `/var/lib/bunkerweb/replaced-plugins` que lorsque le worker effectue le remplacement, pas lorsque le scheduler le fait, par exemple après l'installation ou la mise à jour d'un autre plugin.

!!! info "Les plugins manuels invalides sont ignorés, pas supprimés"
    Un plugin manuel dont le `plugin.json` est illisible ou ne passe pas la validation n'est pas installé : le scheduler journalise la raison, laisse les fichiers intacts sur le disque et continue de fonctionner. Un plugin qui déclare une clé de paramètre, ou un `id` de paramètre, déjà utilisé par un plugin du cœur ou par un plugin déjà enregistré est refusé de la même manière, et le message nomme les deux plugins ; un plugin enregistré conserve toujours ses paramètres. Corrigez le problème signalé : le plugin est vérifié à nouveau la prochaine fois que le scheduler examine le dossier des plugins.

=== "Docker"

    Lors de l'utilisation de l'[intégration Docker](integrations.md#docker), les plugins doivent être placés dans le volume monté sur `/data/plugins` dans le conteneur du planificateur.

    La première chose à faire est de créer le dossier des plugins :

    ```shell
    mkdir -p ./bw-data/plugins
    ```

    Ensuite, vous pouvez déposer les plugins de votre choix dans ce dossier :

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* ./bw-data/plugins
    ```

    ??? warning "Utilisation d'un dossier local pour les données persistantes"
        Le planificateur s'exécute en tant qu'utilisateur non privilégié avec UID 101 et GID 101 à l'intérieur du conteneur. La raison en est la sécurité : en cas d'exploitation d'une vulnérabilité, l'attaquant n'aura pas de privilèges root complets (UID/GID 0).
        Mais il y a un inconvénient : si vous utilisez un **dossier local pour les données persistantes**, vous devrez **définir les permissions correctes** afin que l'utilisateur non privilégié puisse écrire des données dedans. Quelque chose comme ça devrait faire l'affaire :

        ```shell
        mkdir bw-data && \
        chown root:101 bw-data && \
        chmod 770 bw-data
        ```

        Alternativement, si le dossier existe déjà :

        ```shell
        chown -R root:101 bw-data && \
        chmod -R 770 bw-data
        ```

        Si vous utilisez [Docker en mode rootless](https://docs.docker.com/engine/security/rootless) ou [podman](https://podman.io/), les UID et GID dans le conteneur seront mappés à des valeurs différentes sur l'hôte. Vous devrez d'abord vérifier vos subuid et subgid initiaux :

        ```shell
        grep ^$(whoami): /etc/subuid && \
        grep ^$(whoami): /etc/subgid
        ```

        Par exemple, si vous avez une valeur de **100000**, l'UID/GID mappé sera **100100** (100000 + 100) :

        ```shell
        mkdir bw-data && \
        sudo chgrp 100100 bw-data && \
        chmod 770 bw-data
        ```

        Ou si le dossier existe déjà :

        ```shell
        sudo chgrp -R 100100 bw-data && \
        chmod -R 770 bw-data
        ```

    Ensuite, vous pouvez monter le volume lors du démarrage de votre stack Docker :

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

    Lors de l'utilisation de l'[intégration Docker autoconf](integrations.md#docker-autoconf), les plugins doivent être placés dans le volume monté sur `/data/plugins` dans le conteneur du planificateur.


    La première chose à faire est de créer le dossier des plugins :

    ```shell
    mkdir -p ./bw-data/plugins
    ```

    Ensuite, vous pouvez déposer les plugins de votre choix dans ce dossier :

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* ./bw-data/plugins
    ```

    Étant donné que le planificateur s'exécute en tant qu'utilisateur non privilégié avec UID et GID 101, vous devrez modifier les permissions :

    ```shell
    chown -R 101:101 ./bw-data
    ```

    Ensuite, vous pouvez monter le volume lors du démarrage de votre stack Docker :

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

    Lors de l'utilisation de l'[intégration Swarm](integrations.md#swarm), les plugins doivent être placés dans le volume monté sur `/data/plugins` dans le conteneur du planificateur.

    !!! info "Volume Swarm"
      La configuration d'un volume Swarm qui persistera lorsque le service du planificateur s'exécute sur différents nœuds n'est pas couverte dans cette documentation. Nous supposons que vous avez un dossier partagé monté sur `/shared` sur tous les nœuds.

    La première chose à faire est de créer le dossier des plugins :

    ```shell
    mkdir -p /shared/bw-plugins
    ```

    Ensuite, vous pouvez déposer les plugins de votre choix dans ce dossier :

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* /shared/bw-plugins
    ```

    Étant donné que le planificateur s'exécute en tant qu'utilisateur non privilégié avec UID et GID 101, vous devrez modifier les permissions :

    ```shell
    chown -R 101:101 /shared/bw-plugins
    ```

    Ensuite, vous pouvez monter le volume lors du démarrage de votre stack Swarm :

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

    Lors de l'utilisation de l'[intégration Kubernetes](integrations.md#kubernetes), les plugins doivent être placés dans le volume monté sur `/data/plugins` dans le conteneur du planificateur.

    La première chose à faire est de déclarer un [PersistentVolumeClaim](https://kubernetes.io/docs/concepts/storage/persistent-volumes/) qui contiendra nos données de plugins :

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

    Vous pouvez maintenant ajouter le montage de volume et un conteneur d'initialisation pour provisionner automatiquement le volume :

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
                  # Remplacez par votre propre secret, le même pour l'API, le worker et tous les clients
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

    Lors de l'utilisation de l'[intégration Linux](integrations.md#linux), les plugins doivent être écrits dans le dossier `/etc/bunkerweb/plugins` :

    ```shell
    git clone https://github.com/bunkerity/bunkerweb-plugins && \
    cp -rp ./bunkerweb-plugins/* /etc/bunkerweb/plugins && \
    chown -R nginx:nginx /etc/bunkerweb/plugins
    ```

## Écrire un plugin

### Structure

!!! tip "Plugins existants"

    Si la documentation n'est pas suffisante, vous pouvez consulter le code source existant des [plugins officiels](https://github.com/bunkerity/bunkerweb-plugins) et des [plugins core](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/src/common/core) (déjà inclus dans BunkerWeb mais ce sont des plugins, techniquement parlant).

À quoi ressemble la structure d'un plugin :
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

- **conf_name.conf** : Ajout de [configurations NGINX personnalisées](advanced.md#custom-configurations) (en tant que modèles Jinja2).

- **actions.py** : Script à exécuter sur le serveur Flask. Ce script s'exécute dans un contexte Flask, ce qui vous donne accès à des bibliothèques et des utilitaires tels que `jinja2` et `requests`.

- **hooks.py** : Fichier Python personnalisé qui contient les hooks de flask et qui sera exécuté lors du chargement du plugin.

- **template.html** : Page de plugin personnalisée accessible via l'interface utilisateur.

- **Dossier Blueprints (dans l'interface utilisateur) **:
  Ce dossier est utilisé pour remplacer les blueprints Flask existants ou en créer de nouveaux. À l'intérieur, vous pouvez inclure des fichiers de blueprint et un **** sous-dossier de modèles facultatif pour les modèles spécifiques aux blueprints.

- **jobs py file** : Fichiers Python personnalisés exécutés en tant que jobs par le planificateur.

- **Dossier bwcli** : Fichiers Python (ou exécutables) qui étendent la CLI `bwcli` via des commandes personnalisées.

- **my-template.json** : Ajoutez [des modèles personnalisés](concepts.md#templates) pour remplacer les valeurs par défaut des paramètres et appliquer facilement des configurations personnalisées.

- **plugin.lua** : Code exécuté sur NGINX à l'aide du [module NGINX LUA](https://github.com/openresty/lua-nginx-module).

- **plugin.json** : Métadonnées, paramètres et définitions de tâches pour votre plugin.

### Commencer

La première étape consiste à créer un dossier qui contiendra le plugin :

```shell
mkdir myplugin && \
cd myplugin
```

### Métadonnées

Un fichier nommé **plugin.json** et écrit à la racine du dossier du plugin doit contenir des métadonnées sur le plugin. En voici un exemple :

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

Voici le détail des champs :

|     Champ     | Obligatoire | Type  | Description                                                                                                                           |
| :-----------: | :---------: | :---: | :------------------------------------------------------------------------------------------------------------------------------------ |
|     `id`      |     oui     | corde | ID interne du plugin : doit être unique parmi les autres plugins (y compris les "core") et ne contenir que des caractères minuscules. |
|    `name`     |     oui     | corde | Nom de votre plugin.                                                                                                                  |
| `description` |     oui     | corde | Description de votre plugin.                                                                                                          |
|   `version`   |     oui     | corde | Version de votre plugin.                                                                                                              |
|   `stream`    |     oui     | corde | Informations sur la prise en charge des flux : `no`, `yes` ou `partial`.                                                              |
|  `settings`   |     oui     | Dict  | Liste des paramètres de votre plugin.                                                                                                 |
|    `jobs`     |     Non     | liste | Liste des jobs de votre plugin.                                                                                                       |
|    `bwcli`    |     Non     | dict  | Associer les noms de commandes CLI aux fichiers stockés dans le répertoire `bwcli` du plugin pour exposer les plugins CLI.            |
| `extensions`  |     Non     | dict  | Extensions optionnelles du plan de contrôle : routes API, tables de base de données, compilateur de configuration et déclarations. Voir [Extensions](#extensions). |

### Ordre d'exécution

Un plugin peut déclarer sa position dans une phase. La clé est facultative ; tout ce qui suit est une indication, pas une garantie.

```json
{
  "id": "myplugin",
  "order": {
    "ssl_certificate": { "after": ["certificates"] },
    "access": { "before": ["antibot"] }
  }
}
```

- Les noms de phase sont `init`, `init_worker`, `set`, `rewrite`, `access`, `content`, `ssl_client_hello`, `ssl_client_hello_default`, `ssl_certificate`, `ssl_certificate_default`, `header`, `log`, `preread`, `log_stream`, `log_default`, `timer` et `init_workers`. `headers` est accepté comme alias de `header`, comme dans `order.json`.
- `before` / `after` sont des listes d'identifiants de plugins. Un plugin indisponible, ou qui n'implémente pas la phase, est ignoré avec un avertissement dans le journal d'erreurs de BunkerWeb. Au plus cinq de ces identifiants sont nommés par plugin et par phase ; le reste est résumé dans une seule ligne `… more unknown order id(s) for phase <phase>`, afin qu'une longue liste ne puisse pas inonder le journal.
- Les déclarations mutuellement contradictoires (un cycle) sont abandonnées avec un avertissement : les déclarations des plugins du cycle sont ignorées et l'ordre est recalculé en tenant compte des contraintes de tous les autres plugins ; ce n'est que si cette nouvelle tentative échoue aussi que l'ordre par défaut est conservé. Un bloc `order` malformé est également signalé par un avertissement puis abandonné ; le plugin continue de se charger. La vérification est tout-ou-rien et identique dans le générateur de configuration et dans le runtime : une seule entrée invalide — une valeur qui n'est pas une chaîne, un identifiant qui ne correspond pas à `[A-Za-z0-9_.-]{1,64}` ou `"*"`, un nom de phase inconnu, une clé inconnue à côté de `before`/`after`, un `before`/`after` qui n'est pas une liste — supprime **la totalité de la clé `order`**, y compris les phases qui étaient bien formées. Corrigez l'entrée signalée et le reste de la déclaration revient. Une liste `before`/`after` vide, un objet de phase vide et un `order` vide sont tous acceptés et signifient « aucune contrainte ».
- `before` / `after` peuvent contenir le joker `"*"`, qui désigne tout autre plugin implémentant cette phase et n'étant pas lui-même contraint par rapport à moi. `"before": ["*"]` place un plugin avant tout plugin qui ne s'épingle pas lui-même, et `"after": ["*"]` le place en dernier. Les plugins partageant le même joker conservent leur ordre de liste par défaut ; un identifiant de plugin explicite l'emporte sur le joker d'un autre plugin.

Une fois l'initialisation terminée, le `plugins_order` calculé est figé : déclarez `order` dans le manifeste plutôt que d'essayer de le modifier depuis le code du plugin.

**Priorité dans une phase**, de la plus forte à la plus faible :

1. le paramètre `PLUGINS_ORDER_<PHASE>` de l'opérateur (global ou par service) ;
2. les contraintes `order` déclarées, résolues par un tri stable ;
3. les plugins PRO par ordre alphabétique, puis les plugins externes par ordre alphabétique, puis les plugins cœur selon `order.json`, puis les plugins cœur restants par ordre alphabétique.

Chaque paramètre comporte les champs suivants (la clé est l'ID des paramètres utilisés dans une configuration) :

|   Champ    | Obligatoire | Type  | Description                                                                       |
| :--------: | :---------: | :---: | :-------------------------------------------------------------------------------- |
| `context`  |     oui     | corde | Contexte du cadre : `multisite` ou `global`.                                      |
| `default`  |     oui     | corde | Valeur par défaut du paramètre.                                                   |
|   `help`   |     oui     | corde | Texte d'aide sur le plugin (affiché dans l'interface utilisateur Web).            |
|    `id`    |     oui     | corde | ID interne utilisé par l'interface utilisateur web pour les éléments HTML.        |
|  `label`   |     oui     | corde | Étiquette affichée par l'interface utilisateur Web.                               |
|  `regex`   |     oui     | corde | L'expression régulière utilisée pour valider la valeur fournie par l'utilisateur. |
|   `type`   |     oui     | corde | Le type du champ : `text`, `check`, `select` ou `password`.                       |
| `multiple` |     Non     | corde | ID unique pour regrouper plusieurs paramètres avec des chiffres comme suffixe.    |
|  `select`  |     Non     | liste | Liste des valeurs de chaîne possibles lorsque est `type` . `select`               |

Chaque emploi comporte les champs suivants :

|  Champ  | Obligatoire | Type  | Description                                                                                                                                                  |
| :-----: | :---------: | :---: | :----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `name`  |     oui     | corde | Nom de l'emploi.                                                                                                                                             |
| `file`  |     oui     | corde | Nom du fichier à l'intérieur du dossier jobs.                                                                                                                |
| `every` |     oui     | corde | Fréquence de planification des tâches : `minute`, `hour`, `day` `week` , ou `once` (pas de fréquence, une seule fois avant de (ré)générer la configuration). |
| `reload` | non | bool | Indique si un changement issu de ce job doit déclencher un reload des instances BunkerWeb. Par défaut `false`. |
| `async` | non | bool | Indique si le job est routé vers la file `heavy`. Des processus default/heavy séparés s'exécutent par défaut ; voir [Isolation des files de workers](concepts.md#worker-queue-isolation). Par défaut `false`. |
| `regenerate` | non | bool | Indique si un changement issu de ce job nécessite que la configuration NGINX soit **rendue à nouveau**, et pas seulement livrée. Par défaut `false`. |

Les tâches lourdes principales sont `backup-data`, `bunkernet-register`, `bunkernet-data`, `push-configs`, `certbot-new`, `certbot-renew`, `download-plugins`, `download-crs-plugins` et `download-pro-plugins` ; le routage suit le drapeau `async` du manifeste, pas le nom de la tâche.

!!! info "Un manifeste refusé est refusé partout"

    Un `plugin.json` qui échoue à l'une des limites ci-dessous est refusé à la fois par le générateur
    de configuration (Python) et par le runtime NGINX (Lua) : il est retiré de la configuration
    générée et n'est jamais chargé, ordonné ni exécuté. Le refus est journalisé comme une erreur
    `ERROR` nommant l'identifiant du plugin, le fichier, le champ en échec et la limite.

    Les limites de longueur sont mesurées en **octets UTF-8**, pas en caractères. `id`, `version`
    et l'`id` du paramètre sont exclusivement ASCII, donc le nombre d'octets et de caractères
    coïncide toujours pour ces champs.

    | Champ | Limite |
    | :---: | :--- |
    | `id` | lettres ASCII, chiffres, `.`, `_`, `-` uniquement, 1-64 octets |
    | `name` | 128 octets max |
    | `description` | 256 octets max |
    | `version` | doit correspondre à `\d+\.\d+(\.\d+)?` (chiffres ASCII uniquement) |
    | `stream` | l'une des valeurs `yes`, `no`, `partial` |
    | `id` du paramètre | lettres ASCII majuscules, chiffres, `_` uniquement, 1-256 octets |
    | `context` du paramètre | l'une des valeurs `global`, `multisite` |
    | `default` du paramètre | 4096 octets max |
    | `help` du paramètre | 512 octets max |
    | `label` du paramètre | 256 octets max |
    | `regex` du paramètre | 1024 octets max |
    | `type` du paramètre | l'une des valeurs `password`, `text`, `number`, `file`, `check`, `select`, `multiselect`, `multivalue`, `size`, `duration` |

    `extensions` n'est validé que côté Python : le runtime NGINX ne le lit jamais. Les champs de
    job (`jobs[]`) sont également réservés à Python car c'est le Worker qui les distribue.

### Extensions {#extensions}

L'objet optionnel `extensions` permet à un plugin d'étendre le plan de contrôle, pas seulement le runtime NGINX. Il contient les clés ci-dessous ; toute autre clé est ignorée. Un manifeste dont `extensions` ne contient aucune des clés `api`, `db`, `config`, `activation` ou `certificate_source` est refusé.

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

| Clé | Charge du code de plugin | Objectif |
| --- | :---: | --- |
| `api` | oui | Ajoute des routes à l'[API](api.md), montées sur `/<id du plugin>`. |
| `db` | oui | Ajoute des tables à la base de données centrale, et éventuellement des méthodes de requête. |
| `config` | oui | Compile les documents stockés en paramètres et un fichier de données à chaque génération de configuration. |
| `activation` | non | Indique à l'UI web quels paramètres activent le plugin pour un service. |
| `certificate_source` | non | Enregistre le plugin comme propriétaire de certificats dans l'inventaire des certificats. |
| `downgrade` | non | Déclare les versions de BunkerWeb prises en charge par le plugin, pour la vérification de rétrogradation. |

Les chemins de module (`module`, `models`, `methods`) doivent être des fichiers `.py` situés à l'intérieur du dossier du plugin, exprimés comme un chemin relatif sans `..`.

!!! warning "Le code d'extension s'exécute au sein du plan de contrôle"
    `api`, `db` et `config` exécutent le code Python du plugin au sein de l'API, du planificateur et des workers. Les plugins cœur et PRO sont de confiance. Les extensions `api`, `db` et `config` d'un plugin externe sont ignorées, avec un avertissement nommant le plugin, sauf si `PLUGIN_API_EXTENSIONS_ALLOW_EXTERNAL=yes` est défini sur ces composants. Même dans ce cas, les plugins PRO et externes ne sont chargés que lorsque leurs fichiers sur disque correspondent à l'empreinte enregistrée au moment de l'installation du plugin ; une différence ou un enregistrement manquant refuse l'extension avant que le moindre de ses codes ne soit importé. `activation`, `certificate_source` et `downgrade` ne chargent aucun code et sont lus pour chaque plugin.

#### `api`

Le fichier nommé par `module` doit exposer `router = APIRouter(...)` (FastAPI). L'API le découvre au démarrage et le monte sur `/<id du plugin>` ; `prefix` est facultatif et, s'il est présent, doit être égal à `/<id du plugin>`. Le garde d'authentification et le limiteur de débit sont injectés au moment du montage du routeur, si bien que chaque route du plugin exige un jeton valide et compte dans la limite de débit sans que le plugin n'ait à déclarer ni l'un ni l'autre. Un plugin dont le préfixe entre en collision avec une route déjà existante (une route cœur comme `/instances`, ou un autre plugin) n'est pas monté, et l'API journalise `Refusing to mount plugin <id>: prefix /<id> collides with an existing router`. Un plugin dont l'import échoue est journalisé puis écarté ; le reste de l'API continue de fonctionner.

Les plugins cœur `bunkernet`, `customcert`, `letsencrypt`, `selfsigned` et `workflows` utilisent ce mécanisme, ce qui explique que leurs routes apparaissent sous leur propre préfixe dans la [carte des capacités](api.md#api-surface-capability-map).

#### `db`

`models` nomme un module déclarant des tables SQLAlchemy sur le `Base` partagé ; `methods` nomme éventuellement un module contenant un mixin de base de données. Les tables doivent être nommées avec le préfixe `bw_<id du plugin>_`, les caractères `-` et `.` de l'identifiant étant remplacés par `_`. Le préfixe est calculé à partir de l'identifiant : `table_prefix` est facultatif et, s'il est présent, doit lui être égal, et un module qui enregistre une table en dehors de ce préfixe est refusé. Deux plugins dont les identifiants se réduisent au même préfixe (`a-b` et `a_b`) sont tous deux refusés.

#### `config`

`module` doit exposer `compile_config(db, config, logger)`, appelée une fois par génération de configuration et renvoyant `{"variables": {...}, "data": {...}}`. `variables` est fusionné dans les paramètres que voient les templates. Chaque valeur doit être une chaîne, et chaque nom doit commencer par l'identifiant du plugin en majuscules (avec `-` et `.` remplacés par `_`) suivi de `_` ; un nom qui correspond à un paramètre existant doit être un paramètre que le plugin lui-même déclare. `data`, lorsqu'il est présent, est écrit en JSON dans `/var/cache/bunkerweb/<id du plugin>/config.json` et livré aux instances avec le reste du cache de tâches. Chaque compilateur s'exécute avant que quoi que ce soit ne soit écrit, et toute erreur interrompt toute la génération : les instances continuent de servir leur dernière configuration valide.

#### `activation`

Soit `"always"`, pour un plugin toujours appliqué et sans interrupteur, soit une correspondance entre les paramètres propres du plugin et leur valeur inactive, telle que `{"USE_LIMIT_REQ": "no", "USE_LIMIT_CONN": "no"}`. Le plugin est considéré comme actif sur un service dès qu'un paramètre listé diffère de sa valeur inactive ; l'UI web s'en sert pour afficher et basculer les plugins par service. Une correspondance nommant un paramètre que le plugin ne déclare pas est ignorée dans son intégralité, et l'UI se rabat sur la recherche d'un paramètre `USE_<ID DU PLUGIN>`.

#### `certificate_source`

`{"label": "Let's Encrypt", "renews": true}` déclare que le plugin peut posséder des certificats dans l'inventaire centralisé des certificats. `label` est le nom affiché pour la source (le nom du plugin par défaut) et `renews` indique si la source renouvelle elle-même ses certificats (`false` par défaut). Les sources déclarées s'ajoutent aux sources intégrées `letsencrypt`, `customcert` et `selfsigned` ; ensemble elles forment la liste renvoyée par `GET /certificates/sources`, et un certificat ne peut être créé, rafraîchi ou filtré qu'avec une source de cette liste. La liste est relue à chaque appel, si bien qu'une source nouvellement installée est acceptée sans rien redémarrer. La déclaration n'accorde aucun accès par elle-même : le plugin continue d'écrire les certificats via ses propres routes API ou tâches protégées.

#### `downgrade`

`{"min_version": "1.7.0", "max_version": "1.7.9"}` indique les versions de BunkerWeb prises en charge par un plugin non-cœur (PRO, externe ou installé via l'UI) ; les deux bornes sont facultatives. La vérification de rétrogradation du plugin `backup` s'en sert : un plugin dont la plage exclut la version cible, ou un plugin non-cœur sans bloc `downgrade` du tout, limite la rétrogradation à une restauration. Les plugins cœur n'en ont pas besoin. Comme un bloc `downgrade` seul ne satisfait pas la règle ci-dessus, déclarez-le à côté d'au moins une des autres clés.

Les traductions de plugins ne sont pas une clé `extensions` : voir [Traductions des plugins](#plugin-translations).

### Commandes CLI

Les plugins peuvent étendre l'outil `bwcli` avec des commandes personnalisées qui s'exécutent sous `bwcli plugin <plugin_id> ...` :

1. Ajoutez un répertoire `bwcli` dans votre plugin et déposez-y un fichier par commande (par exemple `bwcli/list.py`). La CLI ajoute le chemin du plugin à `sys.path` avant d'exécuter le fichier.
2. Déclarez les commandes dans la section optionnelle `bwcli` de `plugin.json`, en associant chaque nom de commande à son nom de fichier exécutable.

```json
{
  "bwcli": {
    "list": "list.py",
    "save": "save.py"
  }
}
```

Le planificateur expose automatiquement les commandes déclarées une fois le plugin installé. Les plugins principaux, tels que `backup` dans `src/common/core/backup`, suivent le même modèle.

### Configurations

Vous pouvez ajouter des configurations NGINX personnalisées en ajoutant un dossier nommé **confs** avec un contenu similaire aux [configurations personnalisées](advanced.md#custom-configurations). Chaque sous-dossier à l'intérieur des **confs** contiendra  des modèles [jinja2](https://jinja.palletsprojects.com) qui seront générés et chargés dans le contexte correspondant (`http` `server-http` `default-server-http` `stream` `server-stream`, , `modsec` `modsec-crs`, `crs-plugins-before` et `crs-plugins-after`).

Voici un exemple de fichier de modèle de configuration à l'intérieur du dossier **confs/server-http** nommé **example.conf** :

```nginx
location /setting {
  default_type 'text/plain';
    content_by_lua_block {
        ngx.say('{{ DUMMY_SETTING }}')
    }
}
```

`{{ DUMMY_SETTING }}` sera remplacée par la valeur de la `DUMMY_SETTING` choisie par l'utilisateur du plugin.

### Modèles

Pour  plus d'informations[, consultez la documentation des ](concepts.md#templates)modèles.

### LUA

#### Scénario principal

Sous le capot, BunkerWeb utilise le [module LUA de NGINX](https://github.com/openresty/lua-nginx-module) pour exécuter du code dans NGINX. Les plugins qui ont besoin d'exécuter du code doivent fournir un fichier lua dans le répertoire racine du dossier du plugin en utilisant la `id` valeur de **plugin.json** comme nom. Voici un exemple nommé **myplugin.lua** :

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

Les fonctions déclarées sont automatiquement appelées dans des contextes spécifiques. Voici le détail de chaque fonction :

|   Fonction    |                                           Contexte                                            | Description                                                                                                                                                                                                 | Valeur de retour                                                                                                                                                                                                                                                                                                                                                                                |
| :-----------: | :-------------------------------------------------------------------------------------------: | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
|    `init`     |           [init_by_lua](https://github.com/openresty/lua-nginx-module#init_by_lua)            | Appelé lorsque NGINX vient de démarrer ou a reçu un ordre de rechargement. Le cas d'utilisation typique consiste à préparer toutes les données qui seront utilisées par votre plugin.                       | `ret`, `msg`<ul><li>`ret` (booléen) : true s'il n'y a pas d'erreur ou sinon false</li><li>`msg` (chaîne) : message de réussite ou d'erreur</li></ul>                                                                                                                                                                                                                                            |
|     `set`     |            [set_by_lua](https://github.com/openresty/lua-nginx-module#set_by_lua)             | Appelé avant chaque requête reçue par le serveur. Le cas d'utilisation typique est celui de l'informatique avant la phase d'accès.                                                                          | `ret`, `msg`<ul><li>`ret` (booléen) : true s'il n'y a pas d'erreur ou sinon false</li><li>`msg` (chaîne) : message de réussite ou d'erreur</li></ul>                                                                                                                                                                                                                                            |
|   `access`    |         [access_by_lua](https://github.com/openresty/lua-nginx-module#access_by_lua)          | Appelé à chaque requête reçue par le serveur. Le cas d'utilisation typique consiste à effectuer les vérifications de sécurité ici et à refuser la demande si nécessaire.                                    | `ret`, `msg`,`status`,`redirect`<ul><li>`ret` (booléen) : true si pas d'erreur ou sinon false</li><li>`msg` (chaîne) : message de réussite ou d'erreur</li><li>`status` (nombre) : interrompt le processus en cours et renvoie [l'état HTTP](https://github.com/openresty/lua-nginx-module#http-status-constants)</li><li>`redirect` (URL) : si défini, redirigera vers l'URL</li></ul>  donnée |
|     `log`     |            [log_by_lua](https://github.com/openresty/lua-nginx-module#log_by_lua)             | Appelé lorsqu'une requête est terminée (et avant qu'elle ne soit consignée dans les journaux d'accès). Le cas d'utilisation typique est de créer des statistiques ou de calculer des compteurs par exemple. | `ret`, `msg`<ul><li>`ret` (booléen) : true s'il n'y a pas d'erreur ou sinon false</li><li>`msg` (chaîne) : message de réussite ou d'erreur</li></ul>                                                                                                                                                                                                                                            |
| `log_default` |            [log_by_lua](https://github.com/openresty/lua-nginx-module#log_by_lua)             | Identique mais `log` uniquement appelé sur le serveur par défaut.                                                                                                                                           | `ret`, `msg`<ul><li>`ret` (booléen) : true s'il n'y a pas d'erreur ou sinon false</li><li>`msg` (chaîne) : message de réussite ou d'erreur</li></ul>                                                                                                                                                                                                                                            |
|   `preread`   | [](https://github.com/openresty/stream-lua-nginx-module#preread_by_lua_block)  preread_by_lua | Similaire à la `access` fonction mais pour le mode flux.                                                                                                                                                    | `ret`, `msg`,`status`<ul><li>`ret` (booléen) : true s'il n'y a pas d'erreur ou sinon false</li><li>`msg` (chaîne) : message de réussite ou d'erreur</li><li>`status` (nombre) : interrompre le processus en cours et [renvoyer l'état](https://github.com/openresty/lua-nginx-module#http-status-constants)</li></ul>                                                                           |
| `log_stream`  |      [log_by_lua](https://github.com/openresty/stream-lua-nginx-module#log_by_lua_block)      | Similaire à la `log` fonction mais pour le mode flux.                                                                                                                                                       | `ret`, `msg`<ul><li>`ret` (booléen) : true s'il n'y a pas d'erreur ou sinon false</li><li>`msg` (chaîne) : message de réussite ou d'erreur</li></ul>                                                                                                                                                                                                                                            |

**Hook TLS ClientHello.** Un plugin peut aussi voir chaque handshake TLS avant le choix du certificat, pour le serveur par défaut et pour chaque service, en exportant depuis son module Lua principal une fonction de niveau module (pas une méthode, afin qu'aucun objet plugin ne soit créé par handshake) :

```lua
-- dans myplugin/myplugin.lua
function myplugin.client_hello(hello)
    -- hello (lecture seule) : service (nil sur le serveur par défaut), ip (nil si l’adresse du client est inconnue), raw et family
    -- (adresse binaire du pair fournie par ngx.ssl.raw_client_addr()), quic, proxy_protocol, real_ip, trusted, peer_trusted
    return nil -- ou "drop" / "detect" et un motif
end
```

Retournez `"drop"` pour interrompre le handshake, `"detect"` pour seulement journaliser qu'il serait rejeté, ou rien pour le laisser passer. Une erreur ou toute autre valeur laisse passer le handshake. La fonction s'exécute pour chaque handshake, exactement une fois, et **ne doit pas faire de yield** : pas de Redis, pas de cosocket, pas de `ngx.var`, pas de `resty.lock`, pas de sleep. Les appels aux dictionnaires partagés et `ngx.timer.at(0, ...)` sont permis. L'ordre des plugins qui l'exportent suit `PLUGINS_ORDER_SSL_CLIENT_HELLO`. Un plugin qui exporte `client_hello` n'est pas appelé via sa méthode `ssl_client_hello_default` sur le serveur par défaut. Les plugins peuvent détecter la prise en charge avec `require("bunkerweb.tlsdrop").CLIENT_HELLO_PLUGIN_HOOK == 1`. `hello.peer_trusted` vaut vrai lorsque le pair du socket correspond aux réseaux de confiance de l'IP réelle du protocole PROXY, même lorsque l'adresse de l'en-tête PROXY est identique à l'adresse du pair ; il vaut faux lorsqu'aucune liste de confiance n'est configurée. `hello.ip` et `hello.trusted` ne changent pas.

Un plugin qui bannit depuis le ClientHello peut passer `{ if_absent = true }` en dernier argument de `utils.add_ban` : le bannissement n'est écrit que s'il n'en existe aucun pour cette adresse et cette portée, dans le dictionnaire partagé et dans Redis, et un bannissement existant n'est jamais remplacé ni prolongé. Le premier résultat est alors `"added"`, `"exists"` ou `"error"` (suivi d'un message) au lieu d'un booléen. Les plugins peuvent détecter la prise en charge avec `utils.ADD_BAN_IF_ABSENT == 1`.

#### Bibliothèques

Toutes les directives du [module LUA NGINX](https://github.com/openresty/lua-nginx-module) sont disponibles et  le [module LUA de flux NGINX](https://github.com/openresty/stream-lua-nginx-module). En plus de cela, vous pouvez utiliser les bibliothèques LUA incluses dans BunkerWeb : voir [ce script](https://github.com/bunkerity/bunkerweb/blobsrc/deps/clone.sh) pour la liste complète.

Si vous avez besoin de bibliothèques supplémentaires, vous pouvez les mettre dans le dossier racine du plugin et y accéder en les préfixant avec votre ID de plugin. Voici un exemple de fichier nommé **mylibrary.lua** :

```lua
local _M = {}

_M.dummy = function ()
	return "dummy"
end

return _M
```

Et voici comment vous pouvez l'utiliser à partir du fichier **myplugin.lua** :

```lua
local mylibrary = require "myplugin.mylibrary"

...

mylibrary.dummy()

...
```

#### Aides

Certains modules d'aide fournissent des aides utiles courantes :

- `self.variables` : permet d'accéder et de stocker les attributs des plugins
- `self.logger` : journaux d'impression
- `bunkerweb.utils` : diverses fonctions utiles
- `bunkerweb.datastore` : accéder aux données globales partagées sur une instance (magasin de clés/valeurs)
- `bunkerweb.clusterstore` : accéder à un magasin de données Redis partagé entre les instances de BunkerWeb (magasin clé/valeur)

Pour accéder aux fonctions, il faut d'abord **demander** les modules :

```lua
local utils       = require "bunkerweb.utils"
local datastore   = require "bunkerweb.datastore"
local clustestore = require "bunkerweb.clustertore"
```

Récupérer une valeur de réglage :

```lua
local myvar = self.variables["DUMMY_SETTING"]
if not myvar then
    self.logger:log(ngx.ERR, "can't retrieve setting DUMMY_SETTING")
else
    self.logger:log(ngx.NOTICE, "DUMMY_SETTING = " .. value)
end
```

Stockez quelque chose dans le cache local :

```lua
local ok, err = self.datastore:set("plugin_myplugin_something", "somevalue")
if not ok then
    self.logger:log(ngx.ERR, "can't save plugin_myplugin_something into datastore : " .. err)
else
    self.logger:log(ngx.NOTICE, "successfully saved plugin_myplugin_something into datastore")
end
```

Vérifiez si une adresse IP est globale :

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

!!! tip "Plus d'exemples"

    Si vous souhaitez voir la liste complète des fonctions disponibles, vous pouvez consulter les fichiers présents dans le [répertoire lua](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/src/bw/lua/bunkerweb) du dépôt.

#### Appliquer des paramètres sans rechargement {#applying-settings-without-a-reload}

BunkerWeb peut [appliquer une modification de paramètres ou de fichiers de tâches sans recharger NGINX](concepts.md#applying-a-change), lorsque le plugin le permet. Un plugin qui ne déclare rien n'a rien à changer : ses paramètres et les nouveaux fichiers de ses tâches rechargent NGINX, rien ne reste donc périmé (voir les limites à la fin de cette section).

Pour le permettre, définissez `hot_apply` sur la classe du plugin. Après une modification, chaque worker en cours d'exécution rappelle `init()` depuis un timer, avec les nouveaux paramètres, puis bascule sur ceux-ci.

```lua
local class = require "middleclass"
local plugin = require "bunkerweb.plugin"
local utils = require "bunkerweb.utils"

local myplugin = class("myplugin", plugin)

-- init() peut être rappelée, avec de nouveaux paramètres, dans un worker en service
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
    -- Stockage du worker (dernier argument). Écrit à chaque fois, même vide.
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

| Champ | Signification |
| --- | --- |
| `reload = { SETTING = true }` | Paramètres de votre plugin qui nécessitent encore un rechargement, par exemple un paramètre conservé par un objet construit une fois par worker. Pour un paramètre `multiple`, donnez le nom sans le numéro. |
| `with = { SETTING = true }` | Paramètres globaux, ou d'un autre plugin, pour lesquels `init()` doit être rappelée. Les lectures de `init()` sont enregistrées : ce champ n'est utile que pour un paramètre lu dans certaines configurations seulement. |
| `cache = true` | `init()` lit les fichiers sous `/var/cache/bunkerweb/<plugin_id>/` : de nouveaux fichiers à cet endroit rappellent `init()` au lieu de recharger. Ne le définissez que si aucun autre plugin ne lit ces fichiers à son démarrage et qu'aucune directive NGINX ne les charge. |

Comme `init()` s'exécute alors dans un timer d'un worker en service :

- elle n'a ni `self.ctx` ni cosocket (aucun appel Redis, DNS ou HTTP), et ne doit pas écrire dans un dictionnaire partagé (`set()` sans `true` en dernier argument) ;
- conservez ce qu'elle construit à partir des paramètres dans le stockage du worker, pas dans une variable de module ;
- écrivez chaque entrée à chaque fois, même vide : une entrée non écrite garde sa valeur précédente. Ne supprimez ni ne videz les entrées du stockage du worker, les requêtes en cours les lisent encore ;
- si elle échoue, BunkerWeb recharge NGINX à la place.

`init_worker()` et `init_workers()` ne sont pas rappelées. Lorsque ce qu'elles mettent en place dépend d'un paramètre, inscrivez ce paramètre dans `reload` ou ajoutez une méthode `swapped()`. Elle s'exécute dans chaque worker juste après la bascule, quand un paramètre du plugin, un paramètre lu par son `init()` ou ses fichiers de cache ont changé, et renvoie `self:ret(...)` comme les autres méthodes. Elle n'a pas non plus de cosocket : utilisez `ngx.timer.at(0, ...)` pour les appels réseau. Les nouveaux paramètres sont déjà en service à ce moment, un échec est donc seulement journalisé.

BunkerWeb enregistre les paramètres que chaque plugin lit à son démarrage, si bien qu'un plugin ne peut pas manquer la modification d'un paramètre global ou d'un autre plugin. Si `init()` l'a lu, `init()` est rappelée quand le plugin déclare `hot_apply`, sinon NGINX est rechargé. S'il a été lu au moment du `require` ou par `init_worker()`/`init_workers()`, NGINX est rechargé sauf si le plugin a `swapped()`. Dans ce cas, lisez aussi le paramètre dans `init()`, pour que `swapped()` soit appelée pour lui.

BunkerWeb ne peut pas voir les cas suivants. Évitez-les, sinon une modification peut laisser d'anciennes valeurs en service, avec ou sans `hot_apply` :

- un plugin qui lit lui-même `variables.env` ;
- une valeur lue pendant une requête ou un timer et conservée dans une variable de module ;
- des fichiers de cache d'un autre plugin lus au démarrage ;
- un paramètre lu depuis un thread léger lancé par `init()`.

### Emplois

BunkerWeb utilise un planificateur de tâches interne pour des tâches périodiques telles que le renouvellement des certificats avec certbot, le téléchargement de listes noires, le téléchargement de fichiers MMDB, ... Vous pouvez ajouter des tâches de votre choix en les plaçant dans un sous-dossier nommé **tâches** et en les répertoriant dans le  fichier de métadonnées **plugin.json**. N'oubliez pas d'ajouter les permissions d'exécution pour tout le monde afin d'éviter tout problème lorsqu'un utilisateur clone et installe votre plugin.

Le code de sortie d'un job est un protocole : `sys.exit(1)` signifie « quelque chose a changé », ce qui livre le répertoire de cache du job (`/var/cache/bunkerweb/<plugin_id>/`) aux instances et leur demande de l'appliquer, ce qui recharge NGINX sauf si le plugin déclare [`cache = true`](#applying-settings-without-a-reload). `sys.exit(0)` signifie que le job a réussi et n'a rien changé ; `sys.exit(3)` signifie que le job a modifié quelque chose mais que l'exécution a échoué (par exemple un renouvellement réussi pour certains certificats et échoué pour d'autres) : l'exécution est enregistrée comme échouée, mais le répertoire de cache est tout de même livré et le rechargement tout de même demandé ; tout autre code est un échec. Retourner une valeur au lieu de faire exit ne fait rien — les valeurs de retour sont ignorées et enregistrées comme `0`.

Livrer le cache suffit tant que les instances lisent vos fichiers à l'**exécution**. Si l'un de vos templates `confs/` *lit* ce que le job a écrit — en insérant une liste téléchargée, ou en sondant un certificat en cache avec `is_file()` — alors cela ne suffit pas : la configuration que les instances rechargent est celle qui a été rendue avant l'exécution de votre job, et elle ne mentionne pas le nouveau contenu. Déclarez `"regenerate": true` sur ce job et BunkerWeb rend à nouveau la configuration, la livre et recharge. Cela coûte un rendu complet plus une dispatch supplémentaire des jobs de votre plugin, ne l'activez donc que lorsqu'un template lit réellement le cache, et assurez-vous que le job sorte avec `0` quand il n'a rien de nouveau à écrire.

L'indicateur se déclenche à **chaque** sortie `1`. Si votre job veut un rendu sous une condition plus étroite — il sort avec `1` pour faire livrer de nouveaux fichiers, mais seules certaines de ces exécutions changent ce qu'un template produirait — laissez l'indicateur désactivé et demandez le rendu vous-même, sous votre propre condition : `JOB.db.checked_changes(["config"], plugins_changes=["<your plugin id>"], value=True)`. Ne faites pas les deux : déclarer l'indicateur *et* l'appeler à la main provoque deux rendus. Le job fourni `modsecurity/download-crs-plugins` en est l'exemple détaillé.

!!! warning "Les clés inconnues sont refusées"
    Les entrées de job acceptent `name`, `file`, `every`, `reload`, `async` et `regenerate`, et rien d'autre. Une clé mal orthographiée (`"regenrate"`) fait échouer la validation de tout le plugin et le fait ignorer, la clé fautive étant nommée dans les journaux — délibérément, pour qu'une faute de frappe ne puisse pas désactiver silencieusement un indicateur.

#### Entrées sensibles du cache des jobs {#sensitive-job-cache-entries}

Un job qui met un secret en cache (une clé propre à l’installation, un jeton, des identifiants) marque l’entrée comme sensible par son nom stocké :

- Le nom est exactement `secret`, ou se termine par `.secret` (par exemple `token.secret`). La comparaison est sensible à la casse : `SECRET` et `token.SECRET` sont des noms ordinaires.
- Un `.tgz` final est ignoré : un répertoire mis en cache avec `cache_dir` est donc sensible si son propre nom suit la règle. `state.secret` est stocké sous `folder:<chemin>/state.secret.tgz`. Seul le dernier composant du chemin compte, `folder:<chemin>/secret/other.tgz` est une entrée ordinaire.

La lecture d’une entrée sensible est alors restreinte :

- **API** : `GET /cache/{service}/{plugin}/{job}/{file}` renvoie `403` sauf si l’appelant s’est authentifié en HTTP Basic comme administrateur de l’API ou avec l’`API_TOKEN`. Un jeton Biscuit est refusé même s’il a été émis pour un administrateur. `GET /cache?with_data=true` omet `data` et `printable` pour ces entrées et garde les métadonnées (nom, checksum, dernière mise à jour). `DELETE` est inchangé.
- **Interface web** : l’affichage et le téléchargement renvoient `403` sauf pour un super administrateur (l’indicateur `admin`, pas un rôle attribué). La page du cache continue de lister l’entrée.

La restriction porte sur la lecture par l’API et par l’interface web. Elle ne chiffre pas les octets stockés, ne masque ni le nom ni le checksum, et ne change pas la façon dont le scheduler restaure le fichier. Les entrées déjà nommées `secret` ou `*.secret`, et les entrées du cœur qui contiennent des clés privées ou des identifiants sous des noms fixes (clés privées de certificats, identifiants et archive Let's Encrypt, clés clientes mTLS vers l’upstream, configuration CrowdSec et archive de sauvegarde de failover, qui regroupe tout le cache des jobs), sont restreintes sans renommage.

Pour s’appuyer sur la restriction, détectez-la à l’exécution, car un cœur plus ancien sert toute entrée à tout appelant de l’API muni d’un Biscuit `cache_read` :

```python
try:
    from common_utils import SENSITIVE_JOB_CACHE_SUPPORTED  # type: ignore
except ImportError:
    SENSITIVE_JOB_CACHE_SUPPORTED = False
```

### Page du plugin {#plugin-page}

Tout ce qui concerne l'interface utilisateur web se trouve dans le sous-dossier **ui** comme nous l'avons vu dans la [section précédente sur la structure.](#structure).

#### Conditions préalables

Lorsque vous souhaitez créer une page de plugin, vous avez besoin de deux fichiers :

- **template.html** qui seront accessibles avec un **GET /plugins/<*plugin_id*>**.

- **actions.py** où vous pouvez ajouter des scripts et de la logique avec un **POST /plugins/<*plugin_id*>**. Notez que ce fichier **a besoin d'une fonction portant le même nom que le plugin** pour fonctionner. Ce fichier est nécessaire même si la fonction est vide.

#### Exemple de base

!!! info "Modèle Jinja 2"
    Le  fichier **template.html** est un modèle Jinja2, veuillez vous référer à la [documentation Jinja2](https://jinja.palletsprojects.com) si nécessaire.

Nous pouvons mettre de côté le ** fichier actions.py** et commencer à **utiliser uniquement le modèle dans une situation GET**. Le modèle peut accéder au contexte de l'application et aux libs, ce qui vous permet d'utiliser les utilitaires Jinja, request ou flask.

Par exemple, vous pouvez obtenir les arguments de requête dans votre modèle comme ceci :

```html
<p>request args : {{ request.args.get() }}.</p>
```

#### Actions.py

!!! warning "Jeton CSRF"

    Notez que chaque soumission de formulaire est protégée par un jeton CSRF ; vous devrez inclure l'extrait suivant dans vos formulaires :
    ```html
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}" />
    ```

Vous pouvez alimenter votre page de plugin avec des scripts supplémentaires avec le ** fichier actions.py** lors de l  'envoi d'un **POST /plugins/<*plugin_id*>**.

Vous avez deux fonctions par défaut dans **actions.py** :

**pre_render fonction**

Cela vous permet de récupérer les données lorsque vous **OBTENEZ** le modèle, et d'utiliser les données avec la variable pre_render disponible dans Jinja pour afficher le contenu de manière plus dynamique.

```python
def pre_render(**kwargs)
  return <pre_render_data>
```

BunkerWeb vous enverra ce type de réponse :


```python
return jsonify({"status": "ok|ko", "code" : XXX, "data": <pre_render_data>}), 200
```

**Fonction <*plugin_id*>**

Cela vous permet de récupérer des données lorsque vous effectuez un **POST** à partir du point de terminaison du modèle, qui doit être utilisé dans AJAX.

```python
def myplugin(**kwargs)
  return <plugin_id_data>
```

BunkerWeb vous enverra ce type de réponse :

```python
return jsonify({"message": "ok", "data": <plugin_id_data>}), 200
```

**Ce à quoi vous pouvez accéder à partir de action.py**

Voici les arguments qui sont passés et auxquels on accède sur action.py fonctions :

```python
function(app=app, db=db, api_client=api_client, bw_instances_utils=bw_instances_utils, args=args, data=data)
```

`db` est la référence retirée et lève `RetiredDBError` si elle est utilisée ; utilisez `api_client` à la place.

!!! info "Bibliothèques Python Disponibles"

    L'interface utilisateur Web de BunkerWeb inclut un ensemble de bibliothèques Python préinstallées que vous pouvez utiliser dans le fichier `actions.py` de votre plugin ou d'autres scripts liés à l'interface utilisateur. Elles sont disponibles prêtes à l'emploi sans nécessiter d'installations supplémentaires.

    Voici la liste complète des bibliothèques incluses :

    - **bcrypt** - Bibliothèque de hachage de mots de passe
    - **biscuit-python** - Jetons d'authentification Biscuit
    - **certbot** - Client ACME pour Let's Encrypt
    - **Flask** - Framework web
    - **Flask-Login** - Gestion des sessions utilisateur
    - **Flask-Session[cachelib]** - Stockage des sessions côté serveur
    - **Flask-WTF** - Gestion des formulaires et protection CSRF
    - **gunicorn[gthread]** - Serveur HTTP WSGI
    - **pillow** - Traitement d'images
    - **psutil** - Utilitaires système et processus
    - **python_dateutil** - Utilitaires de date et heure
    - **qrcode** - Génération de codes QR
    - **regex** - Expressions régulières avancées
    - **urllib3** - Client HTTP
    - **user_agents** - Analyse des agents utilisateur

    !!! tip "Utilisation des Bibliothèques dans Votre Plugin"
        Pour importer et utiliser ces bibliothèques dans votre fichier `actions.py`, utilisez simplement l'instruction `import` standard de Python. Par exemple :

        ```python
        from flask import request
        import bcrypt
        ```

    ??? warning "Bibliothèques Externes"
        Si vous avez besoin de bibliothèques non listées ci-dessus, installez-les dans le dossier `ui` de votre plugin et importez-les en utilisant la directive `import` classique. Assurez-vous de la compatibilité avec l'environnement existant pour éviter les conflits.

**Quelques exemples**

- Récupérer les données soumises par le formulaire

```python
from flask import request

def myplugin(**kwargs) :
	my_form_value = request.form["my_form_input"]
  return my_form_value
```

- Accéder à la configuration de l'application

**action.py**
```python
from flask import request

def pre_render(**kwargs) :
	config = kwargs['app'].config["CONFIG"].get_config(methods=False)
  return config
```

**modèle**
```html
<!-- metadata + config -->
<div>{{ pre_render }}</div>
```

### Hooks.py

Cette documentation décrit les hooks de cycle de vie utilisés pour gérer les différentes étapes d'une demande au sein de l'application. Chaque crochet est associé à une phase spécifique.

=== "before_request"
    Ces hooks sont exécutés **avant** le traitement d'une requête entrante. Ils sont généralement utilisés pour des tâches de prétraitement telles que l'authentification, la validation ou la journalisation.

    Si le hook retourne un objet de réponse, Flask ignorera le traitement de la requête et retournera la réponse directement. Cela peut être utile pour court-circuiter le pipeline de traitement des requêtes.

    Si un hook lève une exception, ou si les hooks d'un plugin ne peuvent pas être chargés, l'interface web répond 500 sur chaque page, y compris la page des plugins, tandis que les fichiers statiques restent servis. Pour récupérer, corrigez ou supprimez les fichiers du plugin sur le disque puis redémarrez l'interface (ou envoyez HUP au processus maître de gunicorn), ou supprimez le plugin via l'API.

    **Exemple :**

    ```python
    from flask import request, Response

    def before_request():
        print("Before-request: Validating request...", flush=True)
        # Perform authentication, validation, or logging here
        if not is_valid_request(request): # We are in the app context
            return Response("Invalid request!", status=400)

    def is_valid_request(request):
        # Dummy validation logic
        return "user" in request
    ```
=== "after_request"
    Ces hooks qui s'exécutent **après** le traitement de la requête. Ils sont idéaux pour les tâches de post-traitement telles que le nettoyage, la journalisation supplémentaire ou la modification de la réponse avant qu'elle ne soit renvoyée.

    Ils reçoivent l'objet de réponse en tant qu'argument et peuvent le modifier avant de le retourner. Le premier crochet after_request qui retourne une réponse sera utilisé comme réponse finale.

    **Exemple :**

    ```python
    from flask import request

    def after_request(response):
        print("After-request: Logging response...", flush=True)
        # Perform logging, cleanup, or response modifications here
        log_response(response)
        return response

    def log_response(response):
        # Dummy logging logic
        print("Response logged:", response, flush=True)
    ```
=== "teardown_request"
    Ces hooks sont invoqués lorsque le contexte de la requête est en cours de destruction. Ces hooks sont utilisés pour libérer des ressources ou gérer les erreurs qui se sont produites au cours du cycle de vie de la demande.

    **Exemple:**

    ```python
    def teardown_request(error=None):
        print("Teardown-request: Cleaning up resources...", flush=True)
        # Perform cleanup, release resources, or handle errors here
        if error:
            handle_error(error)
        cleanup_resources()

    def handle_error(error):
        # Dummy error handling logic
        print("Error encountered:", error, flush=True)

    def cleanup_resources():
        # Dummy resource cleanup logic
        print("Resources have been cleaned up.", flush=True)
    ```
=== "context_processor"
    Ces points d'entrée sont utilisés pour injecter du contexte supplémentaire dans des modèles ou des vues. Ils enrichissent le contexte d'exécution en transmettant des données courantes (telles que des informations sur l'utilisateur ou des paramètres de configuration) aux modèles.

    Si un processeur de contexte retourne un dictionnaire, les clés et les valeurs seront ajoutées au contexte pour tous les modèles. Cela permet de partager des données entre plusieurs vues ou modèles.

    **Exemple :**

    ```python
    def context_processor() -> dict:
        print("Context-processor: Injecting context data...", flush=True)
        # Return a dictionary containing context data for templates/views
        return {
            "current_user": "John Doe",
            "app_version": "1.0.0",
            "feature_flags": {"new_ui": True}
        }
    ```

Cette conception de crochet de cycle de vie offre une approche modulaire et systématique de la gestion de divers aspects du cycle de vie d'une demande :

- **Modularité :** Chaque crochet est responsable d'une phase distincte, ce qui permet de séparer les préoccupations.
- **Maintenabilité :** les développeurs peuvent facilement ajouter, modifier ou supprimer des implémentations de hooks sans affecter les autres parties du cycle de vie de la requête.
- **Extensibilité :** le cadre est flexible, ce qui permet d'ajouter des crochets ou d'apporter des améliorations à mesure que les exigences de l'application évoluent.

En définissant clairement les responsabilités de chaque hook et leurs préfixes de journalisation associés, le système garantit que chaque étape du traitement des requêtes est transparente et gérable.

### Plans

Dans Flask, **les blueprints** servent de moyen modulaire pour organiser les composants associés, tels que les vues, les modèles et les fichiers statiques, au sein de votre application. Ils vous permettent de regrouper logiquement les fonctionnalités et peuvent être utilisés pour créer de nouvelles sections de votre application ou remplacer celles existantes.

#### Création d'un Blueprint

Pour définir un blueprint, vous devez créer une instance de la `Blueprint` classe, en spécifiant son nom et son chemin d'importation. Vous définissez ensuite les itinéraires et les vues associés à ce blueprint.

**Exemple : Définition d'un nouveau blueprint**

```python
from os.path import dirname
from flask import Blueprint, render_template

# Define the blueprint
my_blueprint = Blueprint('my_blueprint', __name__, template_folder=dirname(__file__) + '/templates') # The template_folder is set to avoid conflicts with the original blueprint

# Define a route within the blueprint
@my_blueprint.route('/my_blueprint')
def my_blueprint_page():
    return render_template('my_blueprint.html')
```


Dans cet exemple, un blueprint nommé `my_blueprint` est créé et un itinéraire `/my_blueprint` est défini à l'intérieur de celui-ci.

#### Remplacement d'un blueprint existant

Les Blueprints peuvent également remplacer les Blueprints existants pour modifier ou étendre les fonctionnalités. Pour ce faire, assurez-vous que le nouveau blueprint porte le même nom que celui que vous remplacez et enregistrez-le après l'original.

**Exemple : Remplacement d'un blueprint existant**

```python
from os.path import dirname
from flask import Flask, Blueprint

# Original blueprint
instances = Blueprint('instances', __name__, template_folder=dirname(__file__) + '/templates') # The template_folder is set to avoid conflicts with the original blueprint

@instances.route('/instances')
def override_instances():
    return "My new instances page"
```

Dans ce scénario, l'accès à l'URL `/instances` affiche "Ma nouvelle page d'instances", car le `instances` blueprint, enregistré en dernier, remplace le blueprint d'origine `instances` .

!!! warning "À propos de la dérogation"
    Soyez prudent lorsque vous remplacez des blueprints existants, car cela peut avoir un impact sur le comportement de l'application. Assurez-vous que les modifications sont conformes aux exigences de l'application et n'introduisent pas d'effets secondaires inattendus.

    Toutes les routes existantes seront supprimées du blueprint original, vous devrez donc les réimplémenter si nécessaire.

#### Conventions de nommage

!!! danger "Important"
    Assurez-vous que le nom du blueprint correspond au nom de la variable de blueprint, sinon il ne sera pas considéré comme un blueprint valide et ne sera pas enregistré.

Pour plus de cohérence et de clarté, il est conseillé de suivre les conventions de nommage suivantes :

- **Noms de blueprint**: utilisez des noms courts et tout en minuscules. Des traits de soulignement peuvent être utilisés pour la lisibilité, par exemple, `user_auth`.

- **Noms de fichiers**: faites correspondre le nom de fichier au nom du blueprint, en vous assurant qu'il est entièrement en minuscules avec des traits de soulignement si nécessaire, par exemple, `user_auth.py`.

Cette pratique s'aligne sur les conventions de nommage des modules de Python et permet de maintenir une structure de projet claire.

**Exemple : Blueprint et nommage de fichier**

```
plugin /
    ui / blueprints / user_auth.py
                      templates / user_auth.html
```

Dans cette structure, `user_auth.py` contient le `user_auth` blueprint et `user_auth.html` est le modèle associé, en respectant les conventions de nommage recommandées.

### Traductions des plugins {#plugin-translations}

Un plugin peut fournir son propre catalogue de traduction et le faire fusionner dans l'UI d'administration, à la fois dans le navigateur (`t()`) et côté serveur (`_()` dans un template Jinja). Aucune déclaration dans `plugin.json` ni aucune étape de build n'est nécessaire. L'URL du catalogue servie au navigateur porte une empreinte de fichier, si bien que les caches du navigateur se rafraîchissent automatiquement dès que le catalogue d'un plugin installé change.

Trois emplacements sont pris en charge, vérifiés dans cet ordre :

1. `locales/<lang>.json` à la racine du plugin, le seul emplacement disponible pour un plugin sans UI.
2. `ui/blueprints/static/locales/<lang>.json` pour un plugin avec un blueprint Flask.
3. `ui/static/locales/<lang>.json` pour une simple page `ui/template.html`.

Un plugin peut fournir l'emplacement racine et un emplacement `ui/` à la fois — celui à la racine pour les métadonnées `plugin.json` / `template.json` (voir ci-dessous), celui en `ui/` pour les chaînes de page — et les deux sont fusionnés : l'emplacement racine l'emporte sur les clés `meta`, `settings` et `templates`, l'emplacement `ui/` l'emporte sur toute autre clé, et une clé fournie par un seul côté passe telle quelle. Ne fournir qu'un seul emplacement fonctionne toujours exactement comme avant ; placez-y aussi vos chaînes de page si vous n'avez aucune raison de les séparer.

`en.json` est le fallback obligatoire ; tout autre fichier de langue est facultatif. Chaque clé de premier niveau de votre catalogue DOIT être votre identifiant de plugin, par exemple `{"my_plugin": {"title": "..."}}`. Toute autre clé de premier niveau est intégralement refusée — non fusionnée, pas seulement la feuille en collision — avec un seul avertissement nommant votre plugin et la ou les clés en cause ; c'est ce qui empêche le catalogue d'un plugin de s'approprier ou de masquer l'espace de noms d'un autre plugin (ou du cœur). À l'intérieur de votre propre espace de noms, une feuille qui entre en collision avec une valeur existante (celle du cœur, ou celle d'un plugin chargé plus tôt et partageant exactement votre identifiant de plugin) est abandonnée avec un avertissement ; une nouvelle feuille sous votre propre espace de noms fusionne toujours. Un identifiant de plugin contenant un `.` ne peut pas avoir de catalogue accessible (`_()` comme `t()` découpent une clé de recherche sur `.`) et est intégralement refusé, avec un avertissement.

Le `_()` côté serveur ne peut pas interpoler les paramètres `{{var}}` comme le fait le `t()` du navigateur. Utilisez `t()` côté navigateur pour les chaînes nécessitant une substitution.

#### Traduire les métadonnées du plugin

Le même catalogue peut traduire le texte de votre `plugin.json` et des templates fournis par votre plugin. Placez ces clés sous votre identifiant de plugin :

| Clé | Traduit |
| --- | --- |
| `<id>.meta.name`, `<id>.meta.description` | `name` et `description` dans `plugin.json` |
| `<id>.settings.<SETTING>.label`, `<id>.settings.<SETTING>.help` | le `label` et le `help` d'un paramètre |
| `<id>.templates.<template>.name` | le `name` de `templates/<template>.json` |
| `<id>.templates.<template>.steps.<n>.title`, `<id>.templates.<template>.steps.<n>.subtitle` | une étape de template, numérotée à partir de 0 |

Le texte anglais reste dans `plugin.json` et `templates/*.json` : vous n'avez pas besoin d'un `en.json` pour ces clés. Chaque chaîne retombe individuellement sur son propre `en.json` si elle y possède la clé, puis sur le texte de `plugin.json`. Un catalogue partiel n'affiche jamais de clé brute. Générez un squelette contenant le texte anglais avec :

```shell
python3 misc/dev/i18n/plugin_meta_keys.py path/to/my_plugin > path/to/my_plugin/locales/fr.json
```

Ces clés ne sont résolues que côté serveur. Elles ne sont pas envoyées au navigateur avec `t()`, elles ne sont donc pas disponibles pour votre JavaScript.

Les widgets renvoyés par votre `pre_render()` (voir [Page du plugin](#plugin-page)) peuvent aussi être traduits. Ajoutez `title_i18n` et `subtitle_i18n` à côté de `title` et `subtitle`, contenant une clé relative à votre identifiant de plugin. Par exemple, `"title_i18n": "widgets.status.title"` lit `<id>.widgets.status.title`. `title` et `subtitle` restent le fallback.

Les plugins cœur fournissent ces catalogues dans `src/common/core/<id>/locales/`, et un test unitaire maintient chaque langue à parité avec le manifeste. Les paramètres de `src/common/settings.json` n'ont pas de dossier de plugin, ils sont donc traduits dans les catalogues cœur sous `general.settings.<SETTING>.label` et `.help`.

### Surface prise en charge des plugins UI

L'UI web ne dispose d'aucune connexion à la base de données. Le code UI d'un plugin accède à l'API centrale via **`PLUGIN_API`** :

```python
from app.dependencies import PLUGIN_API


def my_page():
    return PLUGIN_API.get_services(with_drafts=True)
```

`ui/actions.py` la reçoit sous le nom `api_client` :

```python
def pre_render(**kwargs):
    return {"services": kwargs["api_client"].get_services(with_drafts=True)}
```

Ces méthodes constituent la promesse de compatibilité entre versions mineures ; les autres méthodes du client UI sont internes. `PLUGIN_API` n'est pas une frontière de sécurité : le code du plugin s'exécute dans le processus UI, n'installez donc que des plugins de confiance.

| Méthode | Ce qu'elle renvoie |
| --- | --- |
| `get_global_settings(full=False, methods=False, with_drafts=False, filtered_settings=None, global_only=True)` | La configuration sous forme de dict à plat. |
| `get_plugins(type="all", with_data=False, only_enabled=False, with_settings=True)` | Les plugins installés et leur schéma de paramètres. |
| `get_services(with_drafts=True)` / `get_service(service_id, full=False, methods=True, with_drafts=True)` | Les services ou la configuration d'un service. |
| `get_configs(service=None, type=None, with_drafts=True, with_data=False)` / `get_config_item(service, type, name, with_data=True)` | Les configurations personnalisées. |
| `create_config(**kwargs)` / `update_config(service, type, name, body=None, **kwargs)` / `delete_config(service, type, name)` | Les écritures de configurations personnalisées. |
| `get_cache_files(service=None, plugin=None, job_name=None, with_data=False)` / `get_cache_file(service, plugin, job, filename, download=False)` | Les entrées du cache des jobs. |
| `get_jobs()` / `get_last_job_run(name)` | Les jobs enregistrés et leur dernière exécution. |
| `readonly` | `True` lorsque la base de données est en lecture seule. |

Dans toutes les intégrations, les plugins de l’interface web peuvent appeler les routes API des plugins PRO et des plugins externes autorisés avec `PLUGIN_API.call_extension`.

Après avoir vérifié l’identité de l’utilisateur, un plugin peut ouvrir sa session avec `PLUGIN_LOGIN.sign_in(username)`. Un blocage du compte ou de l’adresse IP après des erreurs de mot de passe n’empêche pas cette connexion. Le compteur d’échecs reste inchangé. En cas de succès, redirigez l’utilisateur, car la session prend effet à la requête suivante. La page TOTP continue de vérifier le blocage et exige le second facteur s’il est activé.

Les paramètres ne sont pas écrits via `PLUGIN_API` : utilisez `BW_CONFIG.edit_global_conf()` ou `BW_CONFIG.edit_service()`, qui les valident d'abord.

**Migration depuis la 1.6.** `app.dependencies.DB` est retiré ; l'utiliser lève une `RuntimeError` nommant le plugin. Remplacez `DB.get_config(...)` par `PLUGIN_API.get_global_settings(...)` ou `PLUGIN_API.get_service(...)`, les appels de configurations personnalisées par les méthodes `get_config*` / d'écriture de configuration correspondantes, les appels de cache de job par `get_cache_files(..., with_data=True)`, et `kwargs["db"]` dans `ui/actions.py` par `kwargs["api_client"]`. `DB._db_session()` n'a pas de remplacement : l'UI n'a pas de session de base de données. `DB` est falsy, remplacez donc `if DB is not None:` par `if DB:` avant d'y accéder.
