# Concepts

## Architecture

<figure markdown>
  ![Vue d'ensemble](assets/img/concepts.svg){ align=center, width="600" }
</figure>

Au sein de votre infrastructure, BunkerWeb agit comme un proxy inverse devant vos services web. L'architecture typique consiste à accéder à BunkerWeb à partir d'Internet, qui transmet ensuite les demandes au service d'application approprié sur un réseau sécurisé.

L'utilisation de BunkerWeb de cette manière (architecture classique de proxy inverse) avec le déchargement TLS et les politiques de sécurité centralisées améliore les performances en réduisant la surcharge de chiffrement sur les serveurs backend tout en garantissant un contrôle d'accès cohérent, l'atténuation des menaces et l'application de la conformité dans tous les services.

Un déploiement comprend cinq composants et leur base de données partagée :

| Composant | Rôle |
| --------- | ---- |
| **BunkerWeb** (`bunkerweb`) | Instance NGINX qui termine TLS et sert le trafic. Une par nœud ; sa configuration lui est fournie par le Scheduler. |
| **Scheduler** (`bw-scheduler`) | Gère les paramètres et configurations personnalisées, génère et distribue la configuration et décide quand lancer les jobs. Il les envoie via l'API sans les exécuter. |
| **API** (`bw-api`) | Plan de contrôle utilisé par l'UI et vos automatisations pour lire et écrire ; l'UI n'accède jamais directement à la base. `bwcli` peut l'utiliser avec `BWCLI_API_URL`. Le Scheduler envoie ses jobs via `POST /jobs/dispatch` : une panne de l'API arrête aussi les jobs d'arrière-plan. |
| **Worker** (`bw-worker`) | Exécute les jobs (renouvellement des certificats, téléchargement des listes, sauvegardes) et enregistre les résultats en base. |
| **Broker de jobs** (`bw-jobs-broker`) | Redis/Valkey dédié transportant les jobs vers le Worker. Il est distinct du stockage facultatif `USE_REDIS` : le broker ne doit jamais évincer de clés, tandis que le stockage est généralement plafonné avec éviction. `maxmemory-policy` s'applique au serveur entier. L'image All-In-One exécute ce broker sur sa boucle locale, port `6380`, indépendamment du Redis du WAF. |

Le Worker et le broker sont nouveaux en 1.7. L'API existait en 1.6, mais elle était facultative et absente des stacks de référence ; chaque stack 1.7 en utilise une. L'UI facultative (`bw-ui`) et le contrôleur `bw-autoconf` des intégrations [autoconf](integrations.md#docker-autoconf), [Kubernetes](integrations.md#kubernetes) et [Swarm](integrations.md#swarm) complètent ces composants.

## Intégrations

Le premier concept est l'intégration de BunkerWeb dans l'environnement cible. Nous préférons utiliser le mot "intégration" au lieu de "installation" car l'un des objectifs de BunkerWeb est de s'intégrer de manière transparente dans les environnements existants.

Les intégrations suivantes sont officiellement prises en charge:

- [Docker](integrations.md#docker)
- [Linux](integrations.md#linux)
- [Docker autoconf](integrations.md#docker-autoconf)
- [Kubernetes](integrations.md#kubernetes)
- [Swarm](integrations.md#swarm)

Si vous pensez qu'une nouvelle intégration doit être prise en charge, n'hésitez pas à ouvrir un [nouveau ticket](https://github.com/bunkerity/bunkerweb/issues) sur le dépôt GitHub.

!!! info "Aller plus loin"

    Les détails techniques de toutes les intégrations de BunkerWeb sont disponibles dans la [section Intégrations](integrations.md) de la documentation.

## Paramètres

!!! tip "Paramètres BunkerWeb PRO"
    Certains plugins sont réservés à la **version PRO**. Essayez gratuitement BunkerWeb PRO pendant 30 jours depuis le [Panel BunkerWeb](https://panel.bunkerweb.io/store/bunkerweb-pro?language=french&utm_campaign=self&utm_source=doc) : commandez une offre, puis gardez **Free 30 Days Trial** comme mode de paiement lors de la commande ([guide pas à pas](index.md#pro-version)).

Une fois BunkerWeb intégré à votre environnement, vous devrez le configurer pour servir et protéger vos applications Web.

La configuration de BunkerWeb se fait à l'aide de ce que nous appelons des "paramètres" ou des "variables". Chaque paramètre est identifié par un nom tel que `AUTO_LETS_ENCRYPT` ou `USE_ANTIBOT`. Vous pouvez attribuer des valeurs à ces paramètres pour configurer BunkerWeb.

Voici un exemple factice de configuration BunkerWeb:

```conf
SERVER_NAME=www.example.com
AUTO_LETS_ENCRYPT=yes
USE_ANTIBOT=captcha
REFERRER_POLICY=no-referrer
USE_MODSECURITY=no
USE_GZIP=yes
USE_BROTLI=no
```

Veuillez noter que si vous utilisez l'interface utilisateur Web, les noms des paramètres sont également affichés en plus d'une étiquette "conviviale":

<figure markdown>
  ![Vue d'ensemble](assets/img/settings-ui1.png){ align=center, width="800" }
  <figcaption>Nom des paramètres dans l'interface utilisateur web</figcaption>
</figure>

Vous pouvez également utiliser la barre de recherche et spécifier directement un nom de paramètre:

<figure markdown>
  ![Vue d'ensemble](assets/img/settings-ui2.png){ align=center, width="600" }
  <figcaption>Recherche de paramètres dans l'interface utilisateur Web</figcaption>
</figure>

!!! info "Aller plus loin"

    La liste complète des paramètres disponibles, avec leurs descriptions et valeurs possibles, est disponible dans la section [Fonctionnalités](features.md) de la documentation.

### Application d'une modification {#applying-a-change}

Lorsque vous enregistrez une modification, BunkerWeb envoie la nouvelle configuration à chaque instance et lui demande de l'appliquer sans recharger NGINX : les connexions des clients restent ouvertes. Une instance qui ne peut pas l'appliquer ainsi se recharge, dans la même requête. Il en va de même après une tâche qui a modifié des fichiers, comme le téléchargement d'une liste.

| Appliqué sans rechargement | Recharge NGINX |
| --- | --- |
| Les paramètres d'un plugin qui le permet, lorsqu'ils ne modifient aucun fichier NGINX généré, comme les listes d'IP des plugins blacklist et whitelist | Un paramètre écrit dans la configuration NGINX |
| Les nouveaux fichiers téléchargés d'un plugin qui le permet | Un service ajouté, supprimé ou renommé |
| Les paramètres de `modsecurity`, `SECURITY_MODE` et les configurations personnalisées `modsec`, `modsec-crs`, `crs-plugins-before`, `crs-plugins-after` ([limites](features.md#modsecurity)) | Les autres configurations personnalisées ou plugins ajoutés, modifiés ou supprimés, et tout autre fichier modifié |
| | Un paramètre d'un plugin qui ne le permet pas, ce qui inclut les plugins externes et PRO sauf s'ils le déclarent |
| | Un rechargement que vous demandez depuis l'interface web ou l'API |

Plugin par plugin, pour les plugins livrés avec BunkerWeb. Un paramètre écrit dans un fichier NGINX généré provoque un rechargement dans tous les cas.

| Plugins | Modification de leurs paramètres | Nouveaux fichiers téléchargés ou générés |
| --- | --- | --- |
| `blacklist`, `bunkernet`, `certificates`, `customcert`, `dnsbl`, `greylist`, `letsencrypt`, `robotstxt`, `selfsigned`, `whitelist`, `workflows` | Sans rechargement | Sans rechargement |
| `antibot`, `authbasic`, `badbehavior`, `clientcache`, `cors`, `country`, `errors`, `headers`, `limit`, `misc`, `mtls`, `redirect`, `reversescan`, `securitytxt`, `ssl`, `ui` | Sans rechargement | Rechargement |
| `reverseproxy`, `grpc` | Sans rechargement, sauf les paramètres de certificat de confiance, de certificat client, de clé client et de CRL | Rechargement |
| `metrics` | Sans rechargement, sauf `MAX_LRU_HISTORY`, `METRICS_COLLECT_TIMINGS`, `METRICS_SAVE_TO_REDIS` et `METRICS_REDIS_TTL` | Rechargement |
| `sessions` | Sans rechargement, sauf `SESSIONS_SECRET`, `SESSIONS_NAME`, `SESSIONS_IDLING_TIMEOUT`, `SESSIONS_ROLLING_TIMEOUT` et `SESSIONS_ABSOLUTE_TIMEOUT` | Rechargement |
| `backup`, `db`, `geoip`, `pro`, `templates` | Sans rechargement | Rechargement |
| `modsecurity` | Sans rechargement, sauf `USE_MODSECURITY` et `USE_MODSECURITY_GLOBAL_CRS` | Sans rechargement |
| `brotli`, `crowdsec`, `gzip`, `inject`, `php`, `realip`, `redis` | Rechargement | Rechargement |

Les paramètres généraux provoquent un rechargement, hormis quelques-uns lus à chaque requête ou uniquement par les tâches et le plan de contrôle, comme `DNS_FAILURE_CACHE_TIME` ou `BUNKERWEB_INSTANCES`.

Les plugins PRO s'appliquent sans rechargement lorsqu'ils le déclarent : c'est le cas de `openidc`, `saml`, `ldap`, `ui_sso`, `acme`, `wildcard`, `antiddos`, `custom_pages`, `maintenance`, `monitoring`, `openapi_validator` et `prometheus_exporter`. `loadbalancer` recharge pour les modifications d'upstreams et de contrôles de santé, et `cache` recharge.

Le journal du worker nomme chaque instance qui a appliqué la modification (`applied the change without a reload`) ou qui s'est rechargée (`reloaded:`), et le journal de l'instance donne la raison d'un rechargement (`reloading, settings not applied without it`). Une instance d'une version antérieure se recharge toujours.

Pour que chaque modification provoque à nouveau un rechargement, définissez `HOT_APPLY=no` sur le worker : le conteneur `bw-worker`, le conteneur all-in-one, ou `/etc/bunkerweb/worker.env` sous Linux.

## Mode multisite {#multisite-mode}

Comprendre le mode multisite est essentiel lors de l'utilisation de BunkerWeb. Comme notre objectif principal est la protection des applications web, notre solution est intimement liée au concept d'« hôtes virtuels » ou « vhosts » (plus d'informations [ici](https://en.wikipedia.org/wiki/Virtual_hosting)). Ces hôtes virtuels permettent de diffuser plusieurs applications Web à partir d'une seule instance ou d'un seul cluster.

Par défaut, le mode multisite est désactivé sur BunkerWeb. Cela signifie qu'une seule application web sera servie et que tous les paramètres lui seront appliqués. Cette configuration est idéale lorsque vous avez une seule application à protéger, car vous n'avez pas besoin de vous soucier des configurations multisites.

Cependant, lorsque le mode multisite est activé, BunkerWeb devient capable de servir et de protéger plusieurs applications Web. Chaque application Web est identifiée par un nom de serveur unique et possède son propre ensemble de paramètres. Ce mode s'avère avantageux lorsque vous avez plusieurs applications à sécuriser et que vous préférez utiliser une seule instance (ou un cluster) de BunkerWeb.

L'activation du mode multisite est contrôlée par le `MULTISITE` paramètre, qui peut être défini pour `yes` l'activer ou `no` pour le garder désactivé (valeur par défaut).

Chaque paramètre de BunkerWeb a un contexte spécifique qui détermine où il peut être appliqué. Si le contexte est défini sur « global », le paramètre ne peut pas être appliqué par serveur ou site, mais à l'ensemble de la configuration. D'autre part, si le contexte est « multisite », le paramètre peut être appliqué globalement et par serveur. Pour définir un paramètre multisite pour un serveur spécifique, il suffit d'ajouter le nom du serveur en tant que préfixe au nom du paramètre. Par exemple, `app1.example.com_AUTO_LETS_ENCRYPT` ou `app2.example.com_USE_ANTIBOT` sont des exemples de définition de noms avec des préfixes de nom de serveur. Lorsqu'un paramètre multisite est défini globalement sans préfixe de serveur, tous les serveurs héritent de ce paramètre. Toutefois, des serveurs individuels peuvent toujours remplacer le paramètre si le même paramètre est défini avec un préfixe de nom de serveur.

Comprendre les subtilités du mode multisite et de ses paramètres associés vous permet d'adapter le comportement de BunkerWeb à vos besoins spécifiques, garantissant ainsi une protection optimale de vos applications Web.

Voici un exemple factice de configuration BunkerWeb multisite:

```conf
MULTISITE=yes
SERVER_NAME=app1.example.com app2.example.com app3.example.com
AUTO_LETS_ENCRYPT=yes
USE_GZIP=yes
USE_BROTLI=yes
app1.example.com_USE_ANTIBOT=javascript
app1.example.com_USE_MODSECURITY=no
app2.example.com_USE_ANTIBOT=cookie
app2.example.com_WHITELIST_COUNTRY=FR
app3.example.com_USE_BAD_BEHAVIOR=no
```

Veuillez noter que le mode multisite est implicite lors de l'utilisation de l'interface utilisateur Web. Vous avez la possibilité d'appliquer des configurations directement à vos services ou de définir des paramètres globaux qui seront appliqués à tous vos services (vous pouvez toujours appliquer des exceptions directement à des services spécifiques):

<figure markdown>
  ![Vue d'ensemble](assets/img/ui-multisite.png){ align=center, width="600" }
  <figcaption>Appliquer un paramètre à tous les services à partir de l'interface utilisateur web</figcaption>
</figure>

!!! info "Le service réservé `default-server`"

    En plus des services que vous créez, le mode multisite comporte toujours un service réservé nommé `default-server`. Il répond aux requêtes qui ne correspondent à **aucun** service configuré — un nom d’hôte inconnu, une adresse IP directe ou un en-tête `Host` que personne ne sert — et est exposé comme un service afin que son certificat, ses paramètres TLS, ses en-têtes de réponse et ses pages d’erreur puissent être configurés comme ceux de n’importe quel autre service. Il est fixé en haut de la liste des services dans l’interface Web, ne peut être créé, renommé, mis en brouillon ou supprimé, et n’est jamais comptabilisé dans le quota de services PRO. Voir [Configuring the Default Server](features.md#miscellaneous).

!!! info "Aller plus loin"

    Vous trouverez des exemples concrets du mode multisite dans la section [Utilisations avancées](advanced.md) de la documentation et dans le répertoire [examples](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/examples) du dépôt.

## Configurations personnalisées {#custom-configurations}

Pour relever des défis uniques et répondre à des cas d'utilisation spécifiques, BunkerWeb offre la flexibilité de configurations personnalisées. Bien que les paramètres fournis et les [plug-ins externes](plugins.md) couvrent un large éventail de scénarios, il peut y avoir des situations qui nécessitent une personnalisation supplémentaire.

BunkerWeb est construit sur le célèbre serveur Web NGINX, qui fournit un système de configuration puissant. Cela signifie que vous pouvez tirer parti des capacités de configuration de NGINX pour répondre à vos besoins spécifiques. Des configurations NGINX personnalisées peuvent être incluses dans divers [contextes](https://docs.nginx.com/nginx/admin-guide/basic-functionality/managing-configuration-files/#contexts) tels que HTTP ou serveur, ce qui vous permet d'affiner le comportement de BunkerWeb en fonction de vos besoins. Que vous ayez besoin de personnaliser les paramètres globaux ou d'appliquer des configurations à des blocs de serveur spécifiques, BunkerWeb vous permet d'optimiser son comportement pour s'aligner parfaitement sur votre cas d'utilisation.

Un autre composant intégral de BunkerWeb est le pare-feu d'application Web ModSecurity. Avec les configurations personnalisées, vous avez la possibilité de traiter les faux positifs ou d'ajouter des règles personnalisées pour améliorer encore la protection fournie par ModSecurity. Ces configurations personnalisées vous permettent d'affiner le comportement du pare-feu et de vous assurer qu'il s'aligne sur les exigences spécifiques de vos applications Web.

En tirant parti de configurations personnalisées, vous débloquez un monde de possibilités pour adapter le comportement et les mesures de sécurité de BunkerWeb précisément à vos besoins. Qu'il s'agisse d'ajuster les configurations NGINX ou d'affiner ModSecurity, BunkerWeb offre la flexibilité nécessaire pour relever efficacement vos défis uniques.

La gestion des configurations personnalisées à partir de l'interface utilisateur web se fait via le ** menu Configs**:

<figure markdown>
  ![Vue d'ensemble](assets/img/configs-ui.png){ align=center, width="800" }
  <figcaption>Gérer les configurations personnalisées à partir de l'interface utilisateur web</figcaption>
</figure>

!!! info "Aller plus loin"

    Vous trouverez des exemples concrets de configurations personnalisées dans la section [Utilisations avancées](advanced.md#custom-configurations) de la documentation et dans le répertoire [examples](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/examples) du dépôt.

## Base de données

BunkerWeb stocke en toute sécurité sa configuration actuelle dans une base de données backend, qui contient des données essentielles pour un fonctionnement sans faille. Les informations suivantes sont stockées dans la base de données:

- **Paramètres pour tous les services** : La base de données contient les paramètres définis pour tous les services fournis par BunkerWeb. Cela garantit que vos configurations et préférences sont préservées et facilement accessibles.

- **Configurations personnalisées**: toutes les configurations personnalisées que vous créez sont également stockées dans la base de données principale. Cela inclut des paramètres personnalisés et des modifications adaptées à vos besoins spécifiques.

- **Instances BunkerWeb**: Les informations sur les instances BunkerWeb, y compris leur configuration et les détails pertinents, sont stockées dans la base de données. Cela permet de gérer et de surveiller facilement plusieurs instances, le cas échéant.

- **Métadonnées sur l'exécution des tâches**: La base de données stocke les métadonnées liées à l'exécution de diverses tâches au sein de BunkerWeb. Cela inclut des informations sur les tâches planifiées, les processus de maintenance et d'autres activités automatisées.

- **Fichiers mis en cache**: BunkerWeb utilise des mécanismes de mise en cache pour améliorer les performances. La base de données contient les fichiers mis en cache, ce qui garantit une récupération et une distribution efficaces des ressources fréquemment utilisées.

Chaque fois que vous modifiez un paramètre ou ajoutez une nouvelle configuration, BunkerWeb stocke automatiquement les modifications dans la base de données, garantissant ainsi la persistance et la cohérence des données. BunkerWeb prend en charge plusieurs options de base de données backend, notamment SQLite, MariaDB, MySQL et PostgreSQL.

!!! tip
    Si vous utilisez l'interface Web pour l'administration quotidienne, nous recommandons de migrer vers un moteur de base de données externe (PostgreSQL ou MySQL/MariaDB) plutôt que de rester sur SQLite. Les moteurs externes gèrent mieux les requêtes simultanées et la croissance à long terme, en particulier dans les environnements multi-utilisateurs.

La configuration de la base de données est simple à l'aide du `DATABASE_URI` paramètre, qui suit les formats spécifiés pour chaque base de données prise en charge:

!!!avertissement
    Lors de l'utilisation de l'intégration Docker, vous devez définir la `DATABASE_URI` variable d'environnement dans tous les conteneurs BunkerWeb (à l'exception du conteneur BunkerWeb lui-même), afin de vous assurer que tous les composants peuvent accéder correctement à la base de données. Ceci est crucial pour maintenir l'intégrité et la fonctionnalité du système.

    In all cases, ensure that `DATABASE_URI` is set before starting BunkerWeb, as it is required for proper operation.

- **SQLite**: `sqlite:///var/lib/bunkerweb/db.sqlite3`
- **MariaDB**: `mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db`
- **MySQL**: `mysql+pymysql://bunkerweb:changeme@bw-db:3306/db`
- **PostgreSQL :** `postgresql://bunkerweb:changeme@bw-db:5432/db`

En spécifiant l'URI de base de données appropriée dans la configuration, vous pouvez intégrer de manière transparente BunkerWeb à votre backend de base de données préféré, garantissant ainsi un stockage efficace et fiable de vos données de configuration.

### Matrice de compatibilité des bases de données

| Integration       | PostgreSQL                                    | MariaDB                   | MySQL                     | SQLite           |
| :---------------- | :-------------------------------------------- | :------------------------ | :------------------------ | :--------------- |
| **Docker**        | ✅ `v18` et antérieures (images 64 bits ; 32 bits : `v17`) | ✅ `v11` et antérieures    | ✅ `v9` et antérieures     | ✅ Pris en charge |
| **Kubernetes**    | ✅ `v18` et antérieures (images 64 bits ; 32 bits : `v17`)                        | ✅ `v11` et antérieures    | ✅ `v9` et antérieures     | ✅ Pris en charge |
| **Autoconf**      | ✅ `v18` et antérieures (images 64 bits ; 32 bits : `v17`)                        | ✅ `v11` et antérieures    | ✅ `v9` et antérieures     | ✅ Pris en charge |
| **Paquets Linux** | Voir les notes ci-dessous                     | Voir les notes ci-dessous | Voir les notes ci-dessous | ✅ Pris en charge |

!!! info "Remarques"
    - **PostgreSQL** : les images de conteneur embarquent le client `v18`, issu du [dépôt apt du projet PostgreSQL lui-même](https://www.postgresql.org/download/linux/) et non de Debian (qui s'arrête à `v17`). `pg_dump` refuse un serveur plus récent que lui mais accepte les plus anciens : le même client sauvegarde donc les serveurs `v13` à `v18`, et une installation `v16` ou `v17` existante n'a rien à faire. **Cela ne vaut que pour les images 64 bits** (`linux/amd64`, `linux/arm64`) : le projet PostgreSQL ne publie aucun paquet 32 bits, donc les images `linux/386` et `linux/arm/v7` conservent le client `v17` de Debian et ne peuvent pas sauvegarder un serveur `v18`. Utilisez un déploiement 64 bits si vous exécutez PostgreSQL 18.
    - **Linux** : la prise en charge dépend des paquets de votre distribution. Les paquets `.deb` demandent `postgresql-client-18` et se rabattent sur le `postgresql-client` de votre distribution lorsque le dépôt PostgreSQL n'est pas configuré — Debian et Ubuntu livrent de `v14` à `v17` selon la version, et sauvegarder un serveur `v18` impose d'ajouter le [dépôt apt PostgreSQL](https://www.postgresql.org/download/linux/) et d'installer `postgresql-client-18` sur l'hôte. Fedora livre déjà un client `v18` ; sous RHEL le paquet n'installe pas du tout le client, qui doit être ajouté à la main (voir le [dépôt yum PostgreSQL](https://www.postgresql.org/download/linux/redhat/)). Il en va de même pour les clients MariaDB/MySQL. Si la version majeure du serveur PostgreSQL est plus récente que celle du client Linux `pg_dump`, les sauvegardes échouent avec `server version mismatch` ; installez un client correspondant depuis le [dépôt PGDG](integrations.md#debian-ubuntu-postgresql-backups).
    - **SQLite** : Est livré avec les paquets et est prêt à l'emploi.

Ressources externes utiles pour installer les clients de bases de données :

- [Guide de téléchargement et de dépôt PostgreSQL](https://www.postgresql.org/download/)
- [Outil de configuration du dépôt MariaDB](https://mariadb.org/download/?t=repo-config)
- [Guide de configuration du dépôt MySQL](https://dev.mysql.com/doc/mysql-yum-repo-quick-guide/en/)
- [Page de téléchargement de SQLite](https://www.sqlite.org/download.html)

<figure markdown>
  ![Vue d'ensemble](assets/img/bunkerweb_db.svg){ align=center, width="800" }
  <figcaption>Schéma de base de données</figcaption>
</figure>

## Programmateur {#scheduler}

Pour une coordination et une automatisation sans faille, BunkerWeb utilise un service spécialisé connu sous le nom de planificateur. Le planificateur joue un rôle essentiel dans le bon fonctionnement en effectuant les tâches suivantes:

- **Stockage des paramètres et des configurations personnalisées**: le planificateur est responsable du stockage de tous les paramètres et configurations personnalisées dans la base de données principale. Cela centralise les données de configuration, ce qui les rend facilement accessibles et gérables.

- **Planification des tâches (jobs)** : le Scheduler décide quand lancer maintenance, mises à jour et renouvellements de listes ou certificats. Depuis 1.7, il transmet les jobs par l'**API** au **broker** ; un **Worker** les exécute et écrit leur résultat en base. Sans API, Worker ou broker, les jobs sont planifiés mais jamais exécutés, sans panne manifeste : voir [Les jobs ne s'exécutent jamais](troubleshooting.md#background-jobs).

- **Génération de la configuration BunkerWeb**: Le planificateur génère une configuration qui est facilement comprise par BunkerWeb. Cette configuration est dérivée des paramètres stockés et des configurations personnalisées, ce qui garantit que l'ensemble du système fonctionne de manière cohérente.

- **Agir en tant qu'intermédiaire pour d'autres services**: Le planificateur agit en tant qu'intermédiaire, facilitant la communication et la coordination entre les différents composants de BunkerWeb. Il s'interface avec des services tels que l'interface utilisateur web ou l'autoconf, assurant un flux continu d'informations et d'échange de données.

En substance, le planificateur sert de cerveau à BunkerWeb, orchestrant diverses opérations et assurant le bon fonctionnement du système.

Le Scheduler s'exécute toujours dans un processus distinct : conteneur `bw-scheduler`, sauf dans l'[image All-In-One](integrations.md#all-in-one-aio-image) qui le supervise avec l'API et le Worker ; sous Linux, unité systemd `bunkerweb-scheduler` aux côtés de `bunkerweb`, `bunkerweb-api` et `bunkerweb-worker`.

En utilisant le planificateur, BunkerWeb rationalise l'automatisation et la coordination des tâches essentielles, permettant un fonctionnement efficace et fiable de l'ensemble du système.

Si vous utilisez l'interface utilisateur Web, vous pouvez gérer les tâches du planificateur en cliquant sur **Tâches** dans le menu:

<figure markdown>
  ![Vue d'ensemble](assets/img/jobs-ui.png){ align=center, width="800" }
  <figcaption>Gérer les tâches à partir de l'interface utilisateur web</figcaption>
</figure>

### Isolation des files de workers {#worker-queue-isolation}

Le worker Docker, l'image All-In-One et les paquets Linux démarrent des processus Celery séparés pour les files `default` et `heavy`. Le processus par défaut dispose de deux slots d'exécution ; le processus heavy en a un seul, de sorte que les jobs longs routés vers `heavy` n'occupent pas les slots du processus par défaut. Sous Linux, les processus s'exécutent en tant que `bunkerweb-worker` et `bunkerweb-worker-heavy`, en partageant `/etc/bunkerweb/worker.env`.

| Variable d'environnement | Défaut | Rôle |
| --- | --- | --- |
| `WORKER_QUEUES` | `default` | Files consommées par le premier processus. |
| `WORKER_CONCURRENCY` | `2` | Slots d'exécution dans le premier processus. |
| `WORKER_MAX_MEMORY_KB` | `300000` | Seuil de recyclage mémoire par enfant, en KiB. |
| `WORKER_HEAVY_QUEUES` | `heavy` | Files consommées par le second processus ; une valeur explicitement vide le désactive. |
| `WORKER_HEAVY_CONCURRENCY` | `1` | Slots d'exécution dans le second processus. |
| `WORKER_HEAVY_MAX_MEMORY_KB` | Valeur de `WORKER_MAX_MEMORY_KB` | Seuil de recyclage mémoire du second processus. |
| `WORKER_HEAVY_HOSTNAME` | `worker-heavy@%h` | Nom d'hôte Celery du second processus. |
| `WORKER_FAILOVER_GRACE` | `30` | Docker : secondes laissées au processus survivant pour s'arrêter après l'échec d'un master, avant de forcer sa sortie ; un arrêt normal du conteneur reste à chaud. |

Gardez les deux listes de files disjointes pour préserver l'isolation. Les déploiements existants qui définissent explicitement `WORKER_QUEUES=default,heavy` conservent cette surcharge : changez-la en `default` pour isoler les jobs heavy. Pour conserver l'ancienne disposition à processus unique, définissez à la fois `WORKER_QUEUES=default,heavy` et `WORKER_HEAVY_QUEUES=`. Redémarrez le conteneur worker, le conteneur All-In-One, ou les deux services worker Linux après avoir modifié ces valeurs. Les seuils mémoire recyclent les enfants après une tâche ; ce ne sont pas des limites strictes de mémoire process.

### Vérification de l'état des instances {#instances-health-check}

Depuis la version 1.6.0, le planificateur dispose d'un système de vérification de l'état intégré qui surveille l'état des instances. Si une instance devient défectueuse, le planificateur cessera de lui envoyer la configuration. Si l'instance redevient saine, le planificateur reprend l'envoi de la configuration.

L'intervalle de vérification de l'état est défini par la `HEALTHCHECK_INTERVAL` variable d'environnement, avec une valeur par défaut de `30`, ce qui signifie que le planificateur vérifiera l'état des instances toutes les 30 secondes.

## Modèles {#templates}

BunkerWeb exploite la puissance des modèles pour simplifier le processus de configuration et améliorer la flexibilité. Les modèles offrent une approche structurée et standardisée de la définition des paramètres et des configurations personnalisées, garantissant ainsi la cohérence et la facilité d'utilisation.

- **Modèles prédéfinis**: la version communautaire propose trois modèles prédéfinis qui encapsulent les configurations et paramètres personnalisés courants. Ces modèles servent de point de départ pour la configuration de BunkerWeb, permettant une configuration et un déploiement rapides. Les modèles prédéfinis sont les suivants:
    - **low**: modèle de base qui fournit des paramètres essentiels pour la protection des applications Web.
    - **medium**: un modèle équilibré qui offre un mélange de fonctionnalités de sécurité et d'optimisations de performances.
    - **élevé**: modèle avancé qui met l'accent sur des mesures de sécurité robustes et une protection complète.

- **Modèles personnalisés**: En plus des modèles prédéfinis, BunkerWeb permet aux utilisateurs de créer des modèles personnalisés adaptés à leurs besoins spécifiques. Les modèles personnalisés permettent d'affiner les paramètres et les configurations personnalisées, garantissant que BunkerWeb s'aligne parfaitement sur les besoins de l'utilisateur.

!!! tip "Modèles communautaires prêts à l'emploi"

    Consultez le [dépôt de modèles BunkerWeb](https://github.com/bunkerity/bunkerweb-templates#installing-templates) et suivez son guide d'installation. La méthode via l'interface Web est recommandée pour la plupart des utilisateurs ; une arborescence de plugin est également documentée pour les déploiements gérés. Après l'installation, sélectionnez le modèle en mode facile ou avec le paramètre `USE_TEMPLATE`.

Avec l'interface utilisateur Web, les modèles sont disponibles en **mode facile** lorsque vous ajoutez ou modifiez un service:

<figure markdown>
  ![Vue d'ensemble](assets/img/templates-ui.png){ align=center, width="800" }
  <figcaption>Utilisation des modèles à partir de l'interface utilisateur web</figcaption>
</figure>

**Création de modèles personnalisés**

La création d'un modèle personnalisé est un processus simple qui implique la définition des paramètres, des configurations personnalisées et des étapes souhaités dans un format structuré.

- **Structure du modèle**: un modèle personnalisé se compose d'un nom, d'une série de paramètres, de configurations personnalisées et d'étapes facultatives. La structure du modèle est définie dans un fichier JSON qui respecte le format spécifié. Les principaux composants d'un modèle personnalisé sont les suivants:
  - **Paramètres**: Un paramètre est défini avec un nom et la valeur correspondante. Cette valeur remplacera la valeur par défaut du paramètre. **Seuls les paramètres multisites sont pris en charge.**
  - **Configurations**: une configuration personnalisée est un chemin d'accès à un fichier de configuration NGINX qui sera inclus en tant que configuration personnalisée. Pour savoir où placer le fichier de configuration personnalisé, référez-vous à l'exemple de l'arborescence d'un plugin ci-dessous. **Seuls les types de configuration multisite sont pris en charge.**
  - **Étapes**: une étape contient un titre, un sous-titre, des paramètres et des configurations personnalisées. Chaque étape représente une étape de configuration que l'utilisateur peut suivre pour configurer BunkerWeb selon le modèle personnalisé dans l'interface utilisateur Web.

!!! info "Spécifications des étapes"

    Si des étapes sont déclarées, **il n'est pas obligatoire d'inclure tous les paramètres et configurations personnalisées dans les sections `settings` et `configs`**. Gardez à l'esprit que les paramètres ou configurations personnalisées déclarés dans une étape pourront être modifiés par l'utilisateur dans l'interface utilisateur Web.

- **Fichier modèle**: le modèle personnalisé est défini dans un fichier JSON dans un `templates` dossier à l'intérieur du répertoire du plugin qui adhère à la structure spécifiée. Le fichier modèle contient un nom, les paramètres, les configurations personnalisées et les étapes requises pour configurer BunkerWeb selon les préférences de l'utilisateur.

- **Sélection d'un modèle**: une fois le modèle personnalisé défini, les utilisateurs peuvent le sélectionner pendant le processus de configuration en mode facile d'un service dans l'interface utilisateur Web. Un modèle peut également être sélectionné avec le `USE_TEMPLATE` paramètre dans la configuration. Le nom du fichier modèle (sans l' `.json` extension) doit être spécifié comme valeur du `USE_TEMPLATE` paramètre.

!!! warning "Modèles et paramètres que vous configurez"

    Lorsqu'un modèle déclare un paramètre que vous configurez aussi, un modèle choisi sur le service l'emporte sur la valeur globale, un modèle choisi globalement cède devant la valeur globale, et une valeur définie sur le service l'emporte sur les deux. Une valeur globale compte où que vous la définissiez : variables d'environnement, API ou interface web.

    Un modèle n'ajoute jamais une deuxième location pour une URL que vous servez déjà : si vous déclarez un emplacement de reverse proxy sous un autre numéro (par exemple `REVERSE_PROXY_URL_1=/`), ou une location gRPC avec la même URL, l'emplacement de reverse proxy du modèle pour cette URL est ignoré, et il en va de même pour l'emplacement gRPC d'un modèle. Un emplacement du modèle avec une URL différente est conservé.

    Sur un service auquel un modèle s'applique, une valeur que vous déclarez dans l'environnement ou comme label ou annotation autoconf est conservée, même si elle est égale à celle dont le service hériterait. Elle reste en vigueur quand un modèle ou une valeur globale change ensuite. Nommer un modèle sur un service dans l'environnement, dans un label ou par les routes de service de l'API le sélectionne sur ce service, même s'il est aussi le modèle global. L'interface web ne sélectionne le modèle global sur un service que lorsque vous le choisissez à l'étape des modèles de la page de création d'un service, ou quand vous faites passer le service à ce modèle depuis un autre choix fait sur ce service.

    Une valeur définie par l'API ou l'interface web et égale à celle que le service tient déjà d'un modèle n'est pas enregistrée : elle suit donc un changement ultérieur de ce modèle ou de la valeur globale. Pour la figer, déclarez-la dans l'environnement ou comme label.

    Les modèles `low`, `medium` et `api` donnent à `CONTENT_SECURITY_POLICY` une valeur vide, et `low` et `api` font de même pour `PERMISSIONS_POLICY`. Un service qui choisit l'un d'eux n'envoie pas cet en-tête, même si vos paramètres globaux contiennent une politique. Définissez la valeur sur le service pour la conserver.

Exemple de fichier modèle personnalisé:
```json
{
    "name": "template name",
	// optional
    "settings": {
        "SETTING_1": "value",
        "SETTING_2": "value"
    },
	// optional
    "configs": [
        "modsec/false_positives.conf",
        "modsec/non_editable.conf",
		"modsec-crs/custom_rules.conf"
    ],
	// optional
    "steps": [
        {
            "title": "Title 1",
            "subtitle": "subtitle 1",
            "settings": [
                "SETTING_1"
            ],
            "configs": [
                "modsec-crs/custom_rules.conf"
            ]
        },
        {
            "title": "Title 2",
            "subtitle": "subtitle 2",
            "settings": [
                "SETTING_2"
            ],
            "configs": [
                "modsec/false_positives.conf"
            ]
        }
    ]
}
```

Exemple d'arborescence d'un plugin incluant des modèles personnalisés:
```tree
.
├── plugin.json
└── templates
    ├── my_other_template.json
    ├── my_template
    │   └── configs
    │       ├── modsec
    │       │   ├── false_positives.conf
    │       │   └── non_editable.conf
    │       └── modsec-crs
    │           └── custom_rules.conf
    └── my_template.json
```
