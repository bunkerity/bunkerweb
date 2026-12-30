# Fonctionnalités

Cette section contient la liste complète des paramètres pris en charge par BunkerWeb. Si vous n’êtes pas encore familier avec BunkerWeb, commencez par lire la section [concepts](concepts.md) de la documentation. Suivez ensuite les instructions de votre [intégration](integrations.md) pour appliquer les paramètres.

## Paramètres globaux


Prise en charge STREAM :warning:

Le plugin General fournit le cadre de configuration de base de BunkerWeb, vous permettant de définir les paramètres essentiels qui régissent la protection et la distribution de vos services web. Ce plugin fondamental gère des aspects clés tels que les modes de sécurité, les valeurs par défaut du serveur, le comportement de journalisation et les paramètres opérationnels critiques pour l’ensemble de l’écosystème BunkerWeb.

Comment ça marche :

1. Au démarrage de BunkerWeb, le plugin General charge et applique vos paramètres de configuration principaux.
2. Les modes de sécurité sont définis globalement ou par site, déterminant le niveau de protection appliqué.
3. Les paramètres par défaut du serveur établissent des valeurs de repli pour toute configuration multisite non spécifiée.
4. Les paramètres de journalisation contrôlent les informations enregistrées et leur format.
5. Ces paramètres constituent la base sur laquelle s’appuient tous les autres plugins et fonctionnalités de BunkerWeb.

### Mode multisite {#multisite-mode}

Lorsque `MULTISITE` vaut `yes`, BunkerWeb peut héberger et protéger plusieurs sites web, chacun avec sa propre configuration. Ce mode est utile notamment pour :

- Héberger plusieurs domaines aux configurations distinctes
- Exécuter plusieurs applications avec des exigences de sécurité différentes
- Appliquer des politiques de sécurité adaptées à différents services

En mode multisite, chaque site est identifié par un `SERVER_NAME` unique. Pour appliquer des paramètres spécifiques à un site, préfixez le nom du paramètre par le `SERVER_NAME` principal. Par exemple :

- `www.example.com_USE_ANTIBOT=captcha` active le CAPTCHA pour `www.example.com`.
- `myapp.example.com_USE_GZIP=yes` active la compression GZIP pour `myapp.example.com`.

Cette approche garantit que les paramètres sont appliqués au bon site dans un environnement multisite.

### Paramètres multiples {#multiple-settings}

Certains paramètres de BunkerWeb supportent plusieurs configurations pour une même fonctionnalité. Pour définir plusieurs groupes de paramètres, ajoutez un suffixe numérique au nom du paramètre. Par exemple :

- `REVERSE_PROXY_URL_1=/subdir` et `REVERSE_PROXY_HOST_1=http://myhost1` définissent le premier reverse proxy.
- `REVERSE_PROXY_URL_2=/anotherdir` et `REVERSE_PROXY_HOST_2=http://myhost2` définissent le second reverse proxy.

Ce modèle permet de gérer plusieurs configurations pour des fonctionnalités comme les reverse proxies, les ports, ou d’autres paramètres nécessitant des valeurs distinctes selon les cas d’usage.

### Ordre d'exécution des plugins {#plugin-order}

Vous pouvez définir l’ordre d’exécution via des listes séparées par des espaces :

- Phases globales : `PLUGINS_ORDER_INIT`, `PLUGINS_ORDER_INIT_WORKER`, `PLUGINS_ORDER_SSL_CLIENT_HELLO`, `PLUGINS_ORDER_TIMER`.
- Phases par site : `PLUGINS_ORDER_SET`, `PLUGINS_ORDER_ACCESS`, `PLUGINS_ORDER_SSL_CERTIFICATE`, `PLUGINS_ORDER_HEADER`, `PLUGINS_ORDER_LOG`, `PLUGINS_ORDER_PREREAD`, `PLUGINS_ORDER_LOG_STREAM`, `PLUGINS_ORDER_LOG_DEFAULT`.
- Sémantique : les plugins listés s’exécutent en premier pour la phase ; les autres s’exécutent ensuite dans leur séquence normale. Séparez les IDs uniquement par des espaces.

### Modes de sécurité {#security-modes}

Le paramètre `SECURITY_MODE` détermine la façon dont BunkerWeb gère les menaces détectées. Ce mécanisme flexible vous permet de choisir entre la surveillance et le blocage actif des activités suspectes, selon vos besoins :

- `detect` : Enregistre les menaces potentielles sans les bloquer. Utile pour analyser les faux positifs sans perturber les utilisateurs légitimes.
- `block` (par défaut) : Bloque activement les menaces détectées tout en journalisant les incidents pour protéger votre application.

Passer en mode `detect` aide à identifier et corriger les faux positifs sans impacter les clients légitimes. Une fois ces problèmes résolus, repassez en mode `block` pour une protection complète.

### Rejeter les bannis dès la négociation TLS {#bans-tls-drop}

Un client banni termine normalement la négociation TLS puis reçoit la page de bannissement (403). `BANS_TLS_DROP_REASONS` liste les motifs de bannissement pour lesquels BunkerWeb ferme à la place la connexion tout au début de la négociation, avant tout travail de certificat ou d'échange de clés. Le client voit une erreur TLS, pas une page. Cela économise du CPU lorsque des adresses bannies se reconnectent sans cesse.

La valeur est une liste de motifs séparés par des espaces, parmi `crowdsec`, `bad_behavior`, `manual`, `ui` et `api`. La valeur par défaut est vide, ce qui conserve la page 403 pour tous les bannissements. Nous suggérons `crowdsec`.

- Seul compte le motif du bannissement qui s'applique. Pour une IP qui a un bannissement `manual` et un bannissement CrowdSec, un bannissement explicite est jugé avant un bannissement CrowdSec : lister seulement `crowdsec` ne rejette donc rien, et le client reçoit la page 403.
- Le rejet est ignoré, et la page 403 reste, lorsque `USE_REAL_IP` vaut `yes` avec une source basée sur un en-tête, ou lorsque `USE_PROXY_PROTOCOL` vaut `yes` sans que `USE_REAL_IP` soit à `yes` et `REAL_IP_HEADER` à `proxy_protocol`, car l'adresse du client n'est pas connue à ce stade. Avec les trois réglés, le rejet utilise l'adresse du protocole PROXY lorsque le pair qui se connecte figure dans `REAL_IP_FROM`, et l'adresse du pair sinon.
- Les IP autorisées par une liste blanche d'adresses IP ou de réseaux ne sont pas rejetées. Les autres types de liste blanche (DNS inverse, ASN, user-agent) ne peuvent pas être évalués à ce stade et sont ignorés.
- Avec Redis activé, une négociation n'est rejetée que tant que l'instance détient une copie locale du bannissement. Une instance met en cache un bannissement Redis jusqu'à 30 secondes après une requête de l'IP : la première requête reçoit donc encore la page 403, et les négociations sont rejetées pendant les 30 secondes suivantes au plus.
- Avec `SECURITY_MODE` réglé sur `detect`, la négociation se poursuit et un avertissement est journalisé.
- Les connexions HTTP/3 (QUIC) ne sont jamais rejetées. Elles reçoivent la page 403.

Limites à connaître :

- Le serveur par défaut lit uniquement le `BANS_TLS_DROP_REASONS` global et le bannissement global.
- Les services TCP et UDP (stream) n'ont pas de point d'accroche pour la négociation TLS : le paramètre ne s'y applique pas.
- L'avertissement est journalisé au plus une fois par minute pour chaque IP et chaque processus worker, et non une fois par minute pour toute la flotte.

### Paramètres de configuration

=== "Paramètres principaux"

    | Paramètre             | Valeur par défaut | Contexte  | Multiple | Description                                                                                              |
    | --------------------- | ----------------- | --------- | -------- | -------------------------------------------------------------------------------------------------------- |
    | `SERVER_NAME`         | `www.example.com` | multisite | Non      | **Domaine principal :** Nom de domaine principal (ou adresse IP) pour ce site. Requis en mode multisite. |
    | `BUNKERWEB_INSTANCES` | `127.0.0.1`       | global    | Non      | **Instances BunkerWeb :** Liste des instances BunkerWeb séparées par des espaces.                        |
    | `MULTISITE`           | `no`              | global    | Non      | **Sites multiples :** Définir à `yes` pour héberger plusieurs sites avec des configurations différentes. |
    | `SECURITY_MODE`       | `block`           | multisite | Non      | **Niveau de sécurité :** `detect` ou `block` pour contrôler l’application de la sécurité.                |
    | `BANS_TLS_DROP_REASONS` |  | multisite | Non | **Bannissements coupés en TLS :** Motifs de bannissement (`crowdsec`, `bad_behavior`, `manual`, `ui`, `api`, séparés par des espaces) dont les IP bannies sont coupées lors de la négociation TLS au lieu de recevoir la page 403. Ignoré avec une IP réelle fondée sur un en-tête, et avec le protocole PROXY sauf si l’IP réelle utilise `proxy_protocol`. Jamais appliqué à HTTP/3. |
    | `SERVER_TYPE`         | `http`            | multisite | Non      | **Type de serveur :** Définit si le serveur est de type `http` ou `stream`.                              |

=== "Paramètres API"

    | Paramètre          | Valeur par défaut | Contexte | Multiple | Description                                                                                                     |
    | ------------------ | ----------------- | -------- | -------- | --------------------------------------------------------------------------------------------------------------- |
    | `USE_API`          | `yes`             | global   | Non      | **Activer l’API :** Active l’API pour piloter BunkerWeb.                                                        |
    | `API_HTTP_PORT`    | `5000`            | global   | Non      | **Port de l’API :** Numéro de port d’écoute de l’API.                                                           |
    | `API_HTTPS_PORT`   | `5443`            | global   | Non      | **Port HTTPS de l’API :** Numéro de port d’écoute (TLS) de l’API.                                               |
    | `API_LISTEN_HTTP`  | `yes`             | global   | Non      | **Écoute HTTP de l’API :** Active l’écoute HTTP pour l’API.                                                     |
    | `API_LISTEN_HTTPS` | `no`              | global   | Non      | **Écoute HTTPS de l’API :** Active l’écoute HTTPS (TLS) pour l’API.                                             |
    | `API_LISTEN_IP`    | `0.0.0.0`         | global   | Non      | **IP d’écoute de l’API :** Adresse IP d’écoute de l’API.                                                        |
    | `API_SERVER_NAME`  | `bwapi`           | global   | Non      | **Nom de serveur de l’API :** Nom de serveur (vhost) pour l’API.                                                |
    | `API_WHITELIST_IP` | `127.0.0.0/8`     | global   | Non      | **Liste blanche API :** Liste IP/réseaux autorisés à contacter l’API.                                           |
    | `API_TOKEN`        |                   | global   | Non      | **Jeton d’accès API (optionnel) :** Si défini, chaque requête API doit inclure `Authorization: Bearer <token>`. |

    Remarque : pour des raisons d’amorçage, si vous activez `API_TOKEN`, vous devez le définir dans l’environnement à la fois de l’instance BunkerWeb et du Scheduler. Le Scheduler ajoute automatiquement l’en-tête `Authorization` quand `API_TOKEN` est présent dans son environnement. S’il n’est pas défini, aucun en-tête n’est envoyé et BunkerWeb n’applique pas l’authentification par jeton. Vous pouvez exposer l’API en HTTPS en définissant `API_LISTEN_HTTPS=yes` (port : `API_HTTPS_PORT`, `5443` par défaut).

    Avec `API_LISTEN_HTTPS=yes`, BunkerWeb crée un certificat auto-signé persistant propre à l’instance dans `/var/lib/bunkerweb` avant le premier rendu de configuration. Les clés privées des certificats internes restent sur l’instance et ne transitent jamais par un worker, la base de données ou l’API. Le démarrage s’interrompt sans revenir au texte en clair si le certificat requis ne peut pas être créé. Une paire valide est réutilisée après redémarrage ; une paire absente, corrompue ou expirant dans moins de 30 jours est remplacée, ce qui change son empreinte. Les clients qui épinglent le certificat doivent alors mettre à jour l’empreinte manuellement.

    Exemple de test avec curl (remplacez le jeton et l’hôte) :

    ```bash
    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         http://<bunkerweb-host>:5000/ping

    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         --insecure \
         https://<bunkerweb-host>:5443/ping
    ```

=== "Paramètres réseau et ports"

    | Paramètre               | Valeur par défaut | Contexte  | Multiple | Description                                                                                        |
    | ----------------------- | ----------------- | --------- | -------- | -------------------------------------------------------------------------------------------------- |
    | `HTTP_PORT`             | `8080`            | multisite | Oui      | **Port HTTP :** Numéro de port pour le trafic HTTP. Laisser vide pour désactiver l'écoute HTTP.    |
    | `HTTPS_PORT`            | `8443`            | multisite | Oui      | **Port HTTPS :** Numéro de port pour le trafic HTTPS. Laisser vide pour désactiver l'écoute HTTPS. |
    | `USE_IPV6`              | `no`              | global    | Non      | **Support IPv6 :** Active la connectivité IPv6.                                                    |
    | `DNS_RESOLVERS`         | `127.0.0.11`      | global    | Non      | **Résolveurs DNS :** Adresses des résolveurs à utiliser.                                           |
    | `DNS_FAILURE_CACHE_TIME` | `60` | global    | Non      | **Durée de mémorisation des échecs DNS :** Secondes pendant lesquelles un échec de requête DNS est mémorisé avant d'être renvoyé (de 1 à 3600). |
    | `CLIENT_BODY_TIMEOUT`   | `10s`             | multisite | Non      | **Timeout corps client :** Délai de lecture du corps de la requête client.                         |
    | `CLIENT_HEADER_TIMEOUT` | `10s`             | multisite | Non      | **Timeout en-têtes client :** Délai de lecture des en-têtes de la requête client.                  |
    | `KEEPALIVE_TIMEOUT`     | `15s`             | global    | Non      | **Timeout keepalive :** Délai des connexions client en keepalive.                                  |
    | `SEND_TIMEOUT`          | `10s`             | global    | Non      | **Timeout d'envoi :** Délai maximal de transmission de la réponse au client.                       |

    Un échec de requête DNS (timeout, SERVFAIL, REFUSED) est mémorisé pendant `DNS_FAILURE_CACHE_TIME` secondes : une panne du résolveur n'envoie plus de requêtes DNS inverses et DNSBL à chaque requête. Un échec mémorisé n'est jamais traité comme un enregistrement absent.

    Définissez `CLIENT_HEADER_TIMEOUT` et `CLIENT_BODY_TIMEOUT` par service pour les flux gRPC de longue durée (par exemple, `netbird.example.com_CLIENT_HEADER_TIMEOUT=1d`). Gardez le `CLIENT_HEADER_TIMEOUT` global court : il borne aussi les handshakes TLS du serveur par défaut et le temps pendant lequel des handshakes incomplets peuvent maintenir d'anciens workers après un rechargement. Les directives `client_header_timeout` ou `client_body_timeout` déjà présentes dans des configurations personnalisées `server-http` continuent de fonctionner quand le service hérite de la valeur globale. Supprimez la directive personnalisée correspondante lorsque vous définissez un timeout différent pour un service, afin d'éviter les directives en double.

=== "Paramètres serveur Stream"

    | Paramètre                | Valeur par défaut | Contexte  | Multiple | Description                                                                                                           |
    | ------------------------ | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------- |
    | `LISTEN_STREAM`          | `yes`             | multisite | Non      | **Écoute stream :** Active l'écoute non-ssl (pass-through).                                                           |
    | `LISTEN_STREAM_PORT`     | `1337`            | multisite | Oui      | **Port stream :** Port d'écoute pour le non-ssl (pass-through). Laisser vide pour désactiver l'écoute stream non-SSL. |
    | `LISTEN_STREAM_PORT_SSL` | `4242`            | multisite | Oui      | **Port stream SSL :** Port d'écoute pour le SSL (pass-through). Laisser vide pour désactiver l'écoute stream SSL.     |
    | `USE_TCP`                | `yes`             | multisite | Non      | **Écoute TCP :** Active l’écoute TCP (stream).                                                                        |
    | `USE_UDP`                | `no`              | multisite | Non      | **Écoute UDP :** Active l’écoute UDP (stream).                                                                        |

=== "Paramètres des workers"

    | Paramètre                 | Valeur par défaut | Contexte | Multiple | Description                                                                                                                                                         |
    | ------------------------- | ----------------- | -------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `WORKER_PROCESSES`        | `auto`            | global   | Non      | **Processus workers :** Nombre de processus workers. `auto` utilise le nombre de cœurs.                                                                             |
    | `WORKER_CONNECTIONS`      | `1024`            | global   | Non      | **Connexions par worker :** Nombre maximal de connexions par worker.                                                                                                |
    | `WORKER_RLIMIT_NOFILE`    | `2048`            | global   | Non      | **Limite descripteurs :** Nombre maximal de fichiers ouverts par worker.                                                                                            |
    | `WORKER_SHUTDOWN_TIMEOUT` | `30s`             | global   | Non      | **Délai d'arrêt des workers :** Après un rechargement, les anciens processus workers ont `WORKER_SHUTDOWN_TIMEOUT` pour terminer ; les connexions encore ouvertes sont alors fermées, sessions WebSocket comprises. |

=== "Paramètres mémoire"

    | Paramètre                      | Valeur par défaut | Contexte | Multiple | Description                                                                           |
    | ------------------------------ | ----------------- | -------- | -------- | ------------------------------------------------------------------------------------- |
    | `WORKERLOCK_MEMORY_SIZE`       | `48k`             | global   | Non      | **Mémoire workerlock :** Taille de lua_shared_dict pour l’initialisation des workers. |
    | `DATASTORE_MEMORY_SIZE`        | `64m`             | global   | Non      | **Mémoire datastore :** Taille du datastore interne.                                  |
    | `DATASTORE_LRU_SIZE`           | `10k`             | global   | Non      | **Taille du LRU datastore :** Nombre d'emplacements pour le LRU du datastore partagé par worker. Accepte un entier ou les suffixes `k`/`m` (par exemple `1k`, `10k`, `1m`). |
    | `CACHESTORE_MEMORY_SIZE`       | `64m`             | global   | Non      | **Mémoire cachestore :** Taille du cache interne.                                     |
    | `CACHESTORE_IPC_MEMORY_SIZE`   | `16m`             | global   | Non      | **Mémoire cachestore IPC :** Taille du cache interne (IPC).                           |
    | `CACHESTORE_MISS_MEMORY_SIZE`  | `16m`             | global   | Non      | **Mémoire cachestore miss :** Taille du cache interne (miss).                         |
    | `CACHESTORE_LOCKS_MEMORY_SIZE` | `16m`             | global   | Non      | **Mémoire cachestore locks :** Taille du cache interne (locks).                       |
    | `SESSIONS_REVOCATION_MEMORY_SIZE` | `16m`          | global   | Non      | **Mémoire de révocation des sessions :** Taille du stockage des identifiants de session cookie révoqués. |

=== "Paramètres de journalisation"

    | Paramètre          | Valeur par défaut                                                                                                                          | Contexte | Multiple | Description                                                                                                                                                    |
    | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ | -------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `LOG_FORMAT`       | `$host $remote_addr - $request_id $bw_log_user [$time_local] \"$request\" $status $body_bytes_sent \"$http_referer\" \"$http_user_agent\"` | global   | Non      | **Format des logs :** Format utilisé pour les logs d’accès.                                                                                                    |
    | `ACCESS_LOG`       | `/var/log/bunkerweb/access.log`                                                                                                            | global   | Oui      | **Chemin du log d'accès :** Fichier, `syslog:server=hôte[:port][,param=valeur]` ou tampon partagé `memory:nom:taille` ; mettez `off` pour désactiver les logs. |
    | `ERROR_LOG`        | `/var/log/bunkerweb/error.log`                                                                                                             | global   | Oui      | **Chemin du log d'erreur :** Fichier, `stderr`, `syslog:server=hôte[:port][,param=valeur]` ou `memory:taille`.                                                 |
    | `LOG_LEVEL`        | `notice`                                                                                                                                   | global   | Oui      | **Niveau de logs :** Verbosité des logs d’erreur. Options : `debug`, `info`, `notice`, `warn`, `error`, `crit`, `alert`, `emerg`.                              |
    | `TIMERS_LOG_LEVEL` | `debug`                                                                                                                                    | global   | Non      | **Niveau des timers :** Niveau de log pour les timers. Options : `debug`, `info`, `notice`, `warn`, `err`, `crit`, `alert`, `emerg`.                           |

    !!! tip "Bonnes pratiques de journalisation"
        - En production, utilisez les niveaux `notice`, `warn` ou `error` pour limiter le volume de logs.
        - Pour le dépannage, passez temporairement le niveau à `debug` pour obtenir plus de détails.

    !!! info "Variables de contexte enrichi"
        En plus des variables natives de NGINX, `LOG_FORMAT` accepte les variables suivantes. Elles sont résolues **une seule fois par requête** (ou par session stream) et partagées avec les plugins : les ajouter à votre format de log ne coûte aucune recherche supplémentaire.

        | Variable           | Valeur                                                                            |
        | ------------------ | --------------------------------------------------------------------------------- |
        | `$bw_kind`         | `http` ou `stream`                                                                |
        | `$bw_protocol`     | `http`, `https`, `tcp` ou `udp`                                                   |
        | `$bw_ip_is_global` | `yes` ou `no`                                                                     |
        | `$bw_ip_version`   | `4` ou `6`                                                                        |
        | `$bw_country`      | Code ISO 3166-1 alpha-2, `local` (IP privée) ou `unknown` (aucune correspondance) |
        | `$bw_city`         | Nom de la ville, ou vide (nécessite `GEOIP_CITY=yes`)                             |
        | `$bw_asn_number`   | Numéro d'AS, ou vide                                                              |
        | `$bw_asn_org`      | Organisation de l'AS, ou vide                                                     |

        Exemple de log d'accès JSON les utilisant :

        ```
        LOG_FORMAT={"request_id":"$request_id","ip":"$remote_addr","country":"$bw_country","asn":"$bw_asn_number","asn_org":"$bw_asn_org","method":"$request_method","uri":"$request_uri","status":$status}
        ```

        Une requête servie par un bloc serveur qui ne les remplit pas (serveur par défaut, API interne) journalise `-`. Les données GeoIP proviennent des bases gérées par le plugin [GeoIP](#geoip) : si l'une manque, `$bw_country` vaut `unknown`, `$bw_city` est vide, et le trafic est servi normalement.

=== "Paramètres d’intégration"

    | Paramètre                | Valeur par défaut | Contexte  | Multiple | Description                                                                                                                                                         |
    | ------------------------ | ----------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `AUTOCONF_MODE`          | `no`              | global    | Non      | **Mode Autoconf :** Active l’intégration Docker Autoconf.                                                                                                           |
    | `SWARM_MODE`             | `no`              | global    | Non      | **Mode Swarm :** Active l’intégration Docker Swarm.                                                                                                                 |
    | `KUBERNETES_MODE`        | `no`              | global    | Non      | **Mode Kubernetes :** Active l’intégration Kubernetes.                                                                                                              |
    | `KEEP_CONFIG_ON_RESTART` | `yes`             | global    | Non      | **Garder la configuration au redémarrage :** Conserver la configuration actuelle lorsque l'instance redémarre, au lieu de revenir à la configuration temporaire de démarrage jusqu'à ce que le Scheduler en envoie une nouvelle. L'instance continue d'appliquer la protection pendant l'attente. Mettre à `no` pour régénérer la configuration temporaire à chaque redémarrage. |
    | `USE_TEMPLATE`           |                   | multisite | Non      | **Utiliser un template :** Modèle de configuration qui surcharge les valeurs par défaut de certains paramètres.                                                     |

=== "Paramètres Nginx"

    | Paramètre                       | Valeur par défaut | Contexte | Multiple | Description                                                                  |
    | ------------------------------- | ----------------- | -------- | -------- | ---------------------------------------------------------------------------- |
    | `NGINX_PREFIX`                  | `/etc/nginx/`     | global   | Non      | **Préfixe Nginx :** Répertoire où NGINX va chercher les configurations.      |
    | `SERVER_NAMES_HASH_BUCKET_SIZE` |                   | global   | Non      | **Taille du hash :** Valeur pour la directive server_names_hash_bucket_size. |

### Exemples de configuration

=== "Configuration de base (production)"

    Configuration standard pour un site de production avec une sécurité stricte :

    ```yaml
    SECURITY_MODE: "block"
    SERVER_NAME: "example.com"
    LOG_LEVEL: "notice"
    ```

=== "Mode développement"

    Configuration pour un environnement de développement avec journalisation détaillée :

    ```yaml
    SECURITY_MODE: "detect"
    SERVER_NAME: "dev.example.com"
    LOG_LEVEL: "debug"
    ```

=== "Configuration multisite"

    Configuration pour héberger plusieurs sites :

    ```yaml
    MULTISITE: "yes"

    # Premier site
    site1.example.com_SERVER_NAME: "site1.example.com"
    site1.example.com_SECURITY_MODE: "block"

    # Second site
    site2.example.com_SERVER_NAME: "site2.example.com"
    site2.example.com_SECURITY_MODE: "detect"
    ```

=== "Configuration serveur Stream"

    Configuration pour un serveur TCP/UDP :

    ```yaml
    SERVER_TYPE: "stream"
    SERVER_NAME: "stream.example.com"
    LISTEN_STREAM: "yes"
    LISTEN_STREAM_PORT: "1337"
    USE_TCP: "yes"
    USE_UDP: "no"
    ```

=== "Désactiver les modes d'écoute"

    Vous pouvez désactiver certains modes d'écoute en laissant les paramètres de port vides :

    ```yaml
    # Désactiver l'écoute HTTP (HTTPS uniquement)
    HTTP_PORT: ""
    HTTPS_PORT: "8443"

    # Désactiver l'écoute HTTPS (HTTP uniquement)
    HTTP_PORT: "8080"
    HTTPS_PORT: ""

    # Stream : désactiver l'écoute non SSL (SSL uniquement)
    LISTEN_STREAM_PORT: ""
    LISTEN_STREAM_PORT_SSL: "4242"

    # Stream : désactiver l'écoute SSL (non SSL uniquement)
    LISTEN_STREAM_PORT: "1337"
    LISTEN_STREAM_PORT_SSL: ""
    ```

## ACME <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#acme).

Prise en charge STREAM :white_check_mark:

Advanced ACME certificate management with custom CA support, certificate monitoring dashboard, expiry alerting, CT log monitoring, and enhanced OCSP stapling. Complements the built-in Let's Encrypt plugin.

| Paramètre                           | Valeur par défaut | Contexte  | Multiple | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| ----------------------------------- | ----------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `USE_ACME`                          | `no`              | multisite | non      | Enable ACME certificate management for this service using a custom ACME-compatible Certificate Authority.                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_PASSTHROUGH`                  | `no`              | multisite | non      | Pass through ACME HTTP-01 challenge requests to the upstream server.                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_DIRECTORY_URL`                |                   | multisite | non      | ACME directory URL of the Certificate Authority (e.g. https://ca.example.com/acme/directory for Step CA, https://vault.example.com/v1/pki/acme/directory for Vault PKI).                                                                                                                                                                                                                                                                                                                         |
| `ACME_EMAIL`                        |                   | multisite | non      | Email address for ACME account registration and notifications.                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `ACME_EAB_KID`                      |                   | multisite | non      | External Account Binding Key ID (required by some CAs like Sectigo, Google Trust Services).                                                                                                                                                                                                                                                                                                                                                                                                      |
| `ACME_EAB_HMAC_KEY`                 |                   | multisite | non      | External Account Binding HMAC key (base64-encoded, required when EAB Key ID is set).                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_CA_CERT_PATH`                 |                   | multisite | non      | File path to the root CA certificate for private ACME servers (Step CA, Vault PKI). Required when the CA root is not in the system trust store.                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_CHALLENGE`                    | `http`            | multisite | non      | ACME challenge type. HTTP-01 is simplest; DNS-01 is required for wildcard certificates; TLS-ALPN-01 works when port 80 is unavailable.                                                                                                                                                                                                                                                                                                                                                           |
| `ACME_DNS_PROVIDER`                 |                   | multisite | non      | DNS provider for DNS-01 challenges.                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `ACME_DNS_CREDENTIAL_ITEM`          |                   | multisite | oui      | Configuration item for the DNS provider credentials (e.g. 'cloudflare_api_token 123456'). Values can be base64 encoded.                                                                                                                                                                                                                                                                                                                                                                          |
| `ACME_DNS_CREDENTIAL_DECODE_BASE64` | `yes`             | multisite | oui      | Automatically decode base64 encoded DNS provider credentials.                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `ACME_DNS_PROPAGATION`              | `default`         | multisite | non      | Time to wait for DNS propagation in seconds for DNS challenges.                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_DNS_ALIAS`                    |                   | multisite | non      | Target zone for DNS-01 CNAME delegation. ACME PRO writes a per-cert domain alias JSON map and passes it to certbot with --dns-<provider>-domain-aliases-file, so DNS credentials only need to control the alias zone. Prerequisite: each cert domain must already have a CNAME `_acme-challenge.<domain>` -> `_acme-challenge.<target>` (and the target zone must resolve). Example: 'alias.acmeplay.org'. Silently ignored on older runtimes or with incompatible DNS providers (e.g. route53). |
| `ACME_KEY_TYPE`                     | `ecdsa`           | multisite | non      | Key type for the certificate. ECDSA is smaller and faster; RSA has broader compatibility.                                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_KEY_SIZE`                     | `256`             | multisite | non      | Key size in bits. For ECDSA: 256 or 384. For RSA: 2048 or 4096.                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_PREFERRED_CHAIN`              |                   | multisite | non      | Preferred certificate chain issuer CN. Selects the preferred chain when the CA provides multiple.                                                                                                                                                                                                                                                                                                                                                                                                |
| `ACME_RENEWAL_DAYS`                 | `30`              | multisite | non      | Renew the certificate when it has fewer than this many days until expiry.                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_SSL_VERIFY`                   | `yes`             | multisite | non      | Verify SSL certificates when communicating with the ACME server. Disable only for testing with self-signed CA certs.                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_WILDCARD`                     | `no`              | multisite | non      | Request wildcard certificate (requires DNS-01 challenge). The base domain is the parent of each server name, so www.example.com yields example.com and *.example.com.                                                                                                                                                                                                                                                                                                                            |
| `ACME_DISABLE_PUBLIC_SUFFIXES`      | `yes`             | multisite | non      | Refuse certificate requests for domains matching the Public Suffix List (recommended, default: yes).                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_MUST_STAPLE`                  | `no`              | multisite | non      | Request the OCSP Must-Staple extension in the certificate.                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_MAX_RETRIES`                  | `3`               | multisite | non      | Number of times to retry certificate generation on failure (0 disables retries).                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `USE_ACME_MONITORING`               | `yes`             | global    | non      | Enable certificate expiry monitoring and status tracking for all managed certificates (including OSS Let's Encrypt certificates).                                                                                                                                                                                                                                                                                                                                                                |
| `ACME_ALERT_DAYS`                   | `30 14 7 1`       | global    | non      | Space-separated list of day thresholds that trigger expiry alerts.                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `USE_ACME_ALERT_WEBHOOK`            | `no`              | global    | non      | Send certificate alerts via webhook.                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_ALERT_WEBHOOK_URLS`           |                   | global    | non      | Space-separated list of webhook URLs for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `USE_ACME_ALERT_EMAIL`              | `no`              | global    | non      | Send certificate alerts via email.                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `ACME_ALERT_SMTP_EMAILS`            |                   | global    | non      | Space-separated list of email recipients for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `ACME_ALERT_SMTP_HOST`              |                   | global    | non      | SMTP host for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `ACME_ALERT_SMTP_PORT`              | `465`             | global    | non      | SMTP port for certificate alert emails (SSL=465, TLS=587).                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_ALERT_SMTP_FROM_EMAIL`        |                   | global    | non      | Sender email address for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `ACME_ALERT_SMTP_FROM_USER`         |                   | global    | non      | SMTP authentication user for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `ACME_ALERT_SMTP_FROM_PASSWORD`     |                   | global    | non      | SMTP authentication password for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_ALERT_SMTP_SSL`               | `SSL`             | global    | non      | Connection type for certificate alert SMTP.                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `USE_ACME_CT_MONITORING`            | `no`              | global    | non      | Enable Certificate Transparency log monitoring. Queries crt.sh to detect unauthorized certificate issuance for your domains.                                                                                                                                                                                                                                                                                                                                                                     |
| `ACME_CT_MONITORED_DOMAINS`         |                   | global    | non      | Space-separated list of domains to monitor in CT logs. Leave empty to auto-detect from configured services.                                                                                                                                                                                                                                                                                                                                                                                      |
| `USE_ACME_OCSP_STAPLING`            | `no`              | multisite | non      | Enable enhanced OCSP stapling with proactive response fetching and caching.                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `ACME_OCSP_CACHE_SIZE`              | `1m`              | global    | non      | Size of the shared dictionary for OCSP response caching.                                                                                                                                                                                                                                                                                                                                                                                                                                         |

## Anti DDoS <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#anti-ddos-pro).

Prise en charge STREAM :x:

Provides enhanced protection against DDoS attacks by analyzing and filtering suspicious traffic.

| Paramètre                    | Valeur par défaut | Contexte | Multiple | Description                                                             |
| ---------------------------- | ----------------- | -------- | -------- | ----------------------------------------------------------------------- |
| `USE_ANTIDDOS`               | `no`              | global   | non      | Enable or disable anti DDoS protection to mitigate high traffic spikes. |
| `ANTIDDOS_METRICS_DICT_SIZE` | `10M`             | global   | non      | Size of in-memory storage for DDoS metrics (e.g., 10M, 500k).           |
| `ANTIDDOS_THRESHOLD`         | `100`             | global   | non      | Maximum suspicious requests allowed from a single IP before blocking.   |
| `ANTIDDOS_WINDOW_TIME`       | `10`              | global   | non      | Time window (seconds) to detect abnormal request patterns.              |
| `ANTIDDOS_STATUS_CODES`      | `429 403 444`     | global   | non      | HTTP status codes treated as suspicious for DDoS analysis.              |
| `ANTIDDOS_DISTINCT_IP`       | `5`               | global   | non      | Minimum distinct IP count before enabling anti DDoS measures.           |

## Antibot

Prise en charge STREAM :x:

Les attaquants utilisent souvent des outils automatisés (bots) pour tenter d’exploiter votre site. Pour s’en protéger, BunkerWeb inclut une fonctionnalité « Antibot » qui demande aux utilisateurs de prouver qu’ils sont humains. Si un utilisateur réussit le défi, il obtient l’accès à votre site. Cette fonctionnalité est désactivée par défaut.

Comment ça marche :

1. Lorsqu’un utilisateur visite votre site, BunkerWeb vérifie s’il a déjà réussi un défi antibot.
2. Sinon, l’utilisateur est redirigé vers une page de défi.
3. L’utilisateur doit compléter le défi (ex. résoudre un CAPTCHA, exécuter du JavaScript).
4. Si le défi est réussi, l’utilisateur est redirigé vers la page initialement demandée et peut naviguer normalement.

### Comment l’utiliser

Suivez ces étapes pour activer et configurer Antibot :

1. Choisir un type de défi : décidez du mécanisme à utiliser (ex. [captcha](#__tabbed_3_3), [hcaptcha](#__tabbed_3_5), [capjs](#__tabbed_3_8), [javascript](#__tabbed_3_2)).
2. Activer la fonctionnalité : définissez le paramètre `USE_ANTIBOT` sur le type choisi dans votre configuration BunkerWeb.
3. Configurer les paramètres : ajustez les autres paramètres `ANTIBOT_*` si nécessaire. Pour reCAPTCHA, hCaptcha et Turnstile, créez un compte auprès du service choisi et obtenez des clés API. Pour mCaptcha et Cap.js, vous pouvez auto-héberger le fournisseur ou utiliser un service hébergé, puis configurer la clé de site et la clé secrète requises.
4. Important : assurez‑vous que `ANTIBOT_URI` est une URL unique de votre site et qu’elle n’est pas utilisée ailleurs.

!!! important "À propos du paramètre `ANTIBOT_URI`"
    Assurez‑vous que `ANTIBOT_URI` est une URL unique de votre site et qu’elle n’est pas utilisée ailleurs.

!!! info "Un défi résolu est lié à ce qui l’a émis"
    Un défi résolu n’est accepté que pour le service, le fournisseur et les paramètres du vérificateur qui l’ont émis : la difficulté JavaScript, ou les identifiants et les URL du fournisseur. Modifier l’un d’eux, ou présenter la session à un autre service, demande une nouvelle résolution. Une session résolue avant une mise à niveau n’en porte aucun : chaque visiteur résout donc le défi une fois de plus après la mise à niveau.

!!! warning "Sessions en environnement cluster"
    La fonction antibot utilise des cookies pour suivre si un utilisateur a complété le défi. Si vous exécutez BunkerWeb en cluster (plusieurs instances), vous devez configurer correctement la gestion des sessions : définissez `SESSIONS_SECRET` et `SESSIONS_NAME` avec les mêmes valeurs sur toutes les instances BunkerWeb. Sinon, les utilisateurs pourront être invités à répéter le défi. Plus d’informations sur la configuration des sessions [ici](#sessions).

### Paramètres communs

Les paramètres suivants sont partagés par tous les mécanismes de défi :

| Paramètre              | Valeur par défaut | Contexte  | Multiple | Description                                                                                                                                                 |
| ---------------------- | ----------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTIBOT_URI`          | `/challenge`      | multisite | non      | URL du défi : l’URL vers laquelle les utilisateurs sont redirigés pour compléter le défi. Veillez à ce que cette URL ne soit pas utilisée pour autre chose. |
| `ANTIBOT_TIME_RESOLVE` | `1m`              | multisite | non      | Délai du défi : temps maximum (en secondes) pour compléter le défi. Au‑delà, un nouveau défi est généré. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `ANTIBOT_TIME_VALID`   | `1d`              | multisite | non      | Validité du défi : durée (en secondes) pendant laquelle un défi réussi reste valide. Passé ce délai, un nouveau défi sera requis. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `ANTIBOT_SUCCESS_URI`  |                   | multisite | non      | URL de redirection après succès : une URL fixe vers laquelle rediriger les utilisateurs après qu’ils ont résolu le défi, au lieu de la page initialement demandée. Laissez vide pour renvoyer les utilisateurs vers leur destination d’origine.                           |

### Exclure du trafic des défis

BunkerWeb permet d’indiquer certains utilisateurs, IP ou requêtes qui doivent contourner totalement le défi antibot. Utile pour des services de confiance, réseaux internes ou des pages à laisser toujours accessibles :

| Paramètre                     | Défaut | Contexte  | Multiple | Description                                                                                                                                                                                           |
| ----------------------------- | ------ | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTIBOT_IGNORE_URI`          |        | multisite | non      | URL exclues : liste d’expressions régulières d’URI séparées par des espaces qui doivent contourner le défi. Les motifs sont vérifiés sur le chemin normalisé, seul ou suivi de `?` et de la query string. |
| `ANTIBOT_INCLUDE_URI`          |        | multisite | non      | URL incluses : motifs PCRE séparés par des espaces pour les seules URI soumises au défi. Vide signifie toutes les URI. Le chemin normalisé est vérifié, seul ou avec `?` et la query string. `ANTIBOT_IGNORE_URI` est prioritaire. |
| `ANTIBOT_IGNORE_IP`           |        | multisite | non      | IP exclues : liste d’adresses IP ou de plages CIDR séparées par des espaces qui doivent contourner le défi.                                                                                           |
| `ANTIBOT_IGNORE_RDNS`         |        | multisite | non      | rDNS exclu : liste de suffixes de DNS inversés séparés par des espaces qui doivent contourner le défi.                                                                                                |
| `ANTIBOT_RDNS_GLOBAL`         | `yes`  | multisite | non      | IP publiques uniquement : si `yes`, ne faire des vérifications rDNS que sur des IP publiques.                                                                                                         |
| `ANTIBOT_IGNORE_ASN`          |        | multisite | non      | ASN exclus : liste de numéros d’ASN séparés par des espaces qui doivent contourner le défi.                                                                                                           |
| `ANTIBOT_IGNORE_USER_AGENT`   |        | multisite | non      | User‑Agents exclus : liste de motifs regex d’User‑Agent séparés par des espaces qui doivent contourner le défi.                                                                                       |
| `ANTIBOT_IGNORE_HEADER_NAME`  |        | multisite | oui      | Nom d’en-tête : nom d’un en-tête de requête permettant à la requête de contourner le défi antibot. Paires numérotées : `_NAME_1` va avec `_VALUE_1`.                                                  |
| `ANTIBOT_IGNORE_HEADER_VALUE` |        | multisite | oui      | Valeur d’en-tête : expression régulière PCRE que la valeur de l’en-tête doit satisfaire. Laisser vide pour ne tester que la présence de l’en-tête.                                                    |
| `ANTIBOT_IGNORE_COUNTRY`      |        | multisite | non      | Pays exclus : liste de codes pays ISO 3166-1 alpha-2 séparés par des espaces qui doivent contourner le défi.                                                                                          |
| `ANTIBOT_ONLY_COUNTRY`        |        | multisite | non      | Pays ciblés : liste de codes pays ISO 3166-1 alpha-2 qui doivent résoudre le défi. Les autres pays sont ignorés.                                                                                      |

!!! warning "Une règle d’en-tête est un secret partagé"
    N’importe quel client peut envoyer un en-tête : une règle d’en-tête est donc un jeton porteur, pas un contrôle réseau. À servir uniquement en HTTPS, avec une regex ancrée par `^` et `$` (la recherche n’est pas ancrée par défaut, `abc` correspond aussi à `xabcx`), et une valeur à faire tourner. Si BunkerWeb est derrière un proxy, ce proxy doit écraser toute copie de l’en-tête envoyée par le client. Ces règles ne valent qu’en HTTP : un service stream ne transporte aucun en-tête de requête, rien n’y correspond donc.

!!! note "Comportement des paramètres basés sur le pays"
      - Lorsque `ANTIBOT_IGNORE_COUNTRY` et `ANTIBOT_ONLY_COUNTRY` sont définis, la liste d’exclusion est prioritaire : un pays présent dans les deux listes contourne le défi.
      - Les adresses IP privées ou inconnues contournent le défi lorsque `ANTIBOT_ONLY_COUNTRY` est défini, car aucun code pays ne peut être déterminé.

!!! tip "Partager l’état du défi entre sous-domaines"
    L’état antibot (y compris `turnstile`, `hcaptcha`, `recaptcha`, `mcaptcha`, `captcha`, `javascript` et `cookie`) est conservé dans le [cookie de session](#sessions) de BunkerWeb. Par défaut, ce cookie est limité à l’hôte exact qui l’a émis. Ainsi, un utilisateur qui résout le défi sur `a.example.com` devra le résoudre à nouveau sur `b.example.com`. Pour résoudre le défi une seule fois pour tous les sous-domaines frères d’un même domaine enregistrable, définissez [`SESSIONS_DOMAIN`](#sessions) sur le domaine parent (par exemple `example.com`) **pour chaque serveur concerné**. `SESSIONS_DOMAIN` est un paramètre multisite : configurez-le par serveur afin que des tenants non liés hébergés sur la même instance BunkerWeb ne reçoivent jamais un attribut `Domain` partagé entre tenants.

!!! warning "Ancrez les motifs d’exclusion au début du chemin"
    `ANTIBOT_IGNORE_URI` est comparé deux fois : au chemin normalisé, puis à ce chemin suivi de `?` et de la query string envoyée par le client. Un motif qui n’est pas ancré au début, comme `\.css$` ou `/static/`, peut donc correspondre à l’intérieur d’une requête forgée (`/login?a=x.css`, `/login?next=/static/`) et contourner le défi. Commencez le motif par `^` et empêchez-le de dépasser le chemin avec `[^?]*` : `^/static/` ou `^[^?]*\.css$`.

Exemples :

- `ANTIBOT_INCLUDE_URI=^/search(/|$) ^/login(/|$)`
  Déclenche le défi uniquement pour `/search`, `/login` et leurs sous-chemins ; une liste vide couvre toutes les URI. Les motifs ne sont pas ancrés : `^/search` seul correspond aussi à `/searchengine`.

- `ANTIBOT_IGNORE_URI: "^/api/ ^/webhook/ ^/assets/"`
  Exclut toutes les URI commençant par `/api/`, `/webhook/` ou `/assets/`.

- `ANTIBOT_IGNORE_URI: "^/index[.]php[?]a=b&c=d$"`
  Exclut du défi antibot la requête exacte `/index.php?a=b&c=d`.

- `ANTIBOT_IGNORE_IP: "192.168.1.0/24 10.0.0.1"`
  Exclut le réseau interne `192.168.1.0/24` et l’IP spécifique `10.0.0.1`.

- `ANTIBOT_IGNORE_RDNS: ".googlebot.com .bingbot.com"`
  Exclut les requêtes provenant d’hôtes dont le DNS inversé se termine par `googlebot.com` ou `bingbot.com`.

!!! info "DNS inversé à confirmation directe (FCrDNS)"
    Les suffixes `ANTIBOT_IGNORE_RDNS` font l’objet d’une confirmation directe : le nom d’hôte PTR correspondant est résolu de nouveau vers une IP et le défi n’est ignoré que lorsque celle-ci correspond à l’IP du client. Un PTR qui ne peut pas être confirmé de cette façon est considéré comme une usurpation possible et le défi reste appliqué. Cela empêche un attaquant qui contrôle son propre enregistrement PTR de le définir sur un suffixe ignoré (par exemple `.googlebot.com`) pour contourner le défi.

- `ANTIBOT_IGNORE_ASN: "15169 8075"`
  Exclut les requêtes des ASN 15169 (Google) et 8075 (Microsoft).

- `ANTIBOT_IGNORE_USER_AGENT: "^Mozilla.+Chrome.+Safari"`
  Exclut les requêtes dont le User-Agent correspond au motif regex spécifié.

- `ANTIBOT_IGNORE_COUNTRY: "US CA"`
  Contourne le défi antibot pour les visiteurs situés aux États-Unis ou au Canada.

- `ANTIBOT_ONLY_COUNTRY: "CN RU"`
  Ne défie que les visiteurs provenant de Chine ou de Russie. Les requêtes d’autres pays (ou d’adresses IP privées) contournent le défi.

### Mécanismes de défi

=== "Cookie"

    Le défi Cookie est un mécanisme léger qui repose sur l’installation d’un cookie dans le navigateur de l’utilisateur. Lorsqu’un utilisateur accède au site, le serveur envoie un cookie au client. Lors des requêtes suivantes, le serveur vérifie la présence de ce cookie pour confirmer que l’utilisateur est légitime. Cette méthode est simple et efficace pour une protection de base contre les bots sans nécessiter d’interaction supplémentaire de l’utilisateur.

    **Comment ça marche :**

    1. Le serveur génère un cookie unique et l’envoie au client.
    2. Le client doit renvoyer le cookie dans les requêtes suivantes.
    3. Si le cookie est manquant ou invalide, l’utilisateur est redirigé vers la page de défi.

    **Paramètres :**

    | Paramètre     | Défaut | Contexte  | Multiple | Description                                                       |
    | ------------- | ------ | --------- | -------- | ----------------------------------------------------------------- |
    | `USE_ANTIBOT` | `no`   | multisite | non      | Activer Antibot : définir sur `cookie` pour activer ce mécanisme. |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "JavaScript"

    Le défi JavaScript demande au client de résoudre une tâche de calcul en utilisant JavaScript. Ce mécanisme garantit que le client a activé JavaScript et peut exécuter le code requis, ce qui est généralement hors de portée de la plupart des bots.

    **Comment ça marche :**

    1. Le serveur envoie un script JavaScript au client.
    2. Le script effectue une tâche de calcul (par exemple, un hachage) et soumet le résultat au serveur.
    3. Le serveur vérifie le résultat pour confirmer la légitimité du client.

    **Fonctionnalités clés :**

    - Le défi génère dynamiquement une tâche unique pour chaque client.
    - La tâche de calcul implique un hachage avec des conditions spécifiques (par exemple, trouver un hachage avec un certain préfixe).

    Le coût du défi se règle avec `ANTIBOT_JAVASCRIPT_DIFFICULTY`, en bits de zéros de poids fort (16 à 28, défaut 16) ; chaque bit supplémentaire double le temps moyen de résolution. Si vous utilisez des pages de défi JavaScript personnalisées PRO, régénérez-les avant d'augmenter ce réglage au-dessus de la valeur par défaut, sinon elles continuent de prouver l'ancienne difficulté, plus basse, et sont rejetées.

    **Paramètres :**

    | Paramètre     | Défaut | Contexte  | Multiple | Description                                                           |
    | ------------- | ------ | --------- | -------- | --------------------------------------------------------------------- |
    | `USE_ANTIBOT` | `no`   | multisite | non      | Activer Antibot : définir sur `javascript` pour activer ce mécanisme. |
    | `ANTIBOT_JAVASCRIPT_DIFFICULTY` | `16`   | multisite | non      | Difficulté JavaScript : difficulté de preuve de travail en bits de zéros de poids fort (16 à 28). |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "Captcha"

    Le défi Captcha est un mécanisme maison qui génère des défis basés sur des images, entièrement hébergés dans votre environnement BunkerWeb. Il teste la capacité des utilisateurs à reconnaître et interpréter des caractères aléatoires, garantissant que les bots automatisés sont bloqués efficacement sans dépendre de services externes.

    **Comment ça marche :**

    1. Le serveur génère une image CAPTCHA contenant des caractères aléatoires.
    2. L’utilisateur doit saisir les caractères affichés dans l’image dans un champ de texte.
    3. Le serveur valide la saisie de l’utilisateur par rapport au CAPTCHA généré.

    **Fonctionnalités clés :**

    - Entièrement auto-hébergé, éliminant le besoin d’API tierces.
    - Les défis générés dynamiquement assurent l’unicité pour chaque session utilisateur.
    - Utilise un jeu de caractères personnalisable pour la génération du CAPTCHA.

    **Caractères pris en charge :**

    Le système CAPTCHA prend en charge les types de caractères suivants :

    - **Lettres :** Toutes les lettres minuscules (a-z) et majuscules (A-Z)
    - **Chiffres :** 2, 3, 4, 5, 6, 7, 8, 9 (exclut 0 et 1 pour éviter toute confusion)
    - **Caractères spéciaux :** ```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„```

    Pour obtenir la liste complète des caractères pris en charge, consultez la [table des caractères de la police](https://www.dafont.com/moms-typewriter.charmap?back=theme) utilisée pour le CAPTCHA.

    **Paramètres :**

    | Paramètre                  | Défaut                                                 | Contexte  | Multiple | Description                                                                                                                                                                                                                                               |
    | -------------------------- | ------------------------------------------------------ | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                                                   | multisite | non      | **Activer Antibot :** définir sur `captcha` pour activer ce mécanisme.                                                                                                                                                                                    |
    | `ANTIBOT_CAPTCHA_ALPHABET` | `abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ` | multisite | non      | **Alphabet du Captcha :** une chaîne de caractères à utiliser pour générer le CAPTCHA. Caractères pris en charge : toutes les lettres (a-z, A-Z), les chiffres 2-9 (exclut 0 et 1), et les caractères spéciaux : ```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„``` |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "reCAPTCHA"

    reCAPTCHA de Google propose une validation des utilisateurs qui s’exécute en arrière‑plan (v3) pour attribuer un score basé sur le comportement. Un score inférieur au seuil configuré déclenchera une vérification supplémentaire ou bloquera la requête. Pour les défis visibles (v2), les utilisateurs doivent interagir avec le widget reCAPTCHA avant de continuer.

    Il existe désormais deux manières d’intégrer reCAPTCHA :
    - La version classique (clés site/secret, point de terminaison de vérification v2/v3)
    - La nouvelle version utilisant Google Cloud (ID de projet + clé API). La version classique reste disponible et peut être activée avec `ANTIBOT_RECAPTCHA_CLASSIC`.

    Pour la version classique, obtenez vos clés de site et secrète depuis la [console d’administration de Google reCAPTCHA](https://www.google.com/recaptcha/admin).
    Pour la nouvelle version, créez une clé reCAPTCHA dans votre projet Google Cloud et utilisez l’ID du projet ainsi qu’une clé API (voir la [console reCAPTCHA de Google Cloud](https://console.cloud.google.com/security/recaptcha)). Une clé de site est toujours requise.

    **Paramètres :**

    | Paramètre                      | Défaut | Contexte  | Multiple | Description                                                                                                         |
    | ------------------------------ | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                  | `no`   | multisite | non      | Activer Antibot : définir sur `recaptcha` pour activer ce mécanisme.                                                |
    | `ANTIBOT_RECAPTCHA_CLASSIC`    | `yes`  | multisite | non      | Utiliser reCAPTCHA classique. Mettre à `no` pour utiliser la nouvelle version basée sur Google Cloud.               |
    | `ANTIBOT_RECAPTCHA_SITEKEY`    |        | multisite | non      | Clé de site reCAPTCHA. Requise pour les deux versions.                                                              |
    | `ANTIBOT_RECAPTCHA_SECRET`     |        | multisite | non      | Clé secrète reCAPTCHA. Requise pour la version classique uniquement.                                                |
    | `ANTIBOT_RECAPTCHA_PROJECT_ID` |        | multisite | non      | ID de projet Google Cloud. Requis pour la nouvelle version uniquement.                                              |
    | `ANTIBOT_RECAPTCHA_API_KEY`    |        | multisite | non      | Clé API Google Cloud utilisée pour appeler l’API reCAPTCHA Enterprise. Requise pour la nouvelle version uniquement. |
    | `ANTIBOT_RECAPTCHA_JA3`        |        | multisite | non      | Empreinte TLS JA3 optionnelle à inclure dans les évaluations Enterprise.                                            |
    | `ANTIBOT_RECAPTCHA_JA4`        |        | multisite | non      | Empreinte TLS JA4 optionnelle à inclure dans les évaluations Enterprise.                                            |
    | `ANTIBOT_RECAPTCHA_SCORE`      | `0.7`  | multisite | non      | Score minimum requis pour passer (s’applique à la v3 classique et à la nouvelle version).                           |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "hCaptcha"

    Lorsqu’il est activé, hCaptcha offre une alternative efficace à reCAPTCHA en vérifiant les interactions des utilisateurs sans reposer sur un mécanisme de score. Il met les utilisateurs au défi avec un test simple et interactif pour confirmer leur légitimité.

    Pour intégrer hCaptcha avec BunkerWeb, vous devez obtenir les informations d’identification nécessaires depuis le tableau de bord hCaptcha sur [hCaptcha](https://www.hcaptcha.com). Ces informations incluent une clé de site et une clé secrète.

    **Paramètres :**

    | Paramètre                  | Défaut | Contexte  | Multiple | Description                                                         |
    | -------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`   | multisite | non      | Activer Antibot : définir sur `hcaptcha` pour activer ce mécanisme. |
    | `ANTIBOT_HCAPTCHA_SITEKEY` |        | multisite | non      | Clé site hCaptcha.                                                  |
    | `ANTIBOT_HCAPTCHA_SECRET`  |        | multisite | non      | Clé secrète hCaptcha.                                               |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "Turnstile"

    Turnstile est un mécanisme de défi moderne et respectueux de la vie privée qui s’appuie sur la technologie de Cloudflare pour détecter et bloquer le trafic automatisé. Il valide les interactions des utilisateurs de manière transparente et en arrière-plan, réduisant les frictions pour les utilisateurs légitimes tout en décourageant efficacement les bots.

    Pour intégrer Turnstile avec BunkerWeb, assurez-vous d’obtenir les informations d’identification nécessaires depuis [Cloudflare Turnstile](https://www.cloudflare.com/turnstile).

    **Paramètres :**

    | Paramètre                   | Défaut | Contexte  | Multiple | Description                                                          |
    | --------------------------- | ------ | --------- | -------- | -------------------------------------------------------------------- |
    | `USE_ANTIBOT`               | `no`   | multisite | non      | Activer Antibot : définir sur `turnstile` pour activer ce mécanisme. |
    | `ANTIBOT_TURNSTILE_SITEKEY` |        | multisite | non      | Clé site Turnstile (Cloudflare).                                     |
    | `ANTIBOT_TURNSTILE_SECRET`  |        | multisite | non      | Clé secrète Turnstile (Cloudflare).                                  |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "mCaptcha"

    mCaptcha est un mécanisme de défi CAPTCHA alternatif qui vérifie la légitimité des utilisateurs en présentant un test interactif similaire à d’autres solutions antibot. Lorsqu’il est activé, il met les utilisateurs au défi avec un CAPTCHA fourni par mCaptcha, s’assurant que seuls les utilisateurs authentiques contournent les contrôles de sécurité automatisés.

    mCaptcha est conçu dans le respect de la vie privée. Il est entièrement conforme au RGPD, garantissant que toutes les données des utilisateurs impliquées dans le processus de défi respectent des normes strictes de protection des données. De plus, mCaptcha offre la flexibilité d’être auto-hébergé, permettant aux organisations de garder un contrôle total sur leurs données et leur infrastructure. Cette capacité d’auto-hébergement améliore non seulement la confidentialité, mais optimise également les performances et la personnalisation pour répondre aux besoins spécifiques de déploiement.

    Pour intégrer mCaptcha avec BunkerWeb, vous devez obtenir les informations d’identification nécessaires depuis la plateforme [mCaptcha](https://mcaptcha.org/) ou votre propre fournisseur. Ces informations incluent une clé de site et une clé secrète pour la vérification.

    **Paramètres :**

    | Paramètre                  | Défaut                      | Contexte  | Multiple | Description                                                         |
    | -------------------------- | --------------------------- | --------- | -------- | ------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                        | multisite | non      | Activer Antibot : définir sur `mcaptcha` pour activer ce mécanisme. |
    | `ANTIBOT_MCAPTCHA_SITEKEY` |                             | multisite | non      | Clé site mCaptcha.                                                  |
    | `ANTIBOT_MCAPTCHA_SECRET`  |                             | multisite | non      | Clé secrète mCaptcha.                                               |
    | `ANTIBOT_MCAPTCHA_URL`     | `https://demo.mcaptcha.org` | multisite | non      | Domaine à utiliser pour mCaptcha.                                   |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "Cap.js"

    [Cap.js](https://capjs.js.org/) est un CAPTCHA de preuve de travail auto-hébergé, open source et respectueux de la vie privée. Au lieu de déléguer la vérification à un service tiers, vous exécutez vous-même le serveur Cap.js et BunkerWeb vérifie les jetons auprès de ce serveur.

    Utilisez l’URL frontend pour le point d’accès visible depuis le navigateur qui sert le widget. Si BunkerWeb peut joindre le serveur Cap.js via une adresse interne, définissez l’URL backend sur ce point d’accès interne ; sinon, laissez-la vide et BunkerWeb utilisera l’URL frontend pour `/siteverify`.

    **Paramètres :**

    | Paramètre                    | Défaut | Contexte  | Multiple | Description                                                                                                                    |
    | ---------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------ |
    | `USE_ANTIBOT`                | `no`   | multisite | non      | Activer Antibot : définir sur `capjs` pour activer ce mécanisme.                                                               |
    | `ANTIBOT_CAPJS_FRONTEND_URL` |        | multisite | non      | URL accessible depuis le navigateur du serveur Cap.js qui sert le widget.                                                       |
    | `ANTIBOT_CAPJS_BACKEND_URL`  |        | multisite | non      | URL interne optionnelle que BunkerWeb utilise pour `/siteverify` ; si elle est vide, l’URL frontend est utilisée.              |
    | `ANTIBOT_CAPJS_SITEKEY`      |        | multisite | non      | Clé site Cap.js.                                                                                                               |
    | `ANTIBOT_CAPJS_SECRET`       |        | multisite | non      | Clé secrète Cap.js utilisée par BunkerWeb pour vérifier les jetons.                                                            |

    !!! note "Exigences d’exploitation"
        - Utilisez HTTPS pour `ANTIBOT_CAPJS_FRONTEND_URL` en production. Le worker du navigateur exige `crypto.subtle` dans un contexte sécurisé, et HTTPS empêche les modifications MITM du widget.
        - Configurez CORS sur la clé de site Cap.js pour autoriser l’origine protégée.
        - Définissez `ANTIBOT_CAPJS_FRONTEND_URL` et `ANTIBOT_CAPJS_BACKEND_URL` uniquement sur des origines : schéma, hôte et port optionnel, sans chemin.
        - Utilisez le widget Cap.js **0.1.48 ou ultérieur**. BunkerWeb diffuse une CSP stricte basée sur un nonce ; les widgets antérieurs cassent les défis d’instrumentation parce que le `<script>` inline injecté dans l’iframe `srcdoc` isolée ne propage pas le nonce. Si vous auto-hébergez `tiago2/cap`, épinglez une version récente (par ex. `tiago2/cap:3.1.2` ou plus récente) ou définissez `WIDGET_VERSION` à `0.1.48` ou plus.
        - L’auto-hébergement de `hashwx.wasm` avec une CSP stricte nécessite le widget Cap.js **0.1.58 ou ultérieur**.
        - Les **défis d’instrumentation** de Cap.js (activés par défaut) exécutent du JavaScript fourni par le serveur via `eval`, qu’un nonce ne peut pas autoriser. BunkerWeb exécute le widget dans une iframe isolée de même origine qui porte le `'unsafe-eval'` nécessaire, afin que la page de défi principale conserve une CSP stricte et sans `eval` — aucune configuration requise.

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

### Les défis dans la page Rapports

Chaque page de défi servie par Antibot est enregistrée comme un rapport et se lit *Antibot challenge (captcha) served* dans la colonne **Raison** de la page Rapports, avec le fournisseur utilisé. BunkerWeb répond lui-même à un défi avec un 200 au lieu de transmettre la requête à votre application : le rapport est donc conservé sur la raison qu'il porte et non sur son statut — le filtre des Rapports ne garde sinon que les blocages (4xx), les détections et les sessions stream bloquées.

Antibot défie tout visiteur non identifié d'un service protégé, et pas seulement ceux qu'il soupçonne : cela fait un rapport par défi servi, un volume bien supérieur à celui d'une liste noire ou d'une décision CrowdSec. Le réglage qui sature en premier est `METRICS_MAX_BLOCKED_REQUESTS` : le tampon en mémoire par worker, `1k` par défaut (ou `METRICS_MAX_BLOCKED_REQUESTS_REDIS`, `10k`, avec Redis). Une fois plein, il évince le plus ancien d'abord — donc de vraies requêtes bloquées pour faire place à des défis ; augmentez-le en premier. Dimensionnez ensuite `METRICS_RETENTION_DAYS` et `METRICS_RETENTION_MAX_ROWS` pour l'historique stocké, ou passez `METRICS_PERSIST_TO_DB=no` si vous ne souhaitez pas le conserver. Les onglets analytiques de la page Rapports ne sont pas concernés : un défi servi apparaît dans le journal d'événements mais n'est jamais compté comme un blocage, donc ni dans **Principaux attaquants** ni sur la carte des menaces.

### Exemples de configuration

=== "Défi Cookie"

    ```yaml
    USE_ANTIBOT: "cookie"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi JavaScript"

    ```yaml
    USE_ANTIBOT: "javascript"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi Captcha"

    ```yaml
    USE_ANTIBOT: "captcha"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ANTIBOT_CAPTCHA_ALPHABET: "23456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ```

    Remarque : l’exemple ci‑dessus utilise les chiffres 2‑9 et toutes les lettres, fréquemment utilisés pour les CAPTCHA. Vous pouvez personnaliser l’alphabet pour inclure des caractères spéciaux si nécessaire.

=== "Défi reCAPTCHA Classique"

    Exemple de configuration pour le reCAPTCHA classique (clés site/secret) :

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

=== "Défi reCAPTCHA (nouveau)"

    Exemple de configuration pour le nouveau reCAPTCHA basé sur Google Cloud (ID de projet + clé API) :

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "no"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_PROJECT_ID: "your-gcp-project-id"
    ANTIBOT_RECAPTCHA_API_KEY: "your-gcp-api-key"
    # Empreintes optionnelles pour améliorer les évaluations Enterprise
    # ANTIBOT_RECAPTCHA_JA3: "<empreinte-ja3>"
    # ANTIBOT_RECAPTCHA_JA4: "<empreinte-ja4>"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi hCaptcha"

    ```yaml
    USE_ANTIBOT: "hcaptcha"
    ANTIBOT_HCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_HCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi Turnstile"

    ```yaml
    USE_ANTIBOT: "turnstile"
    ANTIBOT_TURNSTILE_SITEKEY: "your-site-key"
    ANTIBOT_TURNSTILE_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi mCaptcha"

    ```yaml
    USE_ANTIBOT: "mcaptcha"
    ANTIBOT_MCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_MCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_MCAPTCHA_URL: "https://demo.mcaptcha.org"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi Cap.js"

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

## Auth basic

Prise en charge STREAM :x:

Le plugin Auth Basic fournit une authentification HTTP Basic pour protéger votre site ou certaines ressources. Les utilisateurs doivent saisir un identifiant et un mot de passe avant d’accéder au contenu protégé. Simple à mettre en place et largement supporté par les navigateurs.

Comment ça marche :

1. Sur une zone protégée, le serveur envoie un défi d’authentification.
2. Le navigateur affiche une boîte de connexion.
3. L’utilisateur saisit ses identifiants, envoyés au serveur.
4. Si les identifiants sont valides, l’accès au contenu demandé est accordé.
5. Si les identifiants sont invalides, une erreur 401 Unauthorized est renvoyée.

### Comment l’utiliser

1. Activer : mettez le paramètre `USE_AUTH_BASIC` à `yes`.
2. Portée : configurez le paramètre `AUTH_BASIC_LOCATION` avec `sitewide` (tout le site) ou un chemin (ex. `/admin`).
3. Identifiants : configurez les paramètres `AUTH_BASIC_USER` et `AUTH_BASIC_PASSWORD` (plusieurs paires possibles).
4. Message : optionnel, ajustez `AUTH_BASIC_TEXT`.

### Paramètres

| Paramètre             | Défaut            | Contexte  | Multiple | Description                                                                                                                              |
| --------------------- | ----------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_AUTH_BASIC`      | `no`              | multisite | non      | Activer l’authentification Basic.                                                                                                        |
| `AUTH_BASIC_LOCATION` | `sitewide`        | multisite | non      | Portée : `sitewide` ou un chemin (ex. `/admin`). Vous pouvez également utiliser des modificateurs de style Nginx (`=`, `~`, `~*`, `^~`). |
| `AUTH_BASIC_USER`     | `changeme`        | multisite | oui      | Nom d’utilisateur. Plusieurs paires peuvent être définies. Les deux-points et les sauts de ligne sont interdits dans les noms d’utilisateur. |
| `AUTH_BASIC_PASSWORD` | `changeme`        | multisite | oui      | Mot de passe. Les mots de passe sont hachés avec scrypt pour une sécurité maximale.                                                      |
| `AUTH_BASIC_TEXT`     | `Restricted area` | multisite | non      | Message affiché dans l'invite d'authentification.                                                                                        |

!!! warning "Sécurité"
    Les identifiants sont encodés Base64, pas chiffrés. Utilisez toujours HTTPS avec l’authentification Basic.

!!! tip "Plusieurs comptes"
    Vous pouvez configurer plusieurs paires identifiant/mot de passe pour l'accès. Chaque paramètre `AUTH_BASIC_USER` doit avoir un paramètre `AUTH_BASIC_PASSWORD` correspondant. La paire par défaut `changeme` / `changeme` est ignorée dès qu'une autre paire est configurée ; définissez `AUTH_BASIC_USER` et `AUTH_BASIC_PASSWORD` sans suffixe avec vos propres valeurs pour la conserver.

### Exemples

=== "Tout le site"

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "sitewide"
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "secure_password"
    AUTH_BASIC_TEXT: "Admin Access Only"
    ```

=== "Zone spécifique"

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "/admin"
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "secure_password"
    AUTH_BASIC_TEXT: "Admin Access Only"
    ```

=== "Utilisateurs multiples"

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "sitewide"
    AUTH_BASIC_TEXT: "Staff Area"

    # Premier utilisateur
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "admin_password"

    # Deuxième utilisateur
    AUTH_BASIC_USER_2: "editor"
    AUTH_BASIC_PASSWORD_2: "editor_password"

    # Troisième utilisateur
    AUTH_BASIC_USER_3: "viewer"
    AUTH_BASIC_PASSWORD_3: "viewer_password"
    ```

## Backup

Prise en charge STREAM :white_check_mark:

Le plugin Backup fournit une solution de sauvegarde automatisée pour protéger vos données BunkerWeb. Cette fonctionnalité assure la sécurité et la disponibilité de votre base de données importante en créant des sauvegardes régulières selon la planification choisie. Les sauvegardes sont stockées dans un emplacement dédié et peuvent être gérées facilement par des processus automatisés comme par des commandes manuelles.

**Comment ça marche :**

1. Votre base de données est sauvegardée automatiquement selon la planification définie (quotidienne, hebdomadaire ou mensuelle).
2. Les sauvegardes sont stockées dans un répertoire précis de votre système.
3. Les anciennes sauvegardes sont automatiquement supprimées selon vos paramètres de rétention.
4. Vous pouvez créer des sauvegardes, lister les sauvegardes existantes ou restaurer une sauvegarde manuellement à tout moment.
5. Avant toute opération de restauration, l'état actuel est automatiquement sauvegardé par sécurité.

### Comment l'utiliser

Suivez ces étapes pour configurer et utiliser la fonctionnalité Backup :

1. **Activer la fonctionnalité :** La sauvegarde est activée par défaut. Si nécessaire, vous pouvez la contrôler avec le paramètre `USE_BACKUP`.
2. **Configurer la planification :** Choisissez la fréquence des sauvegardes avec le paramètre `BACKUP_SCHEDULE`.
3. **Définir la politique de rétention :** Indiquez le nombre de sauvegardes à conserver avec le paramètre `BACKUP_ROTATION`. Lesquelles sont conservées est décidé par `BACKUP_ROTATION_STRATEGY`, `hanoi` par défaut.
4. **Définir l'emplacement de stockage :** Choisissez où les sauvegardes seront stockées avec le paramètre `BACKUP_DIRECTORY`.
5. **Utiliser les commandes CLI :** Gérez les sauvegardes manuellement avec les commandes `bwcli plugin backup` lorsque c'est nécessaire.

### Paramètres de configuration

| Paramètre          | Défaut                       | Contexte | Multiple | Description                                                                                                                        |
| ------------------ | ---------------------------- | -------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BACKUP`       | `yes`                        | global   | non      | **Activer Backup :** Mettre à `yes` pour activer les sauvegardes automatiques.                                                     |
| `BACKUP_SCHEDULE`  | `daily`                      | global   | non      | **Fréquence de sauvegarde :** Fréquence d'exécution des sauvegardes. Options : `daily`, `weekly` ou `monthly`.                     |
| `BACKUP_ROTATION`  | `7`                          | global   | non      | **Rétention des sauvegardes :** Nombre de fichiers de sauvegarde à conserver. Les sauvegardes au-delà de ce nombre sont automatiquement supprimées.    |
| `BACKUP_ROTATION_STRATEGY` | `hanoi`              | global   | non      | **Stratégie de rotation :** Comment les sauvegardes sont choisies pour la suppression une fois la limite atteinte. `hanoi` conserve une échelle des tours de Hanoï — fine près du présent, exponentiellement plus grossière en remontant ; `fifo` conserve les plus récentes. Les deux conservent le même nombre de fichiers.    |
| `BACKUP_DIRECTORY` | `/var/lib/bunkerweb/backups` | global   | non      | **Emplacement des sauvegardes :** Répertoire dans lequel les fichiers de sauvegarde seront stockés.                                |

### Interface en ligne de commande

Le plugin Backup fournit plusieurs commandes CLI pour gérer vos sauvegardes :

```bash
# Lister toutes les sauvegardes disponibles
bwcli plugin backup list

# Créer une sauvegarde manuelle
bwcli plugin backup save

# Créer une sauvegarde dans un emplacement personnalisé
bwcli plugin backup save --directory /path/to/custom/location

# Restaurer depuis la sauvegarde la plus récente
bwcli plugin backup restore

# Restaurer depuis un fichier de sauvegarde précis
bwcli plugin backup restore /path/to/backup/backup-sqlite-2023-08-15_12-34-56.zip
```

!!! tip "Priorité à la sécurité"
    Avant toute opération de restauration, le plugin Backup crée automatiquement une sauvegarde de l'état actuel de votre base de données dans un emplacement temporaire. Cela fournit une protection supplémentaire si vous devez annuler la restauration. Le chemin de cette sauvegarde de sécurité est journalisé. Une restauration qui échoue laisse SQLite et PostgreSQL en l'état : avec SQLite, la sauvegarde est d'abord importée dans une copie privée et ne remplace la base que si l'import réussit, et avec PostgreSQL, les tables sont supprimées dans la transaction de restauration, qui est annulée en cas d'échec. MariaDB et MySQL ne peuvent pas annuler une suppression de table : la base est vidée, puis la sauvegarde de sécurité est rejouée, et ce rejeu peut lui aussi échouer, ce qui laisse la base incomplète. Une exécution du job de sauvegarde qui ne fait que purger les archives plus anciennes que `BACKUP_ROTATION` actualise la liste des sauvegardes et conserve la date de la dernière sauvegarde.

!!! warning "Compatibilité des bases de données"
    Le plugin Backup prend en charge les bases SQLite, MySQL/MariaDB et PostgreSQL. Les bases Oracle ne sont pas prises en charge actuellement pour les opérations de sauvegarde et de restauration.

    Une sauvegarde ne peut être restaurée que dans le moteur de base de données depuis lequel elle a été prise — le moteur fait partie du nom de fichier (`backup-mariadb-…`), et une restauration vers un autre moteur est refusée avant que quoi que ce soit ne soit touché. Si vous avez migré d'un moteur à un autre, les deux jeux de sauvegardes restent dans le répertoire : `restore` sans argument prend le fichier le plus récent, quel que soit son moteur, donc indiquez le chemin explicitement pour restaurer une sauvegarde plus ancienne de votre moteur actuel.

    Avant de supprimer une table, la restauration vérifie le moteur indiqué dans le nom (MariaDB et MySQL sont distincts), la présence du fichier SQL attendu et l’intégrité de chaque fichier de l’archive. Une archive absente, renommée ou endommagée, et un fichier SQL sans aucune instruction que le moteur exécuterait (uniquement des commentaires), sont refusés sans modifier la base de données.

### Retour arrière contrôlé

Revenir à une version antérieure de BunkerWeb n'est **pas** l'inverse d'une mise à niveau. Certaines
tables 1.7 n'ont nulle part où aller en 1.6.x, et sur certains moteurs de base de données la
migration ne peut pas être rejouée à l'envers. Trois commandes rendent la décision vérifiable, et
seule la dernière modifie quoi que ce soit :

```bash
# 1. Cette installation peut-elle revenir en arrière ? Lecture seule : aucun schéma, aucune donnée,
#    aucune base créée.
bwcli plugin backup preflight 1.6.14

# 2. Geler les écritures. Au premier plan : le gel dure jusqu'à ce que vous fassiez Ctrl-C.
bwcli plugin backup quiesce 1.6.14

# 3. Dans un autre shell, pendant que l'étape 2 tient : d'abord le rapport, puis l'exécution.
bwcli plugin backup downgrade 1.6.14
bwcli plugin backup downgrade 1.6.14 --execute
```

La possibilité de rétrograder un couple de versions sur place est lue dans un **manifeste de
compatibilité** livré avec la version (`downgrade-manifest.json`, surchargeable via
`DOWNGRADE_MANIFEST`) ; elle n'est jamais déduite du numéro de version. Pour 1.7.0 vers 1.6.14, le
manifeste enregistre, d'après des exécutions de migration mesurées sur de vraies bases :

| Moteur | Retour en place | Pourquoi |
| ------ | --------------- | -------- |
| SQLite | ✅ testé | Le schéma revient exactement à celui que déclare 1.6.14, sans perdre une seule ligne de base. |
| PostgreSQL | ✅ testé | Idem, plus deux types enum inutilisés laissés en place, que 1.6.14 ne regarde jamais. |
| MariaDB | ❌ restauration depuis une sauvegarde | La migration s'interrompt en cours de route (erreur 1553, sur un index dont une clé étrangère a besoin) et laisse un schéma hybride. |
| MySQL | ❌ restauration depuis une sauvegarde | Même interruption, erreur 1553, mesurée aussi sur MySQL 8. |

Une installation 1.7 neuve n'a aucune révision Alembic estampillée — seule une mise à niveau en pose une —
et le préflight y affiche donc ⚠️ *No Alembic revision is stamped*. C'est un avertissement, pas un refus :
le retour en place a besoin de l'estampille pour savoir quelles migrations ont tourné, la restauration
depuis une sauvegarde non, et elle reste disponible.

!!! danger "Un retour en place détruit les données propres à 1.7"
    Tous les certificats stockés de façon centralisée, toutes les ressources attachables
    (redirections, pools d'upstreams, workflows, groupes de ressources), toutes les métriques de
    requêtes et la carte des menaces, toutes les passkeys enregistrées, et tous les identifiants
    d'instance stockés — les instances enrôlées devront être ré-enrôlées ensuite. Les bans sont la
    seule exception : le job `sync-bans` les réapprend, seule leur durée restante est perdue. Le
    preflight compte les tables qu'il sait compter — y compris les groupes de ressources que vous
    avez créés vous-même, mais pas ceux livrés par BunkerWeb — et refuse tant que l'une d'elles
    contient quelque chose. Ce qu'il ne peut pas compter, il l'énonce juste avant la confirmation :
    les colonnes supprimées de tables qui survivent, et les données exclues parce qu'elles ne sont
    jamais vides (métriques de requêtes, préférences d'UI). Lisez cette liste : rien ne refuse à
    votre place pour ces données-là.

    Les brouillons de paramètres (valeurs enregistrées en brouillon dans l'éditeur RAW) sont refusés
    plutôt que perdus : 1.6.14 n'a pas d'indicateur de brouillon et les appliquerait, donc sa migration
    refuse tant qu'il en reste un, et la pré-vérification refuse avant elle. Activez-les ou supprimez-les
    avant de revenir en arrière, ou visez 1.6.15, qui les conserve.

    Deux autres cas appellent une *restauration depuis une sauvegarde* plutôt qu'un retour en arrière sur
    place, car aucune version antérieure ne sait les lire : les plugins installés depuis
    `EXTERNAL_PLUGIN_URLS` (ils portent la méthode `download`, un libellé que 1.6.x ne connaît pas) et les
    archives de plugin, pages de plugin ou caches de jobs stockés par morceaux (table `bw_blob_chunks` :
    sous MySQL et MariaDB quand ils dépassent ce qu'une requête peut transporter, et sur tous les moteurs
    dans le cas rare où leur contenu commence par les octets que BunkerWeb utilise pour signaler une valeur
    découpée en morceaux). La pré-vérification refuse tant que l'un des deux existe et aucune conversion
    n'est proposée.

!!! tip "Chaque échec laisse un état démarrable"
    `downgrade --execute` refuse tant qu'un gel n'est pas en place pour cette même cible, que le
    preflight qu'il relance lui-même n'est pas au vert, et que le manifeste ne marque pas le couple
    comme testé. Ce preflight relancé interroge la base primaire — celle qu'il s'apprête à migrer — même
    lorsque `DATABASE_URI_READONLY` désigne un réplica en lecture seule : un réplica en retard ne peut
    donc pas répondre à la place des lignes que le retour détruirait. Il prend ensuite sa propre
    sauvegarde juste avant de migrer, et la restaure si quoi que ce soit échoue — un retour raté vous
    ramène donc à votre point de départ plutôt que sur un schéma à moitié migré. Dans le cas rare où la
    restauration elle-même n'aboutit pas, il s'arrête et signale `manual_recovery_required`, en nommant
    le fichier de sauvegarde et la commande `bwcli plugin backup restore` exacte pour terminer à la
    main.

### Exemples de configuration

=== "Sauvegardes quotidiennes avec rétention de 7 fichiers"

    Configuration par défaut : sauvegardes quotidiennes, 7 fichiers conservés, répartis par l'échelle des tours de Hanoï.

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "7"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Sauvegardes quotidiennes, 7 derniers jours (FIFO)"

    L'ancien comportement par défaut : les 7 fichiers les plus récents et rien de plus ancien.

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "7"
    BACKUP_ROTATION_STRATEGY: "fifo"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Sauvegardes hebdomadaires avec rétention étendue"

    Configuration pour des sauvegardes moins fréquentes avec une rétention plus longue :

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "weekly"
    BACKUP_ROTATION: "12"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Sauvegardes quotidiennes avec une rétention plus profonde"

    24 fichiers répartis par l'échelle par défaut au lieu de ne couvrir que les 24 derniers jours.
    Les sauvegardes les plus récentes sont conservées à pleine granularité et les plus anciennes
    sont éclaircies exponentiellement, de sorte que le point de restauration le plus ancien recule
    à chaque fois que l'installation double d'âge — un problème remarqué tardivement reste
    récupérable :

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "24"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Sauvegardes mensuelles vers un emplacement personnalisé"

    Configuration pour des sauvegardes mensuelles stockées dans un emplacement personnalisé :

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "monthly"
    BACKUP_ROTATION: "24"
    BACKUP_DIRECTORY: "/mnt/backup-drive/bunkerweb-backups"
    ```

!!! info "Quelles sauvegardes sont conservées"
    `hanoi` est la valeur par défaut. Les deux stratégies suppriment le même **nombre** de fichiers
    — `hanoi` n'en supprime jamais plus que `fifo` ne l'aurait fait — mais elles ne suppriment pas
    les mêmes, et la différence ne se situe pas seulement du côté ancien. L'échelle paie sa
    profondeur en éclaircissant aussi la fenêtre récente : avec une planification quotidienne et le
    `BACKUP_ROTATION: "7"` par défaut, une archive établie conserve une sauvegarde dans chacune des
    fenêtres d'environ 1, 2, 4, 8, 16 et 32 jours — soit des âges d'environ 0, 1, 2–3, 4–7, 8–15,
    16–31 et 32–63 jours, les âges exacts dépendant de l'endroit où le jour courant tombe sur la
    grille fixe de l'échelle — là où `fifo` conserve les 7 derniers jours. **Trois ou quatre des
    sept derniers jours sont abandonnés** en échange de ces points de restauration plus anciens.
    La sauvegarde la plus récente est toujours conservée ; avec une sauvegarde par jour et un
    `BACKUP_ROTATION` d'au moins 2, les deux jours les plus récents le sont aussi. Le compromis est
    plus doux à mesure que `BACKUP_ROTATION` grandit — à `"24"`, les trois dernières semaines
    environ restent contiguës, une durée qui rétrécit lentement à mesure que l'archive vieillit.

    **Plusieurs sauvegardes prises le même jour comptent pour un seul point de restauration, et les
    surnuméraires sont les premiers fichiers qu'une rotation abandonne** — avant tout ce qui est
    plus ancien. Seule la sauvegarde la plus récente de chaque jour survit une fois le budget de
    fichiers épuisé. Ainsi, une sauvegarde manuelle prise avant un changement risqué n'est à l'abri
    que jusqu'à la sauvegarde suivante du même jour et, en devenant la plus récente de ce jour, elle
    évince la sauvegarde planifiée du jour, qui est alors celle qui est supprimée. Avec `fifo`, vous
    auriez conservé les deux.

    Rien de ce qui est déjà sur le disque n'est supprimé par la mise à niveau elle-même — le
    changement prend effet à la rotation suivante. Mettez `BACKUP_ROTATION_STRATEGY: "fifo"` pour
    retrouver le comportement précédent. Chaque suppression est journalisée avec la raison pour
    laquelle le fichier a été choisi.

!!! info "Comment l'échelle est construite"
    L'échelle compte en **périodes**, et une période vaut un `BACKUP_SCHEDULE` : un jour pour
    `daily`, sept pour `weekly`, vingt-huit (quatre semaines, pas un mois calendaire) pour
    `monthly`. Toutes les sauvegardes prises dans une même période constituent le même point de
    restauration, et c'est la plus récente d'entre elles qui le représente.

    `BACKUP_ROTATION` est à la fois le budget de fichiers et la profondeur de l'échelle : elle
    construit `BACKUP_ROTATION - 1` niveaux, le niveau `k` découpant la ligne du temps en blocs
    fixes de `2^k` périodes et conservant la sauvegarde la plus ancienne de ses deux blocs non vides
    les plus récents, la sauvegarde la plus récente étant toujours épinglée par-dessus. Chaque
    niveau coûte au plus un fichier de plus que celui du dessous, si bien que toute l'échelle tient
    dans le budget — tandis que sa portée double à chaque niveau. Ses blocs les plus profonds font
    `2^(BACKUP_ROTATION - 2)` périodes de large : sur une planification quotidienne, le point de
    restauration le plus ancien se situe donc entre **32 et 63 jours** en arrière avec le
    `BACKUP_ROTATION: "7"` par défaut, et entre **1024 et 2047 jours** à `"12"` — le nombre de
    fichiers croît linéairement, la profondeur exponentiellement. À budget égal, `fifo` ne remonte
    jamais au-delà de `BACKUP_ROTATION` périodes.

    Les blocs reposent sur une grille absolue plutôt que sur des fenêtres mesurées depuis
    aujourd'hui, et c'est ce qui rend une suppression sûre : une sauvegarde que l'échelle laisse
    partir ne pourra jamais être redemandée, donc les niveaux profonds ne se vident pas avec le
    temps. Cela signifie aussi que l'échelle **se remplit à mesure que l'archive vieillit** —
    atteindre le niveau `k` demande `2^k` périodes, donc une installation jeune conserve tout ce
    qu'elle a et les points de restauration profonds apparaissent en vieillissant. En attendant, le
    budget non dépensé va aux sauvegardes les plus récentes, à pleine granularité.

!!! info "Comment les sauvegardes sont datées"
    La rotation lit l'horodatage présent dans le nom de chaque archive. Une archive dont le nom n'en
    porte pas d'utilisable — un fichier copié à la main, ou renommé — est datée par sa date de
    modification, sous les deux stratégies.

## Backup S3 <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Prise en charge STREAM :white_check_mark:

Automatically backup your data to an S3 bucket

| Paramètre                     | Valeur par défaut | Contexte | Multiple | Description                                  |
| ----------------------------- | ----------------- | -------- | -------- | -------------------------------------------- |
| `USE_BACKUP_S3`               | `no`              | global   | non      | Enable or disable the S3 backup feature      |
| `BACKUP_S3_SCHEDULE`          | `daily`           | global   | non      | The frequency of the backup                  |
| `BACKUP_S3_ROTATION`          | `7`               | global   | non      | The number of backups to keep                |
| `BACKUP_S3_ENDPOINT`          |                   | global   | non      | The S3 endpoint                              |
| `BACKUP_S3_BUCKET`            |                   | global   | non      | The S3 bucket                                |
| `BACKUP_S3_DIR`               |                   | global   | non      | The S3 directory                             |
| `BACKUP_S3_REGION`            |                   | global   | non      | The S3 region                                |
| `BACKUP_S3_ACCESS_KEY_ID`     |                   | global   | non      | The S3 access key ID                         |
| `BACKUP_S3_ACCESS_KEY_SECRET` |                   | global   | non      | The S3 access key secret                     |
| `BACKUP_S3_COMP_LEVEL`        | `6`               | global   | non      | The compression level of the backup zip file |

## Bad behavior

Prise en charge STREAM :white_check_mark:

Le plugin Bad Behavior protège votre site en détectant et bannissant automatiquement les IP qui génèrent trop d’erreurs (codes HTTP « mauvais ») sur une période donnée. Utile contre la force brute, les scrapers, scanners et activités malveillantes.

Les attaquants déclenchent fréquemment des codes « suspects » lors de sondes ou d’exploitation — bien plus qu’un utilisateur normal sur une même période. En détectant ce comportement, BunkerWeb bannit l’IP fautive.

Comment ça marche :

1. Le plugin surveille les réponses HTTP.
2. À chaque code « mauvais » (400, 401, 403, 404, …), le compteur de l’IP augmente.
3. Au‑delà du seuil et dans la fenêtre configurée, l’IP est bannie.
4. Le bannissement peut être au niveau service (site) ou global (tous les sites).
5. Les bans expirent après la durée configurée (ou sont permanents avec `0`).

!!! success "Avantages clés"

      1. **Protection automatique :** détecte et bloque les clients potentiellement malveillants sans intervention manuelle.
      2. **Règles personnalisables :** adaptez ce qui constitue un « mauvais comportement » à vos besoins.
      3. **Économie de ressources :** empêche les acteurs malveillants de consommer les ressources serveur avec des requêtes invalides répétées.
      4. **Portée flexible :** choisissez si les bans s’appliquent seulement au service courant ou globalement à tous les services.
      5. **Contrôle de durée :** configurez des bans temporaires qui expirent automatiquement ou des bans permanents jusqu’à suppression manuelle.

### Comment l’utiliser

1. Activation : `USE_BAD_BEHAVIOR` (activé par défaut).
2. Codes à compter : `BAD_BEHAVIOR_STATUS_CODES`.
3. Seuil : `BAD_BEHAVIOR_THRESHOLD`.
4. Fenêtre et durée de ban : `BAD_BEHAVIOR_COUNT_TIME`, `BAD_BEHAVIOR_BAN_TIME`.
5. Portée : `BAD_BEHAVIOR_BAN_SCOPE` (`service` ou `global`). Quand le trafic arrive sur le serveur par défaut (nom de serveur `_`), les bans sont toujours appliqués globalement pour bloquer l’IP partout.

!!! tip "Mode stream"
    En mode stream, seul `444` est considéré comme « mauvais ».

### Paramètres

| Paramètre                   | Défaut                        | Contexte  | Multiple | Description                                                    |
| --------------------------- | ----------------------------- | --------- | -------- | -------------------------------------------------------------- |
| `USE_BAD_BEHAVIOR`          | `yes`                         | multisite | non      | Activer la détection et le bannissement.                       |
| `BAD_BEHAVIOR_STATUS_CODES` | `400 401 403 404 405 429 444` | multisite | non      | Codes HTTP considérés « mauvais ».                             |
| `BAD_BEHAVIOR_THRESHOLD`    | `10`                          | multisite | non      | Seuil de réponses « mauvaises » avant bannissement.            |
| `BAD_BEHAVIOR_COUNT_TIME`   | `1m`                          | multisite | non      | Fenêtre de comptage (secondes). Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `BAD_BEHAVIOR_BAN_TIME`     | `1d`                          | multisite | non      | Durée du ban en secondes (`0` = permanent). Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `BAD_BEHAVIOR_BAN_SCOPE`    | `service`                     | global    | non      | Portée du ban : site courant (`service`) ou global (`global`). Sur le serveur par défaut (`_`), les bans sont toujours globaux. |
| `BAD_BEHAVIOR_REPORT_MAX_EVENTS` | `100` | multisite | non | Nombre maximal d’événements récents conservés dans les rapports comme preuves du ban, également limité par `BAD_BEHAVIOR_THRESHOLD`. Plage : de `1` à `10000`. |
| `BAD_BEHAVIOR_REPORT_MAX_STRING_SIZE` | `512` | multisite | non | Nombre maximal d’octets par URL ou méthode dans les preuves du rapport, marqueur `...` compris. Plage : de `4` à `65536`. |

Les preuves du ban conservent les événements correspondants les plus récents. Ces limites concernent uniquement les preuves stockées, sans modifier le bannissement ni `MAX_LRU_HISTORY`. La troncature ne coupe pas les caractères UTF-8. Augmenter une limite accroît le stockage des rapports. Le total des requêtes reste le compteur réel du ban, même si moins d’événements sont conservés.

Les bans créés en HTTP stockent une seule copie des preuves actives ; les rapports chargent les détails à la demande. Les bans créés en Stream conservent des preuves plafonnées dans chaque rapport. Les rapports persistants gardent une copie plafonnée des preuves. Si les preuves disparaissent avant leur enregistrement, les détails indiquent explicitement leur indisponibilité.


!!! warning "Faux positifs"
    Un seuil/fenêtre trop bas peut bannir des utilisateurs légitimes. Démarrez conservateur et ajustez.

!!! tip "Ajuster votre configuration"
    Commencez avec des paramètres prudents (seuil plus élevé, durée de ban plus courte), puis adaptez-les selon vos besoins et vos modèles de trafic. Surveillez vos journaux pour vérifier que les utilisateurs légitimes ne sont pas bannis par erreur.

### Exemples

=== "Défaut"

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "86400"
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "Strict"

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444 500 502 503"
    BAD_BEHAVIOR_THRESHOLD: "5"
    BAD_BEHAVIOR_COUNT_TIME: "120"
    BAD_BEHAVIOR_BAN_TIME: "604800"
    BAD_BEHAVIOR_BAN_SCOPE: "global"
    ```

=== "Tolérant"

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "401 403 429"
    BAD_BEHAVIOR_THRESHOLD: "20"
    BAD_BEHAVIOR_COUNT_TIME: "30"
    BAD_BEHAVIOR_BAN_TIME: "3600"
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "Ban permanent"

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "0"
    BAD_BEHAVIOR_BAN_SCOPE: "global"
    ```

## Blacklist

Prise en charge STREAM :warning:

Le plugin Blacklist protège votre site en bloquant l’accès selon divers attributs client. Cette fonctionnalité défend contre les entités malveillantes connues, les scanners et les visiteurs suspects en refusant l’accès en fonction des adresses IP, des réseaux, des entrées DNS inversées (rDNS), des ASN, des user-agents et de motifs d’URI spécifiques.

**Comment ça marche :**

1. Le plugin vérifie les requêtes entrantes par rapport à plusieurs critères de liste noire (adresses IP, réseaux, rDNS, ASN, User-Agent ou motifs d’URI).
2. Les listes noires peuvent être spécifiées directement dans votre configuration ou chargées depuis des URL externes.
3. Si un visiteur correspond à une règle de la liste noire (et ne correspond à aucune règle d’ignorance), l’accès est refusé.
4. Les listes noires sont mises à jour automatiquement à intervalles réguliers à partir des URL configurées.
5. Vous pouvez personnaliser précisément quels critères sont vérifiés et ignorés en fonction de vos besoins de sécurité spécifiques.

### Comment l’utiliser

Suivez ces étapes pour configurer et utiliser la fonctionnalité Blacklist :

1.  **Activer la fonctionnalité :** La fonctionnalité Blacklist est activée par défaut. Si nécessaire, vous pouvez la contrôler avec le paramètre `USE_BLACKLIST`.
2.  **Configurer les règles de blocage :** Définissez quelles IP, quels réseaux, quels motifs rDNS, quels ASN, quels User-Agents ou quelles URI doivent être bloqués.
3.  **Mettre en place des règles d’ignorance :** Spécifiez les exceptions qui doivent contourner les vérifications de la liste noire.
4.  **Ajouter des sources externes :** Configurez des URL pour télécharger et mettre à jour automatiquement les données de la liste noire.
5.  **Surveiller l’efficacité :** Consultez l'[interface web](web-ui.md) pour voir les statistiques sur les requêtes bloquées.

!!! info "Mode stream"
    En mode stream, seules les vérifications par IP, rDNS et ASN seront effectuées.

### Paramètres de configuration

**Général**

| Paramètre                   | Défaut                                                  | Contexte  | Multiple | Description                                                                                                                                  |
| --------------------------- | ------------------------------------------------------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BLACKLIST`             | `yes`                                                   | multisite | non      | **Activer la Blacklist :** Mettre à `yes` pour activer la fonctionnalité de liste noire.                                                     |
| `BLACKLIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | non | **Intervalle d’actualisation des URL :** Âge minimal du cache avant un nouveau téléchargement. Accepte des secondes sans unité ou un suffixe de durée (`ms`, `s`, `m`, `h`, `d`, `w`, `M`, `y`). |
| `BLACKLIST_COMMUNITY_LISTS` | `ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents` | multisite | non      | **Listes noires communautaires :** Sélectionnez des listes noires pré-configurées et maintenues par la communauté à inclure dans le blocage. |

=== "Listes noires communautaires"
    **Ce que ça fait :** Vous permet d’ajouter rapidement des listes noires bien entretenues et sourcées par la communauté sans avoir à configurer manuellement les URL.

    Le paramètre `BLACKLIST_COMMUNITY_LISTS` vous permet de choisir parmi des sources de listes noires sélectionnées. Les options disponibles incluent :

    | ID                                        | Description                                                                                                                                                                                                             | Source                                                                                                                                |
    | ----------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
    | `ip:danmeuk-tor-exit`                     | Adresses IP des nœuds de sortie Tor (dan.me.uk)                                                                                                                                                                         | `https://www.dan.me.uk/torlist/?exit`                                                                                                 |
    | `ua:mitchellkrogza-bad-user-agents`       | Nginx Block Bad Bots, Spam Referrer Blocker, Vulnerability Scanners, User-Agents, Malware, Adware, Ransomware, Malicious Sites, avec anti-DDOS, Wordpress Theme Detector Blocking et Fail2Ban Jail for Repeat Offenders | `https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list`        |
    | `ip:laurent-minne-data-shield-aggressive` | Data-Shield IPv4 Blocklist (Community Standard) - Laurent M.                                                                                                                                                            | `https://raw.githubusercontent.com/duggytuxy/Data-Shield_IPv4_Blocklist/refs/heads/main/prod_data-shield_ipv4_blocklist.txt`          |

    !!! info "Data-Shield Pro"
        [Data-Shield Pro](https://data-shield.eu/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) est un abonnement payant qui inclut le profil Critical : la liste Standard plus des sources bloquées supplémentaires, pour un filtrage entrant plus strict avec un risque plus élevé de bloquer du trafic légitime. L'ancien preset `ip:laurent-minne-data-shield-critical` est retiré et télécharge désormais la liste gratuite Community Standard.

        Le flux Pro exige une authentification, et BunkerWeb n'a pas de paramètre distinct pour les identifiants d'un flux. Les identifiants intégrés à une URL de paramètre (`http://user:pass@url`) sont stockés dans ce paramètre et affichés dans l'interface web et dans les journaux. Suivez donc les [conseils de l'éditeur](https://data-shield.eu/docs/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) : gardez le jeton de l'appareil hors des URL et utilisez un relais sur votre propre réseau, c'est-à-dire un service qui s'authentifie en amont et ne sert le fichier qu'à vos instances BunkerWeb, puis ajoutez l'URL du relais à `BLACKLIST_IP_URLS`. L'option HTTP Basic prend l'ID de l'appareil comme utilisateur et le jeton comme mot de passe, mais elle place le jeton dans le paramètre. Les abonnés gèrent leurs appareils dans le [portail abonné](https://feeds.data-shield.eu/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs).

    **Configuration :** Spécifiez plusieurs listes séparées par des espaces. Par exemple :
    ```yaml
    BLACKLIST_COMMUNITY_LISTS: "ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents"
    ```

    !!! tip "Listes communautaires vs configuration manuelle"
        Les listes noires communautaires offrent un moyen pratique de démarrer avec des sources de listes noires éprouvées. Vous pouvez les utiliser en parallèle de configurations manuelles d’URL pour une flexibilité maximale.

=== "Adresse IP"
    **Ce que ça fait :** Bloque les visiteurs en fonction de leur adresse IP ou de leur réseau.

    | Paramètre                  | Défaut                                | Contexte  | Multiple | Description                                                                                                                     |
    | -------------------------- | ------------------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_IP`             |                                       | multisite | non      | **Liste noire d’IP :** Liste d’adresses IP ou de réseaux (notation CIDR) à bloquer, séparés par des espaces.                    |
    | `BLACKLIST_IGNORE_IP`      |                                       | multisite | non      | **Liste d’ignorance d’IP :** Liste d’adresses IP ou de réseaux qui doivent contourner les vérifications de la liste noire d’IP. |
    | `BLACKLIST_IP_URLS`        | `https://www.dan.me.uk/torlist/?exit` | multisite | non      | **URL de listes noires d’IP :** Liste d’URL contenant des adresses IP ou des réseaux à bloquer, séparés par des espaces.        |
    | `BLACKLIST_IGNORE_IP_URLS` |                                       | multisite | non      | **URL de listes d’ignorance d’IP :** Liste d’URL contenant des adresses IP ou des réseaux à ignorer.                            |
    !!! info "Formats des listes"
        Les listes d’URL peuvent contenir une entrée par ligne (les lignes commençant par `#` ou `;` sont des commentaires et seul le premier mot de chaque ligne est lu), du CSV, un document JSON ou du JSON Lines. Dans les listes d’IP, les virgules séparent aussi les champs, et les listes JSON conservent chaque chaîne qui correspond à une adresse IP ou à un réseau. Ajoutez un fragment pour ne conserver qu’une partie d’une liste JSON : `#key` conserve les valeurs sous `key`, `#key=value` conserve les objets dont la propriété `key` est égale à `value` ou contient `value`, et `&` combine les termes. Exemple : `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. Une URL avec un fragment ne conserve que les éléments sélectionnés par celui-ci ; si la liste n’est pas au format JSON, elle ne conserve rien.


    Le paramètre par défaut `BLACKLIST_IP_URLS` inclut une URL qui fournit une **liste des nœuds de sortie Tor connus**. C’est une source courante de trafic malveillant et un bon point de départ pour de nombreux sites.

=== "Reverse DNS"
    **Ce que ça fait :** Bloque les visiteurs en fonction de leur nom de domaine inversé. C’est utile pour bloquer les scanners et les crawlers connus en se basant sur les domaines de leur organisation.

    | Paramètre                    | Défaut                  | Contexte  | Multiple | Description                                                                                                                    |
    | ---------------------------- | ----------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------ |
    | `BLACKLIST_RDNS`             | `.shodan.io .censys.io` | multisite | non      | **Liste noire rDNS :** Liste de suffixes de DNS inversé à bloquer, séparés par des espaces.                                    |
    | `BLACKLIST_RDNS_GLOBAL`      | `yes`                   | multisite | non      | **rDNS global uniquement :** N’effectue des vérifications rDNS que sur les adresses IP globales si mis à `yes`.                |
    | `BLACKLIST_IGNORE_RDNS`      |                         | multisite | non      | **Liste d’ignorance rDNS :** Liste de suffixes de DNS inversé qui doivent contourner les vérifications de la liste noire rDNS. |
    | `BLACKLIST_RDNS_URLS`        |                         | multisite | non      | **URL de listes noires rDNS :** Liste d’URL contenant des suffixes de DNS inversé à bloquer.                                   |
    | `BLACKLIST_IGNORE_RDNS_URLS` |                         | multisite | non      | **URL de listes d’ignorance rDNS :** Liste d’URL contenant des suffixes de DNS inversé à ignorer.                              |

    Le paramètre par défaut `BLACKLIST_RDNS` inclut des domaines de scanners courants comme **Shodan** et **Censys**. Ils sont souvent utilisés par des chercheurs en sécurité et des scanners pour identifier des sites vulnérables.

    !!! info "DNS inversé confirmé (FCrDNS)"
        Les suffixes `BLACKLIST_IGNORE_RDNS` sont confirmés par résolution directe : le nom d’hôte PTR correspondant est résolu à nouveau en une IP et le contournement ne s’applique que lorsqu’elle correspond à l’IP du client. Un PTR qui ne peut pas être confirmé par résolution directe est considéré comme une possible usurpation et le contournement n’est pas accordé. Cela empêche un attaquant qui contrôle son propre enregistrement PTR de le définir sur un suffixe ignoré (par exemple `.googlebot.com`) pour contourner les vérifications de la liste noire rDNS.

=== "ASN"
    **Ce que ça fait :** Bloque les visiteurs provenant de fournisseurs de réseaux spécifiques. Les ASN sont comme des codes postaux pour Internet—ils identifient à quel fournisseur ou organisation une IP appartient.

    | Paramètre                   | Défaut | Contexte  | Multiple | Description                                                                                                 |
    | --------------------------- | ------ | --------- | -------- | ----------------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_ASN`             |        | multisite | non      | **Liste noire d’ASN :** Liste de numéros de systèmes autonomes à bloquer, séparés par des espaces.          |
    | `BLACKLIST_IGNORE_ASN`      |        | multisite | non      | **Liste d’ignorance d’ASN :** Liste d’ASN qui doivent contourner les vérifications de la liste noire d’ASN. |
    | `BLACKLIST_ASN_URLS`        |        | multisite | non      | **URL de listes noires d’ASN :** Liste d’URL contenant des ASN à bloquer.                                   |
    | `BLACKLIST_IGNORE_ASN_URLS` |        | multisite | non      | **URL de listes d’ignorance d’ASN :** Liste d’URL contenant des ASN à ignorer.                              |

=== "User-Agent"
    **Ce que ça fait :** Bloque les visiteurs en fonction du navigateur ou de l’outil qu’ils prétendent utiliser. C’est efficace contre les bots qui s’identifient honnêtement (comme "ScannerBot" ou "WebHarvestTool").

    | Paramètre                          | Défaut                                                                                                                         | Contexte  | Multiple | Description                                                                                                                                   |
    | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_USER_AGENT`             |                                                                                                                                | multisite | non      | **Liste noire de User-Agent :** Liste de motifs de User-Agent (regex PCRE) à bloquer, séparés par des espaces.                                |
    | `BLACKLIST_IGNORE_USER_AGENT`      |                                                                                                                                | multisite | non      | **Liste d’ignorance de User-Agent :** Liste de motifs de User-Agent qui doivent contourner les vérifications de la liste noire de User-Agent. |
    | `BLACKLIST_USER_AGENT_URLS`        | `https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list` | multisite | non      | **URL de listes noires de User-Agent :** Liste d’URL contenant des motifs de User-Agent à bloquer.                                            |
    | `BLACKLIST_IGNORE_USER_AGENT_URLS` |                                                                                                                                | multisite | non      | **URL de listes d’ignorance de User-Agent :** Liste d’URL contenant des motifs de User-Agent à ignorer.                                       |

    Le paramètre par défaut `BLACKLIST_USER_AGENT_URLS` inclut une URL qui fournit une **liste de user agents malveillants connus**. Ils sont souvent utilisés par des bots et des scanners malveillants pour identifier des sites vulnérables.

=== "URI"
    **Ce que ça fait :** Bloque les requêtes vers des URL spécifiques de votre site. C’est utile pour bloquer les tentatives d’accès aux pages d’administration, aux formulaires de connexion ou à d’autres zones sensibles qui pourraient être ciblées.

    | Paramètre                   | Défaut | Contexte  | Multiple | Description                                                                                                           |
    | --------------------------- | ------ | --------- | -------- | --------------------------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_URI`             |        | multisite | non      | **Liste noire d’URI :** Liste de motifs d’URI (regex PCRE) à bloquer, séparés par des espaces.                        |
    | `BLACKLIST_IGNORE_URI`      |        | multisite | non      | **Liste d’ignorance d’URI :** Liste de motifs d’URI qui doivent contourner les vérifications de la liste noire d’URI. |
    | `BLACKLIST_URI_URLS`        |        | multisite | non      | **URL de listes noires d’URI :** Liste d’URL contenant des motifs d’URI à bloquer.                                    |
    | `BLACKLIST_IGNORE_URI_URLS` |        | multisite | non      | **URL de listes d’ignorance d’URI :** Liste d’URL contenant des motifs d’URI à ignorer.                               |

=== "Règles composites (AND)"
    **Fonctionnement :** exiger plusieurs critères *simultanément*. Les listes simples ci-dessus fonctionnent en OU : une seule correspondance suffit pour que le visiteur soit bloqué. Une règle fonctionne en ET : tous ses termes doivent correspondre. Cela permet de cibler précisément un comportement.

    | Paramètre | Défaut | Contexte | Multiple | Description |
    | --------- | ------ | -------- | -------- | ----------- |
    | `BLACKLIST_RULE` | | multisite | yes | **Règle de liste noire :** termes reliés par ` AND ` ; tous doivent correspondre. |

    Les termes sont séparés par le texte littéral ` AND `, en majuscules, avec exactement une espace de chaque côté :

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` est un alias de `ua`. Une `<value>` peut être un jeton de groupe de ressources comme `@office`, résolu selon le type du terme. Les règles utilisent les suffixes numériques habituels : `BLACKLIST_RULE_1`, `BLACKLIST_RULE_2`, etc.

    ```yaml
    USE_BLACKLIST: "yes"
    # a scraper, but only when it hits the expensive endpoint
    BLACKLIST_RULE_1: "ua:^ScrapyBot AND uri:^/search"
    # a hosting provider's ASN, except its own monitoring range
    BLACKLIST_RULE_2: "asn:64500 AND NOT ip:198.51.100.0/24"
    ```

    !!! warning "OU entre les règles, ET au sein d'une règle"
        **Les règles sont reliées par OU**, entre elles et avec les listes simples : un visiteur correspondant à `BLACKLIST_IP` ou à une seule règle est bloqué. **Les termes d'une règle sont reliés par ET** : tous doivent correspondre. Deux critères écrits dans deux règles forment un OU ; les mêmes critères écrits dans une seule règle forment un ET.

    !!! info "Limites"
        - Un terme dont la requête ne fournit pas le sujet est **inconnu** : une règle contenant ce terme ne correspond jamais, même avec `NOT`. `ua:` et `uri:` sont toujours inconnus en mode stream ; `ua:` l'est aussi sans en-tête `User-Agent`. Une recherche échouée (base GeoIP absente, erreur de résolution) produit également un résultat inconnu. Une IP privée, en revanche, n'a explicitement aucun ASN et son pays est `local` : `NOT asn:…` peut donc lui correspondre.
        - Une règle contenant `ua:` ou `uri:` ne peut pas correspondre à un service stream. Elle n'est pas refusée, car la même configuration peut aussi servir du HTTP, mais un avertissement nommant la règle apparaît au chargement.
        - Une règle composée uniquement de termes `NOT` est valide, mais correspond à presque toutes les requêtes ; elle produit le même type d'avertissement.
        - Il n'existe pas de syntaxe d'échappement. Une regex `ua:` ou `uri:` ne peut pas contenir « and » entouré d'espaces, quelle que soit la casse : la règle serait refusée à l'enregistrement.
        - Un terme `rdns:` vérifie le PTR **sans** confirmation directe, comme `BLACKLIST_RDNS`. Faire correspondre un PTR usurpé à une liste de refus n'est pas une attaque ; exiger sa résolution directe permettrait à un client sans enregistrement A d'échapper à la règle. Les listes grise et blanche effectuent cette confirmation.

    !!! info "Les listes d'exclusion s'appliquent aussi aux règles, par type"
        Une entrée `BLACKLIST_IGNORE_*` annule le verdict d'une règle comme celui d'une liste simple, **pour son type uniquement**. `BLACKLIST_IGNORE_IP` dispense de la vérification IP simple et ne neutralise une règle que si celle-ci contient un terme `ip:`. Une exclusion d'un type absent de la règle n'a aucun effet.

        Avec `BLACKLIST_RULE_1: "ip:203.0.113.0/24 AND country:CN"` et `BLACKLIST_IGNORE_URI: "^/static"`, une exclusion globale laisserait passer toutes les requêtes vers `/static`. Le client choisissant l'URI, il pourrait contourner toute la règle.

        Les correspondances sont `ip:` ↔ `BLACKLIST_IGNORE_IP`, `rdns:` ↔ `BLACKLIST_IGNORE_RDNS`, `asn:` ↔ `BLACKLIST_IGNORE_ASN`, `ua:` ↔ `BLACKLIST_IGNORE_USER_AGENT` et `uri:` ↔ `BLACKLIST_IGNORE_URI`. `country:` n'a pas de liste d'exclusion : une règle composée uniquement de termes `country:` ne peut pas être neutralisée ainsi. Ajoutez un terme `ip:` ou `asn:` si vous avez besoin d'une exception.

=== "En-tête"
    **Ce que cela fait :** Bloque, ou au contraire exempte, les requêtes portant un en-tête donné, identifié par son nom et, éventuellement, par une regex PCRE sur sa valeur. Une règle d’exclusion l’emporte sur toute correspondance de liste noire, y compris celles servies par le cache.

    | Paramètre                       | Défaut | Contexte  | Multiple | Description                                                                                                                                         |
    | ------------------------------- | ------ | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_HEADER_NAME`         |        | multisite | oui      | Nom d’en-tête : nom d’un en-tête de requête permettant à la requête de être mise en liste noire. Paires numérotées : `_NAME_1` va avec `_VALUE_1`.  |
    | `BLACKLIST_HEADER_VALUE`        |        | multisite | oui      | Valeur d’en-tête : expression régulière PCRE que la valeur de l’en-tête doit satisfaire. Laisser vide pour ne tester que la présence de l’en-tête.  |
    | `BLACKLIST_IGNORE_HEADER_NAME`  |        | multisite | oui      | Nom d’en-tête : nom d’un en-tête de requête permettant à la requête de contourner la liste noire. Paires numérotées : `_NAME_1` va avec `_VALUE_1`. |
    | `BLACKLIST_IGNORE_HEADER_VALUE` |        | multisite | oui      | Valeur d’en-tête : expression régulière PCRE que la valeur de l’en-tête doit satisfaire. Laisser vide pour ne tester que la présence de l’en-tête.  |

    !!! warning "Une règle d’en-tête est un secret partagé"
        N’importe quel client peut envoyer un en-tête : une règle d’en-tête est donc un jeton porteur, pas un contrôle réseau. À servir uniquement en HTTPS, avec une regex ancrée par `^` et `$` (la recherche n’est pas ancrée par défaut, `abc` correspond aussi à `xabcx`), et une valeur à faire tourner. Si BunkerWeb est derrière un proxy, ce proxy doit écraser toute copie de l’en-tête envoyée par le client. Ces règles ne valent qu’en HTTP : un service stream ne transporte aucun en-tête de requête, rien n’y correspond donc.

!!! info "Support des formats d’URL"
    Tous les paramètres `*_URLS` supportent les URL HTTP/HTTPS ainsi que les chemins de fichiers locaux en utilisant le préfixe `file:///`. L’authentification basique est supportée en utilisant le format `http://user:pass@url`.

!!! tip "Mises à jour régulières"
    La tâche s’exécute toutes les heures. `BLACKLIST_URLS_REFRESH_INTERVAL` définit l’âge minimal d’une URL en cache avant un nouveau téléchargement (défaut : `1h`). Utilisez `24h` pour les fournisseurs autorisant au plus un téléchargement par jour, ou `0` pour télécharger à chaque exécution. Les caches récents et les téléchargements échoués conservent les dernières entrées valides. Au sein de ce plugin, les services partagent les caches d’URL : l’intervalle le plus court peut déclencher un téléchargement. Utilisez donc le même intervalle sur tous les services partageant une URL soumise à une limite du fournisseur.

### Exemples de configuration

=== "Protection de base par IP et User-Agent"

    Une configuration simple qui bloque les nœuds de sortie Tor connus et les user agents malveillants courants en utilisant les listes noires communautaires :

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_COMMUNITY_LISTS: "ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents"
    ```

    Alternativement, vous pouvez utiliser une configuration manuelle par URL :

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_IP_URLS: "https://www.dan.me.uk/torlist/?exit"
    BLACKLIST_USER_AGENT_URLS: "https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list"
    ```

=== "Protection avancée avec des règles personnalisées"

    Une configuration plus complète avec des entrées de liste noire personnalisées et des exceptions :

    ```yaml
    USE_BLACKLIST: "yes"

    # Entrées de liste noire personnalisées
    BLACKLIST_IP: "192.168.1.100 203.0.113.0/24"
    BLACKLIST_RDNS: ".shodan.io .censys.io .scanner.com"
    BLACKLIST_ASN: "16509 14618"  # ASN d'AWS et d'Amazon
    BLACKLIST_USER_AGENT: "(?:\b)SemrushBot(?:\b) (?:\b)AhrefsBot(?:\b)"
    BLACKLIST_URI: "^/wp-login\.php$ ^/administrator/"

    # Règles d'ignorance personnalisées
    BLACKLIST_IGNORE_IP: "192.168.1.200 203.0.113.42"

    # Sources de listes noires externes
    BLACKLIST_IP_URLS: "https://www.dan.me.uk/torlist/?exit https://www.spamhaus.org/drop/drop.txt"
    BLACKLIST_USER_AGENT_URLS: "https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list"
    ```

=== "Utilisation de fichiers locaux"

    Configuration utilisant des fichiers locaux pour les listes noires :

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_IP_URLS: "file:///chemin/vers/ip-blacklist.txt"
    BLACKLIST_RDNS_URLS: "file:///chemin/vers/rdns-blacklist.txt"
    BLACKLIST_ASN_URLS: "file:///chemin/vers/asn-blacklist.txt"
    BLACKLIST_USER_AGENT_URLS: "file:///chemin/vers/user-agent-blacklist.txt"
    BLACKLIST_URI_URLS: "file:///chemin/vers/uri-blacklist.txt"
    ```

### Travailler avec des fichiers de listes locaux

Les paramètres `*_URLS` fournis par les plugins Whitelist, Greylist et Blacklist utilisent le même téléchargeur. Lorsque vous référencez une URL `file:///` :

- Le chemin est résolu dans le conteneur du **scheduler** (dans un déploiement Docker il s’agit généralement de `bunkerweb-scheduler`). Montez-y vos fichiers et vérifiez que l’utilisateur scheduler possède un accès en lecture.
- Chaque fichier est un texte encodé en UTF-8 avec une entrée par ligne. Les lignes vides sont ignorées et les commentaires doivent commencer par `#` ou `;`. Les commentaires `//` ne sont pas pris en charge.
- Valeur attendue selon le type de liste :
  - **Listes IP** acceptent des adresses IPv4/IPv6 ou des réseaux CIDR (par exemple `192.0.2.10` ou `2001:db8::/48`).
  - **Listes rDNS** attendent un suffixe sans espaces (par exemple `.search.msn.com`). Les valeurs sont automatiquement converties en minuscules.
  - **Listes ASN** peuvent contenir uniquement le numéro (`32934`) ou le numéro préfixé par `AS` (`AS15169`).
  - **Listes User-Agent** sont traitées comme des motifs PCRE et la ligne complète est conservée (espaces compris). Placez vos commentaires sur une ligne séparée pour éviter qu’ils ne soient interprétés comme motif.
  - **Listes URI** doivent commencer par `/` et peuvent utiliser des jetons PCRE tels que `^` ou `$`.

Exemples de fichiers conformes :

```text
# /etc/bunkerweb/lists/ip-blacklist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-blacklist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## Brotli

Prise en charge STREAM :x:

Le plugin Brotli active la compression des réponses HTTP avec l’algorithme Brotli. Il réduit l’usage de bande passante et accélère le chargement en compressant le contenu avant l’envoi au navigateur.

Par rapport à gzip, Brotli atteint généralement de meilleurs taux de compression, pour des fichiers plus petits et une livraison plus rapide.

Comment ça marche :

1. À la requête d’un client, BunkerWeb vérifie si le navigateur supporte Brotli.
2. Si oui, la réponse est compressée au niveau configuré.
3. Les en‑têtes appropriés indiquent la compression Brotli.
4. Le navigateur décompresse avant affichage.
5. Bande passante et temps de chargement diminuent.

### Comment l’utiliser

1. Activer : mettez le paramètre `USE_BROTLI` à `yes` (désactivé par défaut).
2. Types MIME : définir les contenus à compresser via `BROTLI_TYPES`.
3. Taille minimale : `BROTLI_MIN_LENGTH` pour éviter de compresser les petites réponses.
4. Niveau de compression : `BROTLI_COMP_LEVEL` pour l’équilibre vitesse/ratio.
5. Laisser BunkerWeb faire le reste : une fois configurée, la compression s’applique automatiquement aux réponses éligibles.

### Paramètres

| Paramètre           | Défaut                                                                                                                                                                                                                                                                                                                                                                                                                           | Contexte  | Multiple | Description                                                       |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | -------- | ----------------------------------------------------------------- |
| `USE_BROTLI`        | `no`                                                                                                                                                                                                                                                                                                                                                                                                                             | multisite | non      | Activer la compression Brotli.                                    |
| `BROTLI_TYPES`      | `application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml` | multisite | non      | Types MIME compressés.                                            |
| `BROTLI_MIN_LENGTH` | `1000`                                                                                                                                                                                                                                                                                                                                                                                                                           | multisite | non      | Taille minimale (octets) pour appliquer la compression.           |
| `BROTLI_COMP_LEVEL` | `6`                                                                                                                                                                                                                                                                                                                                                                                                                              | multisite | non      | Niveau 0–11 : plus haut = meilleure compression mais plus de CPU. |

!!! tip "Niveau de compression"
    `6` offre un bon compromis. Pour du statique et CPU disponible : 9–11. Pour du dynamique ou CPU contraint : 4–5.

!!! info "Compatibilité navigateurs"
    Brotli est pris en charge par tous les navigateurs modernes. Les clients qui ne prennent pas en charge Brotli recevront des réponses non compressées ou un autre encodage disponible.

### Exemples

=== "Basique"

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/javascript application/json application/xml application/xhtml+xml text/css text/html text/javascript text/plain text/xml"
    BROTLI_MIN_LENGTH: "1000"
    BROTLI_COMP_LEVEL: "6"
    ```

=== "Compression maximale"

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml"
    BROTLI_MIN_LENGTH: "500"
    BROTLI_COMP_LEVEL: "11"
    ```

=== "Performance équilibrée"

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/javascript application/json text/css text/html text/javascript text/plain"
    BROTLI_MIN_LENGTH: "1000"
    BROTLI_COMP_LEVEL: "4"
    ```

## BunkerNet

Prise en charge STREAM :white_check_mark:

Le plugin BunkerNet permet le partage collectif de renseignements sur les menaces entre instances BunkerWeb, créant un puissant réseau de protection contre les acteurs malveillants. En participant à BunkerNet, votre instance bénéficie d'une base mondiale de menaces connues et y contribue, ce qui renforce la sécurité de toute la communauté BunkerWeb.

**Comment ça marche :**

1. Votre instance BunkerWeb s'enregistre automatiquement auprès de l'API BunkerNet afin de recevoir un identifiant unique.
2. Lorsque votre instance détecte et bloque une adresse IP ou un comportement malveillant, elle signale la menace à BunkerNet. Les champs d'un signalement sont listés dans la note « Contenu d'un signalement » ci-dessous.
3. BunkerNet agrège les renseignements sur les menaces provenant de toutes les instances participantes et distribue la base consolidée.
4. Votre instance télécharge régulièrement une base mise à jour des menaces connues depuis BunkerNet.
5. Cette intelligence collective permet à votre instance de bloquer proactivement des adresses IP ayant eu un comportement malveillant sur d'autres instances BunkerWeb.

!!! success "Avantages clés"
    1. **Défense collective :** Exploitez les détections de sécurité de milliers d'autres instances BunkerWeb dans le monde.
    2. **Protection proactive :** Bloquez les acteurs malveillants avant qu'ils ne ciblent votre site, d'après leur comportement ailleurs.
    3. **Contribution communautaire :** Aidez à protéger les autres utilisateurs BunkerWeb en partageant des données sur les attaquants.
    4. **Zéro configuration :** Fonctionne immédiatement avec des valeurs par défaut adaptées et très peu de configuration.
    5. **Partage maîtrisé :** Un signalement contient un ensemble fixe de champs, et `BUNKERNET_FILTER_HEADERS` peut limiter ses en-têtes de requête à une courte liste autorisée (voir ci-dessous).

### Comment l'utiliser

Suivez ces étapes pour configurer et utiliser la fonctionnalité BunkerNet :

1. **Activer la fonctionnalité :** La fonctionnalité BunkerNet est activée par défaut. Si nécessaire, vous pouvez la contrôler avec le paramètre `USE_BUNKERNET`.
2. **Enregistrement initial :** Au premier démarrage, votre instance s'enregistre automatiquement auprès de l'API BunkerNet et reçoit un identifiant unique.
3. **Mises à jour automatiques :** Votre instance télécharge automatiquement la dernière base de menaces selon une planification régulière.
4. **Signalement automatique :** Lorsque votre instance bloque une adresse IP malveillante, elle contribue automatiquement ces données à la communauté.
5. **Surveiller la protection :** Consultez l'[interface web](web-ui.md) pour voir les statistiques des menaces bloquées grâce aux renseignements BunkerNet.

### Paramètres de configuration

| Paramètre                  | Défaut                     | Contexte  | Multiple | Description                                                                                                                                                                                                                                                                       |
| -------------------------- | -------------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BUNKERNET`            | `yes`                      | multisite | non      | **Activer BunkerNet :** Mettre à `yes` pour activer le partage de renseignements BunkerNet.                                                                                                                                                                                       |
| `BUNKERNET_FILTER_HEADERS` | `no`                       | multisite | non      | **Filtrer les en-têtes signalés :** Mettre à `yes` pour n'envoyer qu'une courte liste d'en-têtes de requête et vider les valeurs trouvées par ModSecurity dans les en-têtes et les cookies. À `no`, un signalement contient tous les en-têtes de requête sauf `Cookie`, `Authorization` et `Proxy-Authorization`, et les valeurs trouvées sauf celles issues de ces en-têtes et des cookies. |
| `BUNKERNET_SERVER`         | `https://api.bunkerweb.io` | global    | non      | **Serveur BunkerNet :** Adresse du serveur API BunkerNet pour partager les renseignements sur les menaces.                                                                                                                                                                        |
| `USE_BUNKERNET_STATS` | `yes` | global | non | **Statistiques d'efficacité :** conserver en base les statistiques BunkerNet de contribution, taille de liste et connectivité. |
| `BUNKERNET_STATS_RETENTION_DAYS` | `30` | global | non | **Rétention :** âge maximal, en jours, des statistiques BunkerNet persistées. |

!!! tip "Protection réseau"
    Lorsque BunkerNet détecte qu'une adresse IP a été impliquée dans une activité malveillante sur plusieurs instances BunkerWeb, il ajoute cette IP à une blacklist collective. Cela fournit une couche de défense proactive, protégeant votre site contre les menaces avant qu'elles ne vous ciblent directement.

!!! info "Contenu d'un signalement"
    Chaque signalement envoyé à BunkerNet contient ces champs, et rien d'autre :

    - les métadonnées de l'instance envoyées avec chaque requête : l'identifiant de l'instance BunkerNet, la version de BunkerWeb, l'intégration, ainsi que le nom, la version, l'identifiant de version, le nom de code, l'identifiant et l'architecture du système d'exploitation ;
    - l'adresse IP du client, la raison du blocage et la date ;
    - la méthode HTTP, l'URL **y compris sa chaîne de requête** et le nom du service (`server_name`) ;
    - les en-têtes de requête, avec leurs valeurs : tous les en-têtes reçus (dans la limite de `MAX_HEADERS`) sauf `Cookie`, `Authorization` et `Proxy-Authorization`, ou seulement `User-Agent`, `Accept`, `Accept-Encoding`, `Accept-Language`, `Content-Type` et `Content-Length` lorsque `BUNKERNET_FILTER_HEADERS` vaut `yes` ;
    - les détails associés à la raison du blocage. Selon le plugin qui a bloqué le client, ils peuvent inclure les ID et messages des règles ModSecurity déclenchées avec les valeurs de la requête qui les ont déclenchées (parties d'arguments, du corps, des en-têtes ou des cookies, chacune tronquée à 512 octets ; les valeurs trouvées dans les cookies et dans les en-têtes `Cookie`, `Authorization` et `Proxy-Authorization` sont toujours vidées, et avec `BUNKERNET_FILTER_HEADERS` à `yes` celles trouvées dans tout autre en-tête aussi ; seul le nom de la variable est envoyé) ou, pour Bad Behavior, la méthode et l'URL des requêtes récentes qui ont mené au bannissement.

    Par défaut (`BUNKERNET_FILTER_HEADERS` à `no`), un signalement contient tous les en-têtes de requête reçus (dans la limite de `MAX_HEADERS`) sauf `Cookie`, `Authorization` et `Proxy-Authorization`, qui ne sont jamais envoyés, et les valeurs trouvées par ModSecurity sauf celles issues des cookies et de ces en-têtes. Mettez `BUNKERNET_FILTER_HEADERS` à `yes` pour n'envoyer que les six en-têtes listés ci-dessus et vider les valeurs trouvées dans les en-têtes et les cookies. Les signalements encore en attente d'envoi sont nettoyés de la même façon avant leur envoi (les identifiants toujours, la liste autorisée lorsqu'il vaut `yes`).

    L'URL et les valeurs trouvées proviennent de la requête : elles contiennent tout ce que le client a envoyé. Définissez `USE_BUNKERNET` sur `no` pour les services dont les URL portent des valeurs sensibles.

!!! info "Statistiques d'efficacité"
    Avec `USE_BUNKERNET_STATS=yes`, le job `bunkernet-stats` conserve à chaque exécution les métriques de contribution et de santé du déploiement (taille de liste, rapports en attente, état d'enregistrement). `bunkernet-cleanup-stats` supprime les lignes dépassant `BUNKERNET_STATS_RETENTION_DAYS`. Avec `USE_BUNKERNET_STATS=no`, les deux jobs sont entièrement ignorés et journalisent la raison.

### Exemples de configuration

=== "Configuration par défaut (recommandée)"

    La configuration par défaut active BunkerNet avec le serveur API officiel de BunkerWeb :

    ```yaml
    USE_BUNKERNET: "yes"
    BUNKERNET_SERVER: "https://api.bunkerweb.io"
    ```

=== "Configuration désactivée"

    Si vous préférez ne pas participer au réseau de renseignements BunkerNet :

    ```yaml
    USE_BUNKERNET: "no"
    ```

=== "Configuration avec serveur personnalisé"

    Pour les organisations exploitant leur propre serveur BunkerNet (peu courant) :

    ```yaml
    USE_BUNKERNET: "yes"
    BUNKERNET_SERVER: "https://bunkernet.example.com"
    ```

### Intégration CrowdSec Console

Si vous ne connaissez pas encore l'intégration CrowdSec Console, [CrowdSec](https://www.crowdsec.net/?utm_campaign=bunkerweb&utm_source=doc) utilise le renseignement participatif pour combattre les cybermenaces. Imaginez un "Waze de la cybersécurité" : lorsqu'un serveur est attaqué, d'autres systèmes dans le monde sont alertés et protégés contre les mêmes attaquants. Vous pouvez en savoir plus [ici](https://www.crowdsec.net/about?utm_campaign=bunkerweb&utm_source=blog).

Grâce à notre partenariat avec CrowdSec, vous pouvez enrôler vos instances BunkerWeb dans votre [CrowdSec Console](https://app.crowdsec.net/signup?utm_source=external-blog&utm_medium=cta&utm_campaign=bunker-web-integration). Les attaques bloquées par BunkerWeb seront visibles dans votre CrowdSec Console aux côtés des attaques bloquées par les CrowdSec Security Engines, ce qui vous donne une vue unifiée des menaces.

Important : CrowdSec n'a pas besoin d'être installé pour cette intégration, même si nous recommandons fortement de l'essayer avec le [plugin CrowdSec pour BunkerWeb](https://docs.bunkerweb.io/latest/features/#crowdsec) afin de renforcer davantage la sécurité de vos services web. Vous pouvez également enrôler vos CrowdSec Security Engines dans le même compte Console pour encore plus de synergie.

**Étape n°1 : Créer votre compte CrowdSec Console**

Rendez-vous sur la [CrowdSec Console](https://app.crowdsec.net/signup?utm_source=external-blog&utm_medium=cta&utm_campaign=bunker-web-integration) et inscrivez-vous si vous n'avez pas encore de compte. Une fois terminé, notez la clé d'enrôlement disponible dans "Security Engines" après avoir cliqué sur "Add Security Engine" :

<figure markdown>
  ![Overview](assets/img/crowdity1.png){ align=center }
  <figcaption>Obtenir votre clé d'enrôlement CrowdSec Console</figcaption>
</figure>

**Étape n°2 : Obtenir votre identifiant BunkerNet**

L'activation de la fonctionnalité BunkerNet (activée par défaut) est obligatoire si vous souhaitez enrôler vos instances BunkerWeb dans votre CrowdSec Console. Activez-la en définissant `USE_BUNKERNET` à `yes`.

Pour Docker, obtenez votre identifiant BunkerNet avec :

```shell
docker exec my-bw-scheduler cat /var/cache/bunkerweb/bunkernet/instance.id
```

Pour Linux, utilisez :

```shell
cat /var/cache/bunkerweb/bunkernet/instance.id
```

**Étape n°3 : Enrôler votre instance avec le Panel**

Une fois votre identifiant BunkerNet et votre clé d'enrôlement CrowdSec Console obtenus, [commandez le produit gratuit "BunkerNet / CrowdSec" sur le Panel](https://panel.bunkerweb.io/store/bunkernet?utm_campaign=self&utm_source=doc). Vous pourrez être invité à créer un compte si ce n'est pas déjà fait.

Vous pouvez maintenant sélectionner le service "BunkerNet / CrowdSec" et remplir le formulaire en collant votre identifiant BunkerNet et votre clé d'enrôlement CrowdSec Console :

<figure markdown>
  ![Overview](assets/img/crowdity2.png){ align=center }
  <figcaption>Enrôler votre instance BunkerWeb dans la CrowdSec Console</figcaption>
</figure>

**Étape n°4 : Accepter le nouveau security engine dans la Console**

Retournez ensuite dans votre CrowdSec Console et acceptez le nouveau Security Engine :

<figure markdown>
  ![Overview](assets/img/crowdity3.png){ align=center }
  <figcaption>Accepter l'enrôlement dans la CrowdSec Console</figcaption>
</figure>

**Félicitations, votre instance BunkerWeb est maintenant enrôlée dans votre CrowdSec Console !**

Astuce : Lorsque vous consultez vos alertes, cliquez sur l'option "columns" et cochez la case "context" pour accéder aux données spécifiques à BunkerWeb.

<figure markdown>
  ![Overview](assets/img/crowdity4.png){ align=center }
  <figcaption>Données BunkerWeb affichées dans la colonne context</figcaption>
</figure>

## Cache <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#cache-pro).

Prise en charge STREAM :x:

Provides caching functionality at the reverse proxy level.

| Paramètre                   | Valeur par défaut                 | Contexte  | Multiple | Description                                                                    |
| --------------------------- | --------------------------------- | --------- | -------- | ------------------------------------------------------------------------------ |
| `CACHE_PATH`                |                                   | global    | oui      | Path and parameters for a cache.                                               |
| `CACHE_ZONE`                |                                   | multisite | non      | Name of cache zone to use (specified in a CACHE_PATH setting).                 |
| `CACHE_HEADER`              | `X-Cache`                         | multisite | non      | Add header about cache status.                                                 |
| `CACHE_BACKGROUND_UPDATE`   | `no`                              | multisite | non      | Enable or disable background update of the cache.                              |
| `CACHE_BYPASS`              |                                   | multisite | non      | List of variables to determine if the cache should be bypassed or not.         |
| `CACHE_NO_CACHE`            | `$http_pragma$http_authorization` | multisite | non      | Disable caching if variables are set.                                          |
| `CACHE_KEY`                 | `$scheme$proxy_host$request_uri`  | multisite | non      | Key used to identify cached elements.                                          |
| `CACHE_CONVERT_HEAD_TO_GET` | `yes`                             | multisite | non      | Convert HEAD requests to GET when caching.                                     |
| `CACHE_LOCK`                | `no`                              | multisite | non      | Lock concurrent requests when populating the cache.                            |
| `CACHE_LOCK_AGE`            | `5s`                              | multisite | non      | Pass request to upstream if cache is locked for that time (possible cache).    |
| `CACHE_LOCK_TIMEOUT`        | `5s`                              | multisite | non      | Pass request to upstream if cache is locked for that time (no cache).          |
| `CACHE_METHODS`             | `GET HEAD`                        | multisite | non      | Only cache response if corresponding method is present.                        |
| `CACHE_MIN_USES`            | `1`                               | multisite | non      | Number of requests before we put the corresponding response in cache.          |
| `CACHE_REVALIDATE`          | `no`                              | multisite | non      | Revalidate expired items using conditional requests to upstream.               |
| `CACHE_USE_STALE`           | `off`                             | multisite | non      | Determines the use of staled cache response (proxy_cache_use_stale directive). |
| `CACHE_VALID`               | `10m`                             | multisite | oui      | Defines default caching with optional status code.                             |

## Client cache

Prise en charge STREAM :x:

Le plugin Client Cache optimise les performances en contrôlant la mise en cache des contenus statiques par les navigateurs. Il réduit la bande passante, la charge serveur et accélère les temps de chargement en instruisant les navigateurs à conserver localement images, CSS, JS, etc., plutôt que de les retélécharger à chaque visite.

Comment ça marche :

1. Une fois activé, BunkerWeb ajoute des en‑têtes Cache-Control aux réponses des fichiers statiques.
2. Ces en‑têtes indiquent aux navigateurs pendant combien de temps conserver localement le contenu.
3. Pour les extensions spécifiées (images, CSS, JS…), BunkerWeb applique la politique de cache configurée.
4. Les ETags (optionnels) fournissent un mécanisme de validation supplémentaire.
5. Lors des visites suivantes, le navigateur réutilise les fichiers en cache, accélérant le chargement.

### Comment l’utiliser

1. Activer : mettez `USE_CLIENT_CACHE` à `yes` (désactivé par défaut).
2. Extensions : définissez `CLIENT_CACHE_EXTENSIONS` pour les types de fichiers à mettre en cache.
3. Directives Cache-Control : personnalisez `CLIENT_CACHE_CONTROL`.
4. ETag : activez ou non via `CLIENT_CACHE_ETAG`.
5. Laisser BunkerWeb faire le reste : une fois configuré, les en-têtes de cache sont appliqués automatiquement aux réponses éligibles.

### Paramètres

| Paramètre                 | Défaut                                                                    | Contexte  | Multiple | Description                                                  |
| ------------------------- | ------------------------------------------------------------------------- | --------- | -------- | ------------------------------------------------------------ |
| `USE_CLIENT_CACHE`        | `no`                                                                      | multisite | non      | Activer la mise en cache côté client des fichiers statiques. |
| `CLIENT_CACHE_EXTENSIONS` | `jpg\|jpeg\|png\|bmp\|ico\|svg\|tif\|css\|js\|otf\|ttf\|eot\|woff\|woff2` | global    | non      | Extensions mises en cache, séparées par des pipes.          |
| `CLIENT_CACHE_CONTROL`    | `public, max-age=15552000`                                                | multisite | non      | Valeur de l’en‑tête HTTP Cache-Control.                      |
| `CLIENT_CACHE_ETAG`       | `yes`                                                                     | multisite | non      | Envoi d’un ETag pour les ressources statiques.               |

!!! tip "Optimiser le cache"
    Contenu fréquemment mis à jour : durée plus courte. Contenu versionné ou peu changeant : durée plus longue. La valeur par défaut (180 jours) convient souvent.

!!! info "Comportement des navigateurs"
    Les navigateurs respectent les en-têtes Cache-Control et ETag selon leurs propres règles de cache. Les utilisateurs peuvent toujours forcer un rechargement ou vider leur cache, ce qui déclenche un nouveau téléchargement.

### Exemples

=== "Basique"

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|gif|css|js|svg|woff|woff2"
    CLIENT_CACHE_CONTROL: "public, max-age=86400"
    CLIENT_CACHE_ETAG: "yes"
    ```

=== "Agressif"

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|gif|css|js|otf|ttf|eot|woff|woff2|pdf|xml|txt"
    CLIENT_CACHE_CONTROL: "public, max-age=31536000, immutable"
    CLIENT_CACHE_ETAG: "yes"
    ```

=== "Mixte"

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|gif|css|js|otf|ttf|eot|woff|woff2"
    CLIENT_CACHE_CONTROL: "public, max-age=604800"
    CLIENT_CACHE_ETAG: "yes"
    ```

## CORS

Prise en charge STREAM :x:

Le plugin CORS active le partage de ressources entre origines (Cross‑Origin Resource Sharing) de manière contrôlée. Il permet de partager vos ressources avec des domaines tiers de confiance en définissant précisément origines, méthodes et en‑têtes autorisés.

Comment ça marche :

1. Pour une requête cross‑origin, le navigateur envoie d’abord une requête « preflight » `OPTIONS`.
2. BunkerWeb vérifie si l’origine est autorisée.
3. Si oui, il renvoie les en‑têtes CORS appropriés décrivant ce qui est permis.
4. Sinon, la requête est refusée ou servie sans en‑têtes CORS selon la configuration.
5. Des politiques supplémentaires, comme [COEP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Embedder-Policy), [COOP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Opener-Policy) et [CORP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Resource-Policy), peuvent renforcer la sécurité.

### Comment l’utiliser

1. Activer : mettez le paramètre `USE_CORS` à `yes` (désactivé par défaut).
2. Origines : `CORS_ALLOW_ORIGIN` (regex PCRE, `*` tous, `self` même origine).
3. Méthodes : `CORS_ALLOW_METHODS`.
4. En‑têtes : `CORS_ALLOW_HEADERS`.
5. Identifiants : `CORS_ALLOW_CREDENTIALS` pour autoriser cookies/auth.

### Paramètres

| Paramètre                      | Défaut                                                                               | Contexte  | Multiple | Description                                                                   |
| ------------------------------ | ------------------------------------------------------------------------------------ | --------- | -------- | ----------------------------------------------------------------------------- |
| `USE_CORS`                     | `no`                                                                                 | multisite | non      | Activer CORS.                                                                 |
| `CORS_ALLOW_ORIGIN`            | `self`                                                                               | multisite | non      | Origines autorisées (regex PCRE). `*` = toute origine, `self` = même origine. |
| `CORS_ALLOW_METHODS`           | `GET, POST, OPTIONS`                                                                 | multisite | non      | Méthodes autorisées.                                                          |
| `CORS_ALLOW_HEADERS`           | `DNT,User-Agent,X-Requested-With,If-Modified-Since,Cache-Control,Content-Type,Range` | multisite | non      | En‑têtes autorisés côté requête.                                              |
| `CORS_ALLOW_CREDENTIALS`       | `no`                                                                                 | multisite | non      | Autoriser les identifiants (cookies, auth HTTP). L'en-tête est envoyé sur les réponses pre-flight et réelles, uniquement pour une origine autorisée, jamais avec `CORS_ALLOW_ORIGIN` à `*`.                              |
| `CORS_EXPOSE_HEADERS`          | `Content-Length,Content-Range`                                                       | multisite | non      | En‑têtes exposés côté réponse.                                                |
| `CROSS_ORIGIN_OPENER_POLICY`   | `same-origin`                                                                        | multisite | non      | Politique COOP.                                                               |
| `CROSS_ORIGIN_EMBEDDER_POLICY` | `require-corp`                                                                       | multisite | non      | Politique COEP.                                                               |
| `CROSS_ORIGIN_RESOURCE_POLICY` | `same-site`                                                                          | multisite | non      | Politique CORP.                                                               |
| `CORS_MAX_AGE`                 | `1d`                                                                                 | multisite | non      | Durée de cache du preflight (secondes). Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `CORS_DENY_REQUEST`            | `yes`                                                                                | multisite | non      | Refuser les origines non autorisées avec un code d’erreur.                    |

!!! tip "Optimiser le preflight"
    Augmenter `CORS_MAX_AGE` réduit la fréquence des preflights (par défaut 24h).

!!! warning "Sécurité"
    Soyez prudent avec le paramètre `CORS_ALLOW_ORIGIN` défini à `*` et/ou le paramètre `CORS_ALLOW_CREDENTIALS` défini à `yes`. Préférez lister explicitement les origines de confiance.

### Exemples

Voici des exemples de valeurs possibles pour `CORS_ALLOW_ORIGIN`, avec leur comportement :

- **`*`** : autorise les requêtes depuis n’importe quelle origine.
- **`self`** : autorise automatiquement les requêtes depuis la même origine que le serveur configuré.
- **`^https://www\.example\.com$`** : autorise uniquement les requêtes depuis `https://www.example.com`.
- **`^https://.+\.example\.com$`** : autorise les requêtes depuis n’importe quel sous-domaine de `example.com`.
- **`^https://(www\.example1\.com|www\.example2\.com)$`** : autorise les requêtes depuis `https://www.example1.com` ou `https://www.example2.com`.
- **`^https?://www\.example\.com$`** : autorise les requêtes depuis `http://www.example.com` et `https://www.example.com`.

En mode regex, ancrez le motif avec `^` et `$` pour correspondre à l’origine entière ; la réponse reprend l’en-tête `Origin` de la requête dans `Access-Control-Allow-Origin` uniquement s’il correspond, et une origine qui ne correspond pas ne reçoit aucun en-tête `Access-Control-Allow-Origin`. Avec `self`, l’`Origin` doit être exactement l’origine du service ; elle n’est pas traitée comme un motif.

=== "Configuration basique"

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "self"
    CORS_ALLOW_METHODS: "GET, POST, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_DENY_REQUEST: "yes"
    ```

=== "API publique"

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "*"
    CORS_ALLOW_METHODS: "GET, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, X-API-Key"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "3600"
    CORS_DENY_REQUEST: "no"
    ```

=== "Plusieurs domaines de confiance"

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://(app|api|dashboard)\\.example\\.com$"
    CORS_ALLOW_METHODS: "GET, POST, PUT, DELETE, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization, X-Requested-With"
    CORS_ALLOW_CREDENTIALS: "yes"
    CORS_EXPOSE_HEADERS: "Content-Length, Content-Range, X-RateLimit-Remaining"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

=== "Wildcard sous‑domaine"

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://.*\\.example\\.com$"
    CORS_ALLOW_METHODS: "GET, POST, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

=== "Multiples motifs de domaine"

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://(.*\\.example\\.com|.*\\.trusted-partner\\.org|api\\.third-party\\.net)$"
    CORS_ALLOW_METHODS: "GET, POST, PUT, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization, X-Custom-Header"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

## Country

Prise en charge STREAM :white_check_mark:

Le plugin Country active le géo‑blocage et permet de restreindre l’accès selon la localisation géographique des visiteurs. Utile pour la conformité régionale, limiter la fraude associée à des zones à risque et appliquer des restrictions de contenu selon les frontières.

Comment ça marche :

1. À chaque visite, BunkerWeb détermine le pays d’origine via l’adresse IP.
2. Votre configuration définit une liste blanche (autorisés) ou noire (bloqués).
3. En liste blanche : seuls les pays listés sont autorisés.
4. En liste noire : les pays listés sont refusés.
5. Le résultat est mis en cache pour les visites répétées.

### Comment l’utiliser

1. Stratégie : choisir liste blanche (peu de pays autorisés) ou liste noire (bloquer certains pays).
2. Codes ou groupes : ajoutez des codes ISO 3166‑1 alpha‑2 (US, GB, FR) et/ou des tokens de groupe pris en charge (comme `@EU`, `@SCHENGEN`) à `WHITELIST_COUNTRY` ou `BLACKLIST_COUNTRY`.
3. Application : une fois configuré, la restriction s’applique à tous les visiteurs.
4. Suivi : consultez la [web UI](web-ui.md) pour les statistiques par pays.

### Paramètres

| Paramètre                     | Défaut | Contexte  | Multiple | Description                                                                                                                                                                                                              |
| ----------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `WHITELIST_COUNTRY`           |        | multisite | non      | Liste blanche : codes pays et/ou tokens de groupe, séparés par des espaces. Seuls ces pays sont autorisés.                                                                                                               |
| `BLACKLIST_COUNTRY`           |        | multisite | non      | Liste noire : codes pays et/ou tokens de groupe, séparés par des espaces. Ces pays sont bloqués.                                                                                                                         |
| `COUNTRY_IGNORE_URI`          |        | multisite | non      | URI ignorée : liste de motifs regex PCRE, séparés par des espaces, pour les URI à exclure de la vérification du pays. Les motifs sont vérifiés sur le chemin normalisé, seul ou suivi de `?` et de la chaîne de requête. |
| `COUNTRY_IGNORE_HEADER_NAME`  |        | multisite | oui      | Nom d’en-tête : nom d’un en-tête de requête permettant à la requête de contourner la vérification du pays. Paires numérotées : `_NAME_1` va avec `_VALUE_1`.                                                             |
| `COUNTRY_IGNORE_HEADER_VALUE` |        | multisite | oui      | Valeur d’en-tête : expression régulière PCRE que la valeur de l’en-tête doit satisfaire. Laisser vide pour ne tester que la présence de l’en-tête.                                                                       |

!!! warning "Ancrez les motifs d’exclusion au début du chemin"
    `COUNTRY_IGNORE_URI` est comparé deux fois : au chemin normalisé, puis à ce chemin suivi de `?` et de la query string envoyée par le client. Un motif qui n’est pas ancré au début, comme `\.css$` ou `/static/`, peut donc correspondre à l’intérieur d’une requête forgée (`/login?a=x.css`, `/login?next=/static/`) et contourner le contrôle du pays. Commencez le motif par `^` et empêchez-le de dépasser le chemin avec `[^?]*` : `^/static/` ou `^[^?]*\.css$`.

!!! warning "Une règle d’en-tête est un secret partagé"
    N’importe quel client peut envoyer un en-tête : une règle d’en-tête est donc un jeton porteur, pas un contrôle réseau. À servir uniquement en HTTPS, avec une regex ancrée par `^` et `$` (la recherche n’est pas ancrée par défaut, `abc` correspond aussi à `xabcx`), et une valeur à faire tourner. Si BunkerWeb est derrière un proxy, ce proxy doit écraser toute copie de l’en-tête envoyée par le client. Ces règles ne valent qu’en HTTP : un service stream ne transporte aucun en-tête de requête, rien n’y correspond donc.

### Groupes de pays pris en charge

Vous pouvez utiliser des tokens de groupe préfixés par `@`. Ils sont étendus côté serveur en pays membres :

- `@EU` : États membres de l’Union européenne.
- `@SCHENGEN` : pays de l’espace Schengen.
- `@EEA` : Espace économique européen (`@EU` + Islande, Liechtenstein, Norvège).
- `@BENELUX` : Belgique, Pays-Bas, Luxembourg.
- `@DACH` : zone germanophone de référence (Allemagne, Autriche, Suisse).
- `@NORDICS` : pays nordiques (Danemark, Finlande, Islande, Norvège, Suède).
- `@USMCA` : zone de l’accord USMCA (États-Unis, Canada, Mexique).
- `@FIVE_EYES` : pays de l’alliance de renseignement Five Eyes.
- `@ASEAN` : États membres de l’ASEAN en Asie du Sud-Est.
- `@GCC` : États membres du Conseil de coopération du Golfe.
- `@G7` : pays du Groupe des Sept.
- `@LATAM` : ensemble Amérique latine utilisé par ce plugin.

!!! tip "Liste blanche vs noire"
    Choisissez l’approche adaptée à vos besoins :

    - Utilisez la liste blanche pour restreindre l’accès à un petit nombre de pays.
    - Utilisez la liste noire pour bloquer des régions problématiques tout en autorisant le reste.

!!! warning "Priorité"
    Si une liste blanche et une liste noire sont définies, la liste blanche a priorité : si le pays n’y figure pas, l’accès est refusé.

!!! warning "Une liste d’autorisation refuse l’accès quand la recherche échoue"
    Avec `WHITELIST_COUNTRY` défini, une requête dont le pays ne peut pas être déterminé (base GeoIP illisible, adresse absente de la base) est refusée, car une liste d’autorisation n’admet qu’un pays listé. Le refus n’est pas mis en cache : la requête suivante cherche de nouveau l’adresse. Un service qui n’utilise que `BLACKLIST_COUNTRY` laisse passer une telle requête.

!!! info "Détection du pays"
    Le pays d'origine provient de la base gérée par le plugin [GeoIP](#geoip). Par défaut il s'agit de la base gratuite [DB-IP Lite](https://db-ip.com/db/download/ip-to-country-lite), rafraîchie quotidiennement ; vous pouvez la remplacer par MaxMind ou par votre propre base sans toucher à ce plugin.

### Exemples

=== "Liste blanche uniquement"

    ```yaml
    WHITELIST_COUNTRY: "US CA GB"
    ```

=== "Liste noire uniquement"

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP"
    ```

=== "UE uniquement"

    ```yaml
    WHITELIST_COUNTRY: "@EU"
    ```

=== "Groupe + pays explicites"

    ```yaml
    WHITELIST_COUNTRY: "@SCHENGEN GB"
    ```

=== "Blocage pays à risque"

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP IR SY"
    ```

## CrowdSec

Prise en charge STREAM :x:

<figure markdown>
  ![Overview](assets/img/crowdsec.svg){ align=center, width="600" }
</figure>

Le plugin CrowdSec intègre BunkerWeb avec le moteur de sécurité CrowdSec, fournissant une couche de protection supplémentaire contre diverses cybermenaces. Ce plugin agit comme un bouncer [CrowdSec](https://crowdsec.net/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs), refusant les requêtes en fonction des décisions de l'API CrowdSec.

CrowdSec est un moteur de sécurité moderne et open-source qui détecte et bloque les adresses IP malveillantes en se basant sur l'analyse comportementale et l'intelligence collective de sa communauté. Vous pouvez également configurer des [scénarios](https://docs.crowdsec.net/docs/concepts?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios) pour bannir automatiquement les adresses IP en fonction de comportements suspects, bénéficiant ainsi d'une liste noire participative.

**Comment ça marche :**

1. Le moteur CrowdSec analyse les journaux et détecte les activités suspectes sur votre infrastructure.
2. Lorsqu'une activité malveillante est détectée, CrowdSec crée une décision pour bloquer l'adresse IP incriminée.
3. BunkerWeb, agissant comme un bouncer, interroge l'API locale de CrowdSec pour obtenir des décisions concernant les requêtes entrantes.
4. Si l'adresse IP d'un client fait l'objet d'une décision de blocage active, BunkerWeb refuse l'accès aux services protégés.
5. En option, le composant de sécurité applicative (Application Security Component) peut effectuer une inspection approfondie des requêtes pour une sécurité renforcée.

!!! success "Bénéfices clés"

      1. **Sécurité communautaire :** Bénéficiez des renseignements sur les menaces partagés par la communauté des utilisateurs de CrowdSec.
      2. **Analyse comportementale :** Détectez les attaques sophistiquées basées sur des modèles de comportement, et non uniquement sur des signatures.
      3. **Intégration légère :** Impact minimal sur les performances de votre instance BunkerWeb.
      4. **Protection multi-niveaux :** Combinez la défense périmétrique (blocage d'IP) avec la sécurité applicative pour une protection en profondeur.

### Prérequis

- Une API locale CrowdSec accessible par BunkerWeb (généralement l’agent exécuté sur la même machine ou dans le même réseau Docker).
- L’accès aux journaux d’accès de BunkerWeb (`/var/log/bunkerweb/access.log` par défaut) pour que l’agent CrowdSec puisse analyser les requêtes.
- L’accès à `cscli` sur l’hôte CrowdSec afin d’enregistrer la clé du bouncer BunkerWeb.

### Parcours d’intégration

1. Préparer l’agent CrowdSec pour ingérer les journaux BunkerWeb.
2. Configurer BunkerWeb pour interroger l’API locale CrowdSec.
3. Valider le lien via l’API `/crowdsec/ping` ou la carte CrowdSec dans l’interface d’administration.

Les sections suivantes détaillent chacune de ces étapes.

### Investigation et suppression des décisions

Ouvrez **Pages supplémentaires → CrowdSec** dans l’interface Web pour consulter chaque connexion configurée, le service concerné, la connectivité à l’API locale et la synchronisation des décisions. La carte d’état du plugin CrowdSec et les actions **Examiner l’IP** des pages Rapports et Bannissements ouvrent cette même page. Les liens d’investigation préremplissent l’adresse. Sélectionnez la connexion lorsque plusieurs services ou instances utilisent CrowdSec.

Une investigation regroupe les décisions CrowdSec actuelles, les alertes CrowdSec disponibles, les rapports BunkerWeb conservés et les bannissements locaux de BunkerWeb. Les décisions actuelles et les éléments capturés dans les rapports sont présentés séparément. Les nouveaux rapports CrowdSec conservent les identifiants de décision, origines, scénarios, cibles, mesures de remédiation et dates d’expiration disponibles, même après l’expiration ou la suppression des décisions. Les rejets AppSec et les blocages dus à une politique de gestion des échecs AppSec ont des sources distinctes. L’historique suit les paramètres existants de conservation des rapports ; les anciens rapports et les métadonnées facultatives évincées du cache peuvent ne contenir aucun détail supplémentaire. La consultation des alertes expose des métadonnées d’événement limitées, sans corps de requête brut, cookies ni en-têtes d’authentification.

Les rapports locaux et les bannissements propres à un service sont limités au périmètre de la connexion sélectionnée ; les bannissements globaux de BunkerWeb sont également inclus. Si ce périmètre ne peut plus être établi à partir de la configuration chargée par l’instance, l’investigation s’arrête pour éviter de renvoyer les données d’autres services. Les rapports conservés restent accessibles lorsque l’API locale est indisponible et que la configuration de la connexion est toujours chargée.

La section **Listes d’autorisation CrowdSec** affiche les listes natives du moteur, leurs entrées, commentaires, dates d’expiration et leur mode de gestion, local ou via la Console CrowdSec. Les investigations IP vérifient l’état actuel des listes d’autorisation du moteur et affichent le motif de correspondance. Leur lecture et leur vérification nécessitent les identifiants de gestion décrits ci-dessous. Une vérification indisponible est distinguée d’une IP absente des listes. Ces exceptions s’appliquent à l’ensemble du moteur CrowdSec ; elles ne suppriment pas les bannissements locaux de BunkerWeb. CrowdSec 1.8.0 expose les opérations de lecture et de vérification via la LAPI, tandis que les modifications natives nécessitent `cscli` sur son hôte ou un accès de gestion distinct à la Console.

Le paramètre existant `CROWDSEC_API_KEY` est une **clé de bouncer** : il permet de lire les décisions, mais pas de les supprimer ni de consulter les alertes. Pour activer ces opérations, enregistrez une machine dédiée sur le moteur CrowdSec concerné et configurez ces deux paramètres multisites facultatifs :

- `CROWDSEC_MANAGEMENT_LOGIN` : l’identifiant de la machine dédiée.
- `CROWDSEC_MANAGEMENT_PASSWORD` : le mot de passe de cette machine.

Enregistrez la machine en suivant la [procédure d’authentification à l’API locale](https://doc.crowdsec.net/docs/local_api/authentication/) de CrowdSec. Conservez les identifiants de manière confidentielle. Si l’un des deux paramètres reste vide, la gestion demeure indisponible. La même configuration s’applique aux moteurs intégrés et externes : les requêtes passent par l’instance BunkerWeb sélectionnée, ce qui permet à une API locale intégrée de continuer à écouter sur localhost. Les requêtes HTTPS de gestion vérifient le certificat du serveur avec la configuration de confiance TLS de BunkerWeb, indépendamment du paramètre de vérification AppSec ; seul `CROWDSEC_API_SSL_VERIFY=no` désactive cette vérification.

L’action **Supprimer la décision CrowdSec** est distincte du débannissement BunkerWeb. Dans l’interface Web, elle nécessite un administrateur disposant d’un accès en écriture, des identifiants de gestion configurés et la confirmation de la décision sélectionnée ; l’API ne doit pas être en lecture seule. Supprimer une décision portant sur une plage affecte toute cette plage. Sur un moteur partagé, la suppression affecte aussi les autres bouncers qui consomment cette décision. L’identifiant, la portée, la cible et la mesure de remédiation sélectionnés sont vérifiés de nouveau avant la suppression ; les autres décisions et les bannissements locaux sont conservés.

Une réponse réussie confirme la suppression dans l’API locale et affiche les décisions correspondantes restantes. Les bouncers prennent en compte le changement lors de leur actualisation du flux ou à l’expiration de leur cache en mode live ; l’interface indique que la propagation est en attente, sans affirmer que tous les clients sont déjà autorisés. Une autre décision, un bannissement local, une nouvelle détection ou une règle AppSec peut encore bloquer une requête. Le résultat de chaque suppression est journalisé avec l’acteur authentifié, la connexion et la décision sélectionnées.

L’API publique expose les mêmes opérations :

- `GET /crowdsec` : connexions, état de synchronisation et erreurs par instance.
- `GET /crowdsec/{connection_id}/decisions` : filtrage par `ip`, `origin` ou `scenario` ; pagination avec `offset` et `limit` (200 au maximum).
- `GET /crowdsec/{connection_id}/ips/{ip}` : investigation comprenant jusqu’à 200 décisions, 50 alertes et 50 rapports, avec les totaux ou limites et des sections explicitement signalées comme indisponibles.
- `GET /crowdsec/{connection_id}/alerts/{alert_id}` : détails d’alerte filtrés pour exclure les données sensibles.
- `GET /crowdsec/{connection_id}/allowlists` : listes d’autorisation natives, avec pagination par `offset` et `limit` ; jusqu’à 200 entrées par liste, avec affichage du nombre total d’entrées.
- `GET /crowdsec/{connection_id}/allowlists/check?ip={ip}` : présence actuelle dans une liste d’autorisation native et motif de correspondance.
- `DELETE /crowdsec/{connection_id}/decisions/{decision_id}` : inclure les valeurs sélectionnées de `scope`, `value` et `decision_type` dans le corps JSON.

Utilisez l’identifiant de connexion renvoyé sans le modifier. Il inclut l’identité de l’instance, afin de distinguer les URL localhost identiques sur des instances différentes. Les administrateurs de l’API peuvent utiliser ces opérations. Les utilisateurs délégués de l’API doivent disposer de la permission indépendante `crowdsec_read` ou `crowdsec_delete` sous la ressource existante `bans`, pour un identifiant de connexion renvoyé ou `*`. La liste des connexions avec `GET /crowdsec` nécessite la permission sur `*`. Une permission ordinaire `ban_delete` n’autorise pas la suppression CrowdSec. Aucune migration de base de données n’est nécessaire.

Le moteur d’exécution conserve les décisions individuelles par cible : en supprimer une ne peut donc pas effacer un autre bannissement sur la même IP ou plage. Les métadonnées facultatives des rapports utilisent un cache distinct de 24 Mio (`CROWDSEC_METADATA_CACHE_SIZE=24m`) et ne peuvent pas évincer les entrées servant au blocage. Les actualisations du flux utilisent un verrou de processus non bloquant dans `/var/run/bunkerweb`, conservé jusqu’à la publication de la mise à jour et libéré automatiquement si le worker s’arrête.

Le mode stream conserve au plus deux emplacements d’instantané et ne bascule qu’après le stockage complet du nouvel instantané. Un rechargement nginx sans changement conserve l’instantané et demande les différences. Un instantané absent, une configuration de décisions modifiée, un démarrage incomplet ou une dernière synchronisation réussie plus ancienne que le maximum de 300 secondes et de 30 fois `CROWDSEC_UPDATE_FREQUENCY` impose un instantané complet. Les échecs produisent au plus une erreur par minute et par préfixe de cache, puis une notification de rétablissement. Si le cache des décisions est plein, augmentez `CROWDSEC_CACHE_SIZE` pour contenir deux instantanés et rechargez BunkerWeb. Redimensionner la zone des décisions lors d’un rechargement crée une zone vide et déclenche une synchronisation complète ; redimensionner seulement celle des métadonnées efface les métadonnées facultatives.

Lors d’une mise à niveau sur place depuis une version antérieure, les anciennes entrées actives conservent leur TTL initial pour que les anciens workers en cours d’arrêt les appliquent encore, même si le nouveau délai d’arrêt est plus court. Les générations obsolètes sont libérées avant d’allouer un instantané. Prévoyez de la place pour ces entrées en plus des deux emplacements ; si l’allocation échoue, la protection précédente reste active et la synchronisation signale une erreur. Dimensionnez le cache des décisions avec ces chiffres, mesurés avec des cibles IPv4 distinctes synthétiques et un TTL d’une heure : prévoyez environ 1,1 Kio par décision en régime établi (deux emplacements d’instantané) et environ 1,4 Kio par décision pendant une mise à niveau tant que des entrées anciennes sont actives, arrondis au supérieur pour garder de la marge. Par exemple, 100 000 décisions demandent environ `120m` en régime établi et `150m` pendant une mise à niveau. Avec ces chiffres, la valeur par défaut `100m` permet de contenir environ 90 000 décisions en régime établi et environ 70 000 pendant une mise à niveau. D’autres types de cibles, comme IPv6 ou les plages, peuvent consommer davantage ; réglez donc `CROWDSEC_CACHE_SIZE` selon la taille de votre liste, idéalement avant la mise à niveau.

Une requête de flux interrompue ou échouée impose un instantané complet au prochain sondage. Une réconciliation complète intervient aussi après 3600 secondes depuis la dernière synchronisation complète réussie. Pendant l’amorçage, les réponses directes de l’API locale utilisent un cache distinct par identifiants et politique effectifs. Si une recherche échoue, seule cette politique suspend ses recherches pendant `CROWDSEC_UPDATE_FREQUENCY` ; les IP inconnues sont autorisées pendant la panne. Les bannissements et captchas connus restent appliqués jusqu’à leur propre expiration. Ni les réponses d’amorçage ni les décisions restaurées ne remplacent un instantané publié plus récent.

Le mode stream sauvegarde chaque instantané complet et chaque différence modifiée dans `/var/lib/bunkerweb/crowdsec-state-*.json`, avec l’expiration absolue des décisions et les associations de services dans `crowdsec-binding-*.json`. Ces fichiers survivent aux envois du cache du scheduler, aux redimensionnements, aux changements de politique (dont la rotation d’URL ou de clé API), aux rechargements nginx et aux redémarrages du même conteneur conservant son système de fichiers. Jusqu’à la publication du nouvel instantané, l’ancien instantané publié ou sa sauvegarde restaurée reste appliqué. La restauration s’effectue à l’initialisation. Les workers partagent une révision de sauvegarde ; un worker dont la copie est obsolète la relit dans une tâche planifiée avant de l’utiliser pendant une panne. Les écritures passent aussi uniquement par ces tâches. Si une sauvegarde ne peut pas être lue ou est corrompue, y compris au démarrage d’un worker ou après une mise à jour interrompue, le contrôle de secours refuse les requêtes jusqu’à ce qu’elle redevienne lisible ou qu’une synchronisation réussie la réécrive. Les sauvegardes sont immédiates, mais un plantage pendant une écriture peut faire perdre la sauvegarde, y compris lors d’une coupure de courant. Une sauvegarde appartenant à une autre configuration est ignorée ; les deux cas sont signalés par des erreurs limitées en fréquence. Recréer un conteneur avec un système de fichiers neuf démarre sans décisions ; les IP inconnues restent autorisées si LAPI est indisponible.

### Bannissements CrowdSec

Par défaut, BunkerWeb interroge CrowdSec pour chaque requête. Réglez `CROWDSEC_BAN_REFRESH` sur une durée, par exemple `5m`, pour transformer un blocage CrowdSec en **bannissement CrowdSec** : un bannissement BunkerWeb court, appelé bail (*lease*), qui est renouvelé tant que la décision CrowdSec dure. Les requêtes suivantes de l'IP sont arrêtées au contrôle des bannissements, avant les autres plugins et avant la consultation de CrowdSec. Le bannissement apparaît sur la page Bannissements avec un badge **Bail CrowdSec** et l'action **Investiguer**. La valeur par défaut `0` conserve le comportement précédent et ne crée aucun bannissement.

Un bail est un bannissement BunkerWeb ordinaire : il a pour motif `crowdsec`, il est stocké dans la même table de la base de données que tous les autres bannissements, et l'API le signale par `kind: "crowdsec_lease"`. Il n'y a ni magasin distinct à dimensionner ni changement de schéma. L'instance qui a bloqué la requête crée le bail, et le job `sync-bans`, exécuté chaque minute, l'apprend dans la base de données. Un bail n'est jamais restauré sur une instance après un redémarrage : la prochaine requête bloquée le crée de nouveau.

- **Quand un bail est créé :** uniquement lorsque BunkerWeb a lui-même bloqué la requête à cause d'une décision `ban` de l'API locale, avec `SECURITY_MODE` réglé sur `block` et une décision qui n'a pas expiré. Les rejets AppSec, les politiques d'échec et les autres remédiations, comme un captcha ou un défi, ne créent jamais de bail.
- **Combien de temps il dure :** le plus court entre `CROWDSEC_BAN_REFRESH` et la durée restante de la plus longue décision de bannissement active, avec un minimum d'une seconde. Quand le bail se termine, la requête suivante est de nouveau vérifiée auprès de CrowdSec, et un nouveau bail est créé si une décision s'applique toujours.
- **Les bannissements explicites l'emportent :** un bail ne remplace jamais un bannissement actif ajouté à la main, depuis l'interface web, depuis l'API, par Bad behavior ou par un autre plugin, et un bannissement de l'un de ces types est signalé avant un bail pour la même IP.
- **Fraîcheur :** lorsqu'une décision est retirée directement dans CrowdSec (avec `cscli`, dans la Console, par une actualisation de liste ou par une allowlist), l'IP est autorisée à passer au bout d'au plus la somme de `CROWDSEC_BAN_REFRESH`, du délai du cache CrowdSec (`CROWDSEC_UPDATE_FREQUENCY` en mode flux, `CROWDSEC_CACHE_EXPIRATION` en mode direct) et, lorsque Redis est activé, d'au plus 30 secondes pour les copies locales des autres instances. En mode flux, aucun nouveau bail n'est créé tant que la dernière synchronisation réussie date de plus de deux fois `CROWDSEC_UPDATE_FREQUENCY`.
- **Emplacements exclus :** tout `CROWDSEC_EXCLUDE_LOCATION` sur un service désactive les bannissements CrowdSec pour ce service, car un bannissement bloquerait aussi les chemins exclus. CrowdSec continue d'y vérifier chaque requête. Il en va de même lorsque le plugin exclut son propre emplacement de défi.
- **Portée :** en mode multisite, un bail s'applique uniquement au service dont la requête a été bloquée ; en mode mono-site, il s'applique globalement. Le serveur par défaut n'interroge jamais CrowdSec, il ne crée donc jamais de bail.
- **Négociation TLS :** indiquez `crowdsec` dans `BANS_TLS_DROP_REASONS` pour fermer la connexion d'une IP qui détient un bail dès le début de la négociation TLS au lieu de servir la page 403 (voir [Rejeter les bannis dès la négociation TLS](#bans-tls-drop)).

**Débannissement et CrowdSec.** Retirer un bannissement CrowdSec supprime aussi les décisions CrowdSec qui le fondent, car l'IP serait sinon bannie de nouveau à la prochaine vérification. L'interface web, l'API et `bwcli unban` suivent le même parcours :

- Il exige les identifiants de gestion (`CROWDSEC_MANAGEMENT_LOGIN` et `CROWDSEC_MANAGEMENT_PASSWORD`) pour chaque connexion où se trouve une décision sélectionnée. Avec l'API, il exige aussi la permission `crowdsec_delete` sur chaque connexion concernée, en plus de `ban_delete`.
- Vous devez confirmer la liste des décisions (IP ou plage, type, origine et scénario) avant qu'une décision CrowdSec soit supprimée. `bwcli unban` prend `-confirm` pour cela : sans lui, la commande se contente d'afficher la liste et ne change rien, ni dans CrowdSec ni dans BunkerWeb. La commande ne fonctionne que sur un hôte qui a accès à la base de données, en général l'hôte du scheduler. Ailleurs, utilisez l'interface web ou l'API.
- Si la connexion qui a vu le blocage est hors service ou a disparu, le débannissement est refusé. Le bail expire de lui-même dans le délai de `CROWDSEC_BAN_REFRESH`.
- Les décisions sont supprimées en premier. BunkerWeb demande ensuite à chaque connexion qui dessert l'IP de l'actualiser, retire le bail de chaque instance et de Redis, puis révoque l'enregistrement en base de données en dernier. Si une décision ne peut pas être supprimée, les autres décisions sélectionnées sont tout de même supprimées, mais les étapes restantes sont ignorées et le bail est conservé. Le résultat est signalé comme partiel et liste les décisions supprimées et celles qui ont échoué. L'IP reste bloquée tant que les décisions en échec ne sont pas supprimées. Réessayer est sans danger : une décision déjà disparue compte comme supprimée.
- Si une instance est hors service pendant le retrait du bail, le résultat est signalé comme partiel, mais l'enregistrement en base de données est révoqué, et le retrait est rejoué sur cette instance, grâce à l'identifiant du bail, quand elle revient.
- Si le bail est renouvelé, ou remplacé par un bannissement explicite, pendant le débannissement, rien n'est retiré et le résultat est signalé comme modifié. Réessayez.
- Les décisions issues de l'API centrale ou de listes (origines `CAPI` et `lists`) peuvent revenir à la prochaine actualisation. Créez une allowlist CrowdSec pour une exception permanente.
- Retirer une décision de plage affecte toute la plage. Les baux déjà créés pour d'autres IP de cette plage restent jusqu'à la fin de leur durée, au plus `CROWDSEC_BAN_REFRESH`.
- Seul le bail est retiré. Un bannissement explicite sur la même IP, quelle que soit sa portée, est une ligne distincte : il reste, et il est débanni séparément.

**Limites acceptées.**

- Un bail est construit à partir de la décision telle qu'elle était au moment où la requête a été bloquée : une décision retirée dans la même seconde peut donc encore produire un bail. Il dure au plus `CROWDSEC_BAN_REFRESH`, et jamais plus longtemps que ce qu'il restait à la décision à ce moment-là.
- Lorsque les données d'identification d'un bail (instance, connexion, portée du service) dépassent 1024 caractères une fois stockées, aucun bail n'est créé et la requête est refusée comme auparavant. Les détails conservés avec un bail se limitent aux dix premières décisions et à 4096 caractères stockés ; les détails facultatifs sont supprimés en premier, jamais les données d'identification.
- Sans Redis, chaque instance crée et conserve son propre bail. La page Bannissements affiche une seule fois un bail appliqué par plusieurs instances, et un débannissement le retire de chacune d'elles.
- Les tuiles de statistiques de la page Bannissements comptent les bannissements stockés dans la base de données. Un bail de moins d'une minute apparaît dans le tableau, depuis les instances, avant d'y être compté.

### Étape&nbsp;1 – Préparer CrowdSec à ingérer les journaux BunkerWeb

=== "Docker"
    **Fichier d'acquisition**

    Vous devrez exécuter une instance de CrowdSec et la configurer pour analyser les journaux de BunkerWeb. Utilisez la valeur dédiée `bunkerweb` pour le paramètre `type` dans votre fichier d'acquisition (en supposant que les journaux de BunkerWeb sont stockés tels quels sans données supplémentaires) :

    ```yaml
    filenames:
      - /var/log/bunkerweb.log
    labels:
      type: bunkerweb
    ```

    Si la collection n'apparaît pas dans le conteneur CrowdSec, exécutez `docker exec -it <crowdsec-container> cscli hub update`, puis redémarrez ce conteneur (`docker restart <crowdsec-container>`) afin que les nouveaux artefacts soient disponibles. Remplacez `<crowdsec-container>` par le nom de votre conteneur CrowdSec.

    **Composant de sécurité applicative (*optionnel*)**

    CrowdSec fournit également un [Composant de sécurité applicative](https://docs.crowdsec.net/docs/appsec/intro?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) qui peut être utilisé pour protéger votre application contre les attaques. Si vous souhaitez l'utiliser, vous devez créer un autre fichier d'acquisition pour le composant AppSec :

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
      type: appsec
    listen_addr: 0.0.0.0:7422
    source: appsec
    ```

    `appsec_configs` (au pluriel) est une liste et s’ajoute : les configurations AppSec supplémentaires étendent `appsec-default` au lieu de le remplacer. La forme au singulier `appsec_config` n’accepte qu’un seul nom et ne peut pas être combinée avec la clé plurielle — utilisez la forme plurielle si vous comptez activer la détection de bots.

    **Syslog**

    Pour les intégrations basées sur des conteneurs, nous recommandons de rediriger les journaux du conteneur BunkerWeb vers un service syslog afin que CrowdSec puisse y accéder facilement. Voici un exemple de configuration pour syslog-ng qui stockera les journaux bruts provenant de BunkerWeb dans un fichier local `/var/log/bunkerweb.log` :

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

    Voici le modèle docker-compose que vous pouvez utiliser (n'oubliez pas de mettre à jour la clé du bouncer) :

    ```yaml
    x-bw-env: &bw-env
      # Nous utilisons une ancre pour éviter de répéter les mêmes paramètres pour les deux services
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Assurez-vous de définir la bonne plage IP pour que le planificateur puisse envoyer la configuration à l'instance
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      API_URL: "http://bw-api:8888"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # N'oubliez pas de définir un mot de passe plus fort pour la base de données

    services:
      bunkerweb:
        # C'est le nom qui sera utilisé pour identifier l'instance dans le planificateur
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Pour le support QUIC / HTTP3
        environment:
          <<: *bw-env # Nous utilisons l'ancre pour éviter de répéter les mêmes paramètres pour tous les services
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services
        logging:
          driver: syslog # Envoyer les journaux à syslog
          options:
            syslog-address: "udp://10.20.30.254:514" # L'adresse IP du service syslog

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Assurez-vous de définir le nom correct de l'instance
          SERVER_NAME: ""
          MULTISITE: "yes"
          USE_CROWDSEC: "yes"
          CROWDSEC_API: "http://crowdsec:8080" # C'est l'adresse de l'API du conteneur CrowdSec dans le même réseau
          CROWDSEC_APPSEC_URL: "http://crowdsec:7422" # Commentez si vous ne voulez pas utiliser le composant AppSec
          CROWDSEC_API_KEY: "s3cr3tb0unc3rk3y" # N'oubliez pas de définir une clé plus forte pour le bouncer
        volumes:
          - bw-storage:/data # Ceci est utilisé pour persister le cache et d'autres données comme les sauvegardes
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
        # noeviction et appendonly : un broker qui évince ou redémarre ne doit pas perdre les jobs en file.
        command: ["valkey-server", "--save", "", "--appendonly", "yes", "--maxmemory", "256mb", "--maxmemory-policy", "noeviction"]
        volumes:
          - bw-jobs-broker-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-db:
        image: mariadb:11
        # Nous définissons la taille maximale des paquets autorisés pour éviter les problèmes avec les grosses requêtes
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # N'oubliez pas de définir un mot de passe plus fort pour la base de données
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      crowdsec:
        image: crowdsecurity/crowdsec:v1.8.0 # Utilisez la dernière version mais épinglez toujours la version pour une meilleure stabilité/sécurité
        volumes:
          - cs-data:/var/lib/crowdsec/data # Pour persister les données de CrowdSec
          - bw-logs:/var/log:ro # Les journaux de BunkerWeb à analyser par CrowdSec
          - ./acquis.yaml:/etc/crowdsec/acquis.yaml # Le fichier d'acquisition pour les journaux de BunkerWeb
          - ./appsec.yaml:/etc/crowdsec/acquis.d/appsec.yaml # Commentez si vous ne voulez pas utiliser le composant AppSec
        environment:
          BOUNCER_KEY_bunkerweb: "s3cr3tb0unc3rk3y" # N'oubliez pas de définir une clé plus forte pour le bouncer
          COLLECTIONS: "bunkerity/bunkerweb crowdsecurity/appsec-virtual-patching crowdsecurity/appsec-generic-rules"
          #   COLLECTIONS: "bunkerity/bunkerweb" # Si vous ne voulez pas utiliser le composant AppSec, utilisez plutôt cette ligne
        networks:
          - bw-universe

      syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # Lier aux ports bas
          - NET_BROADCAST  # Envoyer des diffusions
          - NET_RAW  # Utiliser des sockets brutes
          - DAC_READ_SEARCH  # Lire les fichiers en contournant les autorisations
          - DAC_OVERRIDE  # Outrepasser les autorisations de fichiers
          - CHOWN  # Changer le propriétaire
          - SYSLOG  # Écrire dans les journaux système
        volumes:
          - bw-logs:/var/log/bunkerweb # C'est le volume utilisé pour stocker les journaux
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # C'est le fichier de configuration de syslog-ng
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
            - subnet: 10.20.30.0/24 # Assurez-vous de définir la bonne plage IP pour que le planificateur puisse envoyer la configuration à l'instance
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Linux"

    Vous devez installer CrowdSec et le configurer pour analyser les journaux de BunkerWeb. Suivez la [documentation officielle](https://doc.crowdsec.net/docs/getting_started/install_crowdsec?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios).

    Pour permettre à CrowdSec d'analyser les journaux de BunkerWeb, ajoutez les lignes suivantes à votre fichier d'acquisition situé à `/etc/crowdsec/acquis.yaml` :

    ```yaml
    filenames:
      - /var/log/bunkerweb/access.log
      - /var/log/bunkerweb/error.log
      - /var/log/bunkerweb/modsec_audit.log
    labels:
        type: bunkerweb
    ```

    Mettez à jour le hub CrowdSec et installez la collection BunkerWeb :

    ```shell
    sudo cscli hub update
    sudo cscli collections install bunkerity/bunkerweb
    ```

    Maintenant, ajoutez votre bouncer personnalisé à l'API CrowdSec en utilisant l'outil `cscli` :

    ```shell
    sudo cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6
    ```

    !!! warning "Clé API"
        Conservez la clé générée par la commande `cscli` ; vous en aurez besoin plus tard.

    Ensuite, redémarrez le service CrowdSec :

    ```shell
    sudo systemctl restart crowdsec
    ```

    **Composant de sécurité applicative (*optionnel*)**

    Si vous souhaitez utiliser le composant AppSec, vous devez créer un autre fichier d'acquisition pour celui-ci, situé à `/etc/crowdsec/acquis.d/appsec.yaml` :

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
        type: appsec
    listen_addr: 127.0.0.1:7422
    source: appsec
    ```

    Vous devrez également installer les collections du composant AppSec :

    ```shell
    sudo cscli collections install crowdsecurity/appsec-virtual-patching
    sudo cscli collections install crowdsecurity/appsec-generic-rules
    ```

    Enfin, redémarrez le service CrowdSec :

    ```shell
    sudo systemctl restart crowdsec
    ```

    **Paramètres**

    Configurez le plugin en ajoutant les paramètres suivants à votre fichier de configuration BunkerWeb :

    ```env
    USE_CROWDSEC=yes
    CROWDSEC_API=http://127.0.0.1:8080
    CROWDSEC_API_KEY=<La clé fournie par cscli>
    # Commentez si vous ne voulez pas utiliser le composant AppSec
    CROWDSEC_APPSEC_URL=http://127.0.0.1:7422
    ```

    Enfin, rechargez le service BunkerWeb :

    ```shell
    sudo systemctl reload bunkerweb
    ```

=== "All-in-one"

    L'image Docker BunkerWeb All-In-One (AIO) est livrée avec CrowdSec entièrement intégré. Vous n'avez pas besoin de configurer une instance CrowdSec séparée ou de configurer manuellement les fichiers d'acquisition pour les journaux de BunkerWeb lorsque vous utilisez l'agent CrowdSec interne.

    Référez-vous à la [documentation d'intégration de l'image All-In-One (AIO)](integrations.md#crowdsec-integration).

### Étape&nbsp;2 – Configurer les paramètres de BunkerWeb

Appliquez les variables d’environnement suivantes (ou leurs équivalents via le scheduler) pour permettre à votre instance BunkerWeb de communiquer avec l’API locale CrowdSec. Au minimum, `USE_CROWDSEC`, `CROWDSEC_API` et `CROWDSEC_API_KEY` avec une clé valide générée via `cscli bouncers add` sont nécessaires.

Les paramètres de connexion sont `multisite` : une valeur sans préfixe s’applique à tous les services, et un préfixe de nom de serveur la remplace pour ce service. `CROWDSEC_CACHE_SIZE` et `CROWDSEC_METADATA_CACHE_SIZE` sont `global` ; définissez-les sans préfixe de serveur.

| Paramètre                   | Valeur par défaut      | Contexte  | Multiple | Description                                                                                                                                    |
| --------------------------- | ---------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_CROWDSEC`              | `no`                   | multisite | no       | **Activer CrowdSec :** Mettre à `yes` pour activer le bouncer CrowdSec.                                                                        |
| `CROWDSEC_API`              | `http://crowdsec:8080` | multisite    | no       | **URL de l'API CrowdSec :** L'adresse du service de l'API locale de CrowdSec.                                                                  |
| `CROWDSEC_API_KEY`          |                        | multisite    | no       | **Clé API CrowdSec :** La clé API pour s'authentifier auprès de l'API CrowdSec, obtenue avec `cscli bouncers add`.                             |
| `CROWDSEC_API_SSL_VERIFY`           |                        | multisite | no       | **Vérification SSL de l'API CrowdSec :** Vérifie le certificat TLS de l'API locale CrowdSec lorsque `CROWDSEC_API` est une URL `https` (`yes` ou `no`). Laissez vide pour suivre `CROWDSEC_APPSEC_SSL_VERIFY`. Les requêtes de gestion (`CROWDSEC_MANAGEMENT_LOGIN`) le vérifient sauf si la valeur est `no`. Le certificat doit remonter à une autorité que BunkerWeb approuve.                                                                                                                                                                 |
| `CROWDSEC_API_TLS_AUTH`             | `no`                   | multisite | no       | **Authentification client TLS :** S'authentifie auprès de l'API locale avec un certificat client TLS (TLS mutuel) au lieu de la clé API. Nécessite un `CROWDSEC_API` en `https` ainsi que le certificat et la clé ci-dessous. AppSec utilise toujours la clé API.                                                                                                                                                                                 |
| `CROWDSEC_API_TLS_CERT_PRIORITY`    | `file`                 | multisite | no       | **Priorité du certificat client :** Source du certificat client et de sa clé : `file` (chemins) ou `data` (base64/PEM).                                                                                                                                                                                                                                                                                                                           |
| `CROWDSEC_API_TLS_CERT`             |                        | multisite | no       | **Chemin du certificat client :** Certificat client PEM présenté à l'API locale (priorité `file`, lisible par le scheduler, qui le met en cache et le distribue).                                                                                                                                                                                                                                                                                 |
| `CROWDSEC_API_TLS_CERT_DATA`        |                        | multisite | no       | **Données du certificat client :** Certificat client en base64 ou en PEM brut (priorité `data`).                                                                                                                                                                                                                                                                                                                                                  |
| `CROWDSEC_API_TLS_KEY`              |                        | multisite | no       | **Chemin de la clé client :** Clé privée PEM correspondant au certificat (priorité `file`, lisible par le scheduler). La clé ne doit pas être chiffrée.                                                                                                                                                                                                                                                                                           |
| `CROWDSEC_API_TLS_KEY_DATA`         |                        | multisite | no       | **Données de la clé client :** Clé privée cliente en base64 ou en PEM brut (priorité `data`).                                                                                                                                                                                                                                                                                                                                                     |
| `CROWDSEC_MODE`             | `live`                 | multisite    | no       | **Mode de fonctionnement :** Soit `live` (interroge l'API pour chaque requête) ou `stream` (met en cache périodiquement toutes les décisions). |
| `CROWDSEC_ENABLE_INTERNAL`  | `no`                   | multisite    | no       | **Trafic interne :** Mettre à `yes` pour vérifier le trafic interne par rapport aux décisions de CrowdSec.                                     |
| `CROWDSEC_REQUEST_TIMEOUT`  | `1s`                   | multisite | no       | **Délai d'attente de la requête :** Délai d'attente en millisecondes pour les requêtes HTTP vers l'API locale de CrowdSec en mode live. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en millisecondes. |
| `CROWDSEC_STREAM_REQUEST_TIMEOUT`   | `15s`                  | multisite | no       | **Délai d'attente des requêtes stream :** Délai d'attente des requêtes qui récupèrent les décisions auprès de l'API locale en mode stream. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre seul est en millisecondes.                                                                                                                                                                                                           |
| `CROWDSEC_EXCLUDE_LOCATION` |                        | multisite    | no       | **Emplacements exclus :** Liste d'emplacements (URI) séparés par des virgules à exclure des vérifications de CrowdSec.                         |
| `CROWDSEC_SCENARIOS_CONTAINING`     |                        | multisite | no       | **Scénarios contenant :** N'applique que les décisions dont le scénario contient l'une de ces sous-chaînes séparées par des virgules (ex. `http-,wordpress`). La correspondance est faite par l'API locale. Vide : toutes les décisions sont appliquées.                                                                                                                                                                                          |
| `CROWDSEC_SCENARIOS_NOT_CONTAINING` |                        | multisite | no       | **Scénarios ne contenant pas :** Ignore les décisions dont le scénario contient l'une de ces sous-chaînes séparées par des virgules (ex. `ssh-bf`). Vide : aucune n'est ignorée.                                                                                                                                                                                                                                                                  |
| `CROWDSEC_CACHE_SIZE`          | `100m`                 | global    | no       | **Taille du cache des décisions :** Mémoire partagée entre services ; deux instantanés en mode stream. Mégaoctets entiers positifs (`m`/`M`), minimum `1m`. Un redimensionnement vide la zone ; les décisions connues sont restaurées jusqu’à réconciliation. Les IP inconnues interrogent LAPI et sont autorisées en cas de panne.                                                                                                               |
| `CROWDSEC_METADATA_CACHE_SIZE` | `24m`                  | global    | no       | **Taille du cache des métadonnées :** Mémoire partagée distincte pour les métadonnées facultatives des rapports de tous les services. Nombre entier positif de mégaoctets (`m`/`M`), minimum `1m`. Le redimensionnement au rechargement efface ces métadonnées.                                                                                                                                                                                   |
| `CROWDSEC_CACHE_EXPIRATION` | `1s`                   | multisite | no       | **Expiration du cache :** Le temps d'expiration du cache en secondes pour les décisions IP en mode live. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `CROWDSEC_UPDATE_FREQUENCY` | `10s`                  | multisite | no       | **Fréquence de mise à jour :** À quelle fréquence (en secondes) récupérer les décisions nouvelles/expirées de l'API CrowdSec en mode stream. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `CROWDSEC_BAN_REFRESH` | `0`                    | multisite | no       | **Renouvellement des bannissements CrowdSec:** Transforme les blocages CrowdSec en bannissements BunkerWeb courts, renouvelés tant que la décision CrowdSec dure. La valeur est la durée maximale d'un bannissement avant de redemander à CrowdSec. 0 désactive la fonction. Un service avec `CROWDSEC_EXCLUDE_LOCATION` ne reçoit jamais de bannissement CrowdSec. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `CROWDSEC_USAGE_METRICS`            | `yes`                  | multisite | no       | **Métriques d'usage :** Envoie des métriques d'usage (requêtes vérifiées et bloquées, décisions actives, version du bouncer et système d'exploitation) à l'API CrowdSec toutes les 15 minutes, pour qu'elles apparaissent dans `cscli metrics`. Mettre à `no` pour ne rien envoyer.                                                                                                                                                               |

!!! info "Comment `CROWDSEC_EXCLUDE_LOCATION` compare"
    Chaque entrée séparée par une virgule exclut l’URI elle-même **et tout ce qui se trouve en dessous** : `/health` ignore `/health` et `/health/live`, mais pas `/healthcheck` — un séparateur est toujours exigé avant le reste du chemin. L’exclusion est totale : une requête exclue n’atteint ni la Local API ni le composant AppSec, n’excluez donc pas un chemin que vous voulez continuer à inspecter. En particulier, n’excluez jamais `/crowdsec-internal` : la détection de bots y sert les ressources de son défi et l’exclure le désactive silencieusement.

#### Paramètres du composant de sécurité applicative

| Paramètre                         | Valeur par défaut | Contexte | Multiple | Description                                                                                                                      |
| --------------------------------- | ----------------- | -------- | -------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_APPSEC_URL`             |                   | multisite   | no       | **URL AppSec :** L'URL du composant de sécurité applicative de CrowdSec. Laisser vide pour désactiver AppSec.                    |
| `CROWDSEC_APPSEC_FAILURE_ACTION`  | `passthrough`     | multisite   | no       | **Action en cas d'échec :** Action à entreprendre lorsque AppSec renvoie une erreur. Peut être `passthrough` ou `deny`.          |
| `CROWDSEC_APPSEC_CONNECT_TIMEOUT` | `100ms`           | multisite | no       | **Délai de connexion :** Le délai d'attente en millisecondes pour se connecter au composant AppSec. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en millisecondes. |
| `CROWDSEC_APPSEC_SEND_TIMEOUT`    | `100ms`           | multisite | no       | **Délai d'envoi :** Le délai d'attente en millisecondes pour envoyer des données au composant AppSec. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en millisecondes. |
| `CROWDSEC_APPSEC_PROCESS_TIMEOUT` | `500ms`           | multisite | no       | **Délai de traitement :** Le délai d'attente en millisecondes pour traiter la requête dans le composant AppSec. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en millisecondes. |
| `CROWDSEC_ALWAYS_SEND_TO_APPSEC`  | `no`              | multisite   | no       | **Toujours envoyer :** Mettre à `yes` pour toujours envoyer les requêtes à AppSec, même s'il y a une décision au niveau de l'IP. |
| `CROWDSEC_APPSEC_DROP_UNREADABLE_BODY` | `no`              | multisite | no       | **Rejeter un corps illisible :** Mettre à `yes` pour refuser une requête dont le corps ne peut pas être lu (gRPC, ou HTTP/2+ sans `Content-Length` avec lua-nginx-module 0.10.26) au lieu de l'envoyer à AppSec sans corps. |
| `CROWDSEC_APPSEC_SSL_VERIFY`      | `no`              | multisite   | no       | **Vérification SSL :** Mettre à `yes` pour vérifier le certificat SSL du composant AppSec.                                       |

!!! info "À propos des modes de fonctionnement"
    - Le **mode Live** interroge l'API CrowdSec pour chaque requête entrante, offrant une protection en temps réel au prix d'une latence plus élevée.
    - Le **mode Stream** télécharge un instantané initial, puis interroge les décisions nouvelles et supprimées pour actualiser son cache local, réduisant la latence avec un léger retard dans l'application des nouvelles décisions.

#### TLS mutuel et filtres de décisions

- **TLS vers l'API locale :** `CROWDSEC_API_SSL_VERIFY` vérifie le certificat d'un `CROWDSEC_API` en `https` auprès des autorités que BunkerWeb approuve. Vide par défaut, il suit `CROWDSEC_APPSEC_SSL_VERIFY` (défaut `no`). Les requêtes de gestion (`CROWDSEC_MANAGEMENT_LOGIN`) le vérifient sauf si la valeur est `no`. Mettez `yes` ou `no` pour décider pour l'API locale seule ; `no` convient à une API locale à certificat auto-signé.
- **Certificat client :** avec `CROWDSEC_API_TLS_AUTH=yes`, le bouncer présente un certificat client à l'API locale au lieu de la clé API. Fournissez le certificat et sa clé non chiffrée sous forme de fichiers lisibles par le scheduler (`CROWDSEC_API_TLS_CERT`, `CROWDSEC_API_TLS_KEY`) ou de données base64/PEM (`CROWDSEC_API_TLS_CERT_DATA`, `CROWDSEC_API_TLS_KEY_DATA`) ; `CROWDSEC_API_TLS_CERT_PRIORITY` choisit la paire utilisée. Le scheduler vérifie que les deux vont ensemble et les met en cache pour les instances. Si la paire est absente ou invalide, l'erreur est journalisée et les requêtes vers l'API locale de ce service échouent comme face à une API locale injoignable, tandis qu'AppSec continue de contrôler : il ne retombe jamais sur la clé API. Modifier un paramètre CrowdSec régénère la copie en cache. Le composant AppSec continue d'utiliser la clé API.
- **Filtres de scénarios :** `CROWDSEC_SCENARIOS_CONTAINING` et `CROWDSEC_SCENARIOS_NOT_CONTAINING` limitent les décisions récupérées (mode stream) ou demandées (mode live) à celles dont le scénario contient, ou ne contient pas, l'une des sous-chaînes séparées par des virgules. Les deux sont vides par défaut : toutes les décisions sont appliquées. La Local API conserve une position de stream par clé et par adresse : des services qui partagent une clé mais utilisent des filtres différents téléchargent toutes les décisions à chaque synchronisation. Donnez à chaque jeu de filtres sa propre `CROWDSEC_API_KEY` pour garder des synchronisations incrémentales.

#### Points de terminaison par service

Comme les points de terminaison sont `multisite`, des services sur la même instance peuvent utiliser des composants CrowdSec différents, ou seulement certains d'entre eux. Les deux fonctionnalités sont indépendantes :

- Les **recherches de décisions** sont actives quand `CROWDSEC_API` est défini. Mettez-le à une chaîne vide pour qu'un service ignore entièrement la Local API.
- L'**inspection AppSec** est active quand `CROWDSEC_APPSEC_URL` est défini. Mettez-le à une chaîne vide pour qu'un service ignore l'inspection approfondie des requêtes.

Un service avec `USE_CROWDSEC` à `yes` et les deux URL vides ne vérifie rien, et l'instance journalise qu'aucun des deux points de terminaison n'est défini.

!!! warning "Un seul cache de décisions par instance"
    Les décisions mises en cache vivent dans une unique zone de mémoire partagée pour toute l'instance, indexée par la Local API dont elles proviennent. Les services pointant vers la même `CROWDSEC_API` réutilisent les décisions mises en cache les uns des autres, ce qui garde la recherche peu coûteuse. Les services pointant vers des Local API différentes ne voient jamais les décisions les uns des autres. Le dimensionnement de cette zone se fait à l'échelle de l'instance, donc une flotte avec de nombreuses Local API distinctes et de grandes listes de décisions partage un seul budget.

!!! info "Une clé de bouncer par Local API"
    `CROWDSEC_API_KEY` est résolue par service comme tout autre paramètre. Quand des services ciblent des Local API différentes, donnez à chacun la clé enregistrée avec `cscli bouncers add` sur son propre hôte CrowdSec, sinon les recherches sont rejetées comme non authentifiées.

### Détection de bots (CrowdSec 1.8+)

CrowdSec 1.8 ajoute la détection de bots au composant AppSec. Plutôt que de bannir directement un client suspect, le composant AppSec peut répondre par un **défi** : une page autonome qui prend l’empreinte du navigateur et lui fait résoudre une preuve de travail, dont le résultat est ensuite noté côté CrowdSec. BunkerWeb sert cette page exactement telle que CrowdSec l’a produite — même statut, mêmes en-têtes, même cookie, sur l’URI d’origine — et ne transmet jamais la requête à votre application. Un client qui échoue reste refusé par la page de bannissement propre à BunkerWeb : l’expérience de blocage ne change donc pas.

La détection de bots **n’est pas activée par défaut** : le bouncer relaie un défi dès que le moteur en émet un, mais le moteur n’en émet un qu’une fois la collection installée et sa configuration chargée.

**L’activer sur un moteur CrowdSec autonome**

```shell
cscli collections install crowdsecurity/appsec-bot-challenge
```

Ajoutez ensuite les configurations installées au fichier d’acquisition AppSec, à côté d’`appsec-default` :

```yaml
appsec_configs:
  - crowdsecurity/appsec-default
  - crowdsecurity/appsec-bot-*
labels:
  type: appsec
listen_addr: 0.0.0.0:7422
source: appsec
```

Redémarrez CrowdSec, puis confirmez les rejets avec `cscli alerts list --kind bot-detection`.

Trois lots prêts à l’emploi fixent le seuil de rejet : `crowdsecurity/appsec-bot-challenge` rejette à partir d’un score de 75, `crowdsecurity/appsec-bot-challenge-strict` à partir de 45 et `crowdsecurity/appsec-bot-challenge-permissive` à partir de 100. Installez celui que vous voulez : ce sont des alternatives, pas des couches.

**L’activer sur l’image All-In-One**

Définissez `CROWDSEC_EXTRA_COLLECTIONS` sur le conteneur et redémarrez-le ; le point d’entrée installe la collection et ajoute ses configurations au fichier d’acquisition AppSec à votre place :

```shell
docker run -d --name bunkerweb-aio \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_APPSEC_URL=http://127.0.0.1:7422 \
  -e CROWDSEC_EXTRA_COLLECTIONS="crowdsecurity/appsec-bot-challenge" \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

L'entrypoint dérive également un `master_secret` stable lors de la première activation de la détection de bots et le conserve sous `/var/lib/bunkerweb`. Sans cette persistance, CrowdSec génère un secret à chaque redémarrage et invalide les cookies des défis en cours. Montez un volume persistant sur `/data` pour conserver ce secret et l'identité de l'instance lors d'une recréation.

!!! warning "Les clients défiés ont besoin de JavaScript et des cookies"
    La page du défi exécute un script et enregistre son résultat dans un cookie. Tout client légitime qui n’a ni l’un ni l’autre — consommateurs d’API, sondes de supervision, lecteurs de flux, la plupart des outils en ligne de commande — ne peut pas le résoudre et sera défié en boucle. Excluez-les ou autorisez-les **côté CrowdSec** (le lot fournit des exclusions pour les moteurs de recherche, la supervision, les flux, les fichiers statiques et les chemins d’API), et non avec `CROWDSEC_EXCLUDE_LOCATION`, qui coupe toute vérification CrowdSec sur ce chemin et pas seulement le défi.

!!! warning "L’hôte CrowdSec a besoin de mémoire exécutable"
    Le défi est obfusqué côté serveur par un runtime WebAssembly que CrowdSec n’exécute qu’en mode compilateur — il n’existe pas de repli interprété. L’**hôte qui fait tourner CrowdSec** a donc besoin de SSE4.1 sur amd64 (arm64 n’a pas cette exigence) et d’un noyau autorisant une zone mémoire inscriptible à devenir exécutable. Sur un hôte durci en W^X, ou sous une politique seccomp ou SELinux restrictive, CrowdSec journalise `failed to create wasm runtime in compiler mode` ou `the kernel likely denied an executable memory mapping` au démarrage et la détection de bots reste inactive. C’est une exigence de l’hôte du moteur, pas des navigateurs de vos visiteurs.

!!! tip "Conservez la Content-Security-Policy de la page de défi"
    CrowdSec attache toujours une Content-Security-Policy à la page de défi, et la page en a besoin pour s’exécuter. BunkerWeb la conserve parce que `Content-Security-Policy` figure dans la valeur par défaut de `KEEP_UPSTREAM_HEADERS`. Deux réglages contournent cette liste et casseraient le défi : un `CUSTOM_HEADER` qui définit lui-même `Content-Security-Policy`, et son inscription dans `REMOVE_HEADERS`. Si vous utilisez l’un des deux, l’instance journalise un avertissement au démarrage en nommant le réglage.

**Lire le verdict de CrowdSec dans la page Rapports**

Chaque remédiation CrowdSec est enregistrée comme un rapport, et le rapport nomme désormais le verdict au lieu de se contenter de `crowdsec`. La page **Rapports** le lit comme une phrase — *CrowdSec AppSec: bot-detection challenge*, *CrowdSec LAPI: request blocked (scenario: crowdsecurity/http-probing)* — et le détail du rapport conserve dessous les champs bruts : `source` (`appsec` ou `lapi`), `action` (`ban`, `captcha` ou `challenge`), `http_status` (le statut que la remédiation a *déclaré*, pas toujours celui qui est servi : un ban LAPI n’en porte aucun, et un ban AppSec déclare 403 alors que BunkerWeb répond avec `DENY_HTTP_STATUS`), ainsi que `scenario`, `origin` et `duration` lorsque la décision vient de l’API locale.

Un défi servi répond avec un 200 et non avec un code de blocage, et le filtre des rapports conserve les lignes 4xx, `detect` et stream : sur son seul statut, le défi serait donc écarté. Le filtre conserve désormais une remédiation CrowdSec sur son **motif**, quel que soit le statut sur lequel elle s’est terminée, si bien que le défi est affiché. Avec `SECURITY_MODE=detect`, rien n’est servi et le verdict nomme la remédiation qui *aurait* été appliquée, invisible autrement : les lignes d’alerte du bouncer ne sont émises que sur les chemins qui produisent une réponse.

!!! info "Le scénario n’est présent que sur une décision fraîche"
    Une décision de l’API locale ne transporte son scénario que lors d’une requête en direct. Une fois la remédiation mise en cache, le cache ne conserve que la remédiation, si bien que les requêtes suivantes du même client rapportent l’action sans scénario. Les verdicts AppSec n’en portent jamais : ils ne proviennent pas d’une décision.

### Remédiation captcha (rendue par l’antibot de BunkerWeb)

Une décision CrowdSec de type `captcha` veut dire *prouve que tu es humain*, pas *va-t’en*. BunkerWeb y répond avec son **propre challenge antibot** plutôt qu’avec la page captcha de CrowdSec : une seule apparence pour tous les challenges servis par votre site, pas de second jeu de clés captcha à gérer, et les fournisseurs que CrowdSec ne propose pas — `javascript`, `cookie`, `mcaptcha`, `capjs` — deviennent disponibles pour une décision CrowdSec aussi.

| Paramètre                   | Défaut    | Contexte  | Multiple | Description                                                                                                                            |
| --------------------------- | --------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_CAPTCHA_PROVIDER` | `captcha` | multisite | non      | **Challenge captcha :** quel challenge antibot afficher lorsque CrowdSec demande un captcha. Mettre `no` pour ignorer les décisions captcha. |

Il accepte les mêmes valeurs que `USE_ANTIBOT` : `cookie`, `javascript`, `captcha`, `recaptcha`, `hcaptcha`, `turnstile`, `mcaptcha`, `capjs`. Les fournisseurs tiers lisent leurs clés dans les réglages `ANTIBOT_*` de l’antibot : il n’y a rien à configurer deux fois.

!!! warning "L’antibot doit être activé sur le service"
    La page de challenge n’existe que sur un service dont `USE_ANTIBOT` vaut autre chose que `no` (ou qui a une règle de challenge de workflow). Sur un service sans cela, une décision `captcha` est **bannie** au lieu d’être challengée, et l’instance journalise une ligne nommant les deux réglages. `USE_ANTIBOT: "cookie"` est la façon la moins coûteuse de l’activer : un visiteur ordinaire passe en un aller-retour, tandis qu’un client signalé par CrowdSec se voit présenter le challenge de `CROWDSEC_CAPTCHA_PROVIDER`.

!!! warning "Cela change le comportement lors de la mise à jour"
    Jusqu’ici BunkerWeb ne réagissait qu’aux décisions `ban` : une décision `captcha` de votre Local API n’était jamais récupérée et n’avait aucun effet. Elle est désormais récupérée, mise en cache et honorée, et rend le challenge décrit ci-dessus. Pour conserver le comportement précédent, mettez `CROWDSEC_CAPTCHA_PROVIDER: "no"` : les décisions captcha sont alors ignorées exactement comme avant. Notez que le filtre élargi est `BOUNCING_ON_TYPE=all` et non un couple `ban`+`captcha` — le bouncer n’accepte qu’une seule valeur —, si bien qu’une décision de **tout autre** type émis par vos profils CrowdSec est désormais honorée elle aussi et, inconnue du bouncer, appliquée comme un bannissement. Et l’option de retrait ne rétablit le comportement précédent **complètement que si tous les services partageant la même Local API CrowdSec la positionnent** : le cache de décisions est partitionné par Local API, pas par service (`cache_partition.lua`), si bien qu’un service voisin resté au défaut met la décision captcha en cache et que le service qui se retire la relit et bannit dessus.

!!! tip "`cookie` ne prouve rien ici"
    Le fournisseur `cookie` se résout tout seul, sans rien demander au visiteur. C’est une valeur peu coûteuse et sensée pour `USE_ANTIBOT`, mais en tant que `CROWDSEC_CAPTCHA_PROVIDER` il coûte deux redirections et accorde un laissez-passer valable toute la session face à une décision qui veut dire *prouve que tu es humain*. Préférez `captcha`, `javascript` ou `capjs`.

!!! info "CrowdSec n’apprend jamais que le captcha a été résolu"
    Le challenge est résolu face à BunkerWeb, pas face au moteur : `cscli metrics` ne compte donc aucun captcha, `CAPTCHA_EXPIRATION` ne s’applique pas, et un autre bouncer sur la même Local API continuera de challenger le même client. Ce qui retient la réponse, c’est la session BunkerWeb du visiteur : une fois résolu, ce navigateur n’est plus challengé pendant toute la durée de sa session — y compris si une **nouvelle** décision captcha arrive entre-temps pour la même adresse. Tout client sans cette session (un autre navigateur, un autre appareil, un stockage de cookies vidé) est challengé normalement.

### Confier le verdict à un workflow de sécurité

Un verdict CrowdSec peut être traité par vos propres **workflows de sécurité** plutôt que par la remédiation de CrowdSec : une règle portant une condition *verdict CrowdSec* peut défier, rediriger ou bloquer une requête signalée selon vos propres termes.

| Paramètre                     | Défaut | Contexte  | Multiple | Description                                                                                                                    |
| ----------------------------- | ------ | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_DEFER_TO_WORKFLOWS` | `no`   | multisite | non      | **Laisser les workflows de sécurité décider :** confier le verdict aux workflows attachés à ce service au lieu de l'appliquer ici. |

La condition lit deux faits : la **source** du verdict (`appsec` ou `lapi`) et la **remédiation** demandée par CrowdSec (`ban` ou `captcha` ; un `challenge` est servi par CrowdSec lui-même avant l'exécution des workflows, il n'est donc pas proposé). Une requête que CrowdSec n'a pas jugée laisse la condition indécise, ce qui ne correspond jamais ; une requête que CrowdSec a jugée sans rien lui reprocher la rend fausse.

!!! warning "Rien n'est ouvert par défaut"
    Avec `no` — la valeur par défaut — CrowdSec applique son verdict lui-même, exactement comme avant. Avec `yes`, le verdict est appliqué tel quel dès qu'aucune règle de workflow ne correspond, et l'instance journalise une ligne nommant les deux paramètres lorsque le service n'a aucun workflow attaché.

!!! info "Trois réponses viennent toujours de BunkerWeb pendant que le verdict attend"
    Le préflight CORS (`204`), `/robots.txt` et `/security.txt` sont générés par BunkerWeb avant l'exécution des workflows : un client signalé peut donc encore les recevoir. Aucune n'atteint votre application, et toute requête qui l'atteindrait passe d'abord par l'échelle de workflows.

### Exemples de configurations

=== "Configuration de base"

    C'est une configuration simple pour lorsque CrowdSec s'exécute sur le même hôte :

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "live"
    ```

=== "Configuration avancée avec AppSec"

    Une configuration plus complète incluant le composant de sécurité applicative :

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "stream"
    CROWDSEC_UPDATE_FREQUENCY: "30"
    CROWDSEC_EXCLUDE_LOCATION: "/health,/metrics"

    # Configuration AppSec
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_APPSEC_FAILURE_ACTION: "deny"
    CROWDSEC_ALWAYS_SEND_TO_APPSEC: "yes"
    CROWDSEC_APPSEC_SSL_VERIFY: "yes"
    ```

=== "Configuration par service"

    AppSec sur chaque service public, recherches de décisions sur un sous-ensemble seulement, et un service entièrement exclu. Les valeurs sans préfixe forment la base commune à toute la flotte, et chaque service ne surcharge que ce qui diffère :

    ```yaml
    MULTISITE: "yes"
    SERVER_NAME: "app1.example.com app2.example.com intranet.example.com"

    # Base pour chaque service
    USE_CROWDSEC: "yes"
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_API: "" # Pas de recherche de décision sauf si un service la demande
    CROWDSEC_API_KEY: ""

    # app1 ajoute la recherche de décision via la Local API en plus d'AppSec
    app1.example.com_CROWDSEC_API: "http://crowdsec:8080"
    app1.example.com_CROWDSEC_API_KEY: "your-api-key-here"

    # app2 ne garde qu'AppSec, en héritant de la base CROWDSEC_API vide

    # intranet n'est pas vérifié du tout
    intranet.example.com_USE_CROWDSEC: "no"
    ```

    Un service peut aussi pointer vers un hôte CrowdSec complètement différent, avec sa propre clé de bouncer :

    ```yaml
    app2.example.com_CROWDSEC_API: "http://crowdsec-dmz:8080"
    app2.example.com_CROWDSEC_API_KEY: "dmz-bouncer-key"
    app2.example.com_CROWDSEC_APPSEC_URL: "http://crowdsec-dmz:7422"
    ```

### Étape&nbsp;3 – Valider l’intégration

- Dans les journaux du planificateur, recherchez les entrées `CrowdSec configuration successfully generated` et `CrowdSec bouncer denied request` afin de vérifier que le plugin est actif.
- Côté CrowdSec, surveillez `cscli metrics show` ou la console CrowdSec pour vous assurer que les décisions BunkerWeb apparaissent comme prévu.
- Dans l’interface BunkerWeb, ouvrez la page du plugin CrowdSec pour voir l’état de l’intégration.

## Custom Pages <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#custom-pages-pro).

Prise en charge STREAM :x:

Tweak BunkerWeb error/antibot/default/maintenance pages with custom HTML.

| Paramètre                        | Valeur par défaut | Contexte  | Multiple | Description                                                                                                        |
| -------------------------------- | ----------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------ |
| `CUSTOM_MAINTENANCE_PAGE`        |                   | multisite | non      | Full path of the custom Maintenance plugin page (must be readable by the scheduler) (Can be a lua template).       |
| `CUSTOM_ERROR_PAGE`              |                   | multisite | non      | Full path of the custom error page (must be readable by the scheduler) (Can be a lua template).                    |
| `CUSTOM_DEFAULT_SERVER_PAGE`     |                   | global    | non      | Full path of the custom default server page (must be readable by the scheduler) (Can be a lua template).           |
| `CUSTOM_ANTIBOT_CAPTCHA_PAGE`    |                   | multisite | non      | Full path of the custom antibot captcha page (must be readable by the scheduler) (Can be a lua template).          |
| `CUSTOM_ANTIBOT_JAVASCRIPT_PAGE` |                   | multisite | non      | Full path of the custom antibot javascript check page (must be readable by the scheduler) (Can be a lua template). |
| `CUSTOM_ANTIBOT_RECAPTCHA_PAGE`  |                   | multisite | non      | Full path of the custom antibot recaptcha page (must be readable by the scheduler) (Can be a lua template).        |
| `CUSTOM_ANTIBOT_HCAPTCHA_PAGE`   |                   | multisite | non      | Full path of the custom antibot hcaptcha page (must be readable by the scheduler) (Can be a lua template).         |
| `CUSTOM_ANTIBOT_TURNSTILE_PAGE`  |                   | multisite | non      | Full path of the custom antibot turnstile page (must be readable by the scheduler) (Can be a lua template).        |
| `CUSTOM_ANTIBOT_MCAPTCHA_PAGE`   |                   | multisite | non      | Full path of the custom antibot mcaptcha page (must be readable by the scheduler) (Can be a lua template).         |
| `CUSTOM_ANTIBOT_CAPJS_PAGE`      |                   | multisite | non      | Full path of the custom antibot Cap.js page (must be readable by the scheduler) (Can be a lua template).           |

## Custom SSL certificate

Prise en charge STREAM :white_check_mark:

Le plugin Certificat SSL personnalisé permet d’utiliser vos propres certificats SSL/TLS avec BunkerWeb, au lieu de ceux générés automatiquement. Utile si vous possédez déjà des certificats d’une AC de confiance, avez des besoins spécifiques ou centralisez la gestion des certificats.

Comment ça marche :

1. Vous fournissez le certificat et la clé privée (chemins de fichiers ou données en base64/PEM).
2. BunkerWeb valide le format et l’utilisabilité des fichiers.
3. Lors d’une connexion sécurisée, BunkerWeb sert votre certificat personnalisé.
4. La validité est surveillée et des alertes sont émises avant expiration.
5. Vous gardez le contrôle total sur le cycle de vie des certificats.

!!! info "Surveillance automatique"
    Avec le paramètre `USE_CUSTOM_SSL` défini à `yes`, BunkerWeb surveille le certificat `CUSTOM_SSL_CERT`, détecte les changements et les envoie à vos instances, qui [les appliquent sans recharger NGINX](concepts.md#applying-a-change).

### Comment l’utiliser

1. Activer : mettez le paramètre `USE_CUSTOM_SSL` à `yes`.
2. Méthode : fichiers vs données, priorité via `CUSTOM_SSL_CERT_PRIORITY`.
3. Fichiers : fournissez les chemins du certificat et de la clé privée.
4. Données : fournissez les chaînes base64 ou PEM en clair.
5. Laisser BunkerWeb faire le reste : une fois configuré, vos certificats personnalisés sont utilisés automatiquement pour les connexions HTTPS.

!!! tip "Mode stream"
    En mode stream, configurez `LISTEN_STREAM_PORT_SSL` pour le port SSL/TLS.

### Paramètres

| Paramètre                  | Défaut | Contexte  | Multiple | Description                                                   |
| -------------------------- | ------ | --------- | -------- | ------------------------------------------------------------- |
| `USE_CUSTOM_SSL`           | `no`   | multisite | non      | Activer l’usage d’un certificat personnalisé.                 |
| `CUSTOM_SSL_CERT_PRIORITY` | `file` | multisite | non      | Priorité des sources : `file` (fichiers) ou `data` (données). |
| `CUSTOM_SSL_CERT`          |        | multisite | non      | Chemin complet vers le certificat (ou bundle).                |
| `CUSTOM_SSL_KEY`           |        | multisite | non      | Chemin complet vers la clé privée.                            |
| `CUSTOM_SSL_CERT_DATA`     |        | multisite | non      | Données du certificat (base64 ou PEM en clair).               |
| `CUSTOM_SSL_KEY_DATA`      |        | multisite | non      | Données de la clé privée (base64 ou PEM en clair).            |

### Certificat du serveur par défaut

Le **serveur par défaut** est le bloc qui répond aux requêtes ne correspondant à aucun service configuré : un SNI inconnu, une connexion à une adresse IP brute, un `Host` que personne ne sert. Le seul certificat qu'il pouvait présenter était l'auto-signé interne généré par BunkerWeb au démarrage — c'est pourquoi un navigateur atteignant un nom d'hôte inconnu sur votre instance voit un avertissement de non-correspondance de nom.

Ces quatre réglages globaux le remplacent. Laissez-les vides pour conserver le certificat interne. Ses autres réglages — TLS, en-têtes, pages d'erreur — se modifient sur le service réservé `default-server`, voir [Configuration du serveur par défaut](#miscellaneous).

| Paramètre                      | Défaut | Contexte | Multiple | Description                                                                                                                          |
| :------------------------------ | :----- | :------- | :------- | :-------------------------------------------------------------------------------------------------------------------------------------- |
| `DEFAULT_SERVER_SSL_CERT`      |        | global   | non      | Chemin complet vers le certificat (ou bundle) servi pour les requêtes ne correspondant à aucun service configuré. Servi uniquement là où existe un bloc de serveur par défaut : mode multisite (`MULTISITE=yes`), ou `DISABLE_DEFAULT_SERVER=yes` en mono-site. |
| `DEFAULT_SERVER_SSL_KEY`       |        | global   | non      | Chemin complet vers la clé privée correspondante.                                                                                    |
| `DEFAULT_SERVER_SSL_CERT_DATA` |        | global   | non      | Le même certificat en base64 ou PEM en clair. Utilisé uniquement quand le réglage de chemin est vide. Servi uniquement là où existe un bloc de serveur par défaut : mode multisite (`MULTISITE=yes`), ou `DISABLE_DEFAULT_SERVER=yes` en mono-site. |
| `DEFAULT_SERVER_SSL_KEY_DATA`  |        | global   | non      | La même clé privée en base64 ou PEM en clair. Utilisée uniquement quand le réglage de chemin est vide.                              |

La surcharge est consultée **en dernier**, et uniquement à l'intérieur du serveur par défaut : un service qui résout son propre certificat — via l'inventaire des certificats, `USE_CUSTOM_SSL`, Let's Encrypt ou le fournisseur auto-signé — le conserve toujours.

!!! warning "Un certificat couvrant l'un de vos services est refusé"
    Le serveur par défaut répond à *n'importe quel* nom d'hôte. Si son certificat couvrait aussi `www.example.com`, un client pourrait ouvrir une connexion avec un SNI inconnu, recevoir ce certificat, puis réutiliser la même connexion pour `Host: www.example.com` — un certificat que ce service n'a jamais autorisé, désormais utilisable pour lui (coalescence de connexions HTTP/2). Le job `custom-cert` refuse donc un certificat dont les SAN ou le Common Name couvrent un nom d'hôte d'un service configuré, jokers inclus, et journalise le nom d'hôte pour lequel il l'a refusé. Utilisez un certificat ne couvrant aucun nom d'hôte de service configuré, ou attachez-le au service via `USE_CUSTOM_SSL` à la place.

!!! info "Un refus ne retire jamais ce qui est déjà servi"
    Un matériel invalide, une paire non concordante et un nom d'hôte couvert font tous échouer le job bruyamment et laissent en place le certificat précédemment servi, plutôt que de laisser le serveur par défaut sans rien. L'expiration ne fait qu'avertir, pour la même raison. Vider les deux réglages retire la surcharge et restaure le certificat interne.

!!! tip "Sans effet quand le SNI strict est actif"
    Avec `DISABLE_DEFAULT_SERVER_STRICT_SNI` à `yes`, un SNI inconnu est fermé pendant la négociation TLS, avant même le choix d'un certificat — la surcharge n'est donc jamais atteinte. Laissez-le désactivé si vous voulez que les noms d'hôte inconnus reçoivent votre propre certificat.

!!! warning "Sécurité"
    Protégez la clé privée (droits adaptés, lisible par le scheduler BunkerWeb uniquement).

!!! tip "Format"
    Les certificats doivent être au format PEM. Convertissez si nécessaire.

!!! info "Chaînes de certification"
    Si une chaîne intermédiaire est nécessaire, fournissez le bundle complet dans l’ordre (certificat puis intermédiaires).

### Exemples

=== "Fichiers"

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "file"
    CUSTOM_SSL_CERT: "/path/to/your/certificate.pem"
    CUSTOM_SSL_KEY: "/path/to/your/private-key.pem"
    ```

=== "Données base64"

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "data"
    CUSTOM_SSL_CERT_DATA: "LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSUR..."
    CUSTOM_SSL_KEY_DATA: "LS0tLS1CRUdJTiBQUklWQVRFIEtFWS0tLS0tCk1JSEV..."
    ```

=== "PEM en clair"

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "data"
    CUSTOM_SSL_CERT_DATA: |
    -----BEGIN CERTIFICATE-----
    MIIDdzCCAl+gAwIBAgIUJH...certificate content...AAAA
    -----END CERTIFICATE-----
    CUSTOM_SSL_KEY_DATA: |
    -----BEGIN PRIVATE KEY-----
    MIIEvQIBADAN...key content...AAAA
    -----END PRIVATE KEY-----
    ```

=== "Fallback"

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "file"
    CUSTOM_SSL_CERT: "/path/to/your/certificate.pem"
    CUSTOM_SSL_KEY: "/path/to/your/private-key.pem"
    CUSTOM_SSL_CERT_DATA: "LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSUR..."
    CUSTOM_SSL_KEY_DATA: "LS0tLS1CRUdJTiBQUklWQVRFIEtFWS0tLS0tCk1JSEV..."
    ```

## Database

Prise en charge STREAM :white_check_mark:

Le plugin Base de données fournit une intégration robuste pour BunkerWeb en permettant le stockage centralisé et la gestion des données de configuration, des journaux et d'autres informations essentielles.

Ce composant cœur prend en charge plusieurs moteurs : SQLite, PostgreSQL, MySQL/MariaDB et Oracle, afin de choisir la solution la mieux adaptée à votre environnement et à vos besoins.

Comment ça marche :

1. BunkerWeb se connecte à la base configurée via une URI au format SQLAlchemy.
2. Les données de configuration critiques, les informations d'exécution et les journaux des jobs sont stockés de manière sécurisée en base.
3. Des tâches de maintenance automatiques optimisent la base en gérant la croissance et en purgeant les enregistrements excédentaires.
4. Pour la haute disponibilité, vous pouvez configurer une URI en lecture seule servant de bascule et/ou pour délester les lectures.
5. Les opérations base de données sont journalisées selon le niveau de log spécifié, offrant la visibilité adaptée.

### Comment l'utiliser

Étapes pour configurer la base de données :

1. Choisir un moteur : SQLite (par défaut), PostgreSQL, MySQL/MariaDB ou Oracle.
2. Configurer l'URI : renseignez `DATABASE_URI` (format SQLAlchemy) pour la base principale.
3. Optionnel : `DATABASE_URI_READONLY` pour les opérations en lecture seule ou en secours.

### Paramètres

| Paramètre                         | Défaut                                    | Contexte | Multiple | Description                                                                                                                                                                    |
| --------------------------------- | ----------------------------------------- | -------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `DATABASE_URI`                    | `sqlite:////var/lib/bunkerweb/db.sqlite3` | global   | non      | URI principale de connexion (format SQLAlchemy).                                                                                                                               |
| `DATABASE_URI_READONLY`           |                                           | global   | non      | URI optionnelle en lecture seule (offload/HA).                                                                                                                                 |
| `DATABASE_LOG_LEVEL`              | `warning`                                 | global   | non      | Niveau de verbosité des logs DB : `debug`, `info`, `warn`, `warning`, `error`.                                                                                                 |
| `DATABASE_MAX_JOBS_RUNS`          | `10000`                                   | global   | non      | Nombre max d'entrées de runs de jobs conservées avant purge automatique.                                                                                                       |
| `DATABASE_MAX_SESSION_AGE_DAYS`   | `14d`                                     | global   | non      | Durée max de conservation des sessions UI (en jours) avant purge automatique. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en jours.     |
| `DATABASE_POOL_SIZE`              | `40`                                      | global   | non      | **Taille du pool :** Nombre de connexions maintenues dans le pool de connexions.                                                                                               |
| `DATABASE_POOL_MAX_OVERFLOW`      | `20`                                      | global   | non      | **Dépassement max du pool :** Nombre max de connexions supplémentaires au-delà de la taille du pool. `-1` pour illimité.                                                       |
| `DATABASE_POOL_TIMEOUT`           | `5s`                                      | global   | non      | **Délai d'attente du pool :** Nombre de secondes d'attente avant d'abandonner l'obtention d'une connexion du pool. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `DATABASE_POOL_RECYCLE`           | `30m`                                     | global   | non      | **Recyclage du pool :** Nombre de secondes avant le recyclage automatique d'une connexion. `-1` pour désactiver. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `DATABASE_POOL_PRE_PING`          | `yes`                                     | global   | non      | **Pré-ping du pool :** Tester la vivacité des connexions à chaque extraction du pool.                                                                                          |
| `DATABASE_POOL_RESET_ON_RETURN`   |                                           | global   | non      | **Réinitialisation au retour :** Comment les connexions sont réinitialisées au retour dans le pool. Vide = auto (`none` pour MySQL/MariaDB, `rollback` sinon). Options : `rollback`, `commit`, `none`. |
| `DATABASE_RETRY_TIMEOUT`          | `1m`                                      | global   | non      | **Délai de reconnexion :** Nombre max de secondes d'attente de disponibilité de la base au démarrage. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `DATABASE_CONNECT_TIMEOUT` | `10s` | global   | non      | **Délai de connexion :** Durée maximale d'attente à l'ouverture d'une connexion vers un serveur MySQL, MariaDB ou PostgreSQL. Il doit être supérieur à `0` : les pilotes ne peuvent pas s'en passer, et `0` revient à la valeur par défaut avec un avertissement. Un délai défini dans la query string de `DATABASE_URI` est prioritaire. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre seul est en secondes. |
| `DATABASE_READ_TIMEOUT` | `5m` | global   | non      | **Délai de lecture :** Durée maximale d'attente d'une réponse (ou de l'acceptation de données) d'un serveur MySQL ou MariaDB avant l'échec de l'appel, pour qu'un pair disparu ne bloque pas indéfiniment. PostgreSQL s'appuie sur les keepalives TCP. `0` le désactive. Un délai défini dans la query string de `DATABASE_URI` est prioritaire. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre seul est en secondes. |
| `DATABASE_REQUEST_RETRY_ATTEMPTS` | `2`                                       | global   | non      | **Tentatives de réessai :** Nombre de tentatives en cas d'erreurs transitoires lors des opérations.                                                                            |
| `DATABASE_REQUEST_RETRY_DELAY`    | `250ms`                                   | global   | non      | **Délai entre réessais :** Délai en secondes entre les tentatives de réessai en cas d'erreurs transitoires. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |

!!! tip "Choix du moteur"
    - **SQLite** (défaut) : simple et fichier unique, idéal mono‑nœud/tests.
    - **PostgreSQL** : recommandé en production multi‑instances (robustesse, concurrence).
    - **MySQL/MariaDB** : alternative solide aux capacités proches de PostgreSQL.
    - **Oracle** : adapté aux environnements d'entreprise standardisés sur Oracle.

!!! info "Format SQLAlchemy"
    L'URI de base de données suit le format SQLAlchemy :

    - SQLite : `sqlite:////chemin/vers/database.sqlite3`
    - PostgreSQL : `postgresql://user:password@hôte:port/base`
    - MySQL/MariaDB : `mysql://user:password@hôte:port/base` ou `mariadb://user:password@hôte:port/base`
    - Oracle : `oracle://user:password@hôte:port/base`

!!! warning "Maintenance"
    Des tâches quotidiennes assurent la maintenance automatique :

    - **Purge des runs de jobs excédentaires** : supprime l'historique au-delà de `DATABASE_MAX_JOBS_RUNS`.
    - **Purge des sessions UI expirées** : enlève les sessions plus anciennes que `DATABASE_MAX_SESSION_AGE_DAYS`.

    Ces jobs évitent la croissance illimitée tout en conservant un historique d'exploitation pertinent.

!!! info "Worker et pannes de la base de données"
    Chaque processus du worker se connecte à la base de données principale, en écriture, avant de prendre un job. Tant que cette base est injoignable ou refuse les écritures, les processus qui démarrent continuent d'essayer et les jobs restent en file d'attente jusqu'à ce qu'elle réponde. `DATABASE_RETRY_TIMEOUT` ne limite pas cette attente, et un processus qui démarre n'utilise pas `DATABASE_URI_READONLY`. Un processus déjà connecté au début de la panne peut encore prendre un job, qui peut alors être ignoré jusqu'à sa prochaine planification.

    L'utilisateur de la base doit avoir le droit de créer et de supprimer des tables. Sans ces droits, un processus du worker qui démarre considère la base comme étant en lecture seule et ne prend aucun job. Une fois les droits accordés, le worker reprend les jobs en attente sans redémarrage.

## DNSBL

Prise en charge STREAM :white_check_mark:

Le plugin DNSBL (Domain Name System Blacklist) protège contre les IP malveillantes connues en vérifiant l’adresse IP du client auprès de serveurs DNSBL externes. Cette fonctionnalité aide à se prémunir du spam, des botnets et de diverses menaces en s’appuyant on des listes communautaires d’IP problématiques.

**Comment ça marche :**

1.  Lorsqu’un client se connecte à votre site, BunkerWeb interroge les serveurs DNSBL que vous avez choisis via le protocole DNS.
2.  La vérification s’effectue en envoyant une requête DNS inversée à chaque serveur DNSBL avec l’IP du client.
3.  Si un serveur DNSBL confirme que l’IP du client est listée comme malveillante, BunkerWeb bannit automatiquement ce client, empêchant les menaces potentielles d’atteindre votre application.
4.  Les résultats sont mis en cache pour améliorer les performances pour les visites répétées depuis la même IP.
5.  Les recherches sont asynchrones pour minimiser l’impact sur le temps de chargement.

### Comment l’utiliser

Suivez ces étapes pour configurer et utiliser la fonctionnalité DNSBL :

1.  **Activer la fonction :** La fonction DNSBL est désactivée par défaut. Passez `USE_DNSBL` à `yes` pour l'activer.
2.  **Configurer les serveurs DNSBL :** Ajoutez les noms de domaine des services DNSBL que vous souhaitez utiliser dans le paramètre `DNSBL_LIST`.
3.  **Appliquer les paramètres :** Une fois configuré, BunkerWeb vérifiera automatiquement les connexions entrantes auprès des serveurs DNSBL spécifiés.
4.  **Surveiller l'efficacité :** Consultez la [web UI](web-ui.md) pour voir les statistiques des requêtes bloquées par les vérifications DNSBL.

### Paramètres de configuration

**Général**

| Paramètre    | Défaut                                              | Contexte  | Multiple | Description                                                                                        |
| ------------ | --------------------------------------------------- | --------- | -------- | -------------------------------------------------------------------------------------------------- |
| `USE_DNSBL`  | `no`                                                | multisite | non      | Activer DNSBL : mettre à `yes` pour activer les vérifications DNSBL pour les connexions entrantes. |
| `DNSBL_LIST` | `bl.blocklist.de sbl.spamhaus.org xbl.spamhaus.org` | multisite | non      | Serveurs DNSBL : liste des domaines de serveurs DNSBL à vérifier, séparés par des espaces.         |

**Listes d’exception**

| Paramètre                   | Défaut | Contexte  | Multiple | Description                                                                                                                                                  |
| --------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `DNSBL_IGNORE_IP`           | ``     | multisite | oui      | IP/CIDR séparés par des espaces pour lesquels ignorer les vérifications DNSBL (liste blanche).                                                               |
| `DNSBL_IGNORE_HEADER_NAME`  |        | multisite | oui      | Nom d’en-tête : nom d’un en-tête de requête permettant à la requête de contourner les vérifications DNSBL. Paires numérotées : `_NAME_1` va avec `_VALUE_1`. |
| `DNSBL_IGNORE_HEADER_VALUE` |        | multisite | oui      | Valeur d’en-tête : expression régulière PCRE que la valeur de l’en-tête doit satisfaire. Laisser vide pour ne tester que la présence de l’en-tête.           |
| `DNSBL_IGNORE_IP_URLS`      | ``     | multisite | oui      | URL séparées par des espaces fournissant des IP/CIDR à ignorer. Supporte `http(s)://` et `file://`.                                                          |

!!! warning "Une règle d’en-tête est un secret partagé"
    N’importe quel client peut envoyer un en-tête : une règle d’en-tête est donc un jeton porteur, pas un contrôle réseau. À servir uniquement en HTTPS, avec une regex ancrée par `^` et `$` (la recherche n’est pas ancrée par défaut, `abc` correspond aussi à `xabcx`), et une valeur à faire tourner. Si BunkerWeb est derrière un proxy, ce proxy doit écraser toute copie de l’en-tête envoyée par le client. Ces règles ne valent qu’en HTTP : un service stream ne transporte aucun en-tête de requête, rien n’y correspond donc.

!!! tip "Choisir des serveurs DNSBL"
    Choisissez des fournisseurs DNSBL réputés pour minimiser les faux positifs. La liste par défaut inclut des services bien établis qui conviennent à la plupart des sites web :

    - **bl.blocklist.de :** Liste les IP qui ont été détectées en train d'attaquer d'autres serveurs.
    - **sbl.spamhaus.org :** Se concentre sur les sources de spam et autres activités malveillantes.
    - **xbl.spamhaus.org :** Cible les systèmes infectés, tels que les machines compromises ou les proxys ouverts.

!!! info "Principe de fonctionnement de DNSBL"
    Les serveurs DNSBL fonctionnent en répondant à des requêtes DNS spécialement formatées. Lorsque BunkerWeb vérifie une adresse IP, il inverse l'IP et y ajoute le nom de domaine du DNSBL. Si la requête DNS résultante renvoie une réponse de « succès », l'IP est considérée comme étant sur la liste noire.

!!! warning "Considérations sur la performance"
    Bien que BunkerWeb optimise les recherches DNSBL pour la performance, l'ajout d'un grand nombre de serveurs DNSBL pourrait potentiellement impacter les temps de réponse. Commencez avec quelques serveurs DNSBL réputés et surveillez la performance avant d'en ajouter d'autres.

### Exemples de configuration

=== "Configuration de base"

    Une configuration simple utilisant les serveurs DNSBL par défaut :

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "bl.blocklist.de sbl.spamhaus.org xbl.spamhaus.org"
    ```

=== "Configuration minimale"

    Une configuration minimale se concentrant sur les services DNSBL les plus fiables :

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    ```

    Cette configuration utilise uniquement :

    - **zen.spamhaus.org** : La liste combinée de Spamhaus est souvent considérée comme suffisante en tant que solution autonome en raison de sa large couverture et de sa réputation de précision. Elle combine les listes SBL, XBL et PBL en une seule requête, la rendant efficace et complète.

=== "Exclure des IP de confiance"

    Vous pouvez exclure certains clients des vérifications DNSBL via des valeurs statiques et/ou des fichiers distants :

    - `DNSBL_IGNORE_IP` : Ajoutez des IP et des plages CIDR séparées par des espaces. Exemple : `192.0.2.10 203.0.113.0/24 2001:db8::/32`.
    - `DNSBL_IGNORE_IP_URLS` : Fournissez des URL dont le contenu liste une IP/CIDR par ligne. Les commentaires commençant par `#` ou `;` sont ignorés. Les entrées en double sont dédupliquées.

    Quand une IP cliente correspond à la liste d’exclusion, BunkerWeb saute les requêtes DNSBL et met en cache le résultat « ok » pour accélérer les requêtes suivantes.

=== "Utiliser des URL distantes"

    La tâche `dnsbl-download` télécharge et met en cache les IP à ignorer toutes les heures :

    - Protocoles : `https://`, `http://` et chemins locaux `file://`.
    - Un cache par URL avec une somme de contrôle empêche les téléchargements redondants (délai de grâce d'1 heure).
    - Fichier fusionné par service : `/var/cache/bunkerweb/dnsbl/<service>/IGNORE_IP.list`.
    - Chargé au démarrage et fusionné avec `DNSBL_IGNORE_IP`.

    Exemple combinant des sources statiques et des URL :

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    DNSBL_IGNORE_IP: "10.0.0.0/8 192.168.0.0/16 2001:db8::/32"
    DNSBL_IGNORE_IP_URLS: "https://exemple.com/allow-cidrs.txt file:///etc/bunkerweb/dnsbl/ignore.txt"
    ```

=== "Utiliser des fichiers locaux"

    Chargez des IP à ignorer depuis des fichiers locaux en utilisant des URL `file://` :

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    DNSBL_IGNORE_IP_URLS: "file:///etc/bunkerweb/dnsbl/ignore.txt file:///opt/data/allow-cidrs.txt"
    ```

## Easy Resolve <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/45vX0WJqjxo' title='Easy Resolve' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#easy-resolve-pro).

Prise en charge STREAM :x:

Provides a simpler way to fix false positives in reports.

## Errors

Prise en charge STREAM :x:

Le plugin Errors fournit une gestion personnalisable des erreurs HTTP, afin de définir l’apparence des réponses d’erreur pour vos utilisateurs. Vous pouvez ainsi afficher des pages d’erreur claires et cohérentes avec votre identité, plutôt que les pages techniques par défaut du serveur.

Comment ça marche :

1. Quand une erreur HTTP survient (ex. 400, 404, 500), BunkerWeb intercepte la réponse.
2. À la place de la page par défaut, BunkerWeb affiche une page personnalisée et soignée.
3. Les pages d’erreur sont configurables : vous pouvez fournir un fichier HTML par code d’erreur. Les fichiers doivent être placés dans le répertoire défini par `ROOT_FOLDER` (voir le plugin Misc).
   - Par défaut, `ROOT_FOLDER` vaut `/var/www/html/{server_name}`.
   - En mode multisite, chaque site a son propre `ROOT_FOLDER` ; placez les pages d’erreur dans le dossier correspondant à chaque site.
4. Les pages par défaut expliquent clairement le problème et suggèrent des actions possibles.

### Comment l’utiliser

1. Définir les pages personnalisées : utilisez `ERRORS` pour associer des codes HTTP à des fichiers HTML (dans `ROOT_FOLDER`).
2. Configurer vos pages : utilisez celles de BunkerWeb par défaut ou vos propres fichiers (placés dans le `ROOT_FOLDER` approprié).
3. Définir les codes interceptés : avec `INTERCEPTED_ERROR_CODES`, choisissez les codes toujours gérés par BunkerWeb.
4. Laissez BunkerWeb faire le reste : la gestion d’erreurs sera appliquée automatiquement.

### Paramètres

| Paramètre                 | Défaut                                            | Contexte  | Multiple | Description                                                                                                  |
| ------------------------- | ------------------------------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------ |
| `ERRORS`                  |                                                   | multisite | non      | Pages d’erreur personnalisées : paires `CODE=/chemin/page.html`.                                             |
| `INTERCEPTED_ERROR_CODES` | `400 401 403 404 405 413 429 500 501 502 503 504` | multisite | non      | Codes interceptés : liste de codes gérés avec la page par défaut si aucune page personnalisée n’est définie. |

!!! tip "Conception des pages"
    Les pages d’erreur BunkerWeb par défaut sont informatives, conviviales et professionnelles. Elles incluent :

    - Des descriptions d’erreur claires
    - Des informations sur les causes possibles
    - Des actions suggérées pour résoudre le problème
    - Des repères visuels indiquant si le problème vient du client ou du serveur

!!! info "Types d’erreurs"
    Les codes d’erreur sont classés par type :

    - **Erreurs 4xx (côté client) :** requêtes invalides, ressource inexistante, authentification manquante…
    - **Erreurs 5xx (côté serveur) :** impossibilité de traiter une requête valide (erreur interne, indisponibilité temporaire…).

### Exemples

=== "Gestion par défaut"

    ```yaml
    INTERCEPTED_ERROR_CODES: "400 401 403 404 405 413 429 500 501 502 503 504"
    ```

=== "Pages personnalisées"

    ```yaml
    ERRORS: "404=/custom/404.html 500=/custom/500.html"
    INTERCEPTED_ERROR_CODES: "400 401 403 404 405 413 429 500 501 502 503 504"
    ```

=== "Gestion sélective"

    ```yaml
    INTERCEPTED_ERROR_CODES: "404 500"
    ```

### Conserver les corps d'erreur des API en amont

Par défaut, BunkerWeb remplace les réponses 400 du service en amont par sa propre page d'erreur, ce qui peut casser les clients d'API JSON ou OIDC. Pour laisser passer les erreurs du service en amont pour un seul service, retirez le code de la liste de ce service, par exemple `app.example.com_INTERCEPTED_ERROR_CODES=401 403 404 405 413 429 500 501 502 503 504` (gardez les codes que vous souhaitez toujours intercepter), ou définissez `app.example.com_REVERSE_PROXY_INTERCEPT_ERRORS=no` pour laisser passer toutes les erreurs du service en amont. Les erreurs générées par BunkerWeb lui-même (par exemple un refus du WAF) restent gérées par BunkerWeb.

Pour conserver les erreurs du service en amont sur un seul emplacement, ajoutez un fichier contenant `proxy_intercept_errors off;` et listez-le dans le paramètre `REVERSE_PROXY_INCLUDES` de cet emplacement (par exemple `app.example.com_REVERSE_PROXY_INCLUDES=/opt/keep-errors.conf`, avec le même suffixe numérique que le `REVERSE_PROXY_HOST` de l'emplacement). Le fichier doit exister dans les conteneurs BunkerWeb. Les autres emplacements du service continuent d'intercepter les erreurs.

## GeoIP

Prise en charge STREAM :white_check_mark:

Le plugin GeoIP gère les bases de données au format MaxMind (`.mmdb`) que BunkerWeb utilise pour déterminer le **pays**, l'**ASN** et, éventuellement, la **ville** de chaque adresse IP cliente. Ces recherches alimentent le plugin [Country](#country), les règles ASN des listes noire et grise, les rapports affichés dans l'[interface web](web-ui.md), ainsi que les variables de journalisation `$bw_country`, `$bw_asn_number`, `$bw_asn_org` et `$bw_city`.

Prêt à l'emploi, il ne nécessite aucune configuration : les bases de données de pays et d'ASN proviennent des éditions gratuites [DB-IP Lite](https://db-ip.com/db/lite.php), actualisées quotidiennement. Vous n'avez besoin des paramètres de ce plugin que si vous souhaitez utiliser un **autre fournisseur** — un abonnement MaxMind ou une base de données que vous fournissez vous-même.

**Fonctionnement :**

1. Trois tâches quotidiennes actualisent les bases de données de pays, d'ASN et de villes.
2. Chaque tâche choisit sa source selon une priorité simple : votre propre fichier, puis MaxMind, puis DB-IP.
3. Le fichier téléchargé est décompressé, ouvert et vérifié pour s'assurer qu'il correspond au type de base demandé.
4. S'il diffère de la copie en cache, il est stocké et envoyé à chaque instance BunkerWeb, qui se recharge pour l'utiliser.
5. L'échec d'une recherche ne bloque jamais une requête : le pays devient `unknown` et le trafic est servi normalement.

### Priorité des sources

Il n'existe aucun paramètre « source » à sélectionner. La priorité dépend simplement des paramètres que vous avez renseignés :

| Priorité | Condition d'utilisation                      | Source                                                     |
| -------- | -------------------------------------------- | ---------------------------------------------------------- |
| 1        | `GEOIP_<KIND>_MMDB` est défini              | Votre propre fichier ou URL                                |
| 2        | `MAXMIND_LICENSE_KEY` est défini             | MaxMind (GeoLite2 gratuit ou votre abonnement GeoIP2)      |
| 3        | Aucun paramètre n'est défini                 | DB-IP Lite (par défaut)                                    |

Définir `MAXMIND_LICENSE_KEY` fait basculer les **trois** bases de données vers MaxMind. Il n'est pas possible de mélanger les fournisseurs par base de données ; utilisez `GEOIP_<KIND>_MMDB` si vous souhaitez qu'une base précise provienne d'une autre source.

### Paramètres de configuration

| Paramètre                | Défaut | Contexte | Multiple | Description                                                                                                                                                                     |
| ------------------------ | ------ | -------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `MAXMIND_LICENSE_KEY`    |        | global   | non      | **Clé de licence MaxMind :** lorsqu'elle est définie, les bases de pays, d'ASN et de villes sont téléchargées depuis MaxMind au lieu de DB-IP.                                    |
| `MAXMIND_ACCOUNT_ID`     |        | global   | non      | **ID de compte MaxMind :** facultatif mais recommandé ; sans lui, l'ancien point d'accès utilisant uniquement la clé est employé et place celle-ci dans l'URL.                   |
| `GEOIP_CITY`             | `no`   | global   | non      | **Base de données de villes :** télécharge la base de villes. Beaucoup plus volumineuse que les autres (125 MB décompressée), elle n'est pas incluse dans les images.             |
| `GEOIP_COUNTRY_MMDB`     |        | global   | non      | **Base de pays personnalisée :** chemin absolu lisible par le worker ou URL `http(s)`. Prioritaire sur MaxMind et DB-IP.                                                          |
| `GEOIP_ASN_MMDB`         |        | global   | non      | **Base ASN personnalisée :** chemin absolu lisible par le worker ou URL `http(s)`. Prioritaire sur MaxMind et DB-IP.                                                              |
| `GEOIP_CITY_MMDB`        |        | global   | non      | **Base de villes personnalisée :** chemin absolu lisible par le worker ou URL `http(s)`. Prioritaire sur MaxMind et DB-IP.                                                       |

!!! warning "La base de données de villes est volumineuse"
    DB-IP City Lite représente un **téléchargement de 59 MB qui atteint 125 MB après décompression**, contre 7.8 MB pour la base de pays et 9.2 MB pour celle des ASN. Contrairement à ces deux dernières, elle n'est **pas incluse dans les images** : aucune donnée n'est disponible avant le premier téléchargement réussi, et un échec laisse simplement `$bw_city` vide.

    Comme les caches des tâches sont stockés dans la base de données et envoyés à chaque instance, leur activation a de réelles conséquences :

    - Sur MariaDB et MySQL, augmentez `max_allowed_packet` au-dessus de 125 MB, sinon la tâche échouera (la valeur par défaut est 64 MB). La tâche l'indique explicitement dans ses journaux lorsque cela se produit.
    - Le worker conserve la base en mémoire pendant son stockage ; augmentez donc `WORKER_MAX_MEMORY_KB` et la limite mémoire du conteneur du worker en conséquence.
    - Chaque changement de configuration renvoie le cache à chaque instance ; prévoyez donc la bande passante et l'espace disque nécessaires.

    `GeoLite2-City` de MaxMind est sensiblement plus petite si vous disposez d'une clé de licence.

!!! info "Obtenir une clé de licence MaxMind"
    Créez un compte gratuit sur [maxmind.com](https://www.maxmind.com/en/geolite2/signup), puis générez une clé de licence **et** notez votre ID de compte. Les deux sont affichés dans le portail du compte. GeoLite2 est mise à jour deux fois par semaine, contre une fois par mois pour DB-IP Lite.

    Une clé nouvellement créée peut prendre un moment avant de devenir active ; entre-temps, les téléchargements échouent avec `401`.

!!! warning "Fournissez l'ID de compte, pas seulement la clé"
    L'ID de compte n'est facultatif que pour assurer la rétrocompatibilité. S'en passer est déconseillé pour deux raisons :

    - Le point d'accès de MaxMind utilisant uniquement la clé est **obsolète** et peut être supprimé.
    - Il place votre clé de licence **dans la chaîne de requête de l'URL**, où elle apparaît dans les journaux d'accès de tout proxy de transfert présent sur le chemin. Avec un ID de compte, les identifiants sont transmis dans un en-tête `Authorization`.

    BunkerWeb retire la clé de ses propres journaux dans les deux cas, y compris des messages d'erreur de téléchargement, mais ne peut pas la retirer des journaux de tiers.

!!! info "Utiliser votre propre base de données"
    Toute base `.mmdb` au format MaxMind fonctionne, y compris les éditions commerciales GeoIP2 et les bases internes, à condition d'utiliser les noms de champs standard (`country.iso_code`, `autonomous_system_number`, `autonomous_system_organization`, `city.names.en`).

    Un chemin local doit être lisible par le **worker**, et non par les instances BunkerWeb : le worker le lit une fois puis le distribue. Les fichiers `.mmdb`, `.mmdb.gz` et `.tar.gz` sont tous acceptés.

    Le fichier est ouvert et son type vérifié **avant** d'être stocké ou envoyé. Ainsi, faire pointer un paramètre vers le mauvais type de base — ou vers un fichier qui n'est pas une base — provoque une erreur explicite au lieu de ne rien renvoyer silencieusement.

    Préférez `https` pour une URL. La géolocalisation intervient dans les décisions d'autorisation et de blocage ; une base remplacée pendant le transfert peut faire apparaître le trafic comme provenant d'un pays que vous autorisez.

### Exemples de configuration

=== "Par défaut (DB-IP)"

    Rien à configurer. Les bases de pays et d'ASN sont actualisées quotidiennement depuis DB-IP Lite :

    ```yaml
    # no settings needed
    ```

=== "MaxMind GeoLite2"

    Faites basculer toutes les bases de données vers MaxMind :

    ```yaml
    MAXMIND_ACCOUNT_ID: "123456"
    MAXMIND_LICENSE_KEY: "your-license-key"
    ```

=== "Ajouter les données de ville"

    Activez la base de villes en plus des sources par défaut :

    ```yaml
    GEOIP_CITY: "yes"
    ```

=== "Base de données personnelle"

    Utilisez une base commerciale montée dans le worker, tout en conservant DB-IP pour le reste :

    ```yaml
    GEOIP_COUNTRY_MMDB: "/data/geoip/GeoIP2-Country.mmdb"
    ```

=== "Miroir interne"

    Récupérez toutes les bases depuis un miroir HTTP interne :

    ```yaml
    GEOIP_COUNTRY_MMDB: "https://mirror.example.com/geoip/country.mmdb"
    GEOIP_ASN_MMDB: "https://mirror.example.com/geoip/asn.mmdb"
    GEOIP_CITY: "yes"
    GEOIP_CITY_MMDB: "https://mirror.example.com/geoip/city.mmdb.gz"
    ```

### Licences

- Les bases de données **DB-IP Lite** sont publiées sous licence [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/) et nécessitent une attribution à DB-IP.com.
- Les bases de données **GeoLite2** sont soumises au contrat de licence utilisateur final de MaxMind, que vous acceptez lors de la création de votre clé. BunkerWeb ne les redistribue jamais : elles sont téléchargées avec vos propres identifiants, raison pour laquelle aucune base MaxMind n'est incluse dans les images.

## Greylist

Prise en charge STREAM :warning:

Le plugin Greylist fournit une approche de sécurité flexible qui autorise l'accès des visiteurs tout en conservant les fonctionnalités de sécurité essentielles.

Contrairement aux approches classiques de [blacklist](#blacklist)/[whitelist](#whitelist), qui bloquent ou autorisent complètement l'accès, la greylist crée un compromis en accordant l'accès à certains visiteurs tout en continuant à les soumettre aux contrôles de sécurité.

**Comment ça marche :**

1. Vous définissez les critères des visiteurs à placer en greylist (*adresses IP, réseaux, rDNS, ASN, User-Agent ou motifs d'URI*).
2. Lorsqu'un visiteur correspond à l'un de ces critères, l'accès à votre site lui est accordé, mais les autres fonctionnalités de sécurité restent actives.
3. Si un visiteur ne correspond à aucun critère de greylist, son accès est refusé.
4. Les données de greylist peuvent être automatiquement mises à jour depuis des sources externes selon une planification régulière.

### Comment l'utiliser

Suivez ces étapes pour configurer et utiliser la fonctionnalité Greylist :

1. **Activer la fonctionnalité :** La fonctionnalité Greylist est désactivée par défaut. Mettez le paramètre `USE_GREYLIST` à `yes` pour l'activer.
2. **Configurer les règles de greylist :** Définissez les IP, réseaux, motifs rDNS, ASN, User-Agents ou URI à placer en greylist.
3. **Ajouter des sources externes :** Configurez éventuellement des URL pour télécharger et mettre à jour automatiquement les données de greylist.
4. **Surveiller l'accès :** Consultez l'[interface web](web-ui.md) pour voir quels visiteurs sont autorisés ou refusés.

!!! tip "Comportement du contrôle d'accès"
    Lorsque la fonctionnalité greylist est activée avec le paramètre `USE_GREYLIST` défini à `yes` :

    1. **Visiteurs en greylist :** Ils sont autorisés à accéder au site, mais restent soumis à tous les contrôles de sécurité.
    2. **Visiteurs hors greylist :** Leur accès est entièrement refusé.

!!! info "mode stream"
    En mode stream, seuls les contrôles IP, rDNS et ASN sont effectués.

### Paramètres de configuration

**Général**

| Paramètre      | Défaut | Contexte  | Multiple | Description                                                   |
| -------------- | ------ | --------- | -------- | ------------------------------------------------------------- |
| `USE_GREYLIST` | `no`   | multisite | non      | **Activer Greylist :** Mettre à `yes` pour activer la greylist. |
| `GREYLIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | non | **Intervalle d’actualisation des URL :** Âge minimal du cache avant un nouveau téléchargement. Accepte des secondes sans unité ou un suffixe de durée (`ms`, `s`, `m`, `h`, `d`, `w`, `M`, `y`). |

=== "Adresse IP"
    **Ce que cela fait :** Place les visiteurs en greylist selon leur adresse IP ou leur réseau. Ces visiteurs obtiennent l'accès, mais restent soumis aux contrôles de sécurité.

    | Paramètre          | Défaut | Contexte  | Multiple | Description                                                                                      |
    | ------------------ | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------ |
    | `GREYLIST_IP`      |        | multisite | non      | **Greylist IP :** Liste d'adresses IP ou de réseaux (notation CIDR) à placer en greylist, séparés par des espaces. |
    | `GREYLIST_IP_URLS` |        | multisite | non      | **URL de greylist IP :** Liste d'URL contenant des adresses IP ou des réseaux à placer en greylist, séparées par des espaces. |
    !!! info "Formats des listes"
        Les listes d’URL peuvent contenir une entrée par ligne (les lignes commençant par `#` ou `;` sont des commentaires et seul le premier mot de chaque ligne est lu), du CSV, un document JSON ou du JSON Lines. Dans les listes d’IP, les virgules séparent aussi les champs, et les listes JSON conservent chaque chaîne qui correspond à une adresse IP ou à un réseau. Ajoutez un fragment pour ne conserver qu’une partie d’une liste JSON : `#key` conserve les valeurs sous `key`, `#key=value` conserve les objets dont la propriété `key` est égale à `value` ou contient `value`, et `&` combine les termes. Exemple : `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. Une URL avec un fragment ne conserve que les éléments sélectionnés par celui-ci ; si la liste n’est pas au format JSON, elle ne conserve rien.


=== "DNS inverse"
    **Ce que cela fait :** Place les visiteurs en greylist selon leur nom de domaine inversé. Utile pour autoriser conditionnellement l'accès aux visiteurs de certaines organisations ou de certains réseaux.

    | Paramètre              | Défaut | Contexte  | Multiple | Description                                                                                      |
    | ---------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------ |
    | `GREYLIST_RDNS`        |        | multisite | non      | **Greylist rDNS :** Liste de suffixes DNS inversés à placer en greylist, séparés par des espaces. |
    | `GREYLIST_RDNS_GLOBAL` | `yes`  | multisite | non      | **rDNS global seulement :** Effectue les contrôles de greylist rDNS uniquement sur les adresses IP globales lorsque défini à `yes`. |
    | `GREYLIST_RDNS_URLS`   |        | multisite | non      | **URL de greylist rDNS :** Liste d'URL contenant des suffixes DNS inversés à placer en greylist, séparées par des espaces. |

    !!! info "DNS inverse confirmé par résolution directe (FCrDNS)"
        Les suffixes `GREYLIST_RDNS` sont confirmés par résolution directe : le nom d'hôte PTR correspondant est résolu à nouveau vers une IP et l'accès accordé par la greylist ne s'applique que lorsque cette IP correspond à l'IP du client. Un enregistrement PTR qui ne peut pas être confirmé par résolution directe est considéré comme une possible usurpation et l'accès n'est pas accordé. Cela empêche un attaquant qui contrôle son propre enregistrement PTR de le définir sur un suffixe en greylist afin d'obtenir l'accès.

=== "ASN"
    **Ce que cela fait :** Place les visiteurs de fournisseurs réseau précis en greylist à l'aide des numéros de système autonome. Les ASN identifient le fournisseur ou l'organisation auquel appartient une IP.

    | Paramètre           | Défaut | Contexte  | Multiple | Description                                                                               |
    | ------------------- | ------ | --------- | -------- | ----------------------------------------------------------------------------------------- |
    | `GREYLIST_ASN`      |        | multisite | non      | **Greylist ASN :** Liste de numéros de système autonome à placer en greylist, séparés par des espaces. |
    | `GREYLIST_ASN_URLS` |        | multisite | non      | **URL de greylist ASN :** Liste d'URL contenant des ASN à placer en greylist, séparées par des espaces. |

=== "User Agent"
    **Ce que cela fait :** Place les visiteurs en greylist selon le navigateur ou l'outil qu'ils déclarent utiliser. Cela permet un accès contrôlé pour des outils précis tout en conservant les contrôles de sécurité.

    | Paramètre                  | Défaut | Contexte  | Multiple | Description                                                                                       |
    | -------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------- |
    | `GREYLIST_USER_AGENT`      |        | multisite | non      | **Greylist User-Agent :** Liste de motifs User-Agent (regex PCRE) à placer en greylist, séparés par des espaces. |
    | `GREYLIST_USER_AGENT_URLS` |        | multisite | non      | **URL de greylist User-Agent :** Liste d'URL contenant des motifs User-Agent à placer en greylist. |

=== "URI"
    **Ce que cela fait :** Place en greylist les requêtes vers des URL précises de votre site. Cela permet un accès conditionnel à certains endpoints tout en conservant les contrôles de sécurité.

    | Paramètre           | Défaut | Contexte  | Multiple | Description                                                                           |
    | ------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------- |
    | `GREYLIST_URI`      |        | multisite | non      | **Greylist URI :** Liste de motifs d'URI (regex PCRE) à placer en greylist, séparés par des espaces. |
    | `GREYLIST_URI_URLS` |        | multisite | non      | **URL de greylist URI :** Liste d'URL contenant des motifs d'URI à placer en greylist, séparées par des espaces. |

=== "Règles composites (AND)"
    **Fonctionnement :** exiger plusieurs critères *simultanément*. Les listes simples ci-dessus fonctionnent en OU : une seule correspondance suffit pour que le visiteur soit placé en liste grise. Une règle fonctionne en ET : tous ses termes doivent correspondre. Cela permet de cibler précisément un comportement.

    | Paramètre | Défaut | Contexte | Multiple | Description |
    | --------- | ------ | -------- | -------- | ----------- |
    | `GREYLIST_RULE` | | multisite | yes | **Règle de liste grise :** termes reliés par ` AND ` ; tous doivent correspondre. |

    Les termes sont séparés par le texte littéral ` AND `, en majuscules, avec exactement une espace de chaque côté :

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` est un alias de `ua`. Une `<value>` peut être un jeton de groupe de ressources comme `@office`, résolu selon le type du terme. Les règles utilisent les suffixes numériques habituels : `GREYLIST_RULE_1`, `GREYLIST_RULE_2`, etc.

    ```yaml
    USE_GREYLIST: "yes"
    # a partner's crawler, but only when it comes from the partner's own network
    GREYLIST_RULE_1: "ip:203.0.113.0/24 AND ua:^PartnerCrawler"
    # everything from one ASN, except its scanners
    GREYLIST_RULE_2: "asn:12345 AND NOT ua:(?:nmap|masscan)"
    # a country plus a path, using a resource group for the country list
    GREYLIST_RULE_3: "country:@internal-markets AND uri:^/api/v1/"
    ```

    !!! warning "OU entre les règles, ET au sein d'une règle"
        **Les règles sont reliées par OU**, entre elles et avec les listes simples : un visiteur correspondant à `GREYLIST_IP` ou à une seule règle est placé en liste grise. **Les termes d'une règle sont reliés par ET** : tous doivent correspondre. Deux critères écrits dans deux règles forment un OU ; les mêmes critères écrits dans une seule règle forment un ET.

    !!! info "Limites"
        - Un terme dont la requête ne fournit pas le sujet est **inconnu** : une règle contenant ce terme ne correspond jamais, même avec `NOT`. `ua:` et `uri:` sont toujours inconnus en mode stream ; `ua:` l'est aussi sans en-tête `User-Agent`. Une recherche échouée (base GeoIP absente, erreur de résolution) produit également un résultat inconnu. Une IP privée, en revanche, n'a explicitement aucun ASN et son pays est `local` : `NOT asn:…` peut donc lui correspondre.
        - Une règle contenant `ua:` ou `uri:` ne peut pas correspondre à un service stream. Elle n'est pas refusée, car la même configuration peut aussi servir du HTTP, mais un avertissement nommant la règle apparaît au chargement.
        - Une règle composée uniquement de termes `NOT` est valide, mais correspond à presque toutes les requêtes ; elle produit le même type d'avertissement.
        - Il n'existe pas de syntaxe d'échappement. Une regex `ua:` ou `uri:` ne peut pas contenir « and » entouré d'espaces, quelle que soit la casse : la règle serait refusée à l'enregistrement.
        - Un terme `rdns:` fait l'objet d'une confirmation directe, comme `GREYLIST_RDNS` : le nom PTR correspondant est résolu et le terme n'est vrai que si cette résolution renvoie l'IP du client.

=== "En-tête"
    **Ce que cela fait :** Place en liste grise les requêtes portant un en-tête donné, identifié par son nom et, éventuellement, par une regex PCRE sur sa valeur.

    | Paramètre               | Défaut | Contexte  | Multiple | Description                                                                                                                                        |
    | ----------------------- | ------ | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `GREYLIST_HEADER_NAME`  |        | multisite | oui      | Nom d’en-tête : nom d’un en-tête de requête permettant à la requête de être mise en liste grise. Paires numérotées : `_NAME_1` va avec `_VALUE_1`. |
    | `GREYLIST_HEADER_VALUE` |        | multisite | oui      | Valeur d’en-tête : expression régulière PCRE que la valeur de l’en-tête doit satisfaire. Laisser vide pour ne tester que la présence de l’en-tête. |

    !!! warning "Une règle d’en-tête est un secret partagé"
        N’importe quel client peut envoyer un en-tête : une règle d’en-tête est donc un jeton porteur, pas un contrôle réseau. À servir uniquement en HTTPS, avec une regex ancrée par `^` et `$` (la recherche n’est pas ancrée par défaut, `abc` correspond aussi à `xabcx`), et une valeur à faire tourner. Si BunkerWeb est derrière un proxy, ce proxy doit écraser toute copie de l’en-tête envoyée par le client. Ces règles ne valent qu’en HTTP : un service stream ne transporte aucun en-tête de requête, rien n’y correspond donc.

!!! info "Prise en charge du format d'URL"
    Tous les paramètres `*_URLS` prennent en charge les URL HTTP/HTTPS ainsi que les chemins de fichiers locaux avec le préfixe `file:///`. L'authentification basique est prise en charge avec le format `http://user:pass@url`.

!!! tip "Mises à jour régulières"
    La tâche s’exécute toutes les heures. `GREYLIST_URLS_REFRESH_INTERVAL` définit l’âge minimal d’une URL en cache avant un nouveau téléchargement (défaut : `1h`). Utilisez `24h` pour les fournisseurs autorisant au plus un téléchargement par jour, ou `0` pour télécharger à chaque exécution. Les caches récents et les téléchargements échoués conservent les dernières entrées valides. Au sein de ce plugin, les services partagent les caches d’URL : l’intervalle le plus court peut déclencher un téléchargement. Utilisez donc le même intervalle sur tous les services partageant une URL soumise à une limite du fournisseur.


### Exemples de configuration

=== "Configuration de base"

    Configuration simple qui applique la greylist au réseau interne et au robot d'exploration d'une entreprise :

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_IP: "192.168.1.0/24 10.0.0.0/8"
    GREYLIST_USER_AGENT: "(?:\b)CompanyCrawler(?:\b)"
    ```

=== "Configuration avancée"

    Configuration plus complète avec plusieurs critères de greylist :

    ```yaml
    USE_GREYLIST: "yes"

    # Ressources de l'entreprise et robots approuvés
    GREYLIST_IP: "192.168.1.0/24 203.0.113.0/24"
    GREYLIST_RDNS: ".company.com .partner-company.org"
    GREYLIST_ASN: "12345 67890"  # ASN de l'entreprise et du partenaire
    GREYLIST_USER_AGENT: "(?:\b)GoodBot(?:\b) (?:\b)PartnerCrawler(?:\b)"
    GREYLIST_URI: "^/api/v1/"

    # Sources externes de confiance
    GREYLIST_IP_URLS: "https://example.com/trusted-networks.txt"
    GREYLIST_USER_AGENT_URLS: "https://example.com/trusted-crawlers.txt"
    ```

=== "Utilisation de fichiers locaux"

    Configuration utilisant des fichiers locaux pour les greylists :

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_IP_URLS: "file:///path/to/ip-greylist.txt"
    GREYLIST_RDNS_URLS: "file:///path/to/rdns-greylist.txt"
    GREYLIST_ASN_URLS: "file:///path/to/asn-greylist.txt"
    GREYLIST_USER_AGENT_URLS: "file:///path/to/user-agent-greylist.txt"
    GREYLIST_URI_URLS: "file:///path/to/uri-greylist.txt"
    ```

=== "Accès API sélectif"

    Configuration autorisant l'accès à des endpoints d'API précis :

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_URI: "^/api/v1/public/ ^/api/v1/status"
    GREYLIST_IP: "203.0.113.0/24"  # Réseau partenaire externe
    ```

### Travailler avec des fichiers de listes locaux

Les paramètres `*_URLS` fournis par les plugins Whitelist, Greylist et Blacklist utilisent le même téléchargeur. Lorsque vous référencez une URL `file:///` :

- Le chemin est résolu dans le conteneur du **scheduler** (dans un déploiement Docker il s'agit généralement de `bunkerweb-scheduler`). Montez-y vos fichiers et vérifiez que l'utilisateur scheduler possède un accès en lecture.
- Chaque fichier est un texte encodé en UTF-8 avec une entrée par ligne. Les lignes vides sont ignorées et les commentaires doivent commencer par `#` ou `;`. Les commentaires `//` ne sont pas pris en charge.
- Valeur attendue selon le type de liste :
  - **Listes IP** acceptent des adresses IPv4/IPv6 ou des réseaux CIDR (par exemple `192.0.2.10` ou `2001:db8::/48`).
  - **Listes rDNS** attendent un suffixe sans espaces (par exemple `.search.msn.com`). Les valeurs sont automatiquement converties en minuscules.
  - **Listes ASN** peuvent contenir uniquement le numéro (`32934`) ou le numéro préfixé par `AS` (`AS15169`).
  - **Listes User-Agent** sont traitées comme des motifs PCRE et la ligne complète est conservée (espaces compris). Placez vos commentaires sur une ligne séparée pour éviter qu'ils ne soient interprétés comme motif.
  - **Listes URI** doivent commencer par `/` et peuvent utiliser des jetons PCRE tels que `^` ou `$`.

Exemples de fichiers conformes :

```text
# /etc/bunkerweb/lists/ip-greylist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-greylist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## gRPC

Prise en charge STREAM :x:

Le plugin gRPC permet à BunkerWeb de proxyfier des services gRPC via HTTP/2 avec `grpc_pass`. Il est conçu pour des environnements multisites où chaque hôte virtuel peut exposer un ou plusieurs backends gRPC sur des chemins spécifiques.

!!! example "Fonctionnalité expérimentale"
    Cette fonctionnalité n'est pas prête pour la production. N'hésitez pas à la tester et à nous signaler tout bug via les [issues](https://github.com/bunkerity/bunkerweb/issues) du dépôt GitHub.

**Fonctionnement :**

1. Un client envoie une requête HTTP/2 à BunkerWeb.
2. Le plugin gRPC fait correspondre une `location` configurée (`GRPC_URL`) et transmet la requête à l'upstream configuré (`GRPC_HOST`) avec `grpc_pass`.
3. BunkerWeb ajoute des en-têtes de transfert et applique les paramètres de timeout/réessai upstream.
4. Le serveur gRPC upstream répond et BunkerWeb relaie la réponse vers le client.

### Utilisation

1. **Activer la fonctionnalité :** Définissez `USE_GRPC` sur `yes`.
2. **Configurer le(s) upstream(s) :** Définissez au minimum `GRPC_HOST` (et éventuellement `GRPC_HOST_2`, `GRPC_HOST_3`, ...).
3. **Associer les chemins :** Définissez `GRPC_URL` pour chaque upstream (avec les suffixes correspondants en cas d'entrées multiples).
4. **Ajuster le comportement :** Configurez si besoin les timeouts, les retries, les en-têtes et les options TLS SNI.

!!! info "Changer l'adresse d'un backend sans rechargement"
    La modification de la seule adresse ou du seul port dans `GRPC_HOST` peut [prendre effet sans rechargement de NGINX](concepts.md#applying-a-change). Cela ne s'applique pas à une valeur contenant une variable NGINX ou une barre oblique inverse. Les réponses DNS en cache restent valables jusqu'à leur expiration. Une requête que NGINX redirige en interne pendant le changement peut atteindre le nouveau backend. Les modifications du schéma, du chemin, d'un pool d'upstreams ou des paramètres TLS rechargent toujours lorsqu'elles changent la configuration générée.

!!! tip "Pools réutilisables de backends gRPC"
    Un `GRPC_HOST` pointe vers un seul backend. Pour répartir la charge entre plusieurs backends, ou partager les mêmes backends entre plusieurs services, déclarez un **pool d'upstreams gRPC** sur la page **Upstreams** (ou via l'API `/upstreams`) et attachez-le à un service sur un chemin — BunkerWeb écrit alors `grpc://<pool>` dans le `GRPC_HOST` correspondant à votre place. Notez que les `location` gRPC et reverse proxy partagent un seul espace de noms de chemins sur un service : un même chemin ne peut pas être revendiqué deux fois, quel que soit le plugin qui le sert. Voir la section *Upstreams réutilisables* de la documentation du Reverse Proxy.

!!! tip "TLS mutuel avec le backend gRPC"
    gRPC possède sa propre identité amont, indépendante du reverse proxy. Pour les upstreams TLS, utilisez `grpcs://` et configurez `GRPC_SSL_SNI` et `GRPC_SSL_SNI_NAME` si nécessaire. Pour vérifier le certificat de l'amont, mettez `GRPC_SSL_VERIFY=yes` et fournissez un lot de CA au format PEM via `GRPC_SSL_TRUSTED_CERTIFICATE` ou `_DATA`, en choisissant la source avec `_PRIORITY` (`file` ou `data`). `GRPC_SSL_VERIFY_DEPTH` vaut `1` par défaut. Aucun lot de CA n'est sélectionné automatiquement : sans CA en cache, la configuration générée désactive la vérification et inclut un commentaire expliquant comment la configurer. Une CRL est optionnelle (`GRPC_SSL_CRL` ou `_DATA`) et n'est appliquée que lorsque la vérification et une CA en cache sont présentes. `GRPC_SSL_PROTOCOLS` et `GRPC_SSL_CIPHERS` laissent les valeurs par défaut de NGINX inchangées lorsqu'ils sont vides.

    Pour le TLS mutuel, définissez `GRPC_SSL_CLIENT_CERT` et `GRPC_SSL_CLIENT_KEY`, ou leurs variantes `_DATA` ; `GRPC_SSL_CLIENT_CERT_PRIORITY` choisit des chemins de fichiers ou des données pour la paire. Les deux moitiés doivent être valides et correspondre — BunkerWeb vérifie que le certificat client de l'amont correspond à sa clé ; les échecs de lecture de fichier temporaires conservent le matériel TLS en cache et signalent un échec du job, tandis que des paramètres effacés ou un matériel invalide suppriment le cache concerné. Cette identité appartient à gRPC ; le reverse proxy et le stream utilisent `REVERSE_PROXY_SSL_CLIENT_*` de façon indépendante. Le job partagé `trusted-cert` met en cache la CA gRPC, la CRL et la paire client dans le répertoire de cache reverseproxy, et déclenche une régénération de la configuration lorsque le matériel change. Il n'existe pas de job de certificat gRPC séparé. Les paramètres TLS s'appliquent à l'ensemble du service, y compris les pools amont attachés ; ce ne sont pas des paramètres par location. Voir *TLS mutuel avec l'amont* dans la documentation du Reverse Proxy.

### Paramètres de configuration

| Setting                                 | Défaut  | Contexte  | Multiple | Description                                                                                                                                |
| ---------------------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_GRPC`                              | `no`    | multisite | non      | **Activer gRPC :** Mettez `yes` pour activer le proxy gRPC.                                                                               |
| `GRPC_HOST`                             |         | multisite | oui      | **Upstream gRPC :** Valeur utilisée par `grpc_pass` (ex. `grpc://service:50051` ou `grpcs://...`).                                        |
| `GRPC_URL`                              | `/`     | multisite | oui      | **URL de location :** Chemin proxyfié vers l'upstream gRPC. Une valeur commençant par `^` ou se terminant par `$` est traitée comme un emplacement défini par une expression régulière. Vous pouvez éventuellement préfixer avec `~`, `~*`, `=` ou `^~` suivi d'une espace pour définir explicitement le modificateur d'emplacement nginx ; aucune espace, `;`, `{` ou `}` n'est autorisé ailleurs dans la valeur. |
| `GRPC_CUSTOM_HOST`                      |         | multisite | non      | **En-tête Host personnalisé :** Remplace l'en-tête `Host` envoyé à l'upstream.                                                            |
| `GRPC_HEADERS`                          |         | multisite | oui      | **En-têtes amont :** Liste séparée par des `;` de valeurs `grpc_set_header` ; les en-têtes générés correspondants sont remplacés sans distinction de casse. |
| `GRPC_HIDE_HEADERS`                     |         | multisite | oui      | **En-têtes de réponse masqués :** Liste séparée par des espaces pour `grpc_hide_header`.                                                  |
| `GRPC_HEADERS_CLIENT`                   |         | multisite | oui      | **En-têtes de réponse client :** Liste séparée par des `;` de valeurs `add_header` envoyées au client.                                    |
| `GRPC_PASS_HEADERS`                     |         | multisite | oui      | **En-têtes de réponse transmis :** Liste séparée par des espaces de valeurs `grpc_pass_header`, pour transmettre des en-têtes masqués par défaut. |
| `GRPC_IGNORE_HEADERS`                   |         | multisite | oui      | **En-têtes de réponse ignorés :** Liste séparée par des espaces de valeurs `grpc_ignore_headers`, pour empêcher NGINX de les traiter.      |
| `GRPC_UNDERSCORES_IN_HEADERS`           | `no`    | multisite | non      | **Underscores dans les en-têtes :** Active/désactive `underscores_in_headers`. Partagée à l'échelle du serveur avec les plugins reverse proxy et misc : si un service l'active pour une location, elle s'applique à tout le service. |
| `GRPC_INTERCEPT_ERRORS`                 | `yes`   | multisite | non      | **Intercepter les erreurs :** Active/désactive `grpc_intercept_errors`.                                                                   |
| `GRPC_BUFFER_SIZE`                      |         | multisite | oui      | **Taille du buffer :** Valeur pour `grpc_buffer_size` (buffer utilisé pour lire la réponse de l'amont).                                   |
| `GRPC_CONNECT_TIMEOUT`                  | `60s`   | multisite | oui      | **Timeout de connexion :** Délai pour établir la connexion vers l'upstream.                                                               |
| `GRPC_READ_TIMEOUT`                     | `60s`   | multisite | oui      | **Timeout de lecture :** Délai de lecture depuis l'upstream.                                                                              |
| `GRPC_SEND_TIMEOUT`                     | `60s`   | multisite | oui      | **Timeout d'envoi :** Délai d'envoi vers l'upstream.                                                                                      |
| `GRPC_SOCKET_KEEPALIVE`                 | `off`   | multisite | oui      | **Keepalive socket :** Active/désactive keepalive sur les sockets upstream.                                                               |
| `GRPC_SSL_SNI`                          | `no`    | multisite | non      | **SSL SNI :** Active/désactive SNI pour les upstreams TLS.                                                                                |
| `GRPC_SSL_SNI_NAME`                     |         | multisite | non      | **Nom SSL SNI :** Nom SNI envoyé quand `GRPC_SSL_SNI=yes`.                                                                                |
| `GRPC_SSL_VERIFY`                       | `no`    | multisite | non      | **Vérification SSL :** Active/désactive la vérification du certificat de l'amont gRPC.                                                    |
| `GRPC_SSL_TRUSTED_CERTIFICATE_PRIORITY` | `file`  | multisite | non      | **Priorité du certificat de confiance :** Source du lot de CA, `file` ou `data`.                                                          |
| `GRPC_SSL_TRUSTED_CERTIFICATE`          |         | multisite | non      | **Chemin du certificat de confiance :** Chemin vers un lot de CA PEM lisible par le scheduler (priorité `file`).                          |
| `GRPC_SSL_TRUSTED_CERTIFICATE_DATA`     |         | multisite | non      | **Données du certificat de confiance :** Lot de CA en base64 ou PEM en clair (priorité `data`).                                           |
| `GRPC_SSL_VERIFY_DEPTH`                 | `1`     | multisite | non      | **Profondeur de vérification SSL :** Profondeur de vérification dans la chaîne de certificats de l'amont.                                 |
| `GRPC_SSL_CLIENT_CERT_PRIORITY`         | `file`  | multisite | non      | **Priorité du certificat client :** Source du certificat et de la clé client, `file` ou `data`.                                           |
| `GRPC_SSL_CLIENT_CERT`                  |         | multisite | non      | **Chemin du certificat client :** Certificat client PEM présenté à l'amont pour le TLS mutuel (priorité `file`).                          |
| `GRPC_SSL_CLIENT_CERT_DATA`             |         | multisite | non      | **Données du certificat client :** Certificat client en base64 ou PEM en clair (priorité `data`).                                         |
| `GRPC_SSL_CLIENT_KEY`                   |         | multisite | non      | **Chemin de la clé client :** Clé privée PEM correspondant au certificat client (priorité `file`). Elle ne doit pas être chiffrée.        |
| `GRPC_SSL_CLIENT_KEY_DATA`              |         | multisite | non      | **Données de la clé client :** Clé privée client en base64 ou PEM en clair (priorité `data`).                                             |
| `GRPC_SSL_CRL`                          |         | multisite | non      | **Chemin de la CRL :** Liste de révocation PEM appliquée lors de la vérification de l'amont ; appliquée uniquement lorsque `GRPC_SSL_VERIFY=yes`. Prioritaire sur le paramètre de données de la CRL ; un chemin défini mais manquant est une erreur et le paramètre de données n'est pas utilisé comme repli. |
| `GRPC_SSL_CRL_DATA`                     |         | multisite | non      | **Données de la CRL :** Liste de révocation en base64 ou PEM en clair. Utilisée uniquement lorsque le chemin de la CRL est vide.           |
| `GRPC_SSL_PROTOCOLS`                    |         | multisite | non      | **Protocoles SSL de l'amont :** Versions TLS proposées à l'amont. Vide conserve la valeur par défaut de NGINX.                            |
| `GRPC_SSL_CIPHERS`                      |         | multisite | non      | **Suites de chiffrement SSL de l'amont :** Chaîne de suites de chiffrement proposée à l'amont. Vide conserve la valeur par défaut de NGINX. |
| `GRPC_NEXT_UPSTREAM`                    |         | multisite | oui      | **Conditions de next upstream :** Valeur de `grpc_next_upstream`.                                                                         |
| `GRPC_NEXT_UPSTREAM_TIMEOUT`            |         | multisite | oui      | **Timeout de next upstream :** Valeur de `grpc_next_upstream_timeout`.                                                                    |
| `GRPC_NEXT_UPSTREAM_TRIES`              |         | multisite | oui      | **Essais de next upstream :** Valeur de `grpc_next_upstream_tries`.                                                                       |
| `GRPC_AUTH_REQUEST`                     |         | multisite | oui      | **Auth Request :** Valeur pour `auth_request`, pour s'authentifier via un fournisseur externe.                                            |
| `GRPC_AUTH_REQUEST_SIGNIN_URL`          |         | multisite | oui      | **URL de connexion Auth Request :** Cible de redirection lorsque l'auth request renvoie 401. Les fragments (`#`) sont pris en charge.      |
| `GRPC_AUTH_REQUEST_SET`                 |         | multisite | oui      | **Auth Request Set :** Liste séparée par des `;` de valeurs `auth_request_set`.                                                           |
| `GRPC_INCLUDES`                         |         | multisite | oui      | **Includes additionnels :** Fichiers `include` séparés par des espaces dans le bloc gRPC `location`.                                      |
| `GRPC_MAX_CLIENT_SIZE`                  |         | multisite | oui      | **Taille maximale du corps :** Valeur pour `client_max_body_size` dans cette location (`0` pour illimité). Retombe sur `MAX_CLIENT_SIZE` du service. |

`GRPC_HOST`, `GRPC_URL`, `GRPC_HEADERS`, `GRPC_HIDE_HEADERS`, `GRPC_HEADERS_CLIENT`, `GRPC_PASS_HEADERS`, `GRPC_IGNORE_HEADERS`, `GRPC_BUFFER_SIZE`, `GRPC_CONNECT_TIMEOUT`, `GRPC_READ_TIMEOUT`, `GRPC_SEND_TIMEOUT`, `GRPC_SOCKET_KEEPALIVE`, `GRPC_NEXT_UPSTREAM{,_TIMEOUT,_TRIES}`, `GRPC_AUTH_REQUEST{,_SIGNIN_URL,_SET}`, `GRPC_INCLUDES` et `GRPC_MAX_CLIENT_SIZE` prennent en charge les suffixes numériques pour plusieurs upstreams/locations (`GRPC_HOST_2`, `GRPC_URL_2`, ...). `GRPC_HEADERS_CLIENT` suit la sémantique `add_header` de NGINX (ajoutez `always` si nécessaire). Les URL de connexion conservent la prise en charge des fragments (`#`). ModSecurity reste désactivé dans les locations gRPC.

!!! warning "ModSecurity sur les locations gRPC"
    ModSecurity est actuellement désactivé automatiquement dans les blocs gRPC `location` générés par ce plugin, car ModSecurity ne prend pas en charge de manière fiable les schémas de trafic gRPC.

!!! warning "Flux longue durée et timeouts du cœur"
    Les RPC longue durée ou en streaming peuvent nécessiter des valeurs plus élevées de `CLIENT_BODY_TIMEOUT` et `CLIENT_HEADER_TIMEOUT`. Définissez-les pour le service gRPC dans les paramètres du plugin General ; gardez le `CLIENT_HEADER_TIMEOUT` global court pour borner les handshakes TLS et la durée de vie des anciens workers après un rechargement.

!!! tip "Plusieurs backends gRPC"
    Utilisez des paramètres suffixés pour plusieurs routes :
    - `GRPC_HOST`, `GRPC_URL`
    - `GRPC_HOST_2`, `GRPC_URL_2`
    - `GRPC_HOST_3`, `GRPC_URL_3`

### Exemples de configuration

=== "Proxy gRPC de base"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpc://grpcbin:9000"
    GRPC_URL: "/"
    GRPC_CONNECT_TIMEOUT: "10s"
    GRPC_READ_TIMEOUT: "300s"
    GRPC_SEND_TIMEOUT: "300s"
    ```

=== "Upstream TLS (grpcs + SNI)"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpcs://internal-grpc.example.net:443"
    GRPC_URL: "/"
    GRPC_SSL_SNI: "yes"
    GRPC_SSL_SNI_NAME: "internal-grpc.example.net"
    ```

=== "Plusieurs chemins / backends"

    ```yaml
    USE_GRPC: "yes"

    GRPC_HOST: "grpc://user-service:50051"
    GRPC_URL: "/users.UserService/"

    GRPC_HOST_2: "grpc://billing-service:50052"
    GRPC_URL_2: "/billing.BillingService/"

    GRPC_HOST_3: "grpc://inventory-service:50053"
    GRPC_URL_3: "/inventory.InventoryService/"
    ```

=== "En-têtes et politique de retry"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpc://grpcbin:9000"
    GRPC_URL: "/"
    GRPC_HEADERS: "x-request-source bunkerweb;x-env production"
    GRPC_NEXT_UPSTREAM: "error timeout http_502"
    GRPC_NEXT_UPSTREAM_TIMEOUT: "15s"
    GRPC_NEXT_UPSTREAM_TRIES: "3"
    ```

## Gzip

Prise en charge STREAM :x:

Le plugin GZIP compresse les réponses HTTP avec l’algorithme gzip pour réduire la bande passante et accélérer le chargement des pages.

### Fonctionnement

1. BunkerWeb détecte si le client supporte gzip.
2. Si oui, la réponse est compressée au niveau configuré.
3. Les en‑têtes indiquent l’usage de gzip.
4. Le navigateur décompresse avant l’affichage.
5. La bande passante et les temps de chargement diminuent, améliorant les performances globales du site.

### Comment l’utiliser

1. Activer : mettez le paramètre `USE_GZIP` à `yes` (désactivé par défaut).
2. Types MIME : définir `GZIP_TYPES`.
3. Taille minimale : `GZIP_MIN_LENGTH` pour éviter les très petits fichiers.
4. Niveau de compression : `GZIP_COMP_LEVEL` (1–9).
5. Contenu proxifié : ajuster `GZIP_PROXIED`.

### Paramètres

| Paramètre         | Défaut                                                                                                                                                                                                                                                                                                                                                                                                                           | Contexte  | Multiple | Description                                                                             |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | -------- | --------------------------------------------------------------------------------------- |
| `USE_GZIP`        | `no`                                                                                                                                                                                                                                                                                                                                                                                                                             | multisite | non      | Activer la compression gzip.                                                            |
| `GZIP_TYPES`      | `application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml` | multisite | non      | Types MIME compressés.                                                                  |
| `GZIP_MIN_LENGTH` | `1000`                                                                                                                                                                                                                                                                                                                                                                                                                           | multisite | non      | Taille minimale (octets) pour appliquer la compression.                                 |
| `GZIP_COMP_LEVEL` | `5`                                                                                                                                                                                                                                                                                                                                                                                                                              | multisite | non      | Niveau 1–9 : plus haut = meilleure compression mais plus de CPU.                        |
| `GZIP_PROXIED`    | `no-cache no-store private expired auth`                                                                                                                                                                                                                                                                                                                                                                                         | multisite | non      | Précise quels contenus proxifiés doivent être compressés selon les en‑têtes de réponse. |

!!! tip "Niveau de compression"
    `5` est un bon compromis. Statique/CPU dispo : 7–9. Dynamique/CPU limité : 1–3.

!!! info "Compatibilité navigateurs"
    GZIP est pris en charge par tous les navigateurs modernes et constitue depuis longtemps la méthode de compression standard des réponses HTTP, avec une excellente compatibilité entre appareils et navigateurs.

!!! warning "Compression vs utilisation CPU"
    La compression GZIP réduit la bande passante et améliore les temps de chargement, mais les niveaux de compression élevés consomment plus de CPU. Pour les sites à fort trafic, trouvez le bon équilibre entre efficacité de compression et performance serveur.

### Exemples

=== "Basique"

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json application/xml text/css text/html text/javascript text/plain text/xml"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "5"
    ```

=== "Compression maximale"

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml"
    GZIP_MIN_LENGTH: "500"
    GZIP_COMP_LEVEL: "9"
    GZIP_PROXIED: "any"
    ```

=== "Performance équilibrée"

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json text/css text/html text/javascript text/plain"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "3"
    GZIP_PROXIED: "no-cache no-store private expired"
    ```

=== "Contenu proxifié"

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json text/css text/html text/javascript"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "4"
    GZIP_PROXIED: "any"
    ```

## Headers

Prise en charge STREAM :x:

Les en-têtes HTTP jouent un rôle crucial dans la sécurité. Le plugin Headers offre une gestion robuste des en-têtes HTTP standards et personnalisés, améliorant ainsi la sécurité et les fonctionnalités. Il applique dynamiquement des mesures de sécurité, telles que [HSTS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Strict-Transport-Security), [CSP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy) (y compris un mode de rapport seul), et l'injection d'en-têtes personnalisés, tout en empêchant les fuites d'informations.

**Comment ça marche**

1. Lorsqu'un client demande du contenu depuis votre site web, BunkerWeb traite les en-têtes de la réponse.
2. Les en-têtes de sécurité sont appliqués conformément à votre configuration.
3. Des en-têtes personnalisés peuvent être ajoutés pour fournir des informations ou des fonctionnalités supplémentaires aux clients.
4. Les en-têtes indésirables qui pourraient révéler des informations sur le serveur sont automatiquement supprimés.
5. Les cookies sont modifiés pour inclure les attributs de sécurité appropriés en fonction de vos paramètres.
6. Les en-têtes des serveurs en amont peuvent être préservés de manière sélective lorsque cela est nécessaire.

### Comment l’utiliser

Suivez ces étapes pour configurer et utiliser la fonctionnalité Headers :

1.  **Configurer les en-têtes de sécurité :** Définissez des valeurs pour les en-têtes courants.
2.  **Ajouter des en-têtes personnalisés :** Définissez les en-têtes personnalisés à l'aide du paramètre `CUSTOM_HEADER`.
3.  **Supprimer les en-têtes indésirables :** Utilisez `REMOVE_HEADERS` pour vous assurer que les en-têtes qui pourraient exposer des détails sur le serveur sont supprimés.
4.  **Définir la sécurité des cookies :** Activez une sécurité robuste des cookies en configurant `COOKIE_FLAGS` et en réglant `COOKIE_AUTO_SECURE_FLAG` sur `yes` pour que l'attribut Secure soit automatiquement ajouté sur les connexions HTTPS.
5.  **Préserver les en-têtes en amont :** Spécifiez les en-têtes en amont à conserver en utilisant `KEEP_UPSTREAM_HEADERS`.
6.  **Tirer parti de l'application conditionnelle des en-têtes :** Si vous souhaitez tester des politiques sans interruption, activez le mode [CSP Report-Only](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy-Report-Only) via `CONTENT_SECURITY_POLICY_REPORT_ONLY`.

### Guide de configuration

=== "En-têtes de sécurité"

    **Aperçu**

    Les en-têtes de sécurité renforcent la communication sécurisée, restreignent le chargement des ressources et préviennent les attaques comme le clickjacking et l'injection. Des en-têtes correctement configurés créent une couche de défense robuste pour votre site web.

    !!! success "Avantages des en-têtes de sécurité"
        - **HSTS :** Assure que toutes les connexions sont chiffrées, protégeant contre les attaques de rétrogradation de protocole.
        - **CSP :** Empêche l'exécution de scripts malveillants, réduisant le risque d'attaques XSS.
        - **X-Frame-Options :** Bloque les tentatives de clickjacking en contrôlant l'intégration des iframes.
        - **Referrer Policy :** Limite les fuites d'informations sensibles via les en-têtes referrer.

    | Paramètre                             | Défaut                                                                                              | Contexte  | Multiple | Description                                                                                                                                               |
    | ------------------------------------- | --------------------------------------------------------------------------------------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `STRICT_TRANSPORT_SECURITY`           | `max-age=63072000; includeSubDomains; preload`                                                      | multisite | non      | **HSTS :** Force les connexions HTTPS sécurisées, réduisant les risques d'attaques de type "man-in-the-middle".                                           |
    | `CONTENT_SECURITY_POLICY`             | `object-src 'none'; form-action 'self'; frame-ancestors 'self';`                                    | multisite | non      | **CSP :** Restreint le chargement des ressources aux sources de confiance, atténuant les attaques de type cross-site scripting et d'injection de données. |
    | `CONTENT_SECURITY_POLICY_REPORT_ONLY` | `no`                                                                                                | multisite | non      | **Mode rapport CSP :** Signale les violations sans bloquer le contenu, aidant à tester les politiques de sécurité tout en capturant les journaux.         |
    | `X_FRAME_OPTIONS`                     | `SAMEORIGIN`                                                                                        | multisite | non      | **X-Frame-Options :** Empêche le clickjacking en contrôlant si votre site peut être intégré dans une frame.                                               |
    | `X_CONTENT_TYPE_OPTIONS`              | `nosniff`                                                                                           | multisite | non      | **X-Content-Type-Options :** Empêche les navigateurs de "MIME-sniffer", protégeant contre les attaques de type "drive-by download".                       |
    | `X_DNS_PREFETCH_CONTROL`              | `off`                                                                                               | multisite | non      | **X-DNS-Prefetch-Control :** Régule le préchargement DNS pour réduire les requêtes réseau involontaires et améliorer la confidentialité.                  |
    | `REFERRER_POLICY`                     | `strict-origin-when-cross-origin`                                                                   | multisite | non      | **Politique de Referrer :** Contrôle la quantité d'informations de référent envoyées, protégeant la vie privée de l'utilisateur.                          |
    | `PERMISSIONS_POLICY`                  | `accelerometer=(), ambient-light-sensor=(), attribution-reporting=(), autoplay=(), bluetooth=(), ...` | multisite | non      | **Politique de permissions :** Restreint l'accès aux fonctionnalités du navigateur, réduisant les vecteurs d'attaque potentiels.                          |
    | `KEEP_UPSTREAM_HEADERS`               | `Content-Security-Policy Content-Security-Policy-Report-Only Permissions-Policy X-Frame-Options`                                        | multisite | non      | **Conserver les en-têtes :** Préserve les en-têtes en amont sélectionnés, facilitant l'intégration héritée tout en maintenant la sécurité.                |

    !!! tip "Bonnes pratiques"
        - Révisez et mettez à jour régulièrement vos en-têtes de sécurité pour vous conformer aux normes de sécurité en constante évolution.
        - Utilisez des outils comme [Mozilla Observatory](https://observatory.mozilla.org/) pour valider la configuration de vos en-têtes.
        - Testez la CSP en mode `Report-Only` avant de l'appliquer pour éviter de casser des fonctionnalités.
        - En mode `Report-Only`, un en-tête `Content-Security-Policy` ou `Content-Security-Policy-Report-Only` fourni par l'amont est conservé par défaut (`KEEP_UPSTREAM_HEADERS`) ; retirez le nom de l'en-tête de ce paramètre pour que la politique de BunkerWeb prenne le dessus.
        - La `PERMISSIONS_POLICY` par défaut bloque également les client hints (directives `ch-*`) ; si un service dépend d'`Accept-CH` (par exemple des images adaptatives basées sur les client hints ou la détection du mode sombre via `Sec-CH-Prefers-Color-Scheme`), personnalisez `PERMISSIONS_POLICY` pour réautoriser les fonctionnalités `ch-*` nécessaires (par exemple `ch-dpr=(self)`).
        - La `PERMISSIONS_POLICY` par défaut interdit `unbounded-element`.

=== "Paramètres des cookies"

    **Aperçu**

    Des paramètres de cookies appropriés garantissent la sécurité des sessions utilisateur en empêchant le détournement, la fixation et le cross-site scripting. Les cookies sécurisés maintiennent l'intégrité de la session sur HTTPS et améliorent la protection globale des données des utilisateurs.

    !!! success "Avantages des cookies sécurisés"
        - **Attribut HttpOnly :** Empêche les scripts côté client d'accéder aux cookies, atténuant les risques XSS.
        - **Attribut SameSite :** Réduit les attaques CSRF en restreignant l'utilisation des cookies inter-origines.
        - **Attribut Secure :** Assure que les cookies ne sont transmis que sur des connexions HTTPS chiffrées.

    | Paramètre                 | Défaut                    | Contexte  | Multiple | Description                                                                                                                                                                                   |
    | ------------------------- | ------------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `COOKIE_FLAGS`            | `* HttpOnly SameSite=Lax` | multisite | oui      | **Attributs de cookie :** Ajoute automatiquement des attributs de sécurité tels que HttpOnly et SameSite, protégeant les cookies de l'accès par des scripts côté client et des attaques CSRF. |
    | `COOKIE_AUTO_SECURE_FLAG` | `yes`                     | multisite | non      | **Attribut Secure automatique :** Assure que les cookies ne sont envoyés que sur des connexions HTTPS sécurisées en ajoutant automatiquement l'attribut Secure. Un cookie qui mentionne seulement « secure » dans son nom, sa valeur, son `Path` ou son `Domain` reçoit quand même l'attribut ; un cookie qui porte déjà un attribut `Secure`, quelle que soit la casse, n'en reçoit pas un second. |

    !!! tip "Bonnes pratiques"
        - Utilisez `SameSite=Strict` pour les cookies sensibles afin d'empêcher l'accès inter-origines.
        - Utilisez `SameSite=None` uniquement lorsque les cookies doivent être envoyés dans un contexte intersite (par ex. callbacks SSO ou contenu intégré) ; les navigateurs exigent alors l'attribut `Secure`, gardez donc `COOKIE_AUTO_SECURE_FLAG` activé ou ajoutez `Secure` explicitement.
        - Si la réponse de l'upstream définit déjà une autre valeur `SameSite`, BunkerWeb ajoute la valeur configurée au lieu de la remplacer ; les navigateurs appliquent le dernier attribut `SameSite`, c'est donc la valeur de `COOKIE_FLAGS` qui s'applique.
        - Auditez régulièrement vos paramètres de cookies pour assurer la conformité avec les réglementations de sécurité et de confidentialité.
        - Évitez de définir des cookies sans l'attribut Secure dans les environnements de production.

    !!! example "SameSite=None pour les cookies intersites"
        ```yaml
        COOKIE_FLAGS: "* HttpOnly SameSite=None"
        COOKIE_AUTO_SECURE_FLAG: "yes"
        ```

=== "En-têtes personnalisés"

    **Aperçu**

    Les en-têtes personnalisés vous permettent d'ajouter des en-têtes HTTP spécifiques pour répondre aux exigences de l'application ou de performance. Ils offrent de la flexibilité mais doivent être configurés avec soin pour éviter d'exposer des détails sensibles du serveur.

    !!! success "Avantages des en-têtes personnalisés"
        - Améliorez la sécurité en supprimant les en-têtes inutiles qui pourraient divulguer des détails sur le serveur.
        - Ajoutez des en-têtes spécifiques à l'application pour améliorer la fonctionnalité ou le débogage.

    | Paramètre        | Défaut                                                                               | Contexte  | Multiple | Description                                                                                                                                                                             |
    | ---------------- | ------------------------------------------------------------------------------------ | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `CUSTOM_HEADER`  |                                                                                      | multisite | oui      | **En-tête personnalisé :** Permet d'ajouter des en-têtes définis par l'utilisateur au format NomEnTete: ValeurEnTete pour des améliorations de sécurité ou de performance spécialisées. |
    | `REMOVE_HEADERS` | `Server Expect-CT X-Powered-By X-AspNet-Version X-AspNetMvc-Version Public-Key-Pins` | multisite | non      | **Supprimer les en-têtes :** Spécifie les en-têtes à supprimer, réduisant ainsi le risque d'exposer des détails internes du serveur et des vulnérabilités connues.                      |

    !!! warning "Considérations de sécurité"
        - Évitez d'exposer des informations sensibles via des en-têtes personnalisés.
        - Révisez et mettez à jour régulièrement les en-têtes personnalisés pour les aligner sur les exigences de votre application.

    !!! tip "Bonnes pratiques"
        - Utilisez `REMOVE_HEADERS` pour supprimer les en-têtes comme `Server` et `X-Powered-By` afin de réduire les risques de prise d'empreintes.
        - Testez les en-têtes personnalisés dans un environnement de pré-production avant de les déployer en production.

### Exemples de configuration

=== "En-têtes de sécurité de base"

    Une configuration standard avec les en-têtes de sécurité essentiels :

    ```yaml
    STRICT_TRANSPORT_SECURITY: "max-age=63072000; includeSubDomains; preload"
    CONTENT_SECURITY_POLICY: "default-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'self'"
    X_FRAME_OPTIONS: "SAMEORIGIN"
    X_CONTENT_TYPE_OPTIONS: "nosniff"
    REFERRER_POLICY: "strict-origin-when-cross-origin"
    REMOVE_HEADERS: "Server X-Powered-By X-AspNet-Version"
    ```

=== "Sécurité des cookies renforcée"

    Configuration avec des paramètres de sécurité des cookies robustes :

    ```yaml
    COOKIE_FLAGS: "* HttpOnly SameSite=Strict"
    COOKIE_FLAGS_2: "session_cookie Secure HttpOnly SameSite=Strict"
    COOKIE_FLAGS_3: "auth_cookie Secure HttpOnly SameSite=Strict"
    COOKIE_AUTO_SECURE_FLAG: "yes"
    ```

=== "En-têtes personnalisés pour API"

    Configuration pour un service API avec des en-têtes personnalisés :

    ```yaml
    CUSTOM_HEADER: "API-Version: 1.2.3"
    CUSTOM_HEADER_2: "Access-Control-Max-Age: 86400"
    CONTENT_SECURITY_POLICY: "default-src 'none'; frame-ancestors 'none'"
    REMOVE_HEADERS: "Server X-Powered-By X-AspNet-Version X-Runtime"
    ```

=== "Content Security Policy - Mode rapport"

    Configuration pour tester la CSP sans casser les fonctionnalités :

    ```yaml
    CONTENT_SECURITY_POLICY: "default-src 'self'; script-src 'self' https://trusted-cdn.example.com; img-src 'self' data: https://*.example.com; style-src 'self' 'unsafe-inline' https://trusted-cdn.example.com; connect-src 'self' https://api.example.com; object-src 'none'; frame-ancestors 'self'; form-action 'self'; base-uri 'self'; report-uri https://example.com/csp-reports"
    CONTENT_SECURITY_POLICY_REPORT_ONLY: "yes"
    ```

## HTML injection

Prise en charge STREAM :x:

Le plugin d’injection HTML permet d’ajouter du code HTML personnalisé dans les pages de votre site juste avant `</body>` ou `</head>`. Idéal pour intégrer des scripts d’analytics, pixels de tracking, JS/CSS personnalisés ou des intégrations tierces sans modifier le code source de votre application.

Comment ça marche :

1. À la livraison d’une page, BunkerWeb inspecte la réponse HTML.
2. Si l’injection « body » est configurée, il insère votre HTML juste avant `</body>`.
3. Si l’injection « head » est configurée, il insère votre HTML juste avant `</head>`.
4. L’insertion s’applique automatiquement à toutes les pages HTML servies.
5. Cela permet d’ajouter scripts, styles ou autres éléments sans modifier le code de votre application.
6. La page de challenge antibot et les pages d’erreur de BunkerWeb ne sont pas modifiées : elles sont générées par BunkerWeb et leur Content Security Policy bloquerait de toute façon le code injecté.

### Comment l’utiliser

1. Préparez votre HTML personnalisé.
2. Choisissez l’emplacement : `<head>`, `<body>`, ou les deux.
3. Renseignez `INJECT_HEAD` et/ou `INJECT_BODY` avec votre code.
4. Laissez BunkerWeb gérer le reste : une fois configuré, le HTML sera injecté automatiquement dans toutes les pages HTML servies.

### Paramètres

| Paramètre     | Défaut | Contexte  | Multiple | Description                        |
| ------------- | ------ | --------- | -------- | ---------------------------------- |
| `INJECT_HEAD` |        | multisite | non      | Code HTML injecté avant `</head>`. |
| `INJECT_BODY` |        | multisite | non      | Code HTML injecté avant `</body>`. |

Les valeurs de `INJECT_HEAD` et `INJECT_BODY` sont insérées comme du HTML littéral : les guillemets et les barres obliques inverses ne nécessitent aucun échappement supplémentaire pour NGINX. Si vous aviez ajouté `\'` manuellement pour contourner le problème, retirez la barre oblique inverse. Conservez l’échappement requis par votre format de configuration (comme YAML) ; l’expansion des variables NGINX (`$variable`) reste inchangée.

!!! tip "Bonnes pratiques"
    - Placez de préférence les scripts JS en fin de body pour éviter de bloquer le rendu.
    - Mettez le CSS et le JS critique dans le head pour éviter le flash de contenu non stylé.
    - Attention au contenu injecté qui pourrait casser le site.

!!! info "Cas d’utilisation courants"
    - Ajouter des scripts d’analytics comme Google Analytics ou Matomo.
    - Intégrer des widgets de chat ou des outils de support client.
    - Inclure des pixels de suivi pour des campagnes marketing.
    - Ajouter des styles CSS personnalisés ou des fonctionnalités JavaScript.
    - Inclure des bibliothèques tierces sans modifier le code de votre application.

### Exemples

=== "Google Analytics"

    ```yaml
    INJECT_HEAD: ""
    INJECT_BODY: '<script async src="https://www.googletagmanager.com/gtag/js?id=G-XXXXXXXXXX"></script><script>window.dataLayer = window.dataLayer || [];function gtag(){dataLayer.push(arguments);}gtag(''js'', new Date());gtag(''config'', ''G-XXXXXXXXXX'');</script>'
    ```

=== "Styles personnalisés"

    ```yaml
    INJECT_HEAD: "<style>body { font-family: 'Arial', sans-serif; } .custom-element { color: blue; }</style>"
    INJECT_BODY: ""
    ```

=== "Intégrations multiples"

    ```yaml
    INJECT_HEAD: "<style>body { font-family: 'Arial', sans-serif; } .notification-banner { background: #f8f9fa; padding: 10px; text-align: center; }</style>"
    INJECT_BODY: '<script src="https://cdn.example.com/js/widget.js"></script><script>initializeWidget(''your-api-key'');</script>'
    ```

=== "Bandeau cookies"

    ```yaml
    INJECT_HEAD: "<style>.cookie-banner { position: fixed; bottom: 0; left: 0; right: 0; background: #f1f1f1; padding: 20px; text-align: center; z-index: 1000; } .cookie-banner button { background: #4CAF50; border: none; color: white; padding: 10px 20px; cursor: pointer; }</style>"
    INJECT_BODY: '<div id="cookie-banner" class="cookie-banner">This website uses cookies to ensure you get the best experience. <button onclick="acceptCookies()">Accept</button></div><script>function acceptCookies() { document.getElementById(''cookie-banner'').style.display = ''none''; localStorage.setItem(''cookies-accepted'', ''true''); } if(localStorage.getItem(''cookies-accepted'') === ''true'') { document.getElementById(''cookie-banner'').style.display = ''none''; }</script>'
    ```

## LDAP SSO <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#ldap-sso-pro).

Prise en charge STREAM :x:

LDAP-based single sign-on plugin with session-backed authentication.

| Paramètre                         | Valeur par défaut                                                                                                       | Contexte  | Multiple | Description                                                                                                                                                                                                |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_LDAP`                        | `no`                                                                                                                    | multisite | non      | Enable or disable LDAP SSO authentication.                                                                                                                                                                 |
| `LDAP_HOST`                       |                                                                                                                         | multisite | non      | LDAP server hostname or IP address.                                                                                                                                                                        |
| `LDAP_PORT`                       | `389`                                                                                                                   | multisite | non      | LDAP server port (389 for LDAP/STARTTLS, 636 for LDAPS).                                                                                                                                                   |
| `LDAP_LDAPS`                      | `no`                                                                                                                    | multisite | non      | Use LDAPS (TLS from connection start).                                                                                                                                                                     |
| `LDAP_STARTTLS`                   | `no`                                                                                                                    | multisite | non      | Use STARTTLS upgrade on LDAP connection.                                                                                                                                                                   |
| `LDAP_SSL_VERIFY`                 | `yes`                                                                                                                   | multisite | non      | Verify server TLS certificate.                                                                                                                                                                             |
| `LDAP_TIMEOUT`                    | `10000`                                                                                                                 | multisite | non      | LDAP socket timeout in milliseconds.                                                                                                                                                                       |
| `LDAP_KEEPALIVE_TIMEOUT`          | `60000`                                                                                                                 | multisite | non      | LDAP keepalive timeout in milliseconds.                                                                                                                                                                    |
| `LDAP_KEEPALIVE_POOL_SIZE`        | `10`                                                                                                                    | multisite | non      | LDAP keepalive connection pool size.                                                                                                                                                                       |
| `LDAP_KEEPALIVE_POOL_NAME`        |                                                                                                                         | multisite | non      | Optional custom LDAP keepalive pool name.                                                                                                                                                                  |
| `LDAP_BIND_DN`                    |                                                                                                                         | multisite | non      | Optional service account DN used to perform LDAP user searches.                                                                                                                                            |
| `LDAP_BIND_PASSWORD`              |                                                                                                                         | multisite | non      | Password for LDAP Bind DN service account.                                                                                                                                                                 |
| `LDAP_USER_SEARCH_BASE_DN`        |                                                                                                                         | multisite | non      | Base DN for user discovery search (enables enterprise search mode when set).                                                                                                                               |
| `LDAP_USER_SEARCH_FILTER`         | `(&(objectClass=person)(\|(uid={username})(mail={username})(sAMAccountName={username})(userPrincipalName={username})))` | multisite | non      | LDAP user search filter template. Use {username} placeholder.                                                                                                                                              |
| `LDAP_AUTHZ_FILTER`               |                                                                                                                         | multisite | non      | Optional extra LDAP authorization filter (AND-ed with user search filter).                                                                                                                                 |
| `LDAP_USER_SEARCH_SCOPE`          | `subtree`                                                                                                               | multisite | non      | LDAP search scope for user lookup.                                                                                                                                                                         |
| `LDAP_USER_SEARCH_DEREF_ALIASES`  | `always`                                                                                                                | multisite | non      | LDAP alias dereferencing mode during user lookup.                                                                                                                                                          |
| `LDAP_USER_SEARCH_SIZE_LIMIT`     | `10`                                                                                                                    | multisite | non      | Maximum number of LDAP entries returned by user search.                                                                                                                                                    |
| `LDAP_USER_SEARCH_TIME_LIMIT`     | `10`                                                                                                                    | multisite | non      | Maximum LDAP user search time in seconds.                                                                                                                                                                  |
| `LDAP_USER_SEARCH_ATTRIBUTES`     | `dn`                                                                                                                    | multisite | non      | Attributes requested during user search (space separated).                                                                                                                                                 |
| `LDAP_USER_SEARCH_DN_FIELD`       | `object_name`                                                                                                           | multisite | non      | Preferred field name in search response to extract user DN (e.g. object_name, dn).                                                                                                                         |
| `LDAP_USER_SEARCH_REQUIRE_UNIQUE` | `yes`                                                                                                                   | multisite | non      | Require exactly one search result before authenticating user.                                                                                                                                              |
| `LDAP_USER_DN_TEMPLATE`           | `uid={username},ou=people,dc=example,dc=com`                                                                            | multisite | non      | User DN template used for direct bind fallback. Must include {username} when set.                                                                                                                          |
| `LDAP_USERNAME_REGEX`             | `^[A-Za-z0-9@._-]+$`                                                                                                    | multisite | non      | PCRE regex used to validate submitted usernames.                                                                                                                                                           |
| `LDAP_LOGIN_PATH`                 | `/ldap/login`                                                                                                           | multisite | non      | Login page path exposed by the LDAP plugin.                                                                                                                                                                |
| `LDAP_LOGOUT_PATH`                | `/ldap/logout`                                                                                                          | multisite | non      | Logout path exposed by the LDAP plugin.                                                                                                                                                                    |
| `LDAP_SESSION_TTL`                | `3600`                                                                                                                  | multisite | non      | LDAP session validity duration in seconds.                                                                                                                                                                 |
| `LDAP_REALM`                      | `LDAP SSO`                                                                                                              | multisite | non      | Authentication realm displayed on LDAP login form.                                                                                                                                                         |
| `LDAP_USER_HEADER`                | `X-User`                                                                                                                | multisite | non      | Header to pass authenticated username to upstream (empty to disable).                                                                                                                                      |
| `LDAP_EMAIL_HEADER`               | `X-Email`                                                                                                               | multisite | non      | Header to pass the user email to upstream (empty to disable). Requires search mode and the email attribute returned by the directory.                                                                      |
| `LDAP_EMAIL_ATTRIBUTE`            | `mail`                                                                                                                  | multisite | non      | LDAP attribute used for the email header (e.g. mail).                                                                                                                                                      |
| `LDAP_GROUPS_HEADER`              | `X-Groups`                                                                                                              | multisite | non      | Header to pass the user groups to upstream (empty to disable). Requires search mode and the groups attribute returned by the directory.                                                                    |
| `LDAP_GROUPS_ATTRIBUTE`           | `memberOf`                                                                                                              | multisite | non      | LDAP attribute used for the groups header (e.g. memberOf).                                                                                                                                                 |
| `LDAP_GROUPS_VALUE`               | `cn`                                                                                                                    | multisite | non      | How to serialize group values: 'cn' forwards only the first RDN value (group name, recommended with a comma separator), 'dn' forwards full group DNs (use a non-comma separator since DNs contain commas). |
| `LDAP_GROUPS_SEPARATOR`           | `,`                                                                                                                     | multisite | non      | Separator used to join multiple group values in the groups header.                                                                                                                                         |
| `LDAP_NAME_HEADER`                | `X-Name`                                                                                                                | multisite | non      | Header to pass the user display name to upstream (empty to disable). Requires search mode and the display name attribute returned by the directory.                                                        |
| `LDAP_NAME_ATTRIBUTE`             | `displayName`                                                                                                           | multisite | non      | LDAP attribute used for the display name header (e.g. displayName, cn).                                                                                                                                    |
| `LDAP_REDIRECT_AFTER_LOGIN`       | `/`                                                                                                                     | multisite | non      | Fallback relative path after successful login when no redirect target is provided.                                                                                                                         |
| `LDAP_REDIRECT_AFTER_LOGOUT`      | `/`                                                                                                                     | multisite | non      | Relative path to redirect users to after logout.                                                                                                                                                           |

## Let's Encrypt

Prise en charge STREAM :white_check_mark:

Le plugin Let’s Encrypt simplifie la gestion des certificats SSL/TLS en automatisant la création, le renouvellement et la configuration de certificats gratuits de Let's Encrypt. Cette fonctionnalité active les connexions HTTPS sécurisées pour vos sites web sans la complexité de la gestion manuelle des certificats, réduisant ainsi les coûts et la charge administrative.

**Comment ça marche :**

1.  Une fois activé, BunkerWeb détecte automatiquement les domaines configurés pour votre site.
2.  BunkerWeb demande des certificats SSL/TLS gratuits à l'autorité de certification de Let's Encrypt.
3.  La propriété du domaine est vérifiée par des défis HTTP (prouvant que vous contrôlez le site) ou des défis DNS (prouvant que vous contrôlez le DNS de votre domaine).
4.  Les certificats sont automatiquement installés et configurés pour vos domaines.
5.  BunkerWeb gère les renouvellements de certificats en arrière-plan avant leur expiration, assurant une disponibilité HTTPS continue.
6.  L'ensemble du processus est entièrement automatisé, ne nécessitant qu'une intervention minimale après la configuration initiale.

!!! info "Prérequis"
    Pour utiliser cette fonctionnalité, assurez-vous que des enregistrements DNS **A** corrects sont configurés pour chaque domaine, pointant vers la ou les IP publiques où BunkerWeb est accessible. Sans une configuration DNS correcte, le processus de vérification de domaine échouera.

### Comment l’utiliser

Suivez ces étapes pour configurer et utiliser la fonctionnalité Let's Encrypt :

1.  **Activer la fonctionnalité :** Mettez le paramètre `AUTO_LETS_ENCRYPT` à `yes` pour activer l'émission et le renouvellement automatiques des certificats.
2.  **Fournir un e-mail de contact (recommandé) :** Saisissez votre adresse e-mail dans le paramètre `EMAIL_LETS_ENCRYPT` pour que Let's Encrypt puisse vous prévenir avant l'expiration d'un certificat. Si vous laissez ce champ vide, BunkerWeb s'enregistrera sans adresse (option Certbot `--register-unsafely-without-email`) et vous ne recevrez aucun rappel ni e-mail de récupération.
3.  **Choisir l'autorité de certification :** Définissez `LETS_ENCRYPT_SERVER` sur `letsencrypt` (par défaut) ou `zerossl`.
4.  **Fournir les identifiants ZeroSSL (si nécessaire) :** En utilisant `zerossl`, renseignez `EMAIL_LETS_ENCRYPT` ou `LETS_ENCRYPT_ZEROSSL_API_KEY` afin que `zerossl-bot` puisse récupérer les identifiants EAB.
5.  **Choisir le type de défi :** Sélectionnez la vérification `http` ou `dns` avec le paramètre `LETS_ENCRYPT_CHALLENGE`.
6.  **Configurer le fournisseur DNS :** Si vous utilisez les défis DNS, spécifiez votre fournisseur DNS et vos identifiants.
7.  **Sélectionner un profil de certificat :** Choisissez votre profil de certificat préféré avec le paramètre `LETS_ENCRYPT_PROFILE` (classic, tlsserver ou shortlived).
8.  **Laissez BunkerWeb s'occuper du reste :** Une fois configuré, les certificats sont automatiquement émis, installés et renouvelés selon les besoins.

!!! tip "Profils de certificat"
    Let's Encrypt propose différents profils de certificat pour différents cas d'usage :

    - **classic** : Certificats à usage général avec une validité de 90 jours et jusqu'à 100 noms (par défaut)
    - **tlsserver** : Optimisé pour l'authentification de serveur TLS avec une validité de 45 jours, jusqu'à 25 noms et une charge utile plus petite
    - **shortlived** : Sécurité renforcée avec une validité de 160 heures pour jusqu'à 25 noms dans les environnements automatisés
    - **custom** : Si votre serveur ACME prend en charge un profil différent, définissez-le avec `LETS_ENCRYPT_CUSTOM_PROFILE`.

!!! info "Disponibilité des profils"
    Notez que les profils `tlsserver` et `shortlived` peuvent ne pas être disponibles dans tous les environnements ou avec tous les clients ACME pour le moment. Le profil `classic` a la compatibilité la plus large et est recommandé pour la plupart des utilisateurs. Si un profil sélectionné n'est pas disponible, le système basculera automatiquement sur le profil `classic`.

### Paramètres de configuration

| Paramètre                                   | Défaut        | Contexte  | Multiple | Description                                                                                                                                                                                                                                                                                                                  |
| ------------------------------------------- | ------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AUTO_LETS_ENCRYPT`                         | `no`          | multisite | no       | **Activer Let's Encrypt :** Mettre à `yes` pour activer l'émission et le renouvellement automatiques des certificats.                                                                                                                                                                                                        |
| `LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` | `yes` | multisite | non | **Refuser les suffixes publics :** refuser les demandes de certificat pour les domaines de la [Public Suffix List](https://publicsuffix.org/) (recommandé). Ne désactivez ce contrôle que pour demander sciemment un certificat couvrant un suffixe public nu. |
| `LETS_ENCRYPT_PASSTHROUGH`                  | `no`          | multisite | no       | **Passer à travers Let's Encrypt :** Mettre à `yes` pour passer les requêtes Let's Encrypt au serveur web. Utile si BunkerWeb est devant un autre reverse proxy gérant le SSL.                                                                                                                                               |
| `EMAIL_LETS_ENCRYPT`                        | `-`           | multisite | no       | **E-mail de contact :** Adresse e-mail utilisée pour les rappels Let's Encrypt. Ne laissez ce champ vide que si vous acceptez de ne recevoir aucun avertissement ni e-mail de récupération (Certbot s'enregistre avec `--register-unsafely-without-email`).                                                                  |
| `LETS_ENCRYPT_SERVER`                       | `letsencrypt` | multisite | no       | **Autorité de certification :** Sélectionnez le serveur ACME utilisé pour l'émission. Options : `letsencrypt` ou `zerossl`.                                                                                                                                                                                                  |
| `LETS_ENCRYPT_ZEROSSL_API_KEY`              |               | multisite | no       | **Clé API ZeroSSL :** Clé optionnelle utilisée par `zerossl-bot` lorsque `LETS_ENCRYPT_SERVER=zerossl`. Si elle est vide, `EMAIL_LETS_ENCRYPT` est utilisé pour récupérer les identifiants EAB.                                                                                                                              |
| `LETS_ENCRYPT_ZEROSSL_API_RETRY`            | `3`           | multisite | no       | **Tentatives API ZeroSSL :** Nombre de tentatives pour les requêtes API ZeroSSL effectuées par `zerossl-bot` (`0` désactive les tentatives).                                                                                                                                                                                 |
| `LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY`      | `2s`          | multisite | no       | **Délai de tentative ZeroSSL :** Délai en secondes entre les tentatives API ZeroSSL dans `zerossl-bot`. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes.                                                                                                                      |
| `LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT`  | `5s`          | multisite | no       | **Délai de connexion ZeroSSL :** Délai de connexion en secondes pour les appels API ZeroSSL dans `zerossl-bot`. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes.                                                                                                              |
| `LETS_ENCRYPT_ZEROSSL_API_MAX_TIME`         | `20s`         | multisite | no       | **Durée maximale de requête ZeroSSL :** Durée totale maximale en secondes pour chaque appel API ZeroSSL dans `zerossl-bot`. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes.                                                                                                  |
| `LETS_ENCRYPT_CHALLENGE`                    | `http`        | multisite | no       | **Type de défi :** Méthode utilisée pour vérifier la propriété du domaine. Options : `http` ou `dns`.                                                                                                                                                                                                                        |
| `LETS_ENCRYPT_DNS_PROVIDER`                 |               | multisite | no       | **Fournisseur DNS :** Pour les défis DNS, le fournisseur à utiliser (ex. : cloudflare, route53, digitalocean).                                                                                                                                                                                                               |
| `LETS_ENCRYPT_DNS_PROPAGATION`              | `default`     | multisite | no       | **Propagation DNS :** Le temps d'attente en secondes pour la propagation DNS. Si aucune valeur n'est fournie, le temps par défaut du fournisseur est utilisé. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes.                                                                |
| `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM`          |               | multisite | yes      | **Élément d'identification :** Éléments de configuration pour l'authentification du fournisseur DNS (ex. : `cloudflare_api_token 123456`). Écrivez la clé, une espace, puis la valeur, et ne mettez pas la clé entre guillemets. Les valeurs peuvent être du texte brut, encodées en base64 ou un objet JSON.                                                                                                      |
| `LETS_ENCRYPT_DNS_CREDENTIAL_DECODE_BASE64` | `yes`         | multisite | no       | **Décoder les identifiants DNS Base64 :** Décoder automatiquement les identifiants du fournisseur DNS encodés en base64 lorsqu'il est défini sur `yes`. Les valeurs au format base64 sont décodées avant utilisation (sauf pour le fournisseur `rfc2136`). Désactivez si vos identifiants sont intentionnellement en base64. |
| `USE_LETS_ENCRYPT_WILDCARD`                 | `no`          | multisite | no       | **Certificats Wildcard :** Si mis à `yes`, crée des certificats wildcard pour tous les domaines. Uniquement disponible avec les défis DNS.                                                                                                                                                                                   |
| `USE_LETS_ENCRYPT_STAGING`                  | `no`          | multisite | no       | **Utiliser Staging :** Si mis à `yes`, utilise l'environnement de staging de Let's Encrypt pour les tests. Les limites de débit y sont plus élevées mais les certificats ne sont pas fiables.                                                                                                                                |
| `LETS_ENCRYPT_CLEAR_OLD_CERTS`              | `no`          | global    | no       | **Effacer les anciens certificats :** Si mis à `yes`, supprime les anciens certificats inutiles lors du renouvellement.                                                                                                                                                                                                      |
| `LETS_ENCRYPT_CONCURRENT_REQUESTS`          | `no`          | global    | no       | **Requêtes concurrentes :** Si mis à `yes`, certbot-new effectue les demandes de certificats en parallèle. À utiliser avec prudence pour éviter les limites de débit.                                                                                                                                                        |
| `LETS_ENCRYPT_PROFILE`                      | `classic`     | multisite | no       | **Profil de certificat :** Sélectionnez le profil à utiliser. Options : `classic` (général), `tlsserver` (optimisé TLS), ou `shortlived` (160 heures).                                                                                                                                                                          |
| `LETS_ENCRYPT_CUSTOM_PROFILE`               |               | multisite | no       | **Profil de certificat personnalisé :** Saisissez un profil personnalisé si votre serveur ACME le supporte. Remplace `LETS_ENCRYPT_PROFILE` s'il est défini.                                                                                                                                                                 |
| `LETS_ENCRYPT_MAX_RETRIES`                  | `0`           | multisite | no       | **Tentatives maximales :** Nombre de tentatives de génération de certificat en cas d'échec. `0` pour désactiver. Utile pour les problèmes réseau temporaires.                                                                                                                                                                |
| `LETS_ENCRYPT_MAX_LOG_BACKUPS`              | `50`          | global    | no       | **Nombre maximal de sauvegardes de logs Certbot :** Nombre de sauvegardes rotatives de `letsencrypt.log` que Certbot conserve par job. La valeur par défaut de Certbot, `1000`, s'accumule vite ; `50` est une limite raisonnable. Définissez `0` pour ne conserver que le log actif.                                        |

!!! info "Information et comportement"
    - Le paramètre `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM` est un paramètre multiple et peut être utilisé pour définir plusieurs éléments pour le fournisseur DNS. Les éléments seront enregistrés dans un fichier de cache, et Certbot lira les informations d'identification à partir de celui-ci.
    - Si aucun paramètre `LETS_ENCRYPT_DNS_PROPAGATION` n'est fourni, le temps de propagation par défaut du fournisseur est utilisé.
    - L'automatisation complète de Let's Encrypt avec le défi `http` fonctionne en mode stream tant que vous ouvrez le port `80/tcp` depuis l'extérieur. Utilisez le paramètre `LISTEN_STREAM_PORT_SSL` pour choisir votre port d'écoute SSL/TLS.
    - Si `LETS_ENCRYPT_PASSTHROUGH` est mis à `yes`, BunkerWeb ne gérera pas les requêtes de défi ACME lui-même mais les transmettra au serveur web backend. Ceci est utile dans les scénarios où BunkerWeb agit comme un reverse proxy devant un autre serveur configuré pour gérer les défis Let's Encrypt. Seul un `GET` ou `HEAD` exact d'un seul jeton sous `/.well-known/acme-challenge/` sans chaîne de requête est exempté : une requête avec une chaîne de requête passe par les contrôles habituels. Cette requête est alors placée en liste blanche et atteint le backend sans aucune autre vérification : antibot, liste noire, limitation du débit des requêtes, Basic Auth et la vérification des bannissements sont tous ignorés pour cette requête (les limites de connexion s'appliquent toujours, NGINX les applique), ce qui est plus que ce qu'ignore un défi servi localement. ModSecurity est aussi ignoré, mais seulement tant que `USE_WHITELIST` vaut `yes` (la valeur par défaut), car la règle qui le désactive pour les clients en liste blanche n'est générée que dans ce cas. Les chemins plus profonds, les autres méthodes et les noms qui n'ont pas la forme d'un jeton subissent les vérifications normales. Le backend reçoit aussi le `Host` demandé, même lorsque `REVERSE_PROXY_CUSTOM_HOST` est défini sur un nom fixe, puisque le défi est validé par rapport à ce nom (une valeur utilisant des variables NGINX continue de s'appliquer).

!!! tip "Défis HTTP vs. DNS"
    **Les défis HTTP** sont plus simples à configurer et fonctionnent bien pour la plupart des sites web :

    - Nécessite que votre site soit publiquement accessible sur le port 80
    - Configuré automatiquement par BunkerWeb
    - Ne peut pas être utilisé pour les certificats wildcard

    **Les défis DNS** offrent plus de flexibilité et sont requis pour les certificats wildcard :

    - Fonctionne même si votre site n'est pas publiquement accessible
    - Nécessite les identifiants de l'API de votre fournisseur DNS
    - Requis pour les certificats wildcard (ex. : *.example.com)
    - Utile lorsque le port 80 est bloqué ou indisponible

!!! warning "Certificats wildcard"
    Les certificats wildcard ne sont disponibles qu'avec les défis DNS. Si vous souhaitez les utiliser, vous devez mettre le paramètre `USE_LETS_ENCRYPT_WILDCARD` à `yes` et configurer correctement les identifiants de votre fournisseur DNS.

!!! warning "Limites de débit"
    Let's Encrypt impose des limites de débit sur l'émission de certificats. Lors du test de configurations, utilisez l'environnement de staging en mettant `USE_LETS_ENCRYPT_STAGING` à `yes` pour éviter d'atteindre les limites de production. Les certificats de staging ne sont pas reconnus par les navigateurs mais sont utiles pour valider votre configuration.

### Fournisseurs DNS supportés

Le plugin réalise les défis DNS-01 avec [certbot-dns-multi](https://github.com/alexzorin/certbot-dns-multi), qui intègre les fournisseurs DNS de [lego](https://go-acme.github.io/lego/dns/). **Les plus de 200 fournisseurs lego sont pris en charge**, au-delà de la liste ci-dessous. Définissez le code dans `LETS_ENCRYPT_DNS_PROVIDER` et les identifiants dans `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM`.

Les noms historiques de BunkerWeb restent acceptés, tout comme les noms natifs des variables lego (par exemple `CF_DNS_API_TOKEN` pour Cloudflare). Ajoutez `_FILE` au nom d'une variable lego pour lire sa valeur depuis un fichier. Consultez la [documentation des fournisseurs DNS lego](https://go-acme.github.io/lego/dns/) pour la liste complète et les variables acceptées.

| Fournisseur       | Description      | Paramètres obligatoires                                                                                      | Paramètres optionnels                                                                                                                                                                                                                                                    | Documentation                                                                                         |
| ----------------- | ---------------- | ------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------- |
| `bunny`           | bunny.net        | `api_key`                                                                                                    |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/mwt/certbot-dns-bunny/blob/main/README.rst)                        |
| `cloudns`         | ClouDNS          | soit `auth_id`, `sub_auth_id`, ou `sub_auth_user`<br>et `auth_password`                                      |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/certbot/certbot/blob/master/certbot-dns-cloudns/README.rst)        |
| `cloudflare`      | Cloudflare       | soit `api_token`<br>soit `email` et `api_key`                                                                |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-cloudflare.readthedocs.io/en/stable/)                             |
| `desec`           | deSEC            | `token`                                                                                                      |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/desec-io/certbot-dns-desec/blob/main/README.md)                    |
| `digitalocean`    | DigitalOcean     | `token`                                                                                                      |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-digitalocean.readthedocs.io/en/stable/)                           |
| `domainoffensive` | Domain-Offensive | `api_token`                                                                                                  |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/domainoffensive/certbot-dns-domainoffensive/blob/master/README.md) |
| `domeneshop`      | Domeneshop       | `client_token`<br>`client_secret`                                                                            |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/domeneshop/certbot-dns-domeneshop/blob/master/README.rst)          |
| `dnsimple`        | DNSimple         | `token`                                                                                                      |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-dnsimple.readthedocs.io/en/stable/)                               |
| `dnsmadeeasy`     | DNS Made Easy    | `api_key`<br>`secret_key`                                                                                    |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-dnsmadeeasy.readthedocs.io/en/stable/)                            |
| `duckdns`         | DuckDNS          | `duckdns_token`                                                                                              |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/infinityofspace/certbot_dns_duckdns/blob/main/Readme.md)           |
| `dynu`            | Dynu             | `auth_token`                                                                                                 |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/bikram990/certbot-dns-dynu/blob/main/README.md)                    |
| `gandi`           | Gandi            | `token`                                                                                                      | `sharing_id`                                                                                                                                                                                                                                                             | [Documentation](https://github.com/bunkerity/certbot-plugin-gandi)                                    |
| `gehirn`          | Gehirn DNS       | `api_token`<br>`api_secret`                                                                                  |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-gehirn.readthedocs.io/en/stable/)                                 |
| `godaddy`         | GoDaddy          | `key`<br>`secret`                                                                                            | `ttl` (défaut : `600`)                                                                                                                                                                                                                                                   | [Documentation](https://github.com/miigotu/certbot-dns-godaddy/blob/main/README.md)                   |
| `google`          | Google Cloud     | `project_id`<br>`private_key_id`<br>`private_key`<br>`client_email`<br>`client_id`<br>`client_x509_cert_url` | `type` (défaut : `service_account`)<br>`auth_uri` (défaut : `https://accounts.google.com/o/oauth2/auth`)<br>`token_uri` (défaut : `https://accounts.google.com/o/oauth2/token`)<br>`auth_provider_x509_cert_url` (défaut : `https://www.googleapis.com/oauth2/v1/certs`) | [Documentation](https://certbot-dns-google.readthedocs.io/en/stable/)                                 |
| `hetzner`         | Hetzner          | `api_token`                                                                                                  |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/ctrlaltcoop/certbot-dns-hetzner/blob/main/README.md)               |
| `infomaniak`      | Infomaniak       | `token`                                                                                                      |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/infomaniak/certbot-dns-infomaniak/blob/main/README.rst)            |
| `ionos`           | IONOS            | `prefix`<br>`secret`                                                                                         | `endpoint` (défaut : `https://api.hosting.ionos.com`)                                                                                                                                                                                                                    | [Documentation](https://github.com/helgeerbe/certbot-dns-ionos/blob/master/README.md)                 |
| `linode`          | Linode           | `key`                                                                                                        |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-linode.readthedocs.io/en/stable/)                                 |
| `luadns`          | LuaDNS           | `email`<br>`token`                                                                                           |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-luadns.readthedocs.io/en/stable/)                                 |
| `njalla`          | Njalla           | `token`                                                                                                      |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/chaptergy/certbot-dns-njalla/blob/main/README.md)                  |
| `nsone`           | NS1              | `api_key`                                                                                                    |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-nsone.readthedocs.io/en/stable/)                                  |
| `ovh`             | OVH              | `application_key`<br>`application_secret`<br>`consumer_key`                                                  | `endpoint` (défaut : `ovh-eu`)                                                                                                                                                                                                                                           | [Documentation](https://certbot-dns-ovh.readthedocs.io/en/stable/)                                    |
| `pdns`            | PowerDNS         | `endpoint`<br>`api_key`<br>`server_id` (default: `localhost`)<br>`disable_notify` (default: `false`)         |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/kaechele/certbot-dns-pdns/blob/main/README.md)                     |
| `porkbun`         | Porkbun          | `api_key`<br>`secret_api_key`                                                                                |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/infinityofspace/certbot_dns_porkbun/blob/main/Readme.md)           |
| `rfc2136`         | RFC 2136         | `server`<br>`name`<br>`secret`                                                                               | `port` (défaut : `53`)<br>`algorithm` (défaut : `HMAC-SHA512`)<br>`sign_query` (défaut : `false`)                                                                                                                                                                        | [Documentation](https://certbot-dns-rfc2136.readthedocs.io/en/stable/)                                |
| `route53`         | Amazon Route 53  | `access_key_id`<br>`secret_access_key`                                                                       |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-route53.readthedocs.io/en/stable/)                                |
| `sakuracloud`     | Sakura Cloud     | `api_token`<br>`api_secret`                                                                                  |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-sakuracloud.readthedocs.io/en/stable/)                            |
| `scaleway`        | Scaleway         | `application_token`                                                                                          |                                                                                                                                                                                                                                                                          | [Documentation](https://github.com/vanonox/certbot-dns-scaleway/blob/main/README.rst)                 |
| `transip`         | TransIP          | `key_file`<br>`username`                                                                                     |                                                                                                                                                                                                                                                                          | [Documentation](https://certbot-dns-transip.readthedocs.io/en/stable/)                                |

!!! info "Autres fournisseurs et noms d'identifiants lego"
    Le tableau conserve les fournisseurs documentés historiquement et leurs anciennes clés. Pour tout autre fournisseur lego, utilisez son code et les noms de variables lego dans les entrées `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM`. Certains alias historiques diffèrent : `google` → `gcloud`, `nsone` → `ns1`, `gandi` → `gandiv5`, `rfc2136` → `dnsupdate`, `domainoffensive` → `dode`. Les deux noms sont acceptés.

### Exemples de configuration

=== "Défi HTTP de base"

    Configuration simple utilisant les défis HTTP pour un seul domaine :

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "http"
    ```

=== "DNS Cloudflare avec Wildcard"

    Configuration pour les certificats wildcard utilisant le DNS de Cloudflare :

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "cloudflare"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "api_token VOTRE_JETON_API"
    USE_LETS_ENCRYPT_WILDCARD: "yes"
    ```

=== "Configuration AWS Route53"

    Configuration utilisant Amazon Route53 pour les défis DNS :

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "route53"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "aws_access_key_id VOTRE_CLE_ACCES"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_2: "aws_secret_access_key VOTRE_CLE_SECRETE"
    ```

=== "Test avec l'environnement de Staging et tentatives"

    Configuration pour tester la configuration avec l'environnement de staging et des paramètres de tentatives améliorés :

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "http"
    USE_LETS_ENCRYPT_STAGING: "yes"
    LETS_ENCRYPT_MAX_RETRIES: "5"
    ```

=== "DigitalOcean avec temps de propagation personnalisé"

    Configuration utilisant le DNS de DigitalOcean avec un temps d'attente de propagation plus long :

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "digitalocean"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "token VOTRE_JETON_API"
    LETS_ENCRYPT_DNS_PROPAGATION: "120"
    ```

=== "Google Cloud DNS"

    Configuration utilisant Google Cloud DNS avec les informations d'identification d'un compte de service :

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "google"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "project_id votre-id-projet"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_2: "private_key_id votre-id-cle-privee"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_3: "private_key votre-cle-privee"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_4: "client_email votre-email-compte-service"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_5: "client_id votre-id-client"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_6: "client_x509_cert_url votre-url-cert"
    ```

### Certificats pour les IPv4 publiques

Les adresses IPv4 publiques dans SERVER_NAME nécessitent LETS_ENCRYPT_SERVER=letsencrypt, LETS_ENCRYPT_CHALLENGE=http et LETS_ENCRYPT_PROFILE=shortlived ; IPv6 et les adresses non publiques sont refusées.

Un identifiant IP ne nécessite pas de DNS. Le port 80 doit atteindre BunkerWeb directement pour HTTP-01. Gardez DISABLE_DEFAULT_SERVER_STRICT_SNI=no, car les clients IP omettent généralement le SNI. Sans SNI, le certificat est sélectionné uniquement si l’adresse IPv4 locale de destination est configurée dans SERVER_NAME et présente dans ses SAN IP. Aucun repli vers le seul certificat IP en cache : derrière un NAT, l’adresse locale doit correspondre à l’adresse publique configurée. HTTP Host ne sélectionne pas le certificat. Le certificat personnalisé du serveur par défaut garde la priorité. Le comportement des certificats DNS et les permissions des comptes restent inchangés.

En mode mono-site (`MULTISITE=no`), les autres entrées de `SERVER_NAME` sont des alias de la première et figurent toutes dans le même certificat. Lorsque des noms (noms d'hôte ou adresses IP) sont ajoutés à un service qui possède déjà un certificat, BunkerWeb l'étend et conserve le certificat actuel si la validation d'un nouveau nom échoue. Retirer ou remplacer un nom, ou modifier les identifiants DNS, le profil, l'indicateur staging ou le serveur ACME, commande un nouveau certificat. Un renouvellement forcé de ce type commande dans un répertoire temporaire et ne remplace le certificat actuel qu'une fois le nouveau installé : une commande en échec laisse donc le service sur son certificat actuel. Le job de renouvellement signale aussi un échec d'enregistrement des certificats renouvelés dans la base de données (statut de sortie `2`, ou `3` si un certificat a été renouvelé) au lieu de réussir.

```env
SERVER_NAME=<PUBLIC_IPV4>
AUTO_LETS_ENCRYPT=yes
LETS_ENCRYPT_SERVER=letsencrypt
LETS_ENCRYPT_CHALLENGE=http
LETS_ENCRYPT_PROFILE=shortlived
DISABLE_DEFAULT_SERVER_STRICT_SNI=no
```

## Limit

Prise en charge STREAM :warning:

Le plugin Limit permet d’appliquer des politiques de limitation pour garantir un usage équitable et protéger vos ressources contre les abus, les attaques par déni de service (DoS) et la surconsommation. Ces politiques incluent :

- **Le nombre de connexions simultanées par adresse IP** (support STREAM :white_check_mark:)
- **Le nombre de requêtes par adresse IP et par URL sur une période donnée** (support STREAM :x:)
- **Le débit de requêtes agrégé (global) par service, tous clients et URL confondus** (support STREAM :x:)

### Fonctionnement

1.  **Limitation de débit :** Suit le nombre de requêtes de chaque adresse IP cliente vers des URL spécifiques. Si un client dépasse la limite de débit configurée, les requêtes suivantes sont temporairement refusées.
2.  **Limitation de débit globale :** Suit le nombre total de requêtes vers un service, indépendamment de l'adresse IP cliente ou de l'URL, protégeant la capacité de l'origine/backend contre les pics de trafic agrégés. Cette limitation est indépendante de la limitation par IP/URL et est évaluée avant celle-ci.
3.  **Limitation de connexions :** Surveille et restreint le nombre de connexions simultanées de chaque adresse IP cliente. Différentes limites de connexion peuvent être appliquées en fonction du protocole utilisé (HTTP/1, HTTP/2, HTTP/3 ou stream).
4.  Dans tous les cas, les clients qui dépassent les limites définies reçoivent un code de statut HTTP **« 429 - Too Many Requests »**, ce qui aide à prévenir la surcharge du serveur.

### Utilisation

1.  **Activer la limitation de débit de requêtes :** Utilisez `USE_LIMIT_REQ` pour activer la limitation de débit de requêtes et définissez des motifs d'URL avec leurs limites correspondantes.
2.  **Activer la limitation de débit globale :** Utilisez `USE_LIMIT_REQ_GLOBAL` pour plafonner le débit total agrégé de requêtes d'un service, indépendamment de l'adresse IP cliente ou de l'URL, lorsque la protection de la capacité de l'origine prime sur l'équité par client.
3.  **Activer la limitation de connexions :** Utilisez `USE_LIMIT_CONN` pour activer la limitation de connexions et définissez le nombre maximum de connexions simultanées pour différents protocoles.
4.  **Appliquer un contrôle granulaire :** Créez plusieurs règles de limitation de débit pour différentes URL afin de fournir des niveaux de protection variés sur votre site.
5.  **Suivre l'efficacité :** Utilisez l'[interface web](web-ui.md) pour consulter les statistiques sur les requêtes et les connexions limitées.

### Paramètres

=== "Limitation de requêtes"

    | Paramètre        | Défaut | Contexte  | Multiple | Description                                                                                                                                                                  |
    | ---------------- | ------ | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_LIMIT_REQ`  | `yes`  | multisite | non      | **Activer la limitation de requêtes :** Mettre à `yes` pour activer la fonctionnalité de limitation de débit par requêtes.                                                   |
    | `LIMIT_REQ_URL`  | `/`    | multisite | oui      | **Motif d’URL :** Motif d’URL (regex PCRE) auquel la limite de débit sera appliquée ; utilisez `/` pour l'appliquer à toutes les requêtes.                                   |
    | `LIMIT_REQ_RATE` | `2r/s` | multisite | oui      | **Limite de débit :** Taux de requêtes maximal au format `Nr/t`, où N est le nombre de requêtes et t est l'unité de temps : s (seconde), m (minute), h (heure), ou d (jour). |

    !!! tip "Format de la limitation de débit"
        Le format de la limite de débit est spécifié comme `Nr/t` où :

        - `N` est le nombre de requêtes autorisées
        - `r` est la lettre littérale 'r' (pour 'requêtes')
        - `/` est une barre oblique littérale
        - `t` est l'unité de temps : `s` (seconde), `m` (minute), `h` (heure), ou `d` (jour)

        Par exemple, `5r/m` signifie que 5 requêtes par minute sont autorisées pour chaque adresse IP.

    !!! info "Précision du comptage entre workers"
        Sans Redis, le comptage est exact entre les workers jusqu'à 100 requêtes par fenêtre, pour `LIMIT_REQ_RATE` comme pour `LIMIT_REQ_GLOBAL_RATE` : des requêtes simultanées ne peuvent pas dépasser la limite. Au-delà de 100 requêtes par fenêtre, des requêtes simultanées peuvent dépasser légèrement la limite, car sérialiser à chaque requête le compteur d'un long historique de requêtes coûterait du débit. Avec Redis, le comptage est toujours exact.

=== "Limitation de débit globale"

    | Paramètre               | Défaut    | Contexte  | Multiple | Description                                                                                                                                         |
    | ----------------------- | --------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_LIMIT_REQ_GLOBAL`  | `no`      | multisite | non      | **Activer la limitation de débit globale :** Mettre à `yes` pour plafonner le débit total agrégé de requêtes du service (tous clients, toutes URL). |
    | `LIMIT_REQ_GLOBAL_RATE` | `1000r/s` | multisite | non      | **Limite de débit globale :** Débit maximal agrégé de requêtes au format `Nr/t`, même syntaxe que `LIMIT_REQ_RATE`.                                 |

    !!! note "`USE_LIMIT_REQ=no` désactive les règles d'URL"
        `USE_LIMIT_REQ=no` désactive les règles par URL d'un service même lorsque `USE_LIMIT_REQ_GLOBAL=yes` : les règles d'URL globales par défaut ne s'y appliquent plus. Seul le plafond agrégé de `USE_LIMIT_REQ_GLOBAL` continue de limiter le service.

    !!! tip "Quand utiliser la limitation de débit globale"
        La limitation par IP/URL protège contre un client abusif isolé. La limitation de débit globale protège le serveur d'origine lui-même : elle plafonne le débit total vers un service, quel que soit le demandeur. Utilisez-la lorsque votre backend a une capacité maximale connue (par exemple un pool de connexions à une base de données, ou une API tierce lente) à protéger de tout pic de trafic, légitime ou non. Elle est évaluée avant les règles par IP/URL : c'est donc la première ligne de défense en cas de charge.

=== "Limitation de connexions"

    | Paramètre               | Défaut | Contexte  | Multiple | Description                                                                                                       |
    | ----------------------- | ------ | --------- | -------- | ----------------------------------------------------------------------------------------------------------------- |
    | `USE_LIMIT_CONN`        | `yes`  | multisite | non      | **Activer la limitation de connexions :** Mettre à `yes` pour activer la limitation de connexions simultanées.    |
    | `LIMIT_CONN_MAX_HTTP1`  | `10`   | multisite | non      | **Connexions HTTP/1.X :** Nombre maximal de connexions HTTP/1.X simultanées par adresse IP. Plage : de 1 à 65535. |
    | `LIMIT_CONN_MAX_HTTP2`  | `100`  | multisite | non      | **Flux HTTP/2 :** Nombre maximal de flux HTTP/2 simultanés par adresse IP. Plage : de 1 à 65535.                  |
    | `LIMIT_CONN_MAX_HTTP3`  | `100`  | multisite | non      | **Flux HTTP/3 :** Nombre maximal de flux HTTP/3 simultanés par adresse IP. Plage : de 1 à 65535.                  |
    | `LIMIT_CONN_MAX_STREAM` | `10`   | multisite | non      | **Connexions Stream :** Nombre maximal de connexions stream simultanées par adresse IP. Plage : de 1 à 65535.     |

Lorsque `SECURITY_MODE` est `detect`, les limites de connexions sont évaluées et journalisées (`limiting connections, dry run`) mais pas appliquées.

!!! info "Limitation de connexions vs de requêtes"
    - La **limitation de connexions** restreint le nombre de connexions simultanées qu'une seule adresse IP peut maintenir.
    - La **limitation de débit de requêtes** restreint le nombre de requêtes qu'une adresse IP peut effectuer dans une période de temps définie.

    L'utilisation des deux méthodes offre une protection complète contre divers types d'abus.

!!! warning "Réglages adaptés"
    Des limites trop strictes peuvent impacter des clients légitimes, notamment pour HTTP/2 et HTTP/3 où les navigateurs utilisent souvent plusieurs flux. Les valeurs par défaut sont équilibrées pour la plupart des cas d'utilisation, mais envisagez de les ajuster en fonction des besoins de votre application et du comportement des utilisateurs.

### Exemples de configuration

=== "Protection de base"

    Une configuration simple utilisant les paramètres par défaut pour protéger l'ensemble de votre site :

    ```yaml
    USE_LIMIT_REQ: "yes"
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "2r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "10"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "10"
    ```

=== "Protection d'endpoints spécifiques"

    Configuration avec différentes limites de débit pour divers endpoints :

    ```yaml
    USE_LIMIT_REQ: "yes"

    # Règle par défaut pour toutes les requêtes
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "10r/s"

    # Limite plus stricte pour la page de connexion
    LIMIT_REQ_URL_2: "^/login"
    LIMIT_REQ_RATE_2: "1r/s"

    # Limite plus stricte pour l'API
    LIMIT_REQ_URL_3: "^/api/"
    LIMIT_REQ_RATE_3: "5r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "10"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "10"
    ```

=== "Configuration pour site à fort trafic"

    Configuration optimisée pour les sites à fort trafic avec des limites plus permissives :

    ```yaml
    USE_LIMIT_REQ: "yes"

    # Limite générale
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "30r/s"

    # Protection de la zone d'administration
    LIMIT_REQ_URL_2: "^/admin/"
    LIMIT_REQ_RATE_2: "5r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "50"
    LIMIT_CONN_MAX_HTTP2: "200"
    LIMIT_CONN_MAX_HTTP3: "200"
    LIMIT_CONN_MAX_STREAM: "30"
    ```

=== "Configuration pour serveur d'API"

    Configuration optimisée pour un serveur d'API avec des limites de débit exprimées en requêtes par minute :

    ```yaml
    USE_LIMIT_REQ: "yes"

    # Endpoints de l'API publique
    LIMIT_REQ_URL: "^/api/public/"
    LIMIT_REQ_RATE: "120r/m"

    # Endpoints de l'API privée
    LIMIT_REQ_URL_2: "^/api/private/"
    LIMIT_REQ_RATE_2: "300r/m"

    # Endpoint d'authentification
    LIMIT_REQ_URL_3: "^/api/auth"
    LIMIT_REQ_RATE_3: "10r/m"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "20"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "20"
    ```

## Load Balancer <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/cOVp0rAt5nw?si=iVhDio8o8S4F_uag' title='Load Balancer' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#load-balancer-pro).

Prise en charge STREAM :x:

Provides load balancing feature to group of upstreams with optional healthchecks.

| Paramètre                                 | Valeur par défaut | Contexte | Multiple | Description                                                        |
| ----------------------------------------- | ----------------- | -------- | -------- | ------------------------------------------------------------------ |
| `LOADBALANCER_HEALTHCHECK_DICT_SIZE`      | `10m`             | global   | non      | Shared dict size (datastore for all healthchecks).                 |
| `LOADBALANCER_UPSTREAM_NAME`              |                   | global   | oui      | Name of the upstream (used in REVERSE_PROXY_HOST).                 |
| `LOADBALANCER_UPSTREAM_SERVERS`           |                   | global   | oui      | List of servers/IPs in the server group.                           |
| `LOADBALANCER_UPSTREAM_MODE`              | `round-robin`     | global   | oui      | Load balancing mode (round-robin or sticky).                       |
| `LOADBALANCER_UPSTREAM_STICKY_METHOD`     | `ip`              | global   | oui      | Sticky session method (ip or cookie).                              |
| `LOADBALANCER_UPSTREAM_RESOLVE`           | `no`              | global   | oui      | Dynamically resolve upstream hostnames.                            |
| `LOADBALANCER_UPSTREAM_KEEPALIVE`         |                   | global   | oui      | Number of keepalive connections to cache per worker.               |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIMEOUT` | `60s`             | global   | oui      | Keepalive timeout for upstream connections.                        |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIME`    | `1h`              | global   | oui      | Keepalive time for upstream connections.                           |
| `LOADBALANCER_HEALTHCHECK_URL`            | `/status`         | global   | oui      | The healthcheck URL.                                               |
| `LOADBALANCER_HEALTHCHECK_INTERVAL`       | `2000`            | global   | oui      | Healthcheck interval in milliseconds.                              |
| `LOADBALANCER_HEALTHCHECK_TIMEOUT`        | `1000`            | global   | oui      | Healthcheck timeout in milliseconds.                               |
| `LOADBALANCER_HEALTHCHECK_FALL`           | `3`               | global   | oui      | Number of failed healthchecks before marking the server as down.   |
| `LOADBALANCER_HEALTHCHECK_RISE`           | `1`               | global   | oui      | Number of successful healthchecks before marking the server as up. |
| `LOADBALANCER_HEALTHCHECK_VALID_STATUSES` | `200`             | global   | oui      | HTTP status considered valid in healthchecks.                      |
| `LOADBALANCER_HEALTHCHECK_CONCURRENCY`    | `10`              | global   | oui      | Maximum number of concurrent healthchecks.                         |
| `LOADBALANCER_HEALTHCHECK_TYPE`           | `http`            | global   | oui      | Type of healthcheck (http or https).                               |
| `LOADBALANCER_HEALTHCHECK_SSL_VERIFY`     | `yes`             | global   | oui      | Verify SSL certificate in healthchecks.                            |
| `LOADBALANCER_HEALTHCHECK_HOST`           |                   | global   | oui      | Host header for healthchecks (useful for HTTPS).                   |

## Maintenance <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#maintenance-pro).

Prise en charge STREAM :x:

Serve a maintenance page instead of forwarding requests to the application.

| Paramètre         | Valeur par défaut | Contexte  | Multiple | Description                                                                                                                                                                                               |
| ----------------- | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MAINTENANCE` | `no`              | multisite | non      | Replace reverse proxy responses with a maintenance page. Ignored on services with USE_UI=yes to preserve Web UI access. Let's Encrypt challenges remain accessible. Customize the page with Custom Pages. |

## Metrics

Prise en charge STREAM :warning:

Le plugin Metrics fournit des capacités complètes de surveillance et de collecte de données pour votre instance BunkerWeb. Cette fonctionnalité vous permet de suivre divers indicateurs de performance, événements de sécurité et statistiques système, afin d'obtenir des informations précieuses sur le comportement et l'état de santé de vos sites et services protégés.

**Comment ça marche :**

1. BunkerWeb collecte des métriques clés pendant le traitement des requêtes et des réponses.
2. Ces métriques incluent des compteurs de requêtes bloquées, des mesures de performance et diverses statistiques liées à la sécurité.
3. Les données sont stockées efficacement en mémoire, avec des limites configurables pour éviter une consommation excessive de ressources.
4. Pour les déploiements multi-instances, Redis peut être utilisé pour centraliser et agréger les données de métriques.
5. Les métriques collectées sont accessibles via l'API ou visualisables dans l'[interface web](web-ui.md).
6. Ces informations vous aident à identifier les menaces de sécurité, à résoudre les problèmes et à optimiser votre configuration.

### Implémentation technique

Le plugin Metrics fonctionne en :

- utilisant des dictionnaires partagés dans NGINX, où `metrics_datastore` est utilisé pour HTTP et `metrics_datastore_stream` pour le trafic TCP/UDP ;
- s'appuyant sur un cache LRU pour un stockage efficace en mémoire ;
- synchronisant périodiquement les données entre les workers à l'aide de timers ;
- stockant des informations détaillées sur les requêtes bloquées, notamment l'adresse IP du client, le pays, l'horodatage, les détails de la requête et le motif du blocage ;
- prenant en charge des métriques spécifiques aux plugins via une interface commune de collecte de métriques ;
- fournissant des points d'accès API pour interroger les métriques collectées.

Les compteurs et historiques des plugins dans Redis sont isolés par nom d’hôte de l’instance, sous-système et worker. Chaque instance partageant Redis doit utiliser un nom d’hôte distinct et stable. Si aucun nom d’hôte ne peut être déterminé, ces métriques restent locales. Les historiques inchangés ne sont pas réécrits et les lots ajoutés peuvent être rejoués sans duplication après la perte d’une réponse.

Les anciens compteurs restent lisibles sans être copiés dans chaque instance. Lorsque `METRICS_REDIS_TTL` est supérieur à zéro, leur expiration existante est conservée et les compteurs permanents reçoivent ce TTL une seule fois ; les workers mis à jour ne le renouvellent pas continuellement. Avec `0`, les anciens compteurs sont conservés indéfiniment, conformément au paramètre.

### Utilisation

Suivez ces étapes pour configurer et utiliser la fonctionnalité Metrics :

1. **Activez la fonctionnalité :** la collecte de métriques est activée par défaut. Vous pouvez la contrôler avec le paramètre `USE_METRICS`.
2. **Configurez l'allocation mémoire :** définissez la quantité de mémoire allouée au stockage des métriques avec le paramètre `METRICS_MEMORY_SIZE`.
3. **Définissez les limites de stockage :** indiquez combien de requêtes bloquées stocker par worker et dans Redis avec les paramètres correspondants.
4. **Accédez aux données :** consultez les métriques collectées via l'[interface web](web-ui.md) ou les points d'accès API.
5. **Analysez les informations :** utilisez les données recueillies pour identifier des tendances, détecter des problèmes de sécurité et optimiser votre configuration.

### Métriques collectées

Le plugin Metrics collecte les informations suivantes :

1. **Requêtes bloquées** : pour chaque requête bloquée, les données suivantes sont stockées :
    - identifiant de requête et horodatage ;
    - adresse IP du client et pays (si disponible) ;
    - méthode HTTP et URL ;
    - code d'état HTTP ;
    - agent utilisateur ;
    - motif du blocage et mode de sécurité ;
    - nom du serveur ;
    - données supplémentaires liées au motif du blocage.

2. **Compteurs de plugins** : divers compteurs spécifiques aux plugins qui suivent des activités et événements.

### Accès API

Les données de métriques sont accessibles via les points d'accès API internes de BunkerWeb :

- **Point d'accès** : `/metrics/{filter}`
- **Méthode** : GET
- **Description** : récupère les données de métriques selon le filtre spécifié
- **Format de réponse** : objet JSON contenant les métriques demandées

Par exemple, `/metrics/requests` renvoie des informations sur les requêtes bloquées.

!!! info "Configuration de l'accès API"
    Pour accéder aux métriques via l'API, vous devez vous assurer que :

    1. la fonctionnalité API est activée avec `USE_API: "yes"` (activée par défaut) ;
    2. votre IP cliente est incluse dans le paramètre `API_WHITELIST_IP` (par défaut `127.0.0.0/8`) ;
    3. vous accédez à l'API sur le port configuré (par défaut `5000` via le paramètre `API_HTTP_PORT`) ;
    4. vous utilisez la bonne valeur `API_SERVER_NAME` dans l'en-tête Host (par défaut `bwapi`) ;
    5. si `API_TOKEN` est configuré, vous incluez `Authorization: Bearer <token>` dans les en-têtes de la requête.

    Requêtes typiques :

    Sans jeton (lorsque `API_TOKEN` n'est pas défini) :
    ```bash
    curl -H "Host: bwapi" \
         http://votre-instance-bunkerweb:5000/metrics/requests
    ```

    Avec jeton (lorsque `API_TOKEN` est défini) :
    ```bash
    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         http://votre-instance-bunkerweb:5000/metrics/requests
    ```

    Si vous avez personnalisé `API_SERVER_NAME` avec une valeur différente de `bwapi`, utilisez cette valeur dans l'en-tête Host.

    Pour les environnements de production sécurisés, limitez l'accès à l'API à des IP de confiance et activez `API_TOKEN`.

### Paramètres de configuration

| Paramètre                            | Défaut   | Contexte  | Multiple | Description                                                                                                                                |
| ------------------------------------ | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `USE_METRICS`                        | `yes`    | multisite | non      | **Activer les métriques :** mettez `yes` pour activer la collecte et la récupération des métriques.                                         |
| `METRICS_MEMORY_SIZE`                | `16m`    | global    | non      | **Taille mémoire :** taille du stockage interne des métriques (par exemple `8192`, `16m`, `32m`).                                          |
| `METRICS_MAX_BLOCKED_REQUESTS`       | `1k`     | global    | non      | **Maximum de requêtes bloquées :** nombre maximal de requêtes bloquées à stocker par worker. Accepte la notation abrégée `k`/`m`.          |
| `METRICS_MAX_BLOCKED_REQUESTS_REDIS` | `10k`    | global    | non      | **Maximum Redis de requêtes bloquées :** nombre maximal de requêtes bloquées à stocker dans Redis. Accepte la notation abrégée `k`/`m`.    |
| `METRICS_REDIS_TTL` | `30d` | global | non | **TTL Redis des métriques :** Secondes avant expiration des clés de métriques dans Redis (`0` = permanent) ; rafraîchi à chaque synchronisation pour que les données actives n'expirent jamais, ce qui laisse les données abandonnées devenir évincibles sous `volatile-lru` afin que Redis se remette d'un `maxmemory`. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `MAX_LRU_HISTORY`                    | `1k`     | global    | non      | **Historique LRU maximal :** nombre d'emplacements LRU par worker et limite du tableau d'historique des événements par clé (traces de blocage, traces d'authentification, etc.). Accepte la notation abrégée `k`/`m`. |
| `METRICS_SAVE_TO_REDIS`              | `yes`    | global    | non      | **Enregistrer les métriques dans Redis :** mettez `yes` pour stocker les métriques (compteurs et tableaux) dans Redis pour l'agrégation. |
| `METRICS_COLLECT_TIMINGS` | `yes` | global | non | **Collecter les temps des plugins :** Mesure le temps passé par chaque plugin dans chaque phase de requête, sous forme d'agrégat count/sum/max par (plugin, phase). Cela force un rafraîchissement du temps NGINX autour de chaque appel de plugin — environ une microseconde par requête sur une chaîne complète ; mettez `no` pour supprimer ce coût. La durée totale de la requête est toujours collectée. |
| `METRICS_MEMORY_MAX_RETRIES` | `5` | global | non | **Nombre max de tentatives mémoire :** Nombre maximal de tentatives pour les opérations en mémoire. |
| `METRICS_PERSIST_TO_DB` | `yes` | global | non | **Persister les rapports :** Persiste les rapports de requêtes bloquées en base de données — durables et interrogeables — en interrogeant périodiquement les instances. Désactivé, les rapports ne vivent que dans les stockages en mémoire et Redis. |
| `METRICS_RETENTION_DAYS` | `90` | global | non | **Rétention des rapports (jours) :** Âge maximal des rapports de requêtes bloquées persistés avant que le job de rétention ne les supprime. |
| `METRICS_RETENTION_MAX_ROWS` | `1000000` | global | non | **Rétention des rapports (lignes) :** Nombre maximal de rapports persistés à conserver ; le job de rétention supprime les lignes les plus anciennes au-delà. |
| `METRICS_BASELINE_SAMPLE_RATE` | `1` | global | non | **Taux d'échantillonnage de la baseline :** Pourcentage de requêtes *non bloquées* enregistrées comme baseline de trafic, afin que la détection d'anomalies apprenne à quoi ressemble la normale (`0` la désactive, `1` échantillonne une requête sur cent). L'échantillonnage est déterministe sur l'identifiant de requête, et l'IP du client n'est jamais stockée. |
| `METRICS_MAX_BASELINE_REQUESTS` | `1k` | global | non | **Nombre max d'enregistrements de baseline :** Nombre maximal d'enregistrements de baseline conservés par worker avant que les plus anciens ne soient supprimés. Ce tampon partage `METRICS_MEMORY_SIZE` avec les rapports, mais il est abandonné plutôt que de les évincer lorsque la place manque. Baissez plutôt le taux d'échantillonnage. |
| `METRICS_BASELINE_RETENTION_DAYS` | `14` | global | non | **Rétention de la baseline (jours) :** Âge maximal des enregistrements de baseline avant que le job de rétention ne les supprime. Volontairement plus courte que celle des rapports : une baseline grossit bien plus vite, et un modèle s'entraîne sur le comportement normal récent. |
| `METRICS_BASELINE_RETENTION_MAX_ROWS` | `2000000` | global | non | **Rétention de la baseline (lignes) :** Nombre maximal d'enregistrements de baseline à conserver. Distinct du plafond des rapports, car les deux tables grossissent à des rythmes très différents. |

!!! tip "Dimensionner l'allocation mémoire"
    Le paramètre `METRICS_MEMORY_SIZE` doit être ajusté selon votre volume de trafic et le nombre d'instances. Les valeurs brutes en octets et les suffixes `k`/`m` sont pris en charge. Pour les sites à fort trafic, envisagez d'augmenter cette valeur afin de garantir la capture de toutes les métriques sans perte de données.

!!! info "Intégration Redis"
    Lorsque BunkerWeb est configuré pour utiliser [Redis](#redis), le plugin Metrics synchronise automatiquement les données de requêtes bloquées avec le serveur Redis. Cela fournit une vue centralisée des événements de sécurité sur plusieurs instances de BunkerWeb. Sous pression `maxmemory` de Redis, les nouveaux rapports sont mis en mémoire tampon par worker et synchronisés dès que de la mémoire se libère, de sorte que les rapports de requêtes bloquées ne sont pas perdus tant que Redis est plein.

!!! warning "Considérations de performance"
    Définir des valeurs très élevées pour `METRICS_MAX_BLOCKED_REQUESTS` ou `METRICS_MAX_BLOCKED_REQUESTS_REDIS` peut augmenter l'utilisation de la mémoire. Surveillez les ressources système et ajustez ces valeurs selon vos besoins réels et les ressources disponibles.

!!! note "Stockage spécifique aux workers"
    Chaque worker NGINX maintient ses propres métriques en mémoire. Lors de l'accès aux métriques via l'API, les données de tous les workers sont automatiquement agrégées pour fournir une vue complète.

### Exemples de configuration

=== "Configuration de base"

    Configuration par défaut adaptée à la plupart des déploiements :

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "16m"
    METRICS_MAX_BLOCKED_REQUESTS: "1k"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "10k"
    MAX_LRU_HISTORY: "1k"
    METRICS_SAVE_TO_REDIS: "yes"
    ```

=== "Environnement à faibles ressources"

    Configuration optimisée pour les environnements disposant de ressources limitées :

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "8m"
    METRICS_MAX_BLOCKED_REQUESTS: "500"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "10000"
    MAX_LRU_HISTORY: "500"
    METRICS_SAVE_TO_REDIS: "no"
    ```

=== "Environnement à fort trafic"

    Configuration pour des sites à fort trafic qui doivent suivre davantage d'événements de sécurité :

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "64m"
    METRICS_MAX_BLOCKED_REQUESTS: "5000"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "500000"
    MAX_LRU_HISTORY: "5k"
    METRICS_SAVE_TO_REDIS: "yes"
    ```

=== "Métriques désactivées"

    Configuration avec la collecte de métriques désactivée :

    ```yaml
    USE_METRICS: "no"
    ```

## Migration <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#migration-pro).

Prise en charge STREAM :white_check_mark:

Migration of BunkerWeb configuration between instances made easy via the web UI

## Miscellaneous

Prise en charge STREAM :warning:

Le plugin Divers (Miscellaneous) fournit des **paramètres de base essentiels** qui aident à maintenir la sécurité et la fonctionnalité de votre site web. Ce composant central offre des contrôles complets pour :

- **Le comportement du serveur** - Configurez la manière dont votre serveur répond à diverses requêtes
- **Les paramètres HTTP** - Gérez les méthodes, la taille des requêtes et les options de protocole
- **La gestion des fichiers** - Contrôlez le service des fichiers statiques et optimisez leur livraison
- **Le support des protocoles** - Activez les protocoles HTTP modernes pour de meilleures performances
- **Les configurations système** - Étendez les fonctionnalités et améliorez la sécurité

Que vous ayez besoin de restreindre les méthodes HTTP, de gérer la taille des requêtes, d'optimiser la mise en cache des fichiers ou de contrôler la manière dont votre serveur répond à diverses requêtes, ce plugin vous donne les outils pour **affiner le comportement de votre service web** tout en optimisant à la fois la performance et la sécurité.

### Fonctionnalités clés

| Catégorie de fonctionnalité           | Description                                                                                                  |
| ------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| **Contrôle des méthodes HTTP**        | Définissez quelles méthodes HTTP sont acceptables pour votre application                                     |
| **Protection du serveur par défaut**  | Empêchez l'accès non autorisé par des noms d'hôte incorrects et forcez le SNI pour les connexions sécurisées |
| **Gestion de la taille des requêtes** | Définissez des limites pour le corps des requêtes client et les téléversements de fichiers                   |
| **Service de fichiers statiques**     | Configurez et optimisez la livraison de contenu statique depuis des dossiers racine personnalisés            |
| **Mise en cache des fichiers**        | Améliorez les performances grâce à des mécanismes avancés de mise en cache des descripteurs de fichiers      |
| **Support des protocoles**            | Configurez les options des protocoles HTTP modernes (HTTP2/HTTP3) et les paramètres de port Alt-Svc          |
| **Rapport anonyme**                   | Rapport de statistiques d'utilisation optionnel pour aider à améliorer BunkerWeb                             |
| **Support des plugins externes**      | Étendez les fonctionnalités en intégrant des plugins externes via des URL                                    |
| **Contrôle du statut HTTP**           | Configurez la réponse de votre serveur lors du refus de requêtes (y compris la fermeture de connexion)       |

### Guide de configuration

=== "Sécurité du serveur par défaut"

    **Contrôles du serveur par défaut**

    En HTTP, l'en-tête `Host` spécifie le serveur cible, mais il peut être manquant ou inconnu, souvent à cause de bots recherchant des vulnérabilités.

    Pour bloquer de telles requêtes :

    - Mettez `DISABLE_DEFAULT_SERVER` à `yes` pour refuser silencieusement ces requêtes en utilisant le [code de statut `444` de NGINX](https://http.dev/444).
    - Pour une sécurité plus stricte, activez `DISABLE_DEFAULT_SERVER_STRICT_SNI` pour rejeter les connexions SSL/TLS sans SNI valide.

    !!! success "Avantages en matière de sécurité"
        - Bloque la manipulation de l'en-tête Host et le scan des hôtes virtuels
        - Atténue les risques de contrebande de requêtes HTTP (HTTP request smuggling)
        - Supprime le serveur par défaut comme vecteur d'attaque

    | Paramètre                           | Défaut | Contexte | Multiple | Description                                                                                                                       |
    | ----------------------------------- | ------ | -------- | -------- | --------------------------------------------------------------------------------------------------------------------------------- |
    | `DISABLE_DEFAULT_SERVER`            | `no`   | global   | no       | **Serveur par défaut :** Mettre à `yes` pour désactiver le serveur par défaut lorsqu'aucun nom d'hôte ne correspond à la requête. |
    | `DISABLE_DEFAULT_SERVER_STRICT_SNI` | `no`   | global   | no       | **SNI Strict :** Si mis à `yes`, requiert le SNI pour les connexions HTTPS et rejette les connexions sans SNI valide.             |

    !!! warning "Application du SNI"
        Activer la validation stricte du SNI offre une sécurité renforcée mais peut causer des problèmes si BunkerWeb est derrière un proxy inverse qui transmet les requêtes HTTPS sans préserver les informations SNI. Testez minutieusement avant d'activer en production. `DISABLE_DEFAULT_SERVER_STRICT_SNI` n'a de serveur par défaut sur lequel s'appliquer que lorsque `MULTISITE=yes` (ou `DISABLE_DEFAULT_SERVER=yes` en mode mono-site) — en mono-site pur, il est silencieusement sans effet, puisque le bloc de votre propre service est déjà celui par défaut de NGINX.

=== "Mode du service"

    | Paramètre | Défaut | Contexte | Multiple | Description |
    | --------- | ------ | -------- | -------- | ----------- |
    | `SERVICE_MODE` | `standard` | multisite | non | **Mode du service :** `standard` pour un service ordinaire, `redirect_only` pour un service dédié aux redirections. |

    `SERVICE_MODE` déclare la fonction du service au classificateur central du quota PRO. Un service explicitement `redirect_only`, avec **uniquement** un profil de redirection (aucun reverse proxy, configuration personnalisée ou ressource attachée autre qu'une redirection ou un certificat), est destiné à être exempté du quota sans limite de nombre. Cette exemption n'est jamais déduite de `REDIRECT_TO` ni d'un autre paramètre.

    !!! info "L'exemption n'est pas encore active"
        La classification et ses tests sont prêts, mais un indicateur interne réserve l'activation à une version ultérieure. Pour l'instant, même une déclaration `redirect_only` valide est comptabilisée comme un service ordinaire : la déclaration prépare la future exemption sans modifier la facturation. Un service `redirect_only` ayant une capacité interdite reste comptabilisé quelle que soit la valeur de cet indicateur.

=== "Configuration du serveur par défaut"

    **Le serveur par défaut est un service que vous pouvez modifier**

    Le bloc qui répond aux requêtes ne correspondant à aucun service configuré — un nom d'hôte inconnu, une adresse IP brute, un `Host` que personne ne sert — est exposé comme un **service réservé nommé `default-server`**. Il apparaît épinglé en haut de la liste des services dans l'interface web et `GET /services` le renvoie marqué `reserved: true`.

    !!! warning "Multisite uniquement"
        C'est une **fonctionnalité multisite** : tout ce qui figure sur cette page s'applique lorsque `MULTISITE` vaut `yes`. Les réglages par service ne sont matérialisés et résolubles à l'exécution qu'en mode multisite, donc avec `MULTISITE=no` le service réservé est inerte et invisible — la ligne réservée n'apparaît pas dans `GET /services`, n'est pas affichée dans l'interface web, n'apparaît jamais dans `SERVER_NAME` — un service à vous qui porterait ce même nom est un cas différent, voir la note de mise à niveau à la fin de ce paragraphe — et les trois exécuteurs de phase décrits plus bas ne sont pas rendus. Le serveur par défaut se comporte exactement comme avant la 1.7, et la surcharge globale de certificat `DEFAULT_SERVER_SSL_*` est stockée mais servie uniquement là où existe un bloc de serveur par défaut : avec `MULTISITE=no`, cela signifie `DISABLE_DEFAULT_SERVER=yes`, sinon le bloc de votre unique service est celui par défaut de NGINX et répond aux requêtes non appariées avec son propre certificat (le job journalise un avertissement à ce sujet). Sur un déploiement mono-site existant, la ligne n'est pas créée du tout ; sur une nouvelle installation, elle peut être créée avant que `MULTISITE` n'ait été écrit pour la première fois, auquel cas elle reste simplement en base sans rien faire. Mettez `MULTISITE=yes` et le service réservé sera là à la prochaine sauvegarde de configuration, sans redémarrage. Si un de vos services s'appelle déjà `default-server`, il n'est **pas** adopté : une erreur le nommant est journalisée, et — contrairement au service réservé — il peut toujours être renommé et supprimé pour le sortir du chemin. Avec `MULTISITE=no`, il continue aussi d'être servi exactement comme n'importe lequel de vos services : le nom reste dans `SERVER_NAME` et son bloc `server{}` est rendu, avec un avertissement à chaque génération vous demandant de le renommer avant d'activer `MULTISITE`.

    C'est une véritable ligne de service, donc son certificat, ses réglages TLS, ses en-têtes de réponse, ses pages d'erreur et sa whitelist sont stockés et modifiés exactement comme ceux de n'importe quel autre service. Il est aussi permanent : il ne peut être créé, renommé, converti en brouillon ni supprimé, il n'est jamais compté dans le quota de services PRO, et un déploiement autoconf qui retire son dernier ingress ne le supprime pas.

    Seuls les réglages qui ont un sens sans nom d'hôte sont proposés sur sa page : les fournisseurs de certificat, le TLS, `errors`, `headers`, `whitelist` et les réglages divers. Le reverse proxy, gRPC, les redirections, les sessions, l'antibot, le mTLS, le CORS et l'authentification HTTP basique ne le sont pas — il n'y a pas de `Host` vers lequel router ni d'identité de service à laquelle se lier, donc ces réglages seraient stockés sans jamais s'appliquer.

    Ces réglages s'exécutent réellement : le serveur par défaut exécute les phases `set`, `access` et `header` de ce sous-ensemble sélectionné, ce qu'il ne faisait jamais auparavant. Pour qu'une mise à niveau de déploiement ne change pas ce que répond son bloc fourre-tout, le service réservé est **pré-rempli** à sa création avec `AUTO_REDIRECT_HTTP_TO_HTTPS=no`, `REDIRECT_HTTP_TO_HTTPS=no` et `USE_WHITELIST=no` — visibles sur sa page, et modifiables par vous. Seulement à la création : une ligne existante n'est jamais réécrite. Sur une installation **neuve**, la ligne peut être créée avant que la table des réglages ne soit peuplée, auquel cas elle ne porte aucune valeur pré-remplie et le fourre-tout suit vos réglages globaux ; lors des mises à niveau, où un comportement doit être préservé, le pré-remplissage a toujours lieu.

    Un comportement est volontairement nouveau : `ALLOWED_METHODS` s'applique désormais ici aussi, donc une requête vers un nom d'hôte que vous ne servez pas avec une méthode hors de `GET|POST|HEAD|QUERY` reçoit `405` au lieu de la page par défaut. Les bans sont appliqués sur le serveur par défaut et les en-têtes de réponse y sont émis, ce qui est précisément le but de le rendre configurable.

    !!! info "Où vit le certificat"
        Le certificat que présente le serveur par défaut est défini par les quatre réglages **globaux** `DEFAULT_SERVER_SSL_*` du plugin [Certificat SSL personnalisé](#custom-ssl-certificate), pas par un réglage par service. La page du serveur par défaut renvoie directement vers eux.

    **Fourre-tout stream (TCP)**

    En `stream`, il n'y a pas de SNI en TCP brut et aucun du tout en UDP, donc NGINX sélectionne un bloc uniquement par `address:port` : un serveur par défaut sur un port qu'un service écoute l'emporterait là et répondrait au trafic de ce service. Le serveur par défaut de stream est donc opt-in et possède ses propres ports.

    | Paramètre                        | Défaut | Contexte  | Multiple | Description                                                                                                                                                             |
    | ------------------------------ | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `DEFAULT_SERVER_STREAM_PORTS`  |         | multisite | oui      | **Ports Stream du Serveur par défaut :** Ports sur lesquels le serveur par défaut accepte les connexions stream (TCP) ne correspondant à aucun service configuré. Vide le désactive, ce qui est la valeur par défaut. |
    | `DEFAULT_SERVER_STREAM_PORTS_SSL` |      | multisite | oui      | **Ports Stream du Serveur par défaut (TLS) :** Lesquels de ces ports sont servis en TLS. Doit être un sous-ensemble de `DEFAULT_SERVER_STREAM_PORTS` ; vide signifie TCP simple uniquement.               |

    Définissez-le sur le service réservé, par exemple `default-server_DEFAULT_SERVER_STREAM_PORTS=9000` (et `_1`, `_2`, … pour d'autres ports). C'est un réglage multisite comme un autre, donc le définir **globalement** atteint aussi le serveur par défaut et y ouvre l'écoute — si ce n'est pas ce que vous voulez, limitez-le à `default-server`.

    Trois types de port sont **refusés** lorsque vous les enregistrez sur le service réservé — sa page dans l'interface web, ou `PATCH /services/default-server` — chacun nommant ce qui l'occupe déjà : un port qu'un service stream écoute (sans SNI le serveur par défaut répondrait au trafic de ce service), un port utilisé par un écouteur HTTP ou HTTPS n'importe où dans le déploiement, et un port que BunkerWeb réserve pour lui-même (le serveur de healthcheck, l'API interne, et sur l'image all-in-one son service d'interface web et d'API). Le second n'est pas une préférence : `http{}` et `stream{}` ouvrent leurs propres sockets, donc le même port dans les deux fait échouer le démarrage de NGINX — et `8080`, le `HTTP_PORT` par défaut, est exactement ce cas.

    Écrit **globalement** à la place, la même valeur est acceptée — la page des réglages globaux n'est pas le chemin de sauvegarde du service réservé — et résolue au moment de la génération : le port fautif est retiré du bloc du serveur par défaut et la raison est journalisée. La même chose arrive à un port qu'un service stream réclame *après* que vous l'avez enregistré. Dans les deux cas, le vrai service conserve toujours son port.

    Un port également listé dans `DEFAULT_SERVER_STREAM_PORTS_SSL` est servi avec `ssl` et présente le certificat `DEFAULT_SERVER_SSL_*`. Cette liste est l'interrupteur TLS des ports ci-dessus, pas un second jeu d'écouteurs : un port qui y figure mais que `DEFAULT_SERVER_STREAM_PORTS` ne contient pas est refusé à l'enregistrement, et abandonné avec une ligne de log s'il a atteint la base d'une autre façon. Chaque connexion est répondue puis fermée ; le serveur par défaut de stream ne fait jamais proxy.

=== "Statut HTTP en cas de refus"

    **Contrôle du statut HTTP**

    La première étape dans la gestion de l'accès refusé à un client est de définir l'action appropriée. Cela peut être configuré avec le paramètre `DENY_HTTP_STATUS`. Lorsque BunkerWeb refuse une requête, vous pouvez contrôler sa réponse. Par défaut, il renvoie un statut `403 Forbidden`, affichant une page web ou un contenu personnalisé.

    Alternativement, le régler sur `444` ferme immédiatement la connexion sans envoyer de réponse. Ce [code de statut non standard](https://http.dev/444), spécifique à NGINX, est utile pour ignorer silencieusement les requêtes indésirables.

    | Paramètre          | Défaut | Contexte | Multiple | Description                                                                                                                          |
    | ------------------ | ------ | -------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------ |
    | `DENY_HTTP_STATUS` | `403`  | global   | no       | **Statut HTTP de refus :** Code de statut HTTP à envoyer quand une requête est refusée (403 ou 444). Le code 444 ferme la connexion. |

    !!! warning "Considérations sur le code de statut 444"
        Comme les clients ne reçoivent aucun retour, le dépannage peut être plus difficile. Régler sur `444` est recommandé uniquement si vous avez minutieusement traité les faux positifs, êtes expérimenté avec BunkerWeb et exigez un niveau de sécurité plus élevé.

    !!! info "Mode stream"
        En **mode stream**, ce paramètre est toujours appliqué comme `444`, ce qui signifie que la connexion sera fermée, quelle que soit la valeur configurée.

=== "Méthodes HTTP"

    **Contrôle des méthodes HTTP**

    Restreindre les méthodes HTTP à celles requises par votre application est une mesure de sécurité fondamentale qui respecte le principe du moindre privilège. En définissant explicitement les méthodes acceptables, vous minimisez le risque d'exploitation via des méthodes inutilisées ou dangereuses.

    Cette fonctionnalité est configurée avec `ALLOWED_METHODS`, où les méthodes sont listées et séparées par un `|` (défaut : `GET|POST|HEAD|QUERY`). Si un client tente une méthode non listée, le serveur répondra avec un statut **405 - Method Not Allowed**.

    Pour la plupart des sites web, le défaut `GET|POST|HEAD|QUERY` est suffisant. Si votre application utilise des API RESTful, vous devrez peut-être inclure `PUT` et `DELETE`. Les méthodes personnalisées en majuscules peuvent également contenir des underscores et des tirets pour la compatibilité avec des protocoles non standards (ex. `CCM_POST`, `M-SEARCH`).

    !!! success "Avantages en matière de sécurité"
        - Empêche l'exploitation de méthodes HTTP inutilisées ou inutiles
        - Réduit la surface d'attaque en désactivant les méthodes potentiellement dangereuses
        - Bloque les techniques d'énumération de méthodes HTTP utilisées par les attaquants

    | Paramètre         | Défaut            | Contexte  | Multiple | Description                                                                                   |
    | ----------------- | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------------- |
    | `ALLOWED_METHODS` | `GET\|POST\|HEAD\|QUERY` | multisite | no       | **Méthodes HTTP :** Liste des méthodes HTTP autorisées, séparées par des barres verticales (` | `). Les méthodes personnalisées en majuscules peuvent contenir des underscores et des tirets. |

    !!! abstract "CORS et requêtes pre-flight"
        Lorsque `USE_CORS` vaut `yes`, les requêtes pre-flight CORS (une requête `OPTIONS` portant les en-têtes `Origin` et `Access-Control-Request-Method`) atteignent le plugin [CORS](#cors) même si `OPTIONS` n'est pas dans `ALLOWED_METHODS`. Toute autre requête `OPTIONS` exige toujours `OPTIONS` dans cette liste.

    !!! danger "Considérations de sécurité"
        - **Évitez d'activer `TRACE` ou `CONNECT` :** Ces méthodes sont rarement nécessaires et peuvent introduire des risques de sécurité importants, comme le Cross-Site Tracing (XST) ou les attaques par tunnelisation.
        - **Révisez régulièrement les méthodes autorisées :** Auditez périodiquement `ALLOWED_METHODS` pour vous assurer qu'il correspond aux besoins actuels de votre application.
        - **Testez minutieusement avant le déploiement :** Les changements de restrictions de méthodes HTTP peuvent impacter la fonctionnalité de l'application. Validez votre configuration dans un environnement de pré-production.

=== "Limites de taille des requêtes"

    **Limites de taille des requêtes**

    La taille maximale du corps d'une requête peut être contrôlée avec `MAX_CLIENT_SIZE` (défaut : `10m`). Les valeurs acceptées suivent la syntaxe décrite [ici](https://nginx.org/en/docs/syntax.html).

    !!! success "Avantages en matière de sécurité"
        - Protège contre les attaques par déni de service causées par des charges utiles excessives
        - Atténue les vulnérabilités de débordement de tampon (buffer overflow)
        - Empêche les attaques par téléversement de fichiers
        - Réduit le risque d'épuisement des ressources du serveur

    | Paramètre         | Défaut | Contexte  | Multiple | Description                                                                                                                                       |
    | ----------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `MAX_CLIENT_SIZE` | `10m`  | multisite | no       | **Taille maximale des requêtes :** La taille maximale autorisée pour le corps des requêtes client (ex. : téléversements).                         |
    | `MAX_HEADERS`     | `100`  | global    | no       | **En-têtes maximum :** Nombre maximum de lignes d'en-tête par requête. Les requêtes dépassant cette limite sont rejetées avec `400 Bad Request`.  |

    !!! tip "Bonnes pratiques de configuration de la taille des requêtes"
        Si vous devez autoriser un corps de requête de taille illimitée, vous pouvez mettre la valeur `MAX_CLIENT_SIZE` à `0`. Cependant, ce n'est **pas recommandé** en raison des risques potentiels de sécurité et de performance.

        **Bonnes pratiques :**

        - Configurez toujours `MAX_CLIENT_SIZE` à la plus petite valeur répondant aux besoins légitimes de votre application.
        - Révisez et ajustez régulièrement ce paramètre pour l'aligner sur les besoins évolutifs de votre application.
        - Évitez de mettre `0` sauf en cas de nécessité absolue, car cela peut exposer votre serveur à des attaques par déni de service et à l'épuisement des ressources.

        En gérant soigneusement ce paramètre, vous pouvez garantir une sécurité et des performances optimales pour votre application.

=== "Support des protocoles"

    **Paramètres des protocoles HTTP**

    Les protocoles HTTP modernes comme HTTP/2 et HTTP/3 améliorent la performance et la sécurité. BunkerWeb permet une configuration facile de ces protocoles.

    !!! success "Avantages en matière de sécurité et de performance"
        - **Avantages de sécurité :** Les protocoles modernes comme HTTP/2 et HTTP/3 imposent TLS/HTTPS par défaut, réduisent la sensibilité à certaines attaques et améliorent la confidentialité grâce aux en-têtes chiffrés (HTTP/3).
        - **Avantages de performance :** Des fonctionnalités comme le multiplexage, la compression des en-têtes, le server push et le transfert de données binaires améliorent la vitesse et l'efficacité.

    | Paramètre            | Défaut | Contexte  | Multiple | Description                                                                   |
    | -------------------- | ------ | --------- | -------- | ----------------------------------------------------------------------------- |
    | `LISTEN_HTTP`        | `yes`  | multisite | no       | **Écoute HTTP :** Répondre aux requêtes HTTP (non sécurisées) si mis à `yes`. Peut également être désactivé en laissant `HTTP_PORT` vide. |
    | `HTTP2`              | `yes`  | multisite | no       | **HTTP2 :** Supporte le protocole HTTP2 lorsque HTTPS est activé.             |
    | `HTTP3`              | `yes`  | multisite | no       | **HTTP3 :** Supporte le protocole HTTP3 lorsque HTTPS est activé.             |
    | `HTTP3_ALT_SVC_PORT` | `443`  | multisite | no       | **Port Alt-Svc HTTP3 :** Port à utiliser dans l'en-tête Alt-Svc pour HTTP3.   |

    !!! example "À propos de HTTP/3"
        HTTP/3, la dernière version du protocole Hypertext Transfer, utilise QUIC sur UDP au lieu de TCP, résolvant des problèmes comme le blocage en tête de ligne pour des connexions plus rapides et plus fiables.

        NGINX a introduit un support expérimental pour HTTP/3 et QUIC à partir de la version 1.25.0. Cependant, cette fonctionnalité est encore expérimentale, et la prudence est de mise pour une utilisation en production. Pour plus de détails, consultez la [documentation officielle de NGINX](https://nginx.org/en/docs/quic.html).

        Des tests approfondis sont recommandés avant d'activer HTTP/3 en production.

        HTTP/3 est silencieusement désactivé lorsque `USE_PROXY_PROTOCOL` vaut `yes`. NGINX ne peut pas lire l'en-tête PROXY protocol sur un écouteur QUIC : aucun écouteur `quic` ni en-tête `Alt-Svc` n'est généré, bien que `HTTP3` indique toujours `yes`, et `LIMIT_CONN_MAX_HTTP3` reste sans effet. Terminez le PROXY protocol en amont, ou limitez-vous à HTTP/1.1 et HTTP/2.

=== "Service de fichiers statiques"

    **Configuration du service de fichiers**

    BunkerWeb peut servir des fichiers statiques directement ou agir comme un proxy inverse vers un serveur d'application. Par défaut, les fichiers sont servis depuis `/var/www/html/{server_name}`.

    | Paramètre     | Défaut                        | Contexte  | Multiple | Description                                                                                                                      |
    | ------------- | ----------------------------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------- |
    | `SERVE_FILES` | `yes`                         | multisite | no       | **Servir des fichiers :** Si `yes`, BunkerWeb servira les fichiers statiques depuis le dossier racine configuré.                 |
    | `ROOT_FOLDER` | `/var/www/html/{server_name}` | multisite | no       | **Dossier racine :** Le répertoire depuis lequel servir les fichiers statiques. Vide signifie utiliser l'emplacement par défaut. |

    !!! tip "Bonnes pratiques pour le service de fichiers statiques"
        - **Service direct :** Activez le service de fichiers (`SERVE_FILES=yes`) lorsque BunkerWeb est responsable de servir directement les fichiers statiques.
        - **Proxy inverse :** Si BunkerWeb agit comme un proxy inverse, **désactivez le service de fichiers** (`SERVE_FILES=no`) pour réduire la surface d'attaque et éviter d'exposer des répertoires inutiles.
        - **Permissions :** Assurez-vous que les permissions de fichiers et les configurations de chemin sont correctes pour empêcher tout accès non autorisé.
        - **Sécurité :** Évitez d'exposer des répertoires ou des fichiers sensibles par des mauvaises configurations.

        En gérant soigneusement le service de fichiers statiques, vous pouvez optimiser les performances tout en maintenant un environnement sécurisé.

=== "Paramètres système"

    **Gestion des plugins et du système**

    Ces paramètres gèrent l'interaction de BunkerWeb avec des systèmes externes et contribuent à l'amélioration du produit via des statistiques d'utilisation anonymes optionnelles.

    **Rapport anonyme**

    Le rapport anonyme fournit à l'équipe de BunkerWeb des informations sur la manière dont le logiciel est utilisé. Cela aide à identifier les domaines d'amélioration et à prioriser le développement de fonctionnalités. Les rapports sont strictement statistiques et n'incluent aucune information sensible ou personnellement identifiable. Ils couvrent :

    - Les fonctionnalités activées
    - Les schémas de configuration généraux

    Vous pouvez désactiver cette fonctionnalité si vous le souhaitez en mettant `SEND_ANONYMOUS_REPORT` à `no`.

    **Plugins externes**

    Les plugins externes vous permettent d'étendre les fonctionnalités de BunkerWeb en intégrant des modules tiers. Cela permet une personnalisation supplémentaire et des cas d'utilisation avancés.

    !!! danger "Sécurité des plugins externes"
        **Les plugins externes peuvent introduire des risques de sécurité s'ils ne sont pas correctement vérifiés.** Suivez ces bonnes pratiques pour minimiser les menaces potentielles :

        - N'utilisez que des plugins provenant de sources fiables.
        - Vérifiez l'intégrité des plugins à l'aide de sommes de contrôle (checksums) lorsqu'elles sont disponibles.
        - Révisez et mettez à jour régulièrement les plugins pour garantir la sécurité et la compatibilité.

        Pour plus de détails, consultez la [documentation des Plugins](plugins.md).

    | Paramètre               | Défaut | Contexte | Multiple | Description                                                                                       |
    | ----------------------- | ------ | -------- | -------- | ------------------------------------------------------------------------------------------------- |
    | `SEND_ANONYMOUS_REPORT` | `yes`  | global   | no       | **Rapports anonymes :** Envoyer des rapports d'utilisation anonymes aux mainteneurs de BunkerWeb. |
    | `EXTERNAL_PLUGIN_URLS`  |        | global   | no       | **Plugins externes :** URL pour télécharger des plugins externes (séparées par des espaces). Au maximum 50 Mio par URL ; ajoutez `#sha256=<digest>` pour épingler le contenu ; le simple `http://` est déprécié et sera refusé en 1.7.0. Retirer une URL désinstalle les plugins qu'elle fournissait, avec leurs valeurs enregistrées, dès que toutes les autres URL se téléchargent ; les plugins ajoutés à la main ou téléversés dans l'interface web ne sont jamais supprimés. |

=== "Mise en cache des fichiers"

    **Optimisation du cache de fichiers**

    Le cache de fichiers ouverts améliore les performances en stockant les descripteurs de fichiers et les métadonnées en mémoire, réduisant ainsi le besoin d'opérations répétées sur le système de fichiers.

    !!! success "Avantages de la mise en cache de fichiers"
        - **Performance :** Réduit les E/S du système de fichiers, diminue la latence et abaisse l'utilisation du CPU pour les opérations sur les fichiers.
        - **Sécurité :** Atténue les attaques par synchronisation (timing attacks) en mettant en cache les réponses d'erreur et réduit l'impact des attaques DoS ciblant le système de fichiers.

    | Paramètre                  | Défaut                  | Contexte  | Multiple | Description                                                                                                                            |
    | -------------------------- | ----------------------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_OPEN_FILE_CACHE`      | `no`                    | multisite | no       | **Activer le cache :** Activer la mise en cache des descripteurs de fichiers et des métadonnées pour améliorer les performances.       |
    | `OPEN_FILE_CACHE`          | `max=1000 inactive=20s` | multisite | no       | **Configuration du cache :** Configurez le cache de fichiers ouverts (ex. : nombre max d'entrées et délai d'inactivité).               |
    | `OPEN_FILE_CACHE_ERRORS`   | `yes`                   | multisite | no       | **Mettre en cache les erreurs :** Met en cache les erreurs de recherche de descripteurs de fichiers ainsi que les recherches réussies. |
    | `OPEN_FILE_CACHE_MIN_USES` | `2`                     | multisite | no       | **Utilisations minimales :** Nombre minimum d'accès pendant la période d'inactivité pour qu'un fichier reste en cache.                 |
    | `OPEN_FILE_CACHE_VALID`    | `30s`                   | multisite | no       | **Validité du cache :** Temps après lequel les éléments mis en cache sont revalidés.                                                   |

    **Guide de configuration**

    Pour activer et configurer la mise en cache des fichiers :
    1. Mettez `USE_OPEN_FILE_CACHE` à `yes`.
    2. Ajustez les paramètres `OPEN_FILE_CACHE` pour définir le nombre maximum d'entrées et leur délai d'inactivité.
    3. Utilisez `OPEN_FILE_CACHE_ERRORS` pour mettre en cache les recherches réussies et échouées.
    4. Réglez `OPEN_FILE_CACHE_MIN_USES` pour spécifier le nombre d'accès requis pour qu'un fichier reste en cache.
    5. Définissez la période de validité du cache avec `OPEN_FILE_CACHE_VALID`.

    !!! tip "Bonnes pratiques"
        - Activez la mise en cache pour les sites web avec de nombreux fichiers statiques pour améliorer les performances.
        - Révisez et affinez régulièrement les paramètres de cache pour équilibrer performance et utilisation des ressources.
        - Dans les environnements dynamiques où les fichiers changent fréquemment, envisagez de réduire la période de validité du cache ou de désactiver la fonctionnalité pour garantir la fraîcheur du contenu.

### Exemples de configuration

=== "Sécurité du serveur par défaut"

    Exemple pour désactiver le serveur par défaut et forcer le SNI strict :

    ```yaml
    DISABLE_DEFAULT_SERVER: "yes"
    DISABLE_DEFAULT_SERVER_STRICT_SNI: "yes"
    ```

=== "Statut HTTP en cas de refus"

    Exemple pour ignorer silencieusement les requêtes indésirables :

    ```yaml
    DENY_HTTP_STATUS: "444"
    ```

=== "Méthodes HTTP"

    Exemple pour restreindre les méthodes HTTP à celles requises par une API RESTful :

    ```yaml
    ALLOWED_METHODS: "GET|POST|PUT|DELETE"
    ```

=== "Limites de taille des requêtes"

    Exemple pour limiter la taille maximale du corps d'une requête :

    ```yaml
    MAX_CLIENT_SIZE: "5m"
    ```

=== "Support des protocoles"

    Exemple pour activer HTTP/2 et HTTP/3 avec un port Alt-Svc personnalisé :

    ```yaml
    HTTP2: "yes"
    HTTP3: "yes"
    HTTP3_ALT_SVC_PORT: "443"
    ```

=== "Service de fichiers statiques"

    Exemple pour servir des fichiers statiques depuis un dossier racine personnalisé :

    ```yaml
    SERVE_FILES: "yes"
    ROOT_FOLDER: "/var/www/custom-folder"
    ```

=== "Mise en cache des fichiers"

    Exemple pour activer et optimiser la mise en cache des fichiers :

    ```yaml
    USE_OPEN_FILE_CACHE: "yes"
    OPEN_FILE_CACHE: "max=2000 inactive=30s"
    OPEN_FILE_CACHE_ERRORS: "yes"
    OPEN_FILE_CACHE_MIN_USES: "3"
    OPEN_FILE_CACHE_VALID: "60s"
    ```

## ModSecurity

Prise en charge STREAM :x:

Le plugin ModSecurity intègre le puissant pare-feu applicatif web (WAF) [ModSecurity](https://modsecurity.org) dans BunkerWeb. Cette intégration offre une protection robuste contre un large éventail d'attaques web en s'appuyant sur le [Jeu de Règles de Base OWASP (CRS)](https://coreruleset.org) pour détecter et bloquer des menaces telles que l'injection SQL, le cross-site scripting (XSS), l'inclusion de fichiers locaux, et bien plus encore.

**Comment ça marche :**

1.  Lorsqu'une requête est reçue, ModSecurity l'évalue par rapport au jeu de règles actif.
2.  Le Jeu de Règles de Base OWASP inspecte les en-têtes, les cookies, les paramètres d'URL et le contenu du corps de la requête.
3.  Chaque violation détectée contribue à un score d'anomalie global.
4.  Si ce score dépasse le seuil configuré, la requête est bloquée.
5.  Des journaux détaillés sont créés pour aider à diagnostiquer quelles règles ont été déclenchées et pourquoi.

!!! success "Bénéfices clés"

      1. **Protection standard de l'industrie :** Utilise le pare-feu open-source ModSecurity largement répandu.
      2. **Jeu de Règles de Base OWASP :** Emploie des règles maintenues par la communauté couvrant le Top Dix de l'OWASP et plus encore.
      3. **Niveaux de sécurité configurables :** Ajustez les niveaux de paranoïa pour équilibrer la sécurité avec les faux positifs potentiels.
      4. **Journalisation détaillée :** Fournit des journaux d'audit complets pour l'analyse des attaques.
      5. **Support des plugins :** Étendez la protection avec des plugins CRS optionnels adaptés à vos applications.

### Comment l’utiliser

Suivez ces étapes pour configurer et utiliser ModSecurity :

1.  **Activer la fonctionnalité :** ModSecurity est activé par défaut. Cela peut être contrôlé via le paramètre `USE_MODSECURITY`.
2.  **Sélectionner une version du CRS :** Choisissez une version du Jeu de Règles de Base OWASP (v3 ou v4).
3.  **Ajouter des plugins :** Activez optionnellement des plugins CRS pour améliorer la couverture des règles.
4.  **Surveiller et ajuster :** Utilisez les journaux et l'[interface web](web-ui.md) pour identifier les faux positifs et ajuster les paramètres.

### Paramètres de configuration

| Paramètre                             | Défaut                                | Contexte  | Multiple | Description                                                                                                                                                                                                                     |
| ------------------------------------- | ------------------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MODSECURITY`                     | `yes`                                 | multisite | no       | **Activer ModSecurity :** Active la protection du pare-feu applicatif web ModSecurity.                                                                                                                                          |
| `USE_MODSECURITY_CRS`                 | `yes`                                 | multisite | no       | **Utiliser le Core Rule Set :** Active le Jeu de Règles de Base OWASP pour ModSecurity.                                                                                                                                         |
| `MODSECURITY_CRS_VERSION`             | `4`                                   | multisite | no       | **Version du CRS :** La version du Jeu de Règles de Base OWASP à utiliser. Options : `3` ou `4`. Note : `nightly` est obsolète et utilise v4 par défaut.                                                                        |
| `MODSECURITY_SEC_RULE_ENGINE`         | `On`                                  | multisite | no       | **Moteur de règles :** Contrôle si les règles sont appliquées. Options : `On`, `DetectionOnly`, ou `Off`.                                                                                                                       |
| `MODSECURITY_SEC_AUDIT_ENGINE`        | `RelevantOnly`                        | multisite | no       | **Moteur d'audit :** Contrôle le fonctionnement de la journalisation d'audit. Options : `On`, `Off`, ou `RelevantOnly`.                                                                                                         |
| `MODSECURITY_SEC_AUDIT_LOG_PARTS`     | `BCFH`                                | multisite | no       | **Parties du journal d'audit :** Quelles parties des requêtes/réponses inclure dans les journaux d'audit.                                                                                                                       |
| `MODSECURITY_SEC_AUDIT_LOG`           | `/var/log/bunkerweb/modsec_audit.log` | multisite | no       | **Chemin du journal d'audit :** Chemin du fichier dans lequel ModSecurity écrit les entrées d'audit. Doit être un fichier régulier : l'écrivain d'audit Serial le verrouille, ce qu'un tube ou un flux ne peut pas supporter. Doit se terminer par `.log`, sous `/var/log/bunkerweb/`.   |
| `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` | `131072`                              | multisite | no       | **Limite du corps de requête (sans fichiers) :** Taille maximale pour les corps de requête sans téléversement de fichiers. Accepte les octets bruts ou un suffixe lisible (`k`, `m`, `g`).                                      |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT` | | multisite | non | **Limite du corps inspecté :** taille maximale inspectée par ModSecurity, suffixes `k`/`m`/`g` acceptés. Les dépassements suivent `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION`. Vide, elle est dérivée de `MAX_CLIENT_SIZE`, que NGINX applique avant ModSecurity : une valeur supérieure n'a donc aucun effet. |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION` | `Reject` | multisite | non | **Action au dépassement :** `Reject` renvoie `403` (une requête dépassant `MAX_CLIENT_SIZE` reçoit d'abord un `413` de NGINX) ; `ProcessPartial` inspecte la partie autorisée puis transmet le reste au backend. Utile pour les gros téléversements, mais réduit la couverture WAF pour les contenus sans fichiers, notamment JSON et formulaires. |
| `USE_MODSECURITY_CRS_PLUGINS`         | `yes`                                 | multisite | no       | **Activer les plugins CRS :** Active des jeux de règles de plugins supplémentaires pour le Core Rule Set.                                                                                                                       |
| `MODSECURITY_CRS_PLUGINS`             |                                       | multisite | no       | **Liste des plugins CRS :** Liste de plugins séparés par des espaces à télécharger et installer (`nom-plugin[/tag]` ou URL).                                                                                                    |
| `USE_MODSECURITY_GLOBAL_CRS`          | `no`                                  | global    | no       | **CRS Global :** Si activé, applique les règles CRS globalement au niveau HTTP plutôt que par serveur.                                                                                                                          |

!!! warning "ModSecurity et le Jeu de Règles de Base OWASP"
    **Nous recommandons vivement de garder ModSecurity et le Jeu de Règles de Base OWASP (CRS) activés** pour fournir une protection robuste contre les vulnérabilités web courantes. Bien que des faux positifs occasionnels puissent se produire, ils peuvent être résolus avec un peu d'effort en affinant les règles ou en utilisant des exclusions prédéfinies.

    L'équipe du CRS maintient activement une liste d'exclusions pour des applications populaires telles que WordPress, Nextcloud, Drupal et Cpanel, facilitant ainsi l'intégration sans impacter la fonctionnalité. Les avantages en matière de sécurité l'emportent de loin sur l'effort de configuration minimal requis pour traiter les faux positifs.

!!! warning "Recommandation de sécurité pour les gros téléversements"
    ModSecurity met en mémoire tampon le corps complet de la requête et ne peut pas le plafonner pour les téléversements de plusieurs Go, ce qui peut provoquer un OOM du worker. Si — **et seulement si** — une URL de reverse proxy est utilisée *exclusivement* pour les téléversements de fichiers (par exemple un point de terminaison `/upload` dédié), définissez `REVERSE_PROXY_MODSECURITY_N: "no"` sur cette URL afin d'émettre `modsecurity off;` dans son bloc `location`. Ne le désactivez pas sur des URL à usage mixte : vous perdriez la couverture WAF sur tout ce qui est servi par cette location.

    Pour conserver une protection des téléversements après le contournement de ModSecurity, associez cela à un plugin d'analyse de fichiers comme [ClamAV](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) ou [VirusTotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal) — ils inspectent le fichier téléversé lui-même plutôt que le corps brut de la requête.

!!! warning "Requêtes Range"
    Tant que ModSecurity est activé, le connecteur ignore les en-têtes de requête `Range` et `If-Range` pour les réponses que BunkerWeb produit lui-même, fichiers statiques et réponses en cache, et supprime `Accept-Ranges`. Celles-ci sont renvoyées en entier (200 au lieu de 206), de sorte qu’un client ne puisse pas choisir quels octets sont inspectés. Une requête reverse proxy sans cache atteint toujours le backend avec son en-tête `Range`, le backend peut donc répondre 206 et seule cette partie peut être inspectée.

    Gardez ModSecurity activé pour le service. Si un chemin a vraiment besoin de plages d’octets (vidéo, téléchargements reprenables), désactivez ModSecurity pour ce chemin uniquement : définissez `REVERSE_PROXY_MODSECURITY_N=no` sur une URL de reverse proxy dédiée à ces fichiers, ou ajoutez une configuration personnalisée `server-http` avec un `location` pour ce chemin contenant `modsecurity off;`. Tout ce qui est en dehors de ce chemin reste inspecté.

### Versions du CRS disponibles

Sélectionnez une version du CRS pour répondre au mieux à vos besoins de sécurité :

- **`3`** : Stable [v3.3.10](https://github.com/coreruleset/coreruleset/releases/tag/v3.3.10).
- **`4`** : Stable [v4.32.0](https://github.com/coreruleset/coreruleset/releases/tag/v4.32.0) (**par défaut**).

!!! warning "Version de nuit obsolète"
    L'option `nightly` pour `MODSECURITY_CRS_VERSION` est obsolète car le projet OWASP Core Rule Set a arrêté les versions de nuit. Si votre configuration utilise encore `nightly`, CRS v4 sera utilisé à la place. Veuillez mettre à jour votre configuration pour utiliser `MODSECURITY_CRS_VERSION=4`.

!!! tip "Niveaux de paranoïa"
    Le Jeu de Règles de Base OWASP utilise des "niveaux de paranoïa" (PL) pour contrôler la rigueur des règles :

    - **PL1 (défaut) :** Protection de base avec un minimum de faux positifs
    - **PL2 :** Sécurité renforcée avec une correspondance de motifs plus stricte
    - **PL3 :** Sécurité améliorée avec une validation plus stricte
    - **PL4 :** Sécurité maximale avec des règles très strictes (peut causer de nombreux faux positifs)

    Vous pouvez définir le niveau de paranoïa en ajoutant un fichier de configuration personnalisé dans `/etc/bunkerweb/configs/modsec-crs/`.

### Configurations personnalisées {#custom-configurations}

L'ajustement de ModSecurity et du Jeu de Règles de Base OWASP (CRS) peut être réalisé grâce à des configurations personnalisées. Celles-ci vous permettent de personnaliser le comportement à des étapes spécifiques du traitement des règles de sécurité :

- **`modsec-crs`** : Appliqué **avant** le chargement du Jeu de Règles de Base OWASP.
- **`modsec`** : Appliqué **après** le chargement du Jeu de Règles de Base OWASP. Également utilisé si le CRS n'est pas chargé du tout.
- **`crs-plugins-before`** : Appliqué **avant** le chargement des plugins CRS.
- **`crs-plugins-after`** : Appliqué **après** le chargement des plugins CRS.

Cette structure offre une grande flexibilité, vous permettant d'affiner les paramètres de ModSecurity et du CRS pour répondre aux besoins spécifiques de votre application tout en maintenant un flux de configuration clair.

#### Ajout d'exclusions CRS avec `modsec-crs`

Vous pouvez utiliser une configuration personnalisée de type `modsec-crs` pour ajouter des exclusions pour des cas d'usage spécifiques, comme l'activation d'exclusions prédéfinies pour WordPress :

```conf
SecAction \
 "id:900130,\
  phase:1,\
  nolog,\
  pass,\
  t:none,\
  setvar:tx.crs_exclusions_wordpress=1"
```

Dans cet exemple :

- L'action est exécutée en **Phase 1** (tôt dans le cycle de vie de la requête).
- Elle active les exclusions spécifiques à WordPress du CRS en définissant la variable `tx.crs_exclusions_wordpress`.

#### Mise à jour des règles CRS avec `modsec`

Pour affiner les règles CRS chargées, vous pouvez utiliser une configuration personnalisée de type `modsec`. Par exemple, vous pouvez supprimer des règles ou des balises spécifiques pour certains chemins de requête :

```conf
SecRule REQUEST_FILENAME "/wp-admin/admin-ajax.php" "id:1,ctl:ruleRemoveByTag=attack-xss,ctl:ruleRemoveByTag=attack-rce"
SecRule REQUEST_FILENAME "/wp-admin/options.php" "id:2,ctl:ruleRemoveByTag=attack-xss"
SecRule REQUEST_FILENAME "^/wp-json/yoast" "id:3,ctl:ruleRemoveById=930120"
```

Dans cet exemple :

- **Règle 1** : Supprime les règles avec les balises `attack-xss` et `attack-rce` pour les requêtes vers `/wp-admin/admin-ajax.php`.
- **Règle 2** : Supprime les règles avec la balise `attack-xss` pour les requêtes vers `/wp-admin/options.php`.
- **Règle 3** : Supprime une règle spécifique (ID `930120`) pour les requêtes correspondant à `/wp-json/yoast`.

!!! info "Ordre d'exécution"
    L'ordre d'exécution pour ModSecurity dans BunkerWeb est le suivant, assurant une progression claire et logique de l'application des règles :

    1.  **Configuration OWASP CRS** : Configuration de base pour le Jeu de Règles de Base OWASP.
    2.  **Configuration des plugins personnalisés (`crs-plugins-before`)** : Paramètres spécifiques aux plugins, appliqués avant toute règle CRS.
    3.  **Règles des plugins personnalisés (avant les règles CRS) (`crs-plugins-before`)** : Règles personnalisées pour les plugins exécutées avant les règles CRS.
    4.  **Configuration des plugins téléchargés** : Configuration pour les plugins téléchargés en externe.
    5.  **Règles des plugins téléchargés (avant les règles CRS)** : Règles pour les plugins téléchargés exécutées avant les règles CRS.
    6.  **Règles CRS personnalisées (`modsec-crs`)** : Règles définies par l'utilisateur appliquées avant le chargement des règles CRS.
    7.  **Règles OWASP CRS** : Le jeu de règles de sécurité de base fourni par l'OWASP.
    8.  **Règles des plugins personnalisés (après les règles CRS) (`crs-plugins-after`)** : Règles de plugins personnalisés exécutées après les règles CRS.
    9.  **Règles des plugins téléchargés (après les règles CRS)** : Règles pour les plugins téléchargés exécutées après les règles CRS.
    10. **Règles personnalisées (`modsec`)** : Règles définies par l'utilisateur appliquées après toutes les règles CRS et de plugins.

    **Notes clés** :
    - Les personnalisations **pré-CRS** (`crs-plugins-before`, `modsec-crs`) vous permettent de définir des exceptions ou des règles préparatoires avant le chargement des règles CRS de base.
    - Les personnalisations **post-CRS** (`crs-plugins-after`, `modsec`) sont idéales pour outrepasser ou étendre des règles après l'application des règles CRS et de plugins.
    - Cette structure offre une flexibilité maximale, permettant un contrôle précis de l'exécution et de la personnalisation des règles tout en maintenant une base de sécurité solide.

### Plugins OWASP CRS

Le Jeu de Règles de Base OWASP prend également en charge une gamme de **plugins** conçus pour étendre ses fonctionnalités et améliorer la compatibilité avec des applications ou des environnements spécifiques. Ces plugins peuvent aider à affiner le CRS pour une utilisation avec des plateformes populaires telles que WordPress, Nextcloud et Drupal, ou même des configurations personnalisées. Pour plus d'informations et une liste des plugins disponibles, consultez le [registre des plugins OWASP CRS](https://github.com/coreruleset/plugin-registry).

!!! tip "Téléchargement de plugins"
    Le paramètre `MODSECURITY_CRS_PLUGINS` vous permet de télécharger et d'installer des plugins pour étendre les fonctionnalités du Jeu de Règles de Base OWASP (CRS). Ce paramètre accepte une liste de noms de plugins avec des balises ou des URL optionnelles, facilitant l'intégration de fonctionnalités de sécurité supplémentaires adaptées à vos besoins spécifiques.

    Voici une liste non exhaustive des valeurs acceptées pour le paramètre `MODSECURITY_CRS_PLUGINS` :

    *   `fake-bot` - Télécharge la dernière version du plugin.
    *   `wordpress-rule-exclusions/v1.0.0` - Télécharge la version 1.0.0 du plugin.
    *   `https://github.com/coreruleset/dos-protection-plugin-modsecurity/archive/refs/heads/main.zip` - Télécharge le plugin directement depuis l'URL.

Si un plugin demandé ne peut pas être résolu ou téléchargé, par exemple parce que son nom n'est pas dans le registre, la tâche conserve l'intégralité de l'ensemble précédemment installé et journalise une erreur. Cela dure jusqu'à ce que vous corrigiez ou retiriez cette entrée.

!!! warning "Faux positifs"
    Des paramètres de sécurité plus élevés peuvent bloquer le trafic légitime. Commencez avec les paramètres par défaut et surveillez les journaux avant d'augmenter les niveaux de sécurité. Soyez prêt à ajouter des règles d'exclusion pour les besoins spécifiques de votre application.

### Exemples de configuration

=== "Configuration de base"

    Une configuration standard avec ModSecurity et CRS v4 activés :

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    ```

=== "Mode détection uniquement"

    Configuration pour surveiller les menaces potentielles sans bloquer :

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "DetectionOnly"
    MODSECURITY_SEC_AUDIT_ENGINE: "On"
    MODSECURITY_SEC_AUDIT_LOG_PARTS: "BCEFHJK"
    ```

=== "Configuration avancée avec plugins"

    Configuration avec CRS v4 et des plugins activés pour une protection supplémentaire :

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    USE_MODSECURITY_CRS_PLUGINS: "yes"
    MODSECURITY_CRS_PLUGINS: "wordpress-rule-exclusions fake-bot"
    MODSECURITY_REQ_BODY_NO_FILES_LIMIT: "262144"
    ```

=== "Configuration héritée"

    Configuration utilisant CRS v3 pour la compatibilité avec des installations plus anciennes :

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "3"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    ```

=== "ModSecurity Global"

    Configuration appliquant ModSecurity globalement à toutes les connexions HTTP :

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    USE_MODSECURITY_GLOBAL_CRS: "yes"
    ```

!!! note "Valeurs de taille lisibles"
    Pour les paramètres de taille comme `MODSECURITY_REQ_BODY_NO_FILES_LIMIT`, les suffixes `k`, `m`, et `g` (insensibles à la casse) sont pris en charge et représentent les kibioctets, mébioctets et gibioctets (multiples de 1024). Exemples : `256k` = 262144, `1m` = 1048576, `2g` = 2147483648.

### Modifications appliquées sans rechargement

Les workers NGINX en cours d’exécution prennent sans rechargement une modification de : les paramètres de cette page, `SECURITY_MODE`, la version et les plugins du CRS, et les configurations personnalisées `modsec`, `modsec-crs`, `crs-plugins-before` et `crs-plugins-after`. Chaque worker construit les nouvelles règles à côté des règles actuelles, puis les échange. Une requête déjà en cours se termine avec les règles avec lesquelles elle a commencé.

BunkerWeb recharge à la place lorsque :

- `USE_MODSECURITY`, `USE_MODSECURITY_GLOBAL_CRS`, `DENY_HTTP_STATUS` ou `MAX_CLIENT_SIZE` change ;
- un fichier de règles ne peut pas être chargé : le rechargement le refuse alors et la configuration en cours reste en place ;
- un worker détiendrait trop de jeux de règles propres, par exemple après un paramètre global qui modifie les règles de nombreux services : 4 au maximum, moins avec beaucoup de `WORKER_PROCESSES`. Un jeu de règles avec le Core Rule Set occupe environ 30 Mo dans chaque worker jusqu’au rechargement suivant ;
- un fichier qui n’est pas un `.conf` change dans ces configurations personnalisées ou dans un plugin CRS et aucune règle n’est connue pour le lire, par exemple quand vous retirez un plugin CRS qui fournit un script ou un fichier de données ;
- BunkerWeb ne peut pas savoir quels fichiers vos règles incluent (un caractère générique dans un nom de dossier ou hors des dossiers de BunkerWeb, un fichier hors de ces dossiers, un `Include` ou un fichier de données à l’intérieur de `modsecurity_rules`), ou elles utilisent `modsecurity_rules_remote`.

Un worker que NGINX démarre après une telle modification charge les nouvelles règles avant de servir des requêtes. S’il ne le peut pas, il répond 503 à toute requête que ModSecurity inspecterait, jusqu’à ce qu’il le puisse.

### Journaux d’audit Concurrent

| Paramètre | Défaut | Description |
| --- | --- | --- |
| `MODSECURITY_SEC_AUDIT_LOG_TYPE` | `Serial` | Mode : `Serial` (par défaut) ou `Concurrent`. |
| `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR` | | Vide par défaut ; répertoire de stockage absolu requis pour `Concurrent`. |

Définissez `MODSECURITY_SEC_AUDIT_LOG_TYPE=Concurrent` et `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR=/var/log/bunkerweb/audit`. BunkerWeb crée le répertoire manquant sur chaque instance au démarrage et avant chaque rechargement, avec l’utilisateur nginx pour propriétaire et le mode `0750` (jamais accessible aux autres). Un répertoire que vous fournissez vous-même, par exemple un volume persistant, est conservé tel quel et doit être accessible en écriture et en traversée pour le worker nginx. Utilisez un volume persistant pour conserver les données. BunkerWeb rejette les configurations invalides avant leur application : un démarrage ou un rechargement qui ne peut ni créer ni utiliser le répertoire est refusé, et la configuration en cours reste en place. En mode CRS global (`USE_MODSECURITY_GLOBAL_CRS=yes`), configurez ces deux paramètres globalement ; les valeurs par service ne sélectionnent pas un autre mode d’écriture.

`MODSECURITY_SEC_AUDIT_LOG` reste un fichier `.log` ordinaire et verrouillable : il contient les événements complets en mode `Serial`, et un index vers les fichiers par transaction en mode `Concurrent`. Le chemin de l’index et ses règles de rotation restent inchangés. L’opérateur gère la capacité disque, les permissions et la rétention récursive des sous-répertoires datés. La rotation de l’index ne supprime pas les fichiers de transaction. Vérifiez la compatibilité des lecteurs qui attendent des événements Serial avant de changer de mode.

Concurrent change le stockage des événements ; il n’échantillonne pas les requêtes et ne réduit pas les données sélectionnées par `MODSECURITY_SEC_AUDIT_LOG_PARTS`. Dimensionnez le stockage selon le débit de requêtes, les parties sélectionnées et la durée de rétention ; mesurez la taille des événements avec un trafic représentatif plutôt que de supposer un coût fixe par requête bloquée.

### Format du journal d’audit

| Paramètre | Défaut | Description |
| --- | --- | --- |
| `MODSECURITY_SEC_AUDIT_LOG_FORMAT` | `Native` | Format du journal d’audit : `Native` (par défaut) ou `JSON` (un objet JSON par entrée). En mode CRS global, à définir globalement. |

`Native` ne génère aucune directive `SecAuditLogFormat` : un `SecAuditLogFormat JSON` placé dans votre propre configuration personnalisée `modsec` continue donc de fonctionner. `JSON` écrit un objet JSON par entrée d’audit, que les collecteurs de journaux comme Splunk analysent directement (voir [Envoyer les journaux vers Splunk](advanced.md#send-logs-to-splunk)).

## Monitoring <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Prise en charge STREAM :x:

BunkerWeb monitoring pro system. This plugin is a prerequisite for some other plugins.

| Paramètre                      | Valeur par défaut | Contexte | Multiple | Description                                                                 |
| ------------------------------ | ----------------- | -------- | -------- | --------------------------------------------------------------------------- |
| `USE_MONITORING`               | `yes`             | global   | non      | Enable monitoring of BunkerWeb.                                             |
| `MONITORING_METRICS_DICT_SIZE` | `10M`             | global   | non      | Size of the dict to store monitoring metrics.                               |
| `MONITORING_IGNORE_URLS`       |                   | global   | non      | List of URLs to ignore when monitoring separated with spaces (e.g. /health) |

## Mutual TLS

Prise en charge STREAM :warning:

Le plugin Mutual TLS (mTLS) protège vos applications sensibles en exigeant que les clients présentent des certificats délivrés par des autorités que vous maîtrisez. Une fois activé, BunkerWeb authentifie les appelants avant que leurs requêtes n’atteignent vos services, ce qui sécurise vos outils internes et intégrations partenaires.

BunkerWeb évalue chaque poignée de main TLS en fonction du bundle d’AC et de la politique que vous définissez. Les clients qui ne répondent pas aux règles sont bloqués, tandis que les connexions conformes peuvent transmettre les détails du certificat aux applications amont pour une autorisation affinée.

**Fonctionnement :**

1. Le plugin surveille les échanges HTTPS du site sélectionné.
2. Pendant l’échange TLS, BunkerWeb inspecte le certificat client et vérifie sa chaîne par rapport à votre magasin de confiance.
3. Le mode de vérification détermine si les clients non authentifiés sont rejetés, laissés passer ou autorisés pour des diagnostics. Voir « Ce que protège chaque mode » ci-dessous.
4. (Optionnel) BunkerWeb expose le résultat via les en-têtes `X-SSL-Client-*` afin que vos applications puissent appliquer leur propre logique d’accès.

!!! success "Avantages clés"

      1. **Contrôle renforcé :** limitez l’accès aux machines et utilisateurs authentifiés.
      2. **Politiques souples :** combinez modes stricts et optionnels pour accompagner vos workflows.
      3. **Visibilité applicative :** transférez empreintes et identités de certificats pour l’audit.
      4. **Défense en profondeur :** associez mTLS aux autres plugins BunkerWeb pour multiplier les protections.

### Mise en œuvre

Suivez ces étapes pour déployer le mutual TLS sereinement :

1. **Activer la fonctionnalité :** positionnez `USE_MTLS` à `yes` sur les sites qui nécessitent l’authentification par certificat.
2. **Fournir le bundle d’AC :** renseignez `MTLS_CA_CERTIFICATE` avec le chemin d’un fichier PEM lisible par le Worker, ou fournissez le bundle directement sous forme de données base64/PEM via `MTLS_CA_CERTIFICATE_DATA`. Le Worker valide, met en cache et distribue le bundle à chaque instance, sans montage nécessaire par instance.
3. **Choisir le mode de vérification :** sélectionnez `on` pour rendre les certificats obligatoires, `optional` pour laisser passer les clients sans certificat (et n’en exiger un que sur les chemins listés dans `MTLS_URL`) ou `optional_no_ca` pour un diagnostic temporaire.
4. **Ajuster la profondeur de chaîne :** adaptez `MTLS_VERIFY_DEPTH` si votre organisation utilise plusieurs intermédiaires.
5. **Transmettre le résultat (optionnel) :** laissez `MTLS_FORWARD_CLIENT_HEADERS` à `yes` si vos services amont doivent inspecter le certificat présenté.
6. **Maintenir la révocation :** si vous publiez une CRL, renseignez `MTLS_CRL` (ou `MTLS_CRL_DATA`) pour que BunkerWeb refuse les certificats révoqués.
7. **Choisir ce que devient le HTTP en clair :** `MTLS_HTTP_POLICY` (`redirect` par défaut) décide du sort des requêtes HTTP en clair que mTLS aurait dû protéger.
8. **Décider si les échecs de certificat comptent pour les bannissements (optionnel) :** `MTLS_COUNT_BAD_BEHAVIOR` (`no` par défaut) permet à Bad Behavior de les compter.

Le Worker valide l’intégralité du nouveau bundle d’AC ainsi que chaque CRL avant de remplacer un fichier du cache. Une source de bundle ou de CRL contenant une clé privée est refusée, car les fichiers publiés sont copiés sur chaque instance. Une CRL est refusée si elle ne peut pas être analysée, ou si son émetteur figure dans le bundle et que la signature ne se vérifie pas ; une CRL signée par une AC absente du bundle est publiée avec un avertissement, car NGINX reconstruit la chaîne à partir des intermédiaires présentés par le client. Des données illisibles, invalides ou incompatibles conservent la paire AC/CRL précédente et déclenchent une erreur dans les logs. Renouvelez l’AC et sa CRL ensemble et corrigez rapidement les sources invalides, notamment avant l’expiration d’une CRL. Vider à la fois `MTLS_CRL` et `MTLS_CRL_DATA` supprime volontairement le contrôle de révocation. Supprimer la configuration de l’AC, désactiver mTLS ou supprimer le service retire les fichiers correspondants du cache ; tant que `USE_MTLS` reste à `yes` avec un mode autre que `optional_no_ca`, `ssl_verify_client` s’applique alors contre une AC de remplacement intégrée : chaque client reçoit un 400 en mode `on`, et chaque client présentant un certificat reçoit un 400 en mode `optional`, jusqu’à ce qu’une AC soit de nouveau configurée. Toute suppression effective demande un rechargement.

Le job `client-cert` s’exécute toutes les heures : un bundle d’AC ou un fichier de CRL que vous remplacez sur le disque est donc pris en compte dans l’heure. Il journalise une erreur pour une CRL expirée (tous les clients de l’AC qui l’a signée sont refusés tant qu’aucune CRL à jour n’est publiée) et pour un certificat d’AC expiré. Il journalise un avertissement pour une CRL qui expire dans les 7 jours, pour un certificat d’AC qui expire dans les 30 jours, pour un certificat du bundle qui n’est pas une AC et, dès qu’au moins une CRL est configurée, pour chaque AC du bundle sans CRL. L’avertissement de CRL manquante nomme chaque AC sans CRL : toute AC qui émet un certificat de la chaîne, l’AC racine comprise, doit avoir sa CRL dans l’ensemble, sinon les clients dont la chaîne contient un certificat qu’elle a émis sont refusés. Dans chacun de ces cas, le job publie quand même le matériel : NGINX refuse de toute façon les clients concernés, et conserver un matériel plus ancien ne ferait pas mieux.

### Ce que protège chaque mode

« Atteint votre backend » signifie que la requête est transmise au service une fois que les autres plugins BunkerWeb l’ont eux aussi acceptée.

- **`on` :** chaque requête HTTPS exige un certificat qui se valide par rapport au bundle d’AC. Une requête sans certificat, ou avec un certificat invalide, reçoit un `400` de NGINX et n’atteint jamais votre backend. Le HTTP en clair suit `MTLS_HTTP_POLICY`, sur tous les chemins.
- **`optional` sans `MTLS_URL` :** n’impose rien par lui-même. Un client sans certificat atteint votre backend, en HTTPS comme en HTTP en clair. Un client qui présente un certificat invalide reste refusé (`400`) en HTTPS. Utilisez-le lorsque votre application lit les en-têtes `X-SSL-Client-*` transmis et décide elle-même.
- **`optional` avec `MTLS_URL` :** si le client ne présente pas de certificat sur un chemin HTTPS correspondant, BunkerWeb refuse la requête, en renvoyant `403` par défaut ou en fermant la connexion si `DENY_HTTP_STATUS=444`. En HTTP en clair, ces chemins suivent `MTLS_HTTP_POLICY`. Les autres chemins HTTP en clair passent le contrôle mTLS. Sur les autres chemins HTTPS, mTLS accepte les clients sans certificat ou avec un certificat valide. NGINX refuse les certificats invalides (`400`).
- **`optional_no_ca` :** pour le diagnostic, pas pour la protection. NGINX demande un certificat et tolère les erreurs de chaîne de confiance (certificat auto-signé, émetteur inconnu, chaîne non approuvée) : un client qu’aucune AC ne garantit termine donc quand même le handshake TLS. Toute autre erreur de vérification refuse toujours le client avec un `400` en HTTPS, par exemple un certificat expiré ou révoqué. Sans `MTLS_URL`, il n’impose rien. Avec `MTLS_URL`, les chemins correspondants exigent toujours un certificat qui se valide par rapport à un bundle d’AC ; sans bundle d’AC configuré, rien ne peut être validé et ces chemins refusent donc tous les clients.

Avec `SECURITY_MODE=detect`, les refus et redirections que BunkerWeb émet lui-même (règle par chemin, politique du HTTP en clair, règle `MTLS_URL` invalide) sont seulement journalisés et non appliqués, et la requête passe au plugin suivant. Le contrôle au niveau du handshake de `on` et `optional` est effectué par NGINX et n’est pas affecté par le mode de sécurité.

### Requêtes HTTP en clair

Un certificat client ne circule qu’à l’intérieur de TLS : le contrôle du handshake ne peut donc pas protéger le HTTP en clair. Pour un service avec `USE_MTLS` à `yes`, `MTLS_HTTP_POLICY` décide du sort d’une requête HTTP en clair que mTLS aurait dû protéger : tous les chemins lorsque `MTLS_VERIFY_CLIENT` vaut `on`, les chemins de `MTLS_URL` sinon. Avec `optional` ou `optional_no_ca` sans `MTLS_URL`, mTLS ne protège rien en HTTPS, donc rien non plus en HTTP.

- `redirect` (par défaut) : le client reçoit un `301` vers la même URL en HTTPS. Une requête sans en-tête `Host` exploitable est refusée à la place. Elle conserve le port de l’en-tête `Host`, ou utilise le port HTTPS propre au service quand celui-ci en déclare un, comme la redirection du plugin SSL : lorsque les ports HTTP et HTTPS diffèrent sans cette déclaration et ne forment pas la paire standard 80/443, le client est redirigé en HTTPS vers le numéro du port HTTP. Utilisez alors `MTLS_HTTP_POLICY=deny` ou redirigez en amont de BunkerWeb.
- `deny` : la requête est refusée avec le statut de refus (`DENY_HTTP_STATUS`, `403` par défaut).
- `allow` : le HTTP en clair est servi comme avant lorsque `MTLS_VERIFY_CLIENT` vaut `on`. Les chemins de `MTLS_URL` restent refusés.

Une redirection vers HTTPS déjà émise par le plugin SSL (`REDIRECT_HTTP_TO_HTTPS`, ou `AUTO_REDIRECT_HTTP_TO_HTTPS` lorsqu’il détecte HTTPS) passe en premier : la politique ne voit donc que les requêtes HTTP en clair que cette redirection laisse passer. Les défis ACME HTTP-01 restent accessibles : un `GET` ou `HEAD` HTTP en clair sur `/.well-known/acme-challenge/<token>` n’est pas touché lorsqu’un solveur en est propriétaire, c’est-à-dire le solveur local Let’s Encrypt avec le jeton présent, ou `LETS_ENCRYPT_PASSTHROUGH` ou `ACME_PASSTHROUGH` à `yes`. Tout autre chemin sous `/.well-known/acme-challenge/` suit la politique. Réglez `LISTEN_HTTP` sur `no` pour le service afin de fermer complètement le port HTTP en clair.

### Paramètres de configuration

| Paramètre                      | Valeur par défaut | Contexte  | Multiple | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| ------------------------------ | ----------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MTLS`                     | `no`              | multisite | non      | **Activer le mutual TLS :** active l’authentification par certificat client pour le site courant.                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `MTLS_CA_CERTIFICATE_PRIORITY` | `file`            | multisite | non      | **Priorité du bundle d’AC client :** source du bundle d’AC client : `file` (chemin) ou `data` (base64/PEM).                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `MTLS_CA_CERTIFICATE`          |                   | multisite | non      | **Chemin du bundle d’AC client :** chemin vers le bundle d’AC clients (PEM), lisible par le Worker. Requis lorsque `MTLS_VERIFY_CLIENT` vaut `on` ou `optional`.                                                                                                                                                                                                                                                                                                                                                         |
| `MTLS_CA_CERTIFICATE_DATA`     |                   | multisite | non      | **Données du bundle d’AC client :** bundle d’AC client fourni directement en base64 ou PEM (p. ex. via l’interface web).                                                                                                                                                                                                                                                                                                                                                                                                    |
| `MTLS_VERIFY_CLIENT`           | `on`              | multisite | non      | **Mode de vérification :** `on` exige un certificat valide sur chaque requête HTTPS. `optional` demande un certificat, refuse un certificat invalide et n’impose rien de plus tant que `MTLS_URL` n’est pas défini. `optional_no_ca` demande un certificat sans le valider par rapport à une AC (diagnostic uniquement). Voir « Ce que protège chaque mode ».                                                                                                                                                               |
| `MTLS_URL`                     |                   | multisite | oui      | **URL mTLS :** Expression régulière appliquée à l’URI normalisée de la requête. Les chemins HTTPS correspondants exigent un certificat client valide. Les requêtes HTTP correspondantes suivent `MTLS_HTTP_POLICY`. Utilisez `optional` pour protéger certains chemins. Sensible à la casse, ancrez-la sur un répertoire. Laissez vide pour n’avoir aucune règle par chemin : avec `optional` ou `optional_no_ca`, rien n’est imposé, et exiger un certificat sur tout le site demande `MTLS_VERIFY_CLIENT` réglé sur `on`. |
| `MTLS_HTTP_POLICY`             | `redirect`        | multisite | non      | **Politique HTTP :** que faire d’une requête HTTP en clair que mTLS aurait dû protéger : la rediriger vers HTTPS (`redirect`), la refuser (`deny`) ou l’autoriser (`allow`, mode pour tout le site uniquement, les chemins de `MTLS_URL` restent refusés).                                                                                                                                                                                                                                                                  |
| `MTLS_COUNT_BAD_BEHAVIOR`      | `no`              | multisite | non      | **Compter les échecs mTLS dans Bad Behavior :** laisse Bad Behavior compter le `400` que NGINX renvoie pour un certificat client absent ou invalide, ainsi que les refus émis par mTLS lui-même. Avec `no`, un client sans certificat valide n’est pas banni pour cela seul.                                                                                                                                                                                                                                                |
| `MTLS_VERIFY_DEPTH`            | `2`               | multisite | non      | **Profondeur de vérification :** profondeur maximale de chaîne acceptée pour les certificats clients.                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `MTLS_FORWARD_CLIENT_HEADERS`  | `yes`             | multisite | non      | **Transmettre les en-têtes client :** propage les résultats de vérification (`X-SSL-Client-*` avec statut, DN, émetteur, numéro de série, empreinte, validité). Les en-têtes `X-SSL-*` envoyés par le client sont toujours supprimés en entrée, ces valeurs ne peuvent donc pas être falsifiées.                                                                                                                                                                                                                            |
| `MTLS_CRL_PRIORITY`            | `file`            | multisite | non      | **Priorité de la CRL client :** source de la CRL : `file` (chemin) ou `data` (base64/PEM).                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `MTLS_CRL`                     |                   | multisite | non      | **Chemin de la CRL client :** chemin optionnel vers une liste de révocation de certificats encodée en PEM, lisible par le Worker. Appliqué uniquement si le bundle d’AC est chargé avec succès. NGINX exige une CRL de chaque AC qui émet un certificat de la chaîne, l’AC racine comprise. Une CRL expirée fait refuser les clients de son AC.                                                                                                                                                                          |
| `MTLS_CRL_DATA`                |                   | multisite | non      | **Données de la CRL client :** liste de révocation fournie directement en base64 ou PEM.                                                                                                                                                                                                                                                                                                                                                                                                                                    |

!!! info "Une nouvelle CRL ou un changement d’AC client supprime les sessions TLS en cache"
    Un changement de CRL ou du bundle d’AC client supprime une fois toutes les sessions TLS en cache de l’instance, car le cache de sessions porte le nom d’un hash des bundles d’AC et des CRL publiés. Un certificat révoqué ne peut pas reprendre une session antérieure, et les autres clients effectuent un handshake complet.

!!! tip "Écrivez les règles `MTLS_URL` avec soin"
    - La correspondance est sensible à la casse : `^/admin` ne correspond pas à `/Admin`. Commencez le motif par `(?i)` pour ignorer la casse.
    - La regex s’applique à l’URI telle que NGINX la normalise (décodée, segments de points résolus, barres obliques répétées fusionnées), sans la chaîne de requête ; `/a/../admin` et `//admin` sont donc déjà couverts.
    - Ancrez sur un répertoire, pas sur un nom de fichier. Écrivez `^/admin(/|$)` plutôt que `^/admin$`, qui ne correspond pas à `/admin/`. Une règle ancrée sur un nom de fichier comme `^/admin/index\.html$` ne couvre pas non plus `/admin/` : NGINX le sert depuis ce fichier par une redirection interne.
    - Les paramètres de chemin comme `/admin;x=1` et toute autre normalisation que votre backend applique en plus de celle de NGINX (par exemple `..;/` ou les barres obliques inverses) sont à couvrir vous-même dans la regex. BunkerWeb compare l’URI que voit NGINX.
    - Une regex invalide échoue en mode fermé : toute requête qu’aucune règle précédente n’a retenue est refusée (`403` par défaut, connexion fermée si `DENY_HTTP_STATUS=444`) tant que vous ne la corrigez pas. BunkerWeb journalise une erreur qui nomme le service et le motif au démarrage et après chaque rechargement.

!!! tip "Configurez une fois, distribué partout"
    Les bundles d’AC et les listes de révocation n’ont pas besoin d’être montés dans les conteneurs BunkerWeb. Fournissez-les uniquement au Worker, sous forme de chemin de fichier ou de données en ligne ; le Worker les valide, les met en cache et les distribue à chaque instance. Les mises à jour sont prises en compte et redistribuées automatiquement lors de la prochaine exécution du job.

!!! warning "Bundle d’AC obligatoire en mode strict"
    Lorsque `MTLS_VERIFY_CLIENT` vaut `on` ou `optional`, le Worker doit pouvoir valider et mettre en cache un bundle d’AC client. Tant qu’aucun bundle n’a été validé et distribué, chaque instance bascule sur une AC de remplacement à laquelle aucun client ne peut se rattacher. Avec `on`, tout client est donc rejeté. Avec `optional`, un client qui ne présente pas de certificat passe quand même, puisque c’est le sens de ce mode ; pour ces requêtes, l’exigence vient de `MTLS_URL` lorsqu’il est défini, et rien ne les contrôle lorsqu’il est laissé vide. Un client qui présente un certificat est rejeté, car rien ne permet de le valider. Réservez `optional_no_ca` au diagnostic, car ce mode affaiblit l’authentification.

!!! warning "mTLS s’exécute avant la liste blanche"
    mTLS est évalué juste après le plugin SSL et avant la liste blanche. Un client qui correspond à `WHITELIST_IP`, `WHITELIST_URI`, `WHITELIST_USER_AGENT` (ou à une entrée par défaut de `WHITELIST_RDNS` ou `WHITELIST_ASN`) a toujours besoin d’un certificat là où mTLS en exige un. Dans les versions précédentes, la liste blanche contournait le contrôle de `MTLS_URL`. Pour rétablir cette priorité, réglez `PLUGINS_ORDER_ACCESS` sur `ssl whitelist mtls`. Si vous définissez vous-même `PLUGINS_ORDER_ACCESS`, globalement ou par service, votre valeur est conservée : si elle nomme `whitelist` mais pas `mtls`, mTLS s’exécute toujours après la liste blanche dans ce cas, et si elle ne nomme ni l’un ni l’autre, les plugins qu’elle omet suivent l’ordre par défaut, où mTLS s’exécute avant la liste blanche. Placez `mtls` juste après `ssl` dans cette valeur.

!!! info "Bad Behavior ne compte pas les échecs de certificat par défaut"
    Avec `MTLS_COUNT_BAD_BEHAVIOR` à `no`, le plugin Bad Behavior ne compte ni le `400` que NGINX renvoie lorsque le certificat client est absent ou invalide, ni les refus émis par mTLS lui-même (règle par chemin, politique du HTTP en clair, regex `MTLS_URL` invalide) : un client sans certificat valide n’est donc pas banni pour cela seul. Tout autre `400` sur le même service compte toujours. Réglez-le sur `yes` pour les compter de nouveau. La réponse à un certificat absent ou invalide est désormais la page d’erreur `400` de BunkerWeb lorsque le plugin Errors gère le `400` (cas par défaut, sauf si `ERRORS` définit une page personnalisée pour `400`) ; sinon elle reste la page standard de NGINX.

!!! info "Services stream"
    Seul `on` exige un certificat de chaque client stream. Les deux modes optionnels vérifient les certificats présentés. `optional_no_ca` tolère certaines erreurs dans la chaîne de confiance. `optional` et `optional_no_ca` laissent passer un client sans certificat, et `MTLS_URL` et `MTLS_HTTP_POLICY` ne concernent que HTTP. Un service qui écoute à la fois sur un port stream en clair et sur un port TLS ne demande de certificat que sur le port TLS : le port en clair reste ouvert. Mettez donc `LISTEN_STREAM` à `no` sur un service qui en exige.

!!! info "Les en-têtes `X-SSL-Client-*` n’atteignent que les upstreams reverse proxy et gRPC"
    BunkerWeb transmet les résultats de vérification aux services configurés avec les plugins reverse proxy ou gRPC. PHP/FastCGI et les locations personnalisées ne les reçoivent pas : transmettez vous-même les variables NGINX `$ssl_client_*` dans votre configuration.

!!! info "Certificat approuvé vs. vérification"
    `ssl_client_certificate` et `ssl_trusted_certificate` sont tous deux des magasins de confiance pour la vérification des certificats clients ; la seule différence est que le premier annonce ses AC au client dans le CertificateRequest et le second non. BunkerWeb pointait les deux sur le même fichier : le second n’apportait donc rien et a été supprimé. C’est aussi le magasin utilisé pour vérifier les réponses OCSP lorsque `ssl_stapling` est activé — ce que BunkerWeb n’active jamais : dirigé vers le bundle d’AC *clients*, il restait inerte, mais c’était un piège et il a disparu.

!!! info "Les en-têtes `X-SSL-*` entrants sont toujours supprimés"
    BunkerWeb supprime tout en-tête de requête `X-SSL-*` envoyé par le client avant que la requête n’atteigne votre application : sur chaque site, que mTLS soit activé ou non, et aussi bien en HTTP/1.1, HTTP/2 qu’en HTTP/3. Seules les valeurs que BunkerWeb dérive du handshake TLS vérifié sont transmises, et uniquement lorsque `MTLS_FORWARD_CLIENT_HEADERS` vaut `yes` ; un client ne peut donc pas falsifier `X-SSL-Client-Verify: SUCCESS`. Votre application doit tout de même vérifier que `X-SSL-Client-Verify` vaut `SUCCESS` : avec `MTLS_VERIFY_CLIENT=optional`, une requête anonyme est transmise elle aussi, avec `X-SSL-Client-Verify: NONE` et un `X-SSL-Client-DN` vide ; traiter le DN comme une preuve d’authentification reviendrait à l’accepter.

    Si BunkerWeb est placé derrière un autre proxy qui termine le mTLS et injecte lui-même ces en-têtes, capturez la valeur avant la suppression puis republiez-la. Ajoutez une configuration personnalisée `server-http` :

    ```nginx
    set $trusted_ssl_verify $http_x_ssl_client_verify;
    ```

    puis transmettez-la avec `REVERSE_PROXY_HEADERS: "X-SSL-Client-Verify $trusted_ssl_verify"`. `REVERSE_PROXY_HEADERS` seul ne suffit pas : `$http_x_ssl_client_verify` est déjà vide au moment où `proxy_set_header` l’évalue, alors que `set` s’exécute en phase server-rewrite, avant la suppression.

!!! warning "Configurer le mTLS par chemin"
    La directive `ssl_verify_client` de NGINX n’est valable qu’au niveau `server` : elle ne peut pas être placée dans un bloc `location`. Pour exiger un certificat sur certains chemins seulement, réglez `MTLS_VERIFY_CLIENT` sur `optional` afin que le handshake aboutisse pour tous les chemins, puis listez les chemins protégés dans `MTLS_URL_n`. BunkerWeb applique alors l’exigence de certificat par requête, en Lua, sur les URL correspondantes. Utilisez `optional` pour une vraie protection : `optional_no_ca` ignore la validation de l’AC au handshake, et le contrôle par chemin exige toujours un certificat qui se valide par rapport à un bundle d’AC ; sans bundle d’AC configuré, les chemins correspondants refusent tous les clients. Si vous laissez `MTLS_VERIFY_CLIENT` à `on` tout en renseignant `MTLS_URL_n`, NGINX rejette les clients sans certificat dès le handshake, avant que la logique par chemin ne s’applique : l’exigence reste alors valable pour tout le site (BunkerWeb émet alors un avertissement au démarrage).

!!! info "Invites de certificat des navigateurs en mode optionnel"
    Le handshake TLS a lieu avant que NGINX ne connaisse l’URL demandée : en mode `optional`, NGINX envoie donc toujours un `CertificateRequest` à chaque connexion. L’exigence devient bien par chemin, mais pas l’invitation au niveau du handshake : les navigateurs peuvent encore proposer un certificat sur les chemins non protégés (comportement variable selon le navigateur). Sur les autres chemins HTTPS, mTLS accepte les clients sans certificat ou avec un certificat valide. NGINX refuse les certificats invalides.

### Exemples de configuration

=== "Contrôle d’accès strict"

    Exigez des certificats clients valides émis par votre AC privée et transmettez les informations de vérification au backend :

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/engineering-ca.pem"
    MTLS_VERIFY_CLIENT: "on"
    MTLS_VERIFY_DEPTH: "2"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

=== "Authentification client optionnelle"

    Autorisez les utilisateurs anonymes mais transmettez les détails du certificat lorsqu’un client en présente un. Cela n’impose rien par soi-même : votre application décide à partir des en-têtes transmis :

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/partner-ca.pem"
    MTLS_VERIFY_CLIENT: "optional"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

=== "Diagnostic sans AC"

    Autorisez les connexions à aboutir même si un certificat ne peut pas être rattaché à un bundle d’AC de confiance. Utile uniquement pour le dépannage :

    ```yaml
    USE_MTLS: "yes"
    MTLS_VERIFY_CLIENT: "optional_no_ca"
    MTLS_FORWARD_CLIENT_HEADERS: "no"
    ```

=== "mTLS par chemin (par ex. `/login` uniquement)"

    Exigez des certificats clients sur certains chemins seulement, tout en laissant le reste du site ouvert. La vérification s’exécute en mode `optional` pour que le handshake aboutisse sur les chemins non authentifiés ; BunkerWeb applique ensuite l’exigence de certificat par requête sur les URL correspondant à `MTLS_URL_n` (une regex par emplacement) :

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/partner-ca.pem"
    MTLS_VERIFY_CLIENT: "optional"
    MTLS_URL_1: "^/login(/|$)"
    MTLS_URL_2: "^/admin(/|$)"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

    | Requête               | Certificat        | Résultat                                                              |
    | --------------------- | ----------------- | --------------------------------------------------------------------- |
    | `GET /`               | aucun             | Autorisé (chemin hors mTLS)                                           |
    | `GET /login`          | aucun             | Refusé (`403` par défaut, connexion fermée si `DENY_HTTP_STATUS=444`) |
    | `GET /login`          | valide            | Autorisé, `X-SSL-Client-*` transmis                                   |
    | n’importe quel chemin | invalide / expiré | Refusé par NGINX (`400`)                                              |
    | `GET /login` (HTTP)   | aucun             | Redirigé vers HTTPS (`MTLS_HTTP_POLICY` vaut `redirect`)              |

## OpenAPI Validator <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/3oZOO1XdSlc' title='OpenAPI Validator' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#openapi-validator-pro).

Prise en charge STREAM :x:

Validates incoming HTTP requests against an OpenAPI / Swagger specification.

| Paramètre                    | Valeur par défaut                   | Contexte  | Multiple | Description                                                                                     |
| ---------------------------- | ----------------------------------- | --------- | -------- | ----------------------------------------------------------------------------------------------- |
| `USE_OPENAPI_VALIDATOR`      | `no`                                | multisite | non      | Enable OpenAPI route validation for this site.                                                  |
| `OPENAPI_SPEC`               |                                     | multisite | non      | Absolute path or HTTP(S) URL to the OpenAPI (swagger) document in JSON/YAML format.             |
| `OPENAPI_BASE_PATH`          |                                     | multisite | non      | Optional base path prefix to prepend to every path in the spec (overrides servers[*].url path). |
| `OPENAPI_ALLOW_UNSPECIFIED`  | `no`                                | multisite | non      | Allow requests to paths not listed in the specification (otherwise they are denied).            |
| `OPENAPI_ALLOW_INSECURE_URL` | `no`                                | multisite | non      | Allow fetching the OpenAPI spec over plain HTTP (not recommended).                              |
| `OPENAPI_IGNORE_URLS`        | `^/docs$ ^/redoc$ ^/openapi\.json$` | multisite | non      | List of URL regexes to bypass OpenAPI validation (space separated).                             |
| `OPENAPI_MAX_SPEC_SIZE`      | `2M`                                | global    | non      | Maximum allowed size of the OpenAPI document (accepts suffix k/M/G).                            |
| `OPENAPI_VALIDATE_PARAMS`    | `yes`                               | multisite | non      | Validate query, header, cookie, and path parameters against the OpenAPI specification.          |

## OpenID Connect <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/0e4lcXTIIfs' title='OpenID Connect' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#openid-connect-pro).

Prise en charge STREAM :x:

OpenID Connect authentication plugin providing SSO capabilities with identity providers.

| Paramètre                                 | Valeur par défaut      | Contexte  | Multiple | Description                                                                                                                                                 |
| ----------------------------------------- | ---------------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_OPENIDC`                             | `no`                   | multisite | non      | Enable or disable OpenID Connect authentication.                                                                                                            |
| `OPENIDC_DISCOVERY`                       |                        | multisite | non      | OpenID Connect discovery URL (e.g. https://idp.example.com/.well-known/openid-configuration).                                                               |
| `OPENIDC_CLIENT_ID`                       |                        | multisite | non      | OAuth 2.0 client identifier registered with the IdP.                                                                                                        |
| `OPENIDC_CLIENT_SECRET`                   |                        | multisite | non      | OAuth 2.0 client secret registered with the IdP.                                                                                                            |
| `OPENIDC_TOKEN_ENDPOINT_AUTH_METHOD`      | `basic`                | multisite | non      | Token endpoint auth method: basic (recommended, HTTP Basic), post (POST body), secret_jwt (JWT with client secret), private_key_jwt (JWT with RSA key).     |
| `OPENIDC_CLIENT_RSA_PRIVATE_KEY`          |                        | multisite | non      | PEM-encoded RSA private key for private_key_jwt authentication.                                                                                             |
| `OPENIDC_CLIENT_RSA_PRIVATE_KEY_ID`       |                        | multisite | non      | Optional key ID (kid) for private_key_jwt authentication.                                                                                                   |
| `OPENIDC_CLIENT_JWT_ASSERTION_EXPIRES_IN` |                        | multisite | non      | JWT assertion lifetime in seconds (empty to use library default).                                                                                           |
| `OPENIDC_REDIRECT_URI`                    | `/callback`            | multisite | non      | URI path where the IdP redirects after authentication.                                                                                                      |
| `OPENIDC_SCOPE`                           | `openid email profile` | multisite | non      | Space-separated list of OAuth 2.0 scopes to request.                                                                                                        |
| `OPENIDC_AUTHORIZATION_PARAMS`            |                        | multisite | non      | Additional authorization params as comma-separated key=value pairs (e.g. audience=api,resource=xyz). URL-encode values if needed.                           |
| `OPENIDC_USE_NONCE`                       | `yes`                  | multisite | non      | Use nonce in authentication requests to prevent replay attacks.                                                                                             |
| `OPENIDC_USE_PKCE`                        | `no`                   | multisite | non      | Use PKCE (Proof Key for Code Exchange) for authorization code flow.                                                                                         |
| `OPENIDC_FORCE_REAUTHORIZE`               | `no`                   | multisite | non      | Force re-authorization on every request (not recommended for production).                                                                                   |
| `OPENIDC_REFRESH_SESSION_INTERVAL`        |                        | multisite | non      | Interval in seconds to silently re-authenticate (empty to disable).                                                                                         |
| `OPENIDC_IAT_SLACK`                       | `120`                  | multisite | non      | Allowed clock skew in seconds for token validation.                                                                                                         |
| `OPENIDC_ACCESS_TOKEN_EXPIRES_IN`         | `3600`                 | multisite | non      | Default access token lifetime (seconds) if not provided by IdP.                                                                                             |
| `OPENIDC_RENEW_ACCESS_TOKEN_ON_EXPIRY`    | `yes`                  | multisite | non      | Automatically renew access token using refresh token when expired.                                                                                          |
| `OPENIDC_ACCEPT_UNSUPPORTED_ALG`          | `no`                   | multisite | non      | Accept tokens signed with unsupported algorithms (not recommended).                                                                                         |
| `OPENIDC_LOGOUT_PATH`                     | `/logout`              | multisite | non      | URI path for logout requests.                                                                                                                               |
| `OPENIDC_REVOKE_TOKENS_ON_LOGOUT`         | `no`                   | multisite | non      | Revoke tokens at the IdP when logging out.                                                                                                                  |
| `OPENIDC_REDIRECT_AFTER_LOGOUT_URI`       |                        | multisite | non      | URI to redirect after logout (leave empty for IdP default).                                                                                                 |
| `OPENIDC_POST_LOGOUT_REDIRECT_URI`        |                        | multisite | non      | URI to redirect after IdP logout is complete.                                                                                                               |
| `OPENIDC_TIMEOUT_CONNECT`                 | `10000`                | multisite | non      | Connection timeout in milliseconds for IdP requests.                                                                                                        |
| `OPENIDC_TIMEOUT_SEND`                    | `10000`                | multisite | non      | Send timeout in milliseconds for IdP requests.                                                                                                              |
| `OPENIDC_TIMEOUT_READ`                    | `10000`                | multisite | non      | Read timeout in milliseconds for IdP requests.                                                                                                              |
| `OPENIDC_SSL_VERIFY`                      | `yes`                  | multisite | non      | Verify SSL certificates when communicating with the IdP.                                                                                                    |
| `OPENIDC_KEEPALIVE`                       | `yes`                  | multisite | non      | Enable HTTP keepalive for connections to the IdP.                                                                                                           |
| `OPENIDC_HTTP_PROXY`                      |                        | multisite | non      | HTTP proxy URL for IdP connections (e.g. http://proxy:8080).                                                                                                |
| `OPENIDC_HTTPS_PROXY`                     |                        | multisite | non      | HTTPS proxy URL for IdP connections (e.g. http://proxy:8080).                                                                                               |
| `OPENIDC_USER_HEADER`                     | `X-User`               | multisite | non      | Header to pass user info to upstream (empty to disable).                                                                                                    |
| `OPENIDC_USER_HEADER_CLAIM`               | `sub`                  | multisite | non      | ID token claim to use for the user header (e.g. sub, email, preferred_username).                                                                            |
| `OPENIDC_DISPLAY_CLAIM`                   | `preferred_username`   | multisite | non      | Claim to use for display in logs and metrics (e.g. preferred_username, name, email). Falls back to User Header Claim if not found.                          |
| `OPENIDC_EMAIL_HEADER`                    | `X-Email`              | multisite | non      | Header to pass the user email to upstream (empty to disable).                                                                                               |
| `OPENIDC_EMAIL_CLAIM`                     | `email`                | multisite | non      | ID token/userinfo claim used for the email header (e.g. email).                                                                                             |
| `OPENIDC_GROUPS_HEADER`                   | `X-Groups`             | multisite | non      | Header to pass the user groups to upstream (empty to disable).                                                                                              |
| `OPENIDC_GROUPS_CLAIM`                    | `groups`               | multisite | non      | ID token/userinfo claim used for the groups header (e.g. groups, roles).                                                                                    |
| `OPENIDC_GROUPS_SEPARATOR`                | `,`                    | multisite | non      | Separator used to join multiple group values in the groups header.                                                                                          |
| `OPENIDC_NAME_HEADER`                     | `X-Name`               | multisite | non      | Header to pass the user display name to upstream (empty to disable).                                                                                        |
| `OPENIDC_NAME_CLAIM`                      | `name`                 | multisite | non      | ID token/userinfo claim used for the display name header (e.g. name).                                                                                       |
| `OPENIDC_DISCOVERY_DICT_SIZE`             | `1m`                   | global    | non      | Size of the shared dictionary to cache discovery data.                                                                                                      |
| `OPENIDC_JWKS_DICT_SIZE`                  | `1m`                   | global    | non      | Size of the shared dictionary to cache JWKS data.                                                                                                           |
| `OPENIDC_USE_ACL`                         | `no`                   | multisite | non      | Enable claim-based access control (ACL) after OIDC authentication. When enabled, only users whose claims match the configured rules will be granted access. |
| `OPENIDC_ACL_MATCH_MODE`                  | `all`                  | multisite | non      | How multiple ACL rules are evaluated. 'all' means every rule must pass (AND logic). 'any' means at least one rule must pass (OR logic).                     |
| `OPENIDC_ACL_DENIED_URL`                  |                        | multisite | non      | URL to redirect to when access is denied by ACL. If empty, returns a 403 Forbidden response.                                                                |
| `OPENIDC_ACL_CLAIM`                       |                        | multisite | oui      | Name of the OIDC claim to check (e.g. groups, email, sub, preferred_username).                                                                              |
| `OPENIDC_ACL_CLAIM_VALUE`                 |                        | multisite | oui      | Expected value for the claim. For array claims (e.g. groups), checks if this value is a member. For string claims, checks strict equality.                  |

## PHP

Prise en charge STREAM :x:

Le plugin PHP fournit l’intégration PHP‑FPM avec BunkerWeb pour exécuter du PHP dynamiquement. Il prend en charge des instances locales (même machine) et distantes, offrant de la flexibilité dans l’architecture.

Comment ça marche :

1. À la demande d’un fichier PHP, BunkerWeb route la requête vers l’instance PHP‑FPM configurée.
2. En local, la communication se fait via un socket Unix.
3. À distance, la communication utilise FastCGI vers l’hôte et le port indiqués.
4. PHP‑FPM exécute le script et renvoie la réponse à BunkerWeb qui la livre au client.
5. La réécriture d’URL est automatiquement configurée pour les frameworks/applications qui utilisent des « pretty URLs ».

### Comment l’utiliser

1. Choisissez local vs distant.
2. Connexion : chemin du socket (local) ou hôte+port (distant).
3. Racine de documents : pointez vers le dossier contenant vos fichiers PHP.
4. Laisser BunkerWeb faire le reste : une fois configuré, BunkerWeb route automatiquement les requêtes PHP vers votre instance PHP-FPM.

### Paramètres

| Paramètre         | Défaut | Contexte  | Multiple | Description                                                                    |
| ----------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------ |
| `REMOTE_PHP`      |        | multisite | non      | Hôte PHP‑FPM distant. Laissez vide pour utiliser le local.                     |
| `REMOTE_PHP_PATH` |        | multisite | non      | Chemin racine des fichiers côté PHP‑FPM distant.                               |
| `REMOTE_PHP_PORT` | `9000` | multisite | non      | Port PHP‑FPM distant.                                                          |
| `LOCAL_PHP`       |        | multisite | non      | Chemin du socket PHP‑FPM local. Laissez vide pour utiliser un PHP‑FPM distant. |
| `LOCAL_PHP_PATH`  |        | multisite | non      | Chemin racine des fichiers côté PHP‑FPM local.                                 |

!!! tip "Local vs distant"
    Choisissez la configuration adaptée à votre infrastructure :

    - **PHP-FPM local** offre de meilleures performances grâce à la communication par socket et convient lorsque PHP s’exécute sur la même machine que BunkerWeb.
    - **PHP-FPM distant** apporte davantage de flexibilité et de scalabilité en déportant le traitement PHP sur des serveurs séparés.

!!! warning "Chemins"
    `REMOTE_PHP_PATH`/`LOCAL_PHP_PATH` doivent correspondre au chemin réel des fichiers sous peine d’erreurs « File not found ».

!!! info "Réécriture d’URL"
    Le plugin configure automatiquement la réécriture pour diriger les requêtes vers `index.php` si le fichier demandé n’existe pas.

### Exemples

=== "PHP‑FPM local"

    ```yaml
    LOCAL_PHP: "/var/run/php/php8.1-fpm.sock"
    LOCAL_PHP_PATH: "/var/www/html"
    ```

=== "PHP‑FPM distant"

    ```yaml
    REMOTE_PHP: "php-server.example.com"
    REMOTE_PHP_PORT: "9000"
    REMOTE_PHP_PATH: "/var/www/html"
    ```

=== "Port personnalisé"

    ```yaml
    REMOTE_PHP: "php-server.example.com"
    REMOTE_PHP_PORT: "9001"
    REMOTE_PHP_PATH: "/var/www/html"
    ```

=== "WordPress"

    ```yaml
    LOCAL_PHP: "/var/run/php/php8.1-fpm.sock"
    LOCAL_PHP_PATH: "/var/www/html/wordpress"
    ```

## Pro

Prise en charge STREAM :x:

Le plugin Pro regroupe des fonctionnalités avancées pour les déploiements entreprise de BunkerWeb. Il déverrouille des capacités supplémentaires, des plugins premium et des extensions qui complètent la plateforme BunkerWeb, pour plus de sécurité, de performance et d’options de gestion.

Comment ça marche :

1. Avec une clé de licence Pro valide, BunkerWeb contacte l’API Pro pour valider votre abonnement.
2. Une fois authentifié, le plugin télécharge et installe automatiquement les plugins et extensions exclusifs Pro.
3. Le statut Pro est vérifié périodiquement afin d’assurer l’accès continu aux fonctionnalités premium.
4. Les plugins premium s’intègrent de façon transparente à votre configuration existante.
5. Les fonctionnalités Pro complètent le cœur open‑source, elles ne le remplacent pas.

!!! success "Bénéfices clés"

      1. Extensions premium : accès à des plugins et fonctions exclusives.
      2. Performances accrues : configurations optimisées et mécanismes avancés de cache.
      3. Support entreprise : assistance prioritaire et canaux dédiés.
      4. Intégration fluide : cohabite avec l’édition communautaire sans conflits.
      5. Mises à jour automatiques : plugins premium téléchargés et tenus à jour automatiquement.

### Comment l’utiliser

1. **Obtenir une clé de licence :** démarrez un essai gratuit de 30 jours ou achetez une licence Pro depuis le [BunkerWeb Panel](https://panel.bunkerweb.io/store/bunkerweb-pro?language=french&utm_campaign=self&utm_source=doc) ([guide pas à pas](index.md#pro-version)).
2. Configurer la licence : définissez `PRO_LICENSE_KEY` avec votre clé.
3. Laissez BunkerWeb faire le reste : les plugins Pro sont téléchargés et activés automatiquement.
4. Surveiller le statut Pro : vérifiez les indicateurs de santé dans l’interface [web UI](web-ui.md).

### Paramètres

| Paramètre         | Défaut | Contexte | Multiple | Description                                      |
| ----------------- | ------ | -------- | -------- | ------------------------------------------------ |
| `PRO_LICENSE_KEY` |        | global   | non      | Clé de licence BunkerWeb Pro (authentification). |

!!! tip "Gestion de licence"
    La licence est liée à votre environnement de déploiement. Pour un transfert ou une question d’abonnement, contactez le support via le [BunkerWeb Panel](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc).

!!! info "Fonctionnalités Pro"
    Le périmètre des fonctionnalités peut évoluer. Le plugin Pro gère automatiquement l’installation et la configuration des capacités disponibles.

!!! warning "Accès réseau"
    Le plugin Pro requiert un accès Internet sortant pour contacter l’API BunkerWeb (vérification de licence) et télécharger les plugins premium. Autorisez les connexions HTTPS vers `api.bunkerweb.io:443`.

### FAQ

Q : Que se passe‑t‑il si ma licence Pro expire ?

R : L’accès aux fonctionnalités premium est désactivé, mais votre installation continue de fonctionner avec l’édition communautaire. Pour réactiver les fonctionnalités Pro, renouvelez la licence.

Q : Les fonctionnalités Pro peuvent‑elles perturber ma configuration existante ?

R : Non. Elles sont conçues pour s’intégrer sans modifier votre configuration actuelle.

Q : Puis‑je essayer Pro avant achat ?

R : Oui. Deux offres existent :

- BunkerWeb PRO Standard : accès complet, sans support technique.
- BunkerWeb PRO Enterprise : accès complet, avec support dédié.

Essayez gratuitement BunkerWeb PRO pendant 30 jours depuis le [Panel BunkerWeb](https://panel.bunkerweb.io/store/bunkerweb-pro?language=french&utm_campaign=self&utm_source=doc) : commandez une offre, puis gardez **Free 30 Days Trial** comme mode de paiement lors de la commande ([guide pas à pas](index.md#pro-version)).

## Prometheus exporter <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Prise en charge STREAM :x:

Prometheus exporter for BunkerWeb internal metrics.

| Paramètre                      | Valeur par défaut                                     | Contexte | Multiple | Description                                                              |
| ------------------------------ | ----------------------------------------------------- | -------- | -------- | ------------------------------------------------------------------------ |
| `USE_PROMETHEUS_EXPORTER`      | `no`                                                  | global   | non      | Enable the Prometheus export.                                            |
| `PROMETHEUS_EXPORTER_IP`       | `0.0.0.0`                                             | global   | non      | Listening IP of the Prometheus exporter.                                 |
| `PROMETHEUS_EXPORTER_PORT`     | `9113`                                                | global   | non      | Listening port of the Prometheus exporter.                               |
| `PROMETHEUS_EXPORTER_URL`      | `/metrics`                                            | global   | non      | HTTP URL of the Prometheus exporter.                                     |
| `PROMETHEUS_EXPORTER_ALLOW_IP` | `127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16` | global   | non      | List of IP/networks allowed to contact the Prometheus exporter endpoint. |

### Tableau de bord Grafana

Le plugin installe un tableau de bord Grafana dans `/etc/bunkerweb/pro/plugins/prometheus_exporter/assets/dashboards/bunkerweb.json`. Importez-le dans Grafana et sélectionnez une source de données Prometheus qui interroge l’exporteur. Définissez `USE_MONITORING=yes` et `USE_PROMETHEUS_EXPORTER=yes`, puis ajoutez l’adresse du serveur Prometheus à `PROMETHEUS_EXPORTER_ALLOW_IP`. Le point de terminaison refuse la collecte si la liste des adresses autorisées ne contient pas cette adresse.

Le tableau de bord affiche les taux de requêtes et les classes d’état, les attaques avec des classements des IP attaquantes et des URI, les centiles de latence calculés à partir des buckets d’histogramme, l’état et la latence des serveurs en amont, la répartition des protocoles TLS, les résultats du cache et l’utilisation des dictionnaires partagés NGINX. La ligne de prévision indique l’épuisement prévu des dictionnaires partagés. Les variables de modèle `job`, `instance` et `server_name` filtrent les panneaux.

### Modèle Zabbix

Le plugin installe un modèle au format d’export Zabbix 7.0 LTS dans `/etc/bunkerweb/pro/plugins/prometheus_exporter/assets/templates/zabbix/bunkerweb.yaml`. Dans Zabbix, ouvrez _Data collection → Templates → Import_, importez le modèle, puis créez un hôte par instance BunkerWeb. Ajoutez à chaque hôte une interface dont l’adresse pointe vers son instance et associez-lui le modèle _BunkerWeb by HTTP_. L’URL de collecte utilise `{HOST.CONN}`, donc l’adresse de l’interface sélectionne l’instance. Chaque hôte doit représenter une instance, car l’exporteur fournit des compteurs en mémoire propres à chaque instance et n’agrège pas les données d’un cluster.

Un élément maître de type agent HTTP interroge `/metrics` une fois par intervalle. Tous les autres éléments tirent leurs valeurs de cette réponse. Vous n’avez rien d’autre à installer côté BunkerWeb. La découverte de bas niveau crée des éléments pour chaque service et chaque dictionnaire partagé NGINX. Zabbix déclenche les alertes fournies si l’exporteur est inaccessible, si le plugin Monitoring n’est pas initialisé, si la collecte des métriques signale des erreurs, si les erreurs serveur persistent, si le taux d’attaques augmente, si un backend échoue, si des versions obsolètes de TLS sont utilisées ou si un dictionnaire partagé risque de s’épuiser.

Définissez `USE_MONITORING=yes` et `USE_PROMETHEUS_EXPORTER=yes`, puis ajoutez l’adresse du serveur ou du proxy Zabbix à `PROMETHEUS_EXPORTER_ALLOW_IP`. Le point de terminaison refuse la collecte si la liste des adresses autorisées ne contient pas cette adresse. Chaque seuil utilise une macro, notamment `{$BUNKERWEB.5XX.WARN}`, `{$BUNKERWEB.ATTACKS.MAX}` et `{$BUNKERWEB.SHM.TIMELEFT}`. Vous pouvez remplacer les seuils par hôte sans modifier le modèle. Si vous avez modifié `PROMETHEUS_EXPORTER_PORT` ou `PROMETHEUS_EXPORTER_URL`, adaptez `{$BUNKERWEB.EXPORTER.PORT}` et `{$BUNKERWEB.EXPORTER.PATH}` à ces valeurs.

## Real IP

Prise en charge STREAM :warning:

Le plugin Real IP garantit que BunkerWeb identifie correctement l’adresse IP du client même derrière des proxys. Indispensable pour appliquer les règles de sécurité, la limitation de débit et des logs fiables : sinon toutes les requêtes sembleraient venir de l’IP du proxy.

Comment ça marche :

1. Activé, BunkerWeb inspecte les en‑têtes (ex. [`X-Forwarded-For`](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/X-Forwarded-For)) contenant l’IP d’origine.
2. Il vérifie que l’IP source figure dans `REAL_IP_FROM` (liste de proxys de confiance) pour n’accepter que les proxys légitimes.
3. L’IP client est extraite de l’en‑tête `REAL_IP_HEADER` et utilisée pour l’évaluation sécurité et la journalisation.
4. En chaînes d’IPs, une recherche récursive peut déterminer l’IP d’origine.
5. Le support du [PROXY protocol](https://netnut.io/what-is-proxy-protocol-and-how-does-it-work/) peut être activé pour recevoir l’IP client directement depuis des proxys compatibles (ex. [HAProxy](https://www.haproxy.org/)).
6. Les listes d’IP de proxys de confiance peuvent être téléchargées automatiquement via des URLs.

### Comment l’utiliser

1. Activer : mettez le paramètre `USE_REAL_IP` à `yes`.
2. Proxys de confiance : renseignez IP/plages dans `REAL_IP_FROM`.
3. En‑tête : indiquez lequel porte l’IP réelle via `REAL_IP_HEADER`.
4. Récursif : activez `REAL_IP_RECURSIVE` si nécessaire.
5. Sources URL : utilisez `REAL_IP_FROM_URLS` pour télécharger des listes.
6. PROXY protocol : activez `USE_PROXY_PROTOCOL` si l’amont le supporte.

!!! danger "Avertissement PROXY protocol"
    Activer `USE_PROXY_PROTOCOL` sans un amont correctement configuré pour l’émettre cassera votre application. Assurez‑vous de l’avoir configuré avant activation.

### Paramètres

| Paramètre            | Défaut                                    | Contexte  | Multiple | Description                                                                      |
| -------------------- | ----------------------------------------- | --------- | -------- | -------------------------------------------------------------------------------- |
| `USE_REAL_IP`        | `no`                                      | multisite | non      | Activer la récupération de l’IP réelle depuis les en‑têtes ou le PROXY protocol. |
| `REAL_IP_FROM`       | `192.168.0.0/16 172.16.0.0/12 10.0.0.0/8` | multisite | non      | Proxys de confiance : liste d’IP/réseaux séparés par des espaces.                |
| `REAL_IP_HEADER`     | `X-Forwarded-For`                         | multisite | non      | En‑tête porteur de l’IP réelle ou valeur spéciale `proxy_protocol`.              |
| `REAL_IP_RECURSIVE`  | `yes`                                     | multisite | non      | Recherche récursive dans un en‑tête contenant plusieurs IPs.                     |
| `REAL_IP_FROM_URLS`  |                                           | multisite | non      | URLs fournissant des IPs/réseaux de proxys de confiance (supporte `file://`).    |
| `USE_PROXY_PROTOCOL` | `no`                                      | global    | non      | Activer le support PROXY protocol pour la communication directe proxy→BunkerWeb. |

!!! info "Formats des listes"
    Les listes d’URL peuvent contenir une entrée par ligne (les lignes commençant par `#` ou `;` sont des commentaires et seul le premier mot de chaque ligne est lu), du CSV, un document JSON ou du JSON Lines. Dans les listes d’IP, les virgules séparent aussi les champs, et les listes JSON conservent chaque chaîne qui correspond à une adresse IP ou à un réseau. Ajoutez un fragment pour ne conserver qu’une partie d’une liste JSON : `#key` conserve les valeurs sous `key`, `#key=value` conserve les objets dont la propriété `key` est égale à `value` ou contient `value`, et `&` combine les termes. Exemple : `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. Une URL avec un fragment ne conserve que les éléments sélectionnés par celui-ci ; si la liste n’est pas au format JSON, elle ne conserve rien.


!!! tip "Fournisseurs cloud"
    Ajoutez les IP de vos load balancers (AWS/GCP/Azure…) à `REAL_IP_FROM` pour une identification correcte.

!!! danger "Considérations sécurité"
    N’ajoutez que des sources de confiance, sinon risque d’usurpation d’IP via en‑têtes manipulés.

!!! info "Multiples adresses"
    Avec `REAL_IP_RECURSIVE`, si l’en‑tête contient plusieurs IPs, la dernière (la plus à droite) non listée comme proxy de confiance est retenue comme IP client.

### Exemples

=== "Basique (derrière reverse proxy)"

    Configuration simple pour un site derrière un reverse proxy :

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.1.0/24 10.0.0.5"
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

=== "Load balancer cloud"

    Configuration pour un site derrière un load balancer cloud :

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

=== "PROXY Protocol"

    Configuration utilisant le PROXY protocol avec un load balancer compatible :

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.1.0/24"
    REAL_IP_HEADER: "proxy_protocol"
    USE_PROXY_PROTOCOL: "yes"
    ```

=== "Sources de proxys multiples avec URL"

    Configuration avancée avec des listes d'IP de proxys mises à jour automatiquement :

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_HEADER: "X-Real-IP"
    REAL_IP_RECURSIVE: "yes"
    REAL_IP_FROM_URLS: "https://example.com/proxy-ips.txt file:///etc/bunkerweb/custom-proxies.txt"
    ```

=== "Configuration CDN"

    Configuration pour un site web derrière un CDN :

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_FROM_URLS: "https://cdn-provider.com/ip-ranges.txt"
    REAL_IP_HEADER: "CF-Connecting-IP"  # Exemple pour Cloudflare
    REAL_IP_RECURSIVE: "no"  # Inutile avec les en-têtes à IP unique
    ```

=== "Derrière Cloudflare"

    Configuration pour un site web derrière Cloudflare :

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "" # Nous faisons uniquement confiance aux IP Cloudflare
    REAL_IP_FROM_URLS: "https://www.cloudflare.com/ips-v4/ https://www.cloudflare.com/ips-v6/" # Télécharge automatiquement les IP Cloudflare
    REAL_IP_HEADER: "CF-Connecting-IP"  # En-tête Cloudflare pour l'IP client
    REAL_IP_RECURSIVE: "yes"
    ```

=== "Derrière AWS CloudFront"

    Configuration pour un site web derrière AWS CloudFront :

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "" # We only trust CloudFront IPs
    REAL_IP_FROM_URLS: "https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT" # IPv4 and IPv6 CloudFront edges
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

## Redirect

Prise en charge STREAM :x:

Le plugin Redirect fournit des redirections HTTP simples et efficaces. Il permet de rediriger des visiteurs d’une URL à une autre, pour un domaine entier, des chemins précis, avec ou sans conservation du chemin d’origine.

Comment ça marche :

1. À l’accès d’un visiteur, BunkerWeb vérifie si une redirection est définie.
2. Si activée, il redirige vers l’URL de destination.
3. Vous pouvez préserver le chemin d’origine en activant l’option correspondante.
4. Le code HTTP peut être `301` (permanent) ou `302` (temporaire).
5. Idéal pour migrations, canonicals, URLs obsolètes.

### Comment l’utiliser

1. Source : `REDIRECT_FROM` (ex. `/`, `/old-page`).
2. Destination : `REDIRECT_TO`.
3. Type : `REDIRECT_TO_REQUEST_URI` pour conserver le chemin.
4. Code : `REDIRECT_TO_STATUS_CODE` (`301` ou `302`).
5. Laisser BunkerWeb faire le reste : une fois configurées, les redirections sont appliquées automatiquement à vos visiteurs.

### Redirections réutilisables

Au-delà des paramètres par service ci-dessous, une redirection peut être enregistrée une fois comme **règle nommée et réutilisable**, puis attachée à autant de services que vous le souhaitez, depuis la page **Redirections** de l'interface web ou via les endpoints d'API `/redirects`.

- Une règle porte les mêmes quatre valeurs que les paramètres en ligne : chemin source, URL de destination, code de statut et conservation ou non de l'URI de la requête.
- Les paramètres `REDIRECT_*` en ligne continuent de fonctionner exactement comme avant. Les règles attachées sont rendues **après** eux, en prenant les suffixes libres suivants, de sorte que les configurations existantes ne changent pas et qu'aucune migration n'est nécessaire.
- Une règle attachée à rien ne rend rien.
- **Un chemin, un propriétaire.** Une redirection rend un `location` dans le même serveur que les plugins reverse proxy et gRPC, et NGINX refuse deux blocs `location` portant la même URI. Un chemin source est donc pris pour les trois à la fois — qu'il soit revendiqué par une règle attachée, un pool d'upstreams attaché ou un paramètre en ligne — et la modification en conflit est refusée avec un message nommant ce qui le détient déjà.
- La suppression d'une règle est refusée tant qu'elle est encore attachée à un service ; détachez-la d'abord.

### Paramètres

| Paramètre                 | Défaut | Contexte  | Multiple | Description                                                         |
| ------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------- |
| `REDIRECT_FROM`           | `/`    | multisite | oui      | Chemin source à rediriger. Une valeur commençant par `^` ou se terminant par `$` est traitée comme un emplacement défini par une expression régulière. Vous pouvez éventuellement préfixer avec `~`, `~*`, `=` ou `^~` suivi d'une espace pour définir explicitement le modificateur d'emplacement nginx ; aucune espace, `;`, `{` ou `}` n'est autorisé ailleurs dans la valeur. |
| `REDIRECT_TO`             |        | multisite | oui      | URL de destination. Laisser vide pour désactiver.                   |
| `REDIRECT_TO_REQUEST_URI` | `no`   | multisite | oui      | Conserver le chemin d'origine en l'ajoutant à l'URL de destination. |
| `REDIRECT_TO_STATUS_CODE` | `301`  | multisite | oui      | Code HTTP : `301`, `302`, `303`, `307` ou `308`.                    |

!!! tip "Choisir le bon code"
    - **`301` (Moved Permanently) :** Redirection permanente, mise en cache par les navigateurs. Peut changer POST en GET. Idéal pour migrations de domaine.
    - **`302` (Found) :** Redirection temporaire. Peut changer POST en GET.
    - **`303` (See Other) :** Redirige toujours en GET. Utile après soumission de formulaire.
    - **`307` (Temporary Redirect) :** Redirection temporaire qui préserve la méthode HTTP. Idéal pour les APIs.
    - **`308` (Permanent Redirect) :** Redirection permanente qui préserve la méthode HTTP. Pour migrations d'API permanentes.

!!! info "Conservation du chemin"
    Avec le paramètre `REDIRECT_TO_REQUEST_URI` défini à `yes`, `/blog/post-1` vers `https://new.com` devient `https://new.com/blog/post-1`.

### Exemples

=== "Multiples chemins"

    ```yaml
    REDIRECT_FROM: "/blog/"
    REDIRECT_TO: "https://blog.example.com/"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"

    REDIRECT_FROM_2: "/shop/"
    REDIRECT_TO_2: "https://shop.example.com/"
    REDIRECT_TO_REQUEST_URI_2: "no"
    REDIRECT_TO_STATUS_CODE_2: "301"

    REDIRECT_FROM_3: "/"
    REDIRECT_TO_3: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI_3: "no"
    REDIRECT_TO_STATUS_CODE_3: "301"
    ```

=== "Domaine entier"

    ```yaml
    REDIRECT_TO: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "Conserver le chemin"

    ```yaml
    REDIRECT_TO: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "Temporaire"

    ```yaml
    REDIRECT_TO: "https://maintenance.example.com"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "302"
    ```

=== "Sous‑domaine → chemin"

    ```yaml
    REDIRECT_TO: "https://example.com/support"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "Migration API"

    ```yaml
    REDIRECT_FROM: "/api/v1/"
    REDIRECT_TO: "https://api.example.com/v2/"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "308"
    ```

=== "Après soumission de formulaire"

    ```yaml
    REDIRECT_TO: "https://example.com/merci"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "303"
    ```

## Redis

Prise en charge STREAM :white_check_mark:

Le plugin Redis intègre [Redis](https://redis.io/) ou [Valkey](https://valkey.io/) à BunkerWeb pour la mise en cache et l’accès rapide aux données. Essentiel en haute disponibilité pour partager sessions, métriques et autres informations entre plusieurs nœuds.

Avec `REDIS_SSL=yes` et `REDIS_SSL_VERIFY=yes`, un point de terminaison TLS vérifié par IP doit présenter cette adresse dans un Subject Alternative Name (SAN) de type IP. Un SAN DNS ou un nom commun numérique seul ne suffit pas. Cela concerne aussi Redis autonome et les points de terminaison Sentinel. Avant la mise à niveau, réémettez les certificats concernés avec le SAN IP correct ou utilisez un nom DNS correspondant ; gardez la vérification des certificats activée.

Comment ça marche :

1. Activé, BunkerWeb se connecte au serveur Redis/Valkey configuré.
2. Les données critiques (sessions, métriques, sécurité) y sont stockées.
3. Plusieurs instances partagent ces données pour un clustering fluide.
4. Prend en charge déploiements standalone, auth par mot de passe, SSL/TLS et Redis Sentinel.
5. Reconnexion automatique et timeouts configurables pour la robustesse.

### Comment l’utiliser

1. Activer : mettez le paramètre `USE_REDIS` à `yes`.
2. Connexion : hôte/IP et port.
3. Sécurité : identifiants si requis.
4. Avancé : base, SSL et timeouts.
5. Haute dispo : configurez Sentinel si utilisé.

### Paramètres

| Paramètre                 | Défaut     | Contexte | Multiple | Description                                                    |
| ------------------------- | ---------- | -------- | -------- | -------------------------------------------------------------- |
| `USE_REDIS`               | `no`       | global   | non      | Activer l’intégration Redis/Valkey (mode cluster).             |
| `REDIS_HOST`              |            | global   | non      | Hôte/IP du serveur Redis/Valkey. Inutile lorsque `REDIS_SENTINEL_HOSTS` est défini (le master est résolu via les Sentinels). |
| `REDIS_PORT`              | `6379`     | global   | non      | Port Redis/Valkey.                                             |
| `REDIS_DATABASE`          | `0`        | global   | non      | Numéro de base (0–15).                                         |
| `REDIS_SSL`               | `no`       | global   | non      | Activer SSL/TLS.                                               |
| `REDIS_SSL_VERIFY`        | `yes`      | global   | non      | Vérifier le certificat SSL du serveur.                         |
| `REDIS_SSL_CA`            |            | global   | non      | Bundle d’AC (PEM) pour vérifier le certificat du serveur (AC privée). Utilisé par les clients Python et, via le bundle de confiance généré, par le chemin de requête. Un fichier absent ou invalide fait échouer la génération de configuration. |
| `REDIS_TIMEOUT`           | `1s`       | global   | non      | Timeout (ms) pour connexion/lecture/écriture. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en millisecondes. |
| `REDIS_USERNAME`          |            | global   | non      | Nom d’utilisateur (Redis ≥ 6.0).                               |
| `REDIS_PASSWORD`          |            | global   | non      | Mot de passe.                                                  |
| `REDIS_CLUSTER_NODES` | | global | non | Nœuds de départ `host[:port]` séparés par des espaces (le port par défaut est `6379` ; `[ipv6]:port` pour IPv6). Vide conserve le mode autonome ou Sentinel. |
| `REDIS_SENTINEL_HOSTS`    |            | global   | non      | Hôtes Sentinel (séparés par espaces, `hôte:port`).             |
| `REDIS_SENTINEL_USERNAME` |            | global   | non      | Utilisateur Sentinel.                                          |
| `REDIS_SENTINEL_PASSWORD` |            | global   | non      | Mot de passe Sentinel.                                         |
| `REDIS_SENTINEL_MASTER`   | `mymaster` | global   | non      | Nom du master Sentinel.                                        |
| `REDIS_KEEPALIVE_IDLE`    | `30s`      | global   | non      | Temps d’inactivité max (ms) avant fermeture d’une connexion du pool. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en millisecondes. |
| `REDIS_KEEPALIVE_POOL`    | `64`       | global   | non      | Nb max de connexions conservées dans le pool, par worker NGINX. |

!!! info "Autorité privée : comment `REDIS_SSL_CA` est approuvée"
    Avec `REDIS_SSL_VERIFY: "yes"` (valeur par défaut), la vérification utilise les autorités système/certifi, qui ne contiennent pas votre autorité privée. Un certificat valide peut donc échouer avec `CERTIFICATE_VERIFY_FAILED`. `REDIS_SSL_CA` désigne un bundle PEM à approuver selon deux chemins :

    - **Clients Python :** le chemin est transmis au client, notamment pour l'URL du broker Celery (worker et API), les jobs `push-configs` et `sync-bans`, le limiteur API, `bwcli` et l'UI. L'URL du broker et le limiteur API ne transmettent l'autorité que lorsque la vérification est activée ; avec `REDIS_SSL_VERIFY: "no"`, elle n'est pas utilisée.
    - **Requêtes NGINX Lua (`clusterstore.lua`, avec `USE_REDIS: "yes"`) :** l'autorité est ajoutée au bundle de confiance. Les cosockets OpenResty utilisent le fichier global `lua_ssl_trusted_certificate`, sans magasin par connexion. Le générateur ajoute votre autorité au bundle racine livré, sans retirer les autorités publiques utilisées pour HTTPS.

    Le fichier doit être lisible sur le worker qui génère la configuration et par chaque client Python : montez-le au même chemin dans scheduler, worker, API et UI. Les instances BunkerWeb reçoivent le bundle combiné sans montage supplémentaire. Un fichier absent, illisible ou PEM invalide **fait échouer la génération** : aucune configuration n'est envoyée et la flotte conserve celle en cours.

    Un `CELERY_BROKER_URL` explicite reste prioritaire : ajoutez-y vous-même `ssl_cert_reqs=required&ssl_ca_certs=/path/to/ca.pem`.

!!! tip "Haute disponibilité"
    Configurez Redis Sentinel pour un failover automatique en production.

!!! warning "Sécurité"
    - Mots de passe forts pour Redis et Sentinel
    - Envisagez SSL/TLS
    - Ne pas exposer Redis sur Internet
    - Restreignez l’accès au port Redis (pare‑feu, segmentation)

!!! info "Prérequis pour le clustering"
    Lors du déploiement de BunkerWeb en cluster :

    - Toutes les instances BunkerWeb doivent se connecter au même serveur Redis/Valkey ou cluster Sentinel
    - Configurez le même numéro de base de données sur toutes les instances
    - Assurez-vous de la connectivité réseau entre toutes les instances BunkerWeb et les serveurs Redis/Valkey

### Cluster Redis

Définissez `USE_REDIS=yes` et `REDIS_CLUSTER_NODES="redis1:7000 redis2:7001 redis3:7002"`. Chaque nœud nécessite un port explicite de 1 à 65535. Vide est la valeur par défaut et conserve le mode autonome ou Sentinel. Le cluster exige une valeur numérique `REDIS_DATABASE=0` ; une combinaison avec Sentinel, un nœud invalide ou une autre base produit une erreur et utilise le repli local existant. L’authentification et TLS vérifié utilisent les paramètres Redis existants.

Les bannissements et compteurs Bad Behavior partagent un slot par IP client ; les rapports de requêtes bloquées et leurs facettes partagent un slot. Tous les primaires sont parcourus pour énumérer les bannissements et métriques distribuées. Le cluster doit annoncer des adresses IPv4 ou noms d’hôte joignables ; les annonces et redirections IPv6 ne sont pas prises en charge.

Changer de mode change les clés Redis : sessions et rapports ne sont pas migrés. Les bannissements durables restent en base et le scheduler projette les bannissements actifs dans le nouveau stockage Redis. Le broker Celery reste indépendant ; configurez séparément un broker autonome ou Sentinel (ou un `CELERY_BROKER_URL` explicite).

### Exemples

=== "Configuration basique"

    Une configuration simple pour se connecter à un serveur Redis ou Valkey sur la machine locale :

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "localhost"
    REDIS_PORT: "6379"
    ```

=== "Configuration sécurisée"

    Configuration avec authentification par mot de passe et SSL activé :

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "redis.example.com"
    REDIS_PORT: "6379"
    REDIS_PASSWORD: "your-strong-password"
    REDIS_SSL: "yes"
    REDIS_SSL_VERIFY: "yes"
    ```

=== "Redis Sentinel"

    Configuration pour la haute disponibilité utilisant Redis Sentinel :

    ```yaml
    USE_REDIS: "yes"
    # REDIS_HOST est inutile : le master est résolu via les Sentinels
    REDIS_SENTINEL_HOSTS: "sentinel1:26379 sentinel2:26379 sentinel3:26379"
    REDIS_SENTINEL_MASTER: "mymaster"
    REDIS_SENTINEL_PASSWORD: "sentinel-password"
    REDIS_PASSWORD: "redis-password"
    ```

=== "Tuning avancé"

    Configuration avec des paramètres de connexion avancés pour l'optimisation des performances :

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "redis.example.com"
    REDIS_PORT: "6379"
    REDIS_PASSWORD: "your-strong-password"
    REDIS_DATABASE: "3"
    REDIS_TIMEOUT: "3000"
    REDIS_KEEPALIVE_IDLE: "60000"
    REDIS_KEEPALIVE_POOL: "5"
    ```

!!! info "Redis sur Kubernetes (configuration pilotée par le scheduler)"
    Sur Kubernetes, c’est le **scheduler** qui lit les paramètres et pousse la configuration générée
    vers les instances BunkerWeb — les instances ne lisent pas ces paramètres Redis depuis leur propre
    environnement de pod. Avec le chart Helm officiel, configurez Redis sous `settings.redis`, y
    compris Sentinel via `settings.redis.redisSentinelHosts` et `settings.redis.redisSentinelMaster`
    (chart ≥ v1.0.21). Pour tout paramètre sans clé dédiée dans le chart, utilisez
    `scheduler.extraEnvs`. Les définir uniquement sur `bunkerweb.extraEnvs` n’a **aucun effet**.

### Bonnes pratiques Redis

Lorsque vous utilisez Redis ou Valkey avec BunkerWeb, prenez en compte ces bonnes pratiques pour garantir des performances, une sécurité et une fiabilité optimales :

#### Gestion de la mémoire
- **Surveillez l'utilisation de la mémoire :** Configurez Redis avec des paramètres `maxmemory` appropriés pour éviter les erreurs de mémoire insuffisante
- **Définissez une politique d'éviction :** Utilisez une `maxmemory-policy` (par exemple, `volatile-lru` pour un usage général ou `allkeys-lru` pour les charges de travail à forte composante cache) adaptée à votre cas d'utilisation
- **Valeurs par défaut de l'all-in-one :** L'image Docker AIO livre Redis avec `maxmemory=256mb` et `maxmemory-policy=volatile-lru` ; remplacez ces valeurs via les variables d'environnement `REDIS_MAXMEMORY` et `REDIS_MAXMEMORY_POLICY`. Avec `volatile-lru`, les compteurs transitoires (rate-limit, bad-behavior) sont évincés avant les clés dont la TTL est importante pour les sessions et les bannissements temporaires, et les clés sans expiration (bannissements permanents) restent intactes. La même politique est recommandée pour les serveurs Redis ou Valkey externes utilisés par BunkerWeb.
- **Gardez les rapports de sécurité hors du pool d'éviction :** avec la valeur par défaut de `METRICS_REDIS_TTL`, les rapports de requêtes bloquées portent une expiration, et c'est cette expiration qui les rend éligibles à l'éviction sous `volatile-lru`. La liste est une clé unique qui contient toute la fenêtre conservée : une éviction emporte donc l'ensemble, et non les rapports les plus anciens. Définissez `METRICS_REDIS_TTL=0` sur chaque instance partageant le serveur, sinon une instance restée sur la valeur par défaut réarme l'expiration en quelques secondes. Cela ne change rien sous `allkeys-lru`, où aucune clé n'est immunisée, et cela ne réduit pas la pression mémoire, cela la reporte sur les clés qui expirent encore, dont les bannissements temporaires, les sessions et les verdicts en cache. Dimensionnez `maxmemory` pour les rapports conservés plutôt que de compter sur l'éviction : `METRICS_MAX_BLOCKED_REQUESTS_REDIS` fixe ce plafond.
- **Évitez les clés volumineuses :** Assurez-vous que les clés Redis individuelles restent d'une taille raisonnable pour éviter la dégradation des performances

#### Persistance des données
- **Activez les instantanés RDB :** Configurez des instantanés périodiques pour la persistance des données sans impact significatif sur les performances
- **Envisagez AOF :** Pour les données critiques, activez la persistance AOF (Append-Only File) avec une politique fsync appropriée
- **Stratégie de sauvegarde :** Mettez en œuvre des sauvegardes régulières de Redis dans le cadre de votre plan de reprise après sinistre

#### Optimisation des performances
- **Pooling de connexions :** BunkerWeb l'implémente déjà, mais assurez-vous que les autres applications suivent cette pratique. `REDIS_KEEPALIVE_POOL` s'applique par worker NGINX : en régime établi, le nombre de connexions vaut environ `WORKER_PROCESSES x REDIS_KEEPALIVE_POOL x instances`. Dimensionnez la limite `maxclients` de Redis/Valkey au-dessus, car une connexion refusée empêche, pour cette requête, la vérification des bannissements conservés uniquement dans Redis
- **Pipelining :** Lorsque c'est possible, utilisez le pipelining pour les opérations en masse afin de réduire la surcharge réseau
- **Évitez les opérations coûteuses :** Soyez prudent avec les commandes comme KEYS dans les environnements de production
- **Testez votre charge de travail :** Utilisez redis-benchmark pour tester vos modèles de charge de travail spécifiques

### Ressources supplémentaires

- [Documentation Redis](https://redis.io/documentation)
- [Guide de sécurité Redis](https://redis.io/topics/security)
- [Haute disponibilité Redis](https://redis.io/topics/sentinel)
- [Persistance Redis](https://redis.io/topics/persistence)

## Reporting <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Prise en charge STREAM :x:

Regular reporting of important data from BunkerWeb (global, attacks, bans, requests, reasons, AS...). Monitoring pro plugin needed to work.

| Paramètre                      | Valeur par défaut  | Contexte | Multiple | Description                                                                                                                                                                            |
| ------------------------------ | ------------------ | -------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_REPORTING_SMTP`           | `no`               | global   | non      | Enable sending the report via email.                                                                                                                                                   |
| `USE_REPORTING_WEBHOOK`        | `no`               | global   | non      | Enable sending the report via webhook.                                                                                                                                                 |
| `REPORTING_SCHEDULE`           | `weekly`           | global   | non      | The frequency at which reports are sent.                                                                                                                                               |
| `REPORTING_TOP_N`              | `3`                | global   | non      | Number of entries shown in 'Top' tables (IPs, AS, reasons, countries, URIs and offenders). Range: 1-50. Values are clamped at runtime; the upstream metric caps at rank 50 per server. |
| `REPORTING_WEBHOOK_URLS`       |                    | global   | non      | List of webhook URLs to receive the report in Markdown (separated by spaces).                                                                                                          |
| `REPORTING_SMTP_EMAILS`        |                    | global   | non      | List of email addresses to receive the report in HTML format (separated by spaces).                                                                                                    |
| `REPORTING_SMTP_HOST`          |                    | global   | non      | The host server used for SMTP sending.                                                                                                                                                 |
| `REPORTING_SMTP_PORT`          | `465`              | global   | non      | The port used for SMTP. Please note that there are different standards depending on the type of connection (SSL = 465, TLS = 587).                                                     |
| `REPORTING_SMTP_FROM_EMAIL`    |                    | global   | non      | The email address used as the sender. Note that 2FA must be disabled for this email address.                                                                                           |
| `REPORTING_SMTP_FROM_USER`     |                    | global   | non      | The user authentication value for sending via the from email address.                                                                                                                  |
| `REPORTING_SMTP_FROM_PASSWORD` |                    | global   | non      | The password authentication value for sending via the from email address.                                                                                                              |
| `REPORTING_SMTP_SSL`           | `SSL`              | global   | non      | Determine whether or not to use a secure connection for SMTP.                                                                                                                          |
| `REPORTING_SMTP_SUBJECT`       | `BunkerWeb Report` | global   | non      | The subject line of the email.                                                                                                                                                         |

## Reverse proxy

Prise en charge STREAM :warning:

Le plugin Reverse Proxy offre des capacités de proxy transparentes pour BunkerWeb, vous permettant de router les requêtes vers des serveurs et services backend. Cette fonctionnalité permet à BunkerWeb d'agir comme une façade sécurisée pour vos applications tout en offrant des avantages supplémentaires tels que la terminaison SSL et le filtrage de sécurité.

**Comment ça marche :**

1.  Lorsqu'un client envoie une requête à BunkerWeb, le plugin Reverse Proxy la transmet à votre serveur backend configuré.
2.  BunkerWeb ajoute des en-têtes de sécurité, applique des règles WAF et effectue d'autres contrôles de sécurité avant de transmettre les requêtes à votre application.
3.  Le serveur backend traite la requête et renvoie une réponse à BunkerWeb.
4.  BunkerWeb applique des mesures de sécurité supplémentaires à la réponse avant de la renvoyer au client.
5.  Le plugin prend en charge le proxying de flux HTTP et TCP/UDP, permettant un large éventail d'applications, y compris les WebSockets et d'autres protocoles non-HTTP.

### Comment l’utiliser

Suivez ces étapes pour configurer et utiliser la fonctionnalité Reverse Proxy :

1.  **Activer la fonctionnalité :** Mettez le paramètre `USE_REVERSE_PROXY` à `yes` pour activer la fonctionnalité de reverse proxy.
2.  **Configurer vos serveurs backend :** Spécifiez les serveurs en amont à l'aide du paramètre `REVERSE_PROXY_HOST`.
3.  **Ajuster les paramètres du proxy :** Affinez le comportement avec des paramètres optionnels pour les délais d'attente, les tailles de tampon, et d'autres paramètres.
4.  **Configurer les options spécifiques au protocole :** Pour les WebSockets ou des exigences HTTP spéciales, ajustez les paramètres correspondants.
5.  **Mettre en place la mise en cache (optionnel) :** Activez et configurez la mise en cache du proxy pour améliorer les performances pour le contenu fréquemment accédé.

### Upstreams réutilisables

Les paramètres ci-dessous font pointer un `location` vers un seul backend. Lorsque plusieurs backends servent la même application, ou que plusieurs services partagent les mêmes backends, vous pouvez à la place déclarer un **pool nommé et réutilisable** — un upstream — depuis la page **Upstreams** de l'interface web ou via les endpoints d'API `/upstreams`, et l'attacher à autant de services que vous le souhaitez. Modifier le pool met à jour tous les services auxquels il est attaché.

- Un pool porte un nom, un **protocole**, une méthode de répartition de charge (`round_robin`, `least_conn` ou `ip_hash`), un nombre de connexions `keepalive` facultatif, et un ou plusieurs serveurs.
- Chaque serveur porte son adresse (`hôte` ou `hôte:port`, sans schéma), un `weight`, et les paramètres de contrôle de santé passif `max_fails` et `fail_timeout` ; il peut aussi être marqué `backup` (utilisé uniquement lorsque les autres échouent) ou `down` (temporairement retiré).
- Le **protocole** décide quel consommateur utilise le pool et comment il est attaché :
    - `http` — le reverse proxy (`proxy_pass`). Attaché à un **service et un chemin**, de sorte qu'un même service peut relayer `/` vers un pool et `/api` vers un autre.
    - `grpc` — le plugin gRPC (`grpc_pass`), attaché de la même façon. Les pools HTTP et gRPC partagent un seul espace de noms de chemins, puisque tous deux rendent un `location` dans le même serveur.
    - `stream` — un service TCP/UDP. Il n'y a pas de chemin : le pool prend en charge tout le service et remplace le backend unique implicite que la configuration stream construit à partir de `REVERSE_PROXY_HOST`. Un service ne peut en porter qu'un seul, et `keepalive` ne s'applique pas.
- Le commutateur `backend_ssl` sélectionne TLS vers les serveurs : `https://` au lieu de `http://`, `grpcs://` au lieu de `grpc://`.
- Le protocole doit correspondre au service : un pool HTTP ou gRPC va sur un service dont le `SERVER_TYPE` est `http`, un pool stream sur un service dont le `SERVER_TYPE` est `stream`. L'interface web ne propose que les services compatibles ; l'API refuse les autres avec une explication.
- Les paramètres `REVERSE_PROXY_HOST` et `GRPC_HOST` en ligne continuent de fonctionner exactement comme avant. Les pools attachés sont rendus **après** eux, en prenant les suffixes libres suivants, de sorte que les configurations existantes ne changent pas et qu'aucune migration n'est nécessaire. Un service auquel un pool est attaché voit `USE_REVERSE_PROXY` (ou `USE_GRPC`) activé automatiquement.
- **Un chemin, un propriétaire.** Le reverse proxy, gRPC et les **redirections** rendent tous un `location` dans le même serveur, et NGINX refuse deux blocs `location` portant la même URI. Un chemin est donc pris pour les trois à la fois — qu'il soit revendiqué par un pool attaché, une redirection attachée ou un paramètre en ligne — et la modification en conflit est refusée avec un message nommant ce qui le détient déjà.
- Un pool attaché à rien ne rend rien, et la suppression d'un pool est refusée tant qu'il est encore attaché à un service ; détachez-le d'abord. Changer le protocole d'un pool attaché est refusé pour la même raison.
- Les noms de pool n'acceptent que des lettres, des chiffres, des tirets et des tirets bas. Les points sont refusés volontairement : NGINX résout un nom contre les upstreams déclarés avant le résolveur DNS, donc un pool nommé comme un hôte réel capterait le trafic qui lui est destiné.

### TLS mutuel avec l'upstream

Les paramètres `REVERSE_PROXY_SSL_VERIFY` ci-dessous vérifient le certificat *du backend*. Pour présenter aussi un certificat **au** backend — TLS mutuel — configurez la paire client :

- `REVERSE_PROXY_SSL_CLIENT_CERT` / `REVERSE_PROXY_SSL_CLIENT_KEY` pour des chemins de fichiers lisibles par le scheduler, ou `REVERSE_PROXY_SSL_CLIENT_CERT_DATA` / `REVERSE_PROXY_SSL_CLIENT_KEY_DATA` pour du PEM en base64 ou en clair, sélectionnés par `REVERSE_PROXY_SSL_CLIENT_CERT_PRIORITY` (`file` ou `data`).
- La paire est validée avec OpenSSL, mise en cache et distribuée à chaque instance par le même job que celui qui gère l'autorité de certification de confiance, et y est écrite avec des permissions restreintes au propriétaire et au groupe. BunkerWeb valide chaque certificat d'un lot de CA et vérifie que le certificat client de l'upstream correspond à sa clé ; les échecs de lecture de fichier temporaires conservent le matériel TLS en cache et signalent un échec du job, tandis que des paramètres effacés ou un matériel invalide suppriment le cache concerné.
- **Les deux moitiés sont obligatoires.** Un certificat sans sa clé (ou l'inverse) est refusé plutôt qu'appliqué à moitié, car NGINX a besoin des deux directives ou d'aucune.
- L'identité client du reverse proxy est par service et utilisée par ses reverse proxies HTTP et stream. gRPC possède sa propre identité, configurée avec `GRPC_SSL_CLIENT_CERT` / `GRPC_SSL_CLIENT_KEY` ou leurs variantes `_DATA`, sélectionnée par `GRPC_SSL_CLIENT_CERT_PRIORITY`.
- Dans le contexte stream, une paire certificat/clé client en cache, `REVERSE_PROXY_SSL_VERIFY=yes`, un paramètre de protocole ou de chiffrement non vide active TLS vers le backend (`proxy_ssl on`). Un service sans aucun de ces éléments conserve son comportement en clair actuel. Définir uniquement un chemin de CA ou le SNI n'active pas le TLS stream.
- Effacer les paramètres supprime les fichiers à l'exécution suivante, ce qui désactive le TLS mutuel.

C'est indépendant du plugin `mtls`, qui authentifie *les clients qui se connectent à BunkerWeb* — la direction opposée.

!!! warning "Un backend non résoluble fait échouer le rechargement"
    NGINX résout les adresses des serveurs upstream au chargement de sa configuration. Si un serveur d'un pool attaché ne peut pas être résolu, toute la configuration est refusée et BunkerWeb conserve la dernière valide. Utilisez une adresse qui se résout au moment du rechargement, ou marquez le serveur comme `down` tant qu'il est indisponible.

!!! info "Changer l'adresse d'un backend sans rechargement"
    La modification de la seule adresse ou du seul port dans `REVERSE_PROXY_HOST` peut [prendre effet sans rechargement de NGINX](concepts.md#applying-a-change). Les services TCP/UDP rechargent toujours. Cela ne s'applique pas à une valeur contenant une variable NGINX ou une barre oblique inverse. Les réponses DNS en cache restent valables jusqu'à leur expiration. Une requête que NGINX redirige en interne pendant le changement peut atteindre le nouveau backend. Les modifications du schéma, du chemin, d'un pool d'upstreams ou des paramètres TLS rechargent toujours lorsqu'elles changent la configuration générée.

### Guide de configuration

=== "Configuration de base"

    **Paramètres principaux**

    Les paramètres de configuration essentiels activent et contrôlent la fonctionnalité de base du reverse proxy.

    !!! success "Bénéfices du Reverse Proxy"
        - **Amélioration de la sécurité :** Tout le trafic passe par les couches de sécurité de BunkerWeb avant d'atteindre vos applications
        - **Terminaison SSL :** Gérez les certificats SSL/TLS de manière centralisée tandis que les services backend peuvent utiliser des connexions non chiffrées
        - **Gestion des protocoles :** Prise en charge de HTTP, HTTPS, WebSockets, et d'autres protocoles
        - **Interception des erreurs :** Personnalisez les pages d'erreur pour une expérience utilisateur cohérente

    | Paramètre                         | Défaut | Contexte  | Multiple | Description                                                                                                                                                                                                                                       |
    | --------------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_REVERSE_PROXY`               | `no`   | multisite | no       | **Activer le Reverse Proxy :** Mettre à `yes` pour activer la fonctionnalité de reverse proxy.                                                                                                                                                    |
    | `REVERSE_PROXY_HOST`              |        | multisite | yes      | **Hôte Backend :** URL complète de la ressource proxifiée (proxy_pass).                                                                                                                                                                           |
    | `REVERSE_PROXY_URL`               | `/`    | multisite | yes      | **URL d'emplacement :** Chemin qui sera proxifié vers le serveur backend. Une valeur commençant par `^` ou se terminant par `$` est traitée comme un emplacement défini par une expression régulière. Vous pouvez éventuellement préfixer avec `~`, `~*`, `=` ou `^~` suivi d'une espace pour définir explicitement le modificateur d'emplacement nginx ; aucune espace, `;`, `{` ou `}` n'est autorisé ailleurs dans la valeur.                                             |
    | `REVERSE_PROXY_BUFFERING`         | `yes`  | multisite | yes      | **Mise en tampon de la réponse :** Active ou désactive la mise en tampon des réponses de la ressource proxifiée.                                                                                                                                  |
    | `REVERSE_PROXY_REQUEST_BUFFERING` | `yes`  | multisite | yes      | **Mise en tampon des requêtes :** Active ou désactive la mise en tampon des requêtes vers la ressource proxifiée.                                                                                                                                 |
    | `REVERSE_PROXY_KEEPALIVE`         | `no`   | multisite | yes      | **Keep-Alive :** Envoie à la ressource proxifiée la version HTTP configurée (`1.1` par défaut) et un en-tête `Connection` vide. Cela ne crée pas à lui seul de pool de connexions : pour réutiliser les connexions, faites pointer `REVERSE_PROXY_HOST` vers un `upstream` nommé avec `keepalive`, déclaré dans une configuration personnalisée `http`.                                                           |
    | `REVERSE_PROXY_HTTP_VERSION`      | `1.1`  | multisite | yes      | **Version HTTP :** Version du protocole HTTP utilisée pour communiquer avec l'amont (`1.0`, `1.1` ou `2`). Définissez à `2` pour activer le multiplexage HTTP/2 sur le lien amont. Les emplacements WebSocket sont fixés à 1.1 quoi qu'il arrive. |
    | `REVERSE_PROXY_CUSTOM_HOST`       |        | multisite | no       | **Hôte personnalisé :** Remplace l'en-tête Host envoyé au serveur en amont.                                                                                                                                                                       |
    | `REVERSE_PROXY_INTERCEPT_ERRORS`  | `yes`  | multisite | no       | **Intercepter les erreurs :** Intercepte et réécrit les réponses d'erreur du backend. Voir [Conserver les corps d'erreur des API en amont](#errors).                                                                                                                                                             |

    !!! tip "Bonnes pratiques"
        - Spécifiez toujours l'URL complète dans `REVERSE_PROXY_HOST`, y compris le protocole (http:// ou https://)
        - Utilisez `REVERSE_PROXY_INTERCEPT_ERRORS` pour fournir des pages d'erreur cohérentes sur tous vos services
        - Lors de la configuration de plusieurs backends, utilisez le format de suffixe numéroté (par exemple, `REVERSE_PROXY_HOST_2`, `REVERSE_PROXY_URL_2`)

    !!! warning "Comportement de la mise en tampon des requêtes"
        La désactivation de `REVERSE_PROXY_REQUEST_BUFFERING` n'a d'effet que lorsque ModSecurity est désactivé, car la mise en tampon des requêtes est autrement imposée.

    !!! info "Réutiliser les connexions vers le backend"
        `REVERSE_PROXY_KEEPALIVE=yes` fait seulement envoyer par BunkerWeb la version HTTP configurée (`1.1` par défaut) et un en-tête `Connection` vide au backend. Cela ne crée pas de pool de connexions : avec une URL `REVERSE_PROXY_HOST` ordinaire, NGINX ouvre une nouvelle connexion vers le backend pour chaque requête.

        Pour réutiliser les connexions vers le backend, déclarez un `upstream` nommé avec `keepalive` dans une [configuration personnalisée `http`](advanced.md#custom-configurations), puis faites pointer `REVERSE_PROXY_HOST` vers le nom du groupe **sans port** : le port va sur la ligne `server` de l'`upstream`.

        ```nginx
        upstream app_pool {
            server backend.internal:8443;
            keepalive 32;
        }
        ```

        ```conf
        REVERSE_PROXY_HOST=https://app_pool
        REVERSE_PROXY_KEEPALIVE=yes
        # HTTPS uniquement : envoyer le nom de l'origine comme SNI et vérifier par rapport à celui-ci
        REVERSE_PROXY_SSL_SNI=yes
        REVERSE_PROXY_SSL_SNI_NAME=backend.example.com
        # uniquement si le backend vérifie l'en-tête Host
        REVERSE_PROXY_CUSTOM_HOST=backend.example.com
        ```

        - Le nom de l'`upstream` doit être unique, et le nom d'hôte de la ligne `server` doit se résoudre au moment où NGINX charge la configuration.
        - En HTTPS, NGINX utilise le nom du groupe comme nom SNI et nom de vérification tant que `REVERSE_PROXY_SSL_SNI_NAME` est vide ; ce paramètre est ignoré tant que `REVERSE_PROXY_SSL_SNI` vaut `no`. Définissez les deux, comme ci-dessus, pour que le backend voie son vrai nom.
        - L'en-tête `Host` reste le `$host` du client ; définissez `REVERSE_PROXY_CUSTOM_HOST` si le backend attend un autre nom.

        Vous pouvez aussi utiliser les upstreams réutilisables ci-dessus : définissez le nombre de connexions `keepalive` du pool, attachez-le au service et activez `REVERSE_PROXY_KEEPALIVE` pour cet emplacement. Les en-têtes `Connection` personnalisés et les paramètres WebSocket sont prioritaires.

=== "Paramètres de connexion"

    **Configuration des connexions et des délais d'attente**

    Ces paramètres contrôlent le comportement des connexions, la mise en tampon et les valeurs de délai d'attente pour les connexions proxifiées.

    !!! success "Bénéfices"
        - **Performance optimisée :** Ajustez les tailles de tampon et les paramètres de connexion en fonction des besoins de votre application
        - **Gestion des ressources :** Contrôlez l'utilisation de la mémoire grâce à des configurations de tampon appropriées
        - **Fiabilité :** Configurez des délais d'attente appropriés pour gérer les connexions lentes ou les problèmes de backend

    | Paramètre                       | Défaut | Contexte  | Multiple | Description                                                                                                        |
    | ------------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------ |
    | `REVERSE_PROXY_CONNECT_TIMEOUT` | `60s`  | multisite | yes      | **Délai de connexion :** Temps maximum pour établir une connexion avec le serveur backend.                         |
    | `REVERSE_PROXY_STREAM_HALF_CLOSE` | `no` | multisite | oui | **Fermeture à moitié (stream) :** à `yes`, garde la connexion vers le backend ouverte après que le client a fermé son sens d'écriture. Nécessaire pour les protocoles TCP où le client ferme à moitié puis attend la réponse ; nginx ferme les deux sens par défaut. Services stream (TCP/UDP) uniquement. |
    | `REVERSE_PROXY_READ_TIMEOUT`    | `60s`  | multisite | yes      | **Délai de lecture :** Temps maximum entre les transmissions de deux paquets successifs depuis le serveur backend. |
    | `REVERSE_PROXY_SEND_TIMEOUT`    | `60s`  | multisite | yes      | **Délai d'envoi :** Temps maximum entre les transmissions de deux paquets successifs vers le serveur backend.      |
    | `PROXY_BUFFERS`                 |        | multisite | no       | **Tampons :** Nombre et taille des tampons pour lire la réponse du serveur backend.                                |
    | `PROXY_BUFFER_SIZE`             |        | multisite | no       | **Taille du tampon :** Taille du tampon pour lire la première partie de la réponse du serveur backend.             |
    | `PROXY_BUSY_BUFFERS_SIZE`       |        | multisite | no       | **Taille des tampons occupés :** Taille des tampons qui peuvent être occupés à envoyer une réponse au client.      |

    !!! warning "Considérations sur les délais d'attente"
        - Des délais trop courts peuvent interrompre des connexions légitimes mais lentes
        - Des délais trop longs peuvent laisser des connexions ouvertes inutilement, épuisant potentiellement les ressources
        - Pour les applications WebSocket, augmentez considérablement les délais de lecture et d'envoi (300s ou plus recommandé)

=== "Configuration SSL/TLS"

    **Paramètres SSL/TLS pour les connexions Backend**

    Ces paramètres contrôlent la manière dont BunkerWeb établit des connexions sécurisées avec les serveurs backend.

    !!! success "Bénéfices"
        - **Chiffrement de bout en bout :** Maintenez des connexions chiffrées du client au backend
        - **Validation des certificats :** Contrôlez la validation des certificats des serveurs backend
        - **Support SNI :** Spécifiez l'indication du nom du serveur (SNI) pour les backends hébergeant plusieurs sites

    | Paramètre                    | Défaut | Contexte  | Multiple | Description                                                                                    |
    | ---------------------------- | ------ | --------- | -------- | ---------------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_SSL_SNI`      | `no`   | multisite | no       | **SSL SNI :** Active ou désactive l'envoi du SNI (Server Name Indication) à l'amont.           |
    | `REVERSE_PROXY_SSL_SNI_NAME` |        | multisite | no       | **Nom SSL SNI :** Définit le nom d'hôte SNI à envoyer à l'amont lorsque le SSL SNI est activé. |
    | `REVERSE_PROXY_SSL_VERIFY`                       | `no`   | multisite | no       | **SSL Verify :** Active ou désactive la vérification du certificat SSL du serveur amont.                |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_PRIORITY` | `file` | multisite | no       | **Priorité du certificat de confiance :** Source de l'AC de confiance : `file` (chemin) ou `data` (base64/PEM). |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE`          |        | multisite | no       | **Chemin du certificat de confiance SSL :** Chemin vers un bundle d'AC au format PEM (lisible par le planificateur) utilisé pour vérifier l'amont. |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_DATA`     |        | multisite | no       | **Données du certificat de confiance SSL :** AC de confiance fournie directement en base64 ou PEM (p. ex. via l'interface web). |
    | `REVERSE_PROXY_SSL_VERIFY_DEPTH`                 | `1`    | multisite | no       | **Profondeur de vérification SSL :** Profondeur de vérification dans la chaîne de certificats de l'amont. |
    | `REVERSE_PROXY_SSL_CLIENT_CERT_PRIORITY` | `file` | multisite | non | **Priorité du certificat client :** Source du certificat et de la clé présentés à l'upstream : `file` (chemin) ou `data` (base64/PEM). |
    | `REVERSE_PROXY_SSL_CLIENT_CERT` | | multisite | non | **Chemin du certificat client :** Chemin vers le certificat client PEM que BunkerWeb présente à l'upstream, lisible par le scheduler. Nécessite la clé correspondante. |
    | `REVERSE_PROXY_SSL_CLIENT_CERT_DATA` | | multisite | non | **Données du certificat client :** Certificat client fourni directement en base64 ou en PEM (par ex. via l'interface web). |
    | `REVERSE_PROXY_SSL_CLIENT_KEY` | | multisite | non | **Chemin de la clé client :** Chemin vers la clé privée PEM correspondant au certificat client, lisible par le scheduler. |
    | `REVERSE_PROXY_SSL_CLIENT_KEY_DATA` | | multisite | non | **Données de la clé client :** Clé privée client fournie directement en base64 ou en PEM. Préférez un chemin de fichier quand c'est possible : une clé définie ici est stockée comme valeur de paramètre. |
    | `REVERSE_PROXY_SSL_CRL` | | multisite | non | **Chemin de la CRL :** Chemin vers une liste de révocation de certificats PEM lisible par le worker. Prioritaire sur `REVERSE_PROXY_SSL_CRL_DATA` ; un chemin défini mais manquant est une erreur et les données ne sont pas utilisées comme repli ; appliquée uniquement lorsque la vérification du certificat de l'amont est activée. |
    | `REVERSE_PROXY_SSL_CRL_DATA` | | multisite | non | **Données de la CRL :** Liste de révocation de certificats fournie en base64 ou en PEM en clair. Utilisée uniquement lorsque `REVERSE_PROXY_SSL_CRL` est vide. |
    | `REVERSE_PROXY_SSL_PROTOCOLS` | | multisite | non | **Protocoles TLS de l'amont :** Versions TLS proposées à l'amont, séparées par des espaces, par exemple `TLSv1.2 TLSv1.3`. Vide conserve la valeur par défaut de NGINX. |
    | `REVERSE_PROXY_SSL_CIPHERS` | | multisite | non | **Suites de chiffrement TLS de l'amont :** Chaîne de suites de chiffrement OpenSSL proposée à l'amont, par exemple `HIGH:!MD5`. Vide conserve la valeur par défaut de NGINX. |

    !!! info "Vérification du certificat"
        Lorsque `REVERSE_PROXY_SSL_VERIFY` est défini sur `yes`, NGINX valide à la fois la chaîne de certificats de l'amont et son nom :

        - **AC de confiance :** fournissez-la soit comme chemin de fichier (`REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE`, lisible par le planificateur), soit comme données base64/PEM (`REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_DATA`), selon `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_PRIORITY`. Le planificateur la valide, la met en cache et la distribue à chaque instance, vous ne la configurez donc qu'une fois, sans montage par instance.
        - **Obligatoire :** un certificat de confiance est requis ; NGINX n'a pas de magasin système implicite pour la vérification de l'amont. Pour vérifier un amont public, pointez le chemin vers le bundle d'AC du système (p. ex. `/etc/ssl/certs/ca-certificates.crt`).
        - **Nom :** vérifié par défaut par rapport à l'hôte issu de `REVERSE_PROXY_HOST`. Si le CN/SAN du certificat du backend diffère, définissez `REVERSE_PROXY_SSL_SNI` sur `yes` et `REVERSE_PROXY_SSL_SNI_NAME` sur le nom attendu.
        - **Sécurité intégrée :** si aucun certificat de confiance valide n'est disponible, la vérification est désactivée pour ce serveur au lieu de rompre chaque connexion amont.
        - **Révocation :** Définissez `REVERSE_PROXY_SSL_CRL` avec un chemin vers une liste de révocation PEM, ou fournissez du PEM en base64/clair via `REVERSE_PROXY_SSL_CRL_DATA`. Le chemin l'emporte si les deux sont définis ; il n'existe pas de paramètre de priorité pour la CRL. Le worker valide et distribue la CRL. NGINX ne l'applique que lorsque `REVERSE_PROXY_SSL_VERIFY=yes` et qu'une AC de confiance en cache valide est disponible.

        Ces paramètres s'appliquent par service : toutes les entrées amont (`REVERSE_PROXY_HOST`, `REVERSE_PROXY_HOST_1`, ...) partagent la même configuration de vérification.

        Les protocoles, suites de chiffrement et paramètres de révocation TLS s'appliquent eux aussi par service, sur toutes ses locations de reverse proxy et les pools amont attachés. Ils ne permettent pas de choisir des politiques TLS différentes pour des pools individuels.

    !!! info "Explication du SNI"
        L'Indication du Nom du Serveur (SNI) est une extension TLS qui permet à un client de spécifier le nom d'hôte auquel il tente de se connecter pendant la négociation. Cela permet aux serveurs de présenter plusieurs certificats sur la même adresse IP et le même port, permettant ainsi de servir plusieurs sites web sécurisés (HTTPS) à partir d'une seule adresse IP sans que tous ces sites n'utilisent le même certificat.

=== "Support des protocoles"

    **Configuration spécifique aux protocoles**

    Configurez la gestion de protocoles spéciaux, notamment pour les WebSockets et autres protocoles non-HTTP.

    !!! success "Bénéfices"
        - **Flexibilité des protocoles :** Le support des WebSockets permet des applications en temps réel
        - **Applications web modernes :** Activez des fonctionnalités interactives nécessitant une communication bidirectionnelle

    | Paramètre          | Défaut | Contexte  | Multiple | Description                                                             |
    | ------------------ | ------ | --------- | -------- | ----------------------------------------------------------------------- |
    | `REVERSE_PROXY_WS` | `no`   | multisite | yes      | **Support WebSocket :** Active le protocole WebSocket sur la ressource. |

    !!! tip "Configuration WebSocket"
        - Lors de l'activation des WebSockets avec `REVERSE_PROXY_WS: "yes"`, envisagez d'augmenter les valeurs des délais d'attente
        - Les connexions WebSocket restent ouvertes plus longtemps que les connexions HTTP typiques
        - Pour les applications WebSocket, une configuration recommandée est :
          ```yaml
          REVERSE_PROXY_WS: "yes"
          REVERSE_PROXY_READ_TIMEOUT: "300s"
          REVERSE_PROXY_SEND_TIMEOUT: "300s"
          ```
        - Un rechargement ferme les sessions encore ouvertes après `WORKER_SHUTDOWN_TIMEOUT` (`30s` par défaut). Un rechargement a lieu chaque fois qu'une modification [ne peut pas être appliquée sans lui](concepts.md#applying-a-change), que vous l'ayez enregistrée ou qu'un job planifié l'ait faite. Si les longues sessions doivent y survivre, augmentez le paramètre (par exemple à `4h`) : chaque ancien worker garde alors sa mémoire jusqu'à la fin de sa dernière connexion ou l'expiration du délai, et des rechargements fréquents en empilent plusieurs.
        - NGINX n'enregistre l'expiration d'une connexion mise à niveau qu'au niveau `info` : ajoutez `ERROR_LOG_1=/var/log/bunkerweb/error-info.log` avec `LOG_LEVEL_1=info` pour la voir. Une fermeture due à `WORKER_SHUTDOWN_TIMEOUT` n'est enregistrée qu'au niveau `debug` : comparez l'heure de la coupure avec les lignes de rechargement.

=== "Gestion des en-têtes"

    **Configuration des en-têtes HTTP**

    Contrôlez quels en-têtes sont envoyés aux serveurs backend et aux clients, vous permettant d'ajouter, de modifier ou de préserver des en-têtes HTTP.

    !!! success "Bénéfices"
        - **Contrôle de l'information :** Gérez précisément les informations partagées entre les clients et les backends
        - **Amélioration de la sécurité :** Ajoutez des en-têtes liés à la sécurité ou supprimez ceux qui pourraient divulguer des informations sensibles
        - **Support d'intégration :** Fournissez les en-têtes nécessaires à l'authentification et au bon fonctionnement du backend

    | Paramètre                              | Défaut    | Contexte  | Multiple | Description                                                                                       |
    | -------------------------------------- | --------- | --------- | -------- | ------------------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_HEADERS`                |           | multisite | yes      | **En-têtes personnalisés :** En-têtes HTTP à envoyer au backend, séparés par des points-virgules ; les en-têtes générés correspondants (Host, informations client transmises, en-têtes mTLS transmis, Upgrade/Connection, ...) sont remplacés sans distinction de casse plutôt que dupliqués. Une valeur explicitement vide supprime cet en-tête. |
    | `REVERSE_PROXY_HIDE_HEADERS`           | `Upgrade` | multisite | yes      | **Cacher les en-têtes :** En-têtes HTTP à cacher aux clients lorsqu'ils sont reçus du backend.    |
    | `REVERSE_PROXY_HEADERS_CLIENT`         |           | multisite | yes      | **En-têtes client :** En-têtes HTTP à envoyer au client, séparés par des points-virgules.         |
    | `REVERSE_PROXY_UNDERSCORES_IN_HEADERS` | `no`      | multisite | no       | **Underscores dans les en-têtes :** Active ou désactive la directive `underscores_in_headers`. Partagée à l'échelle du serveur avec les plugins gRPC et misc : si un service l'active pour une location, elle s'applique à tout le service. |

    !!! warning "Considérations de sécurité"
        Lors de l'utilisation de la fonctionnalité de reverse proxy, soyez prudent quant aux en-têtes que vous transmettez à vos applications backend. Certains en-têtes peuvent exposer des informations sensibles sur votre infrastructure ou contourner les contrôles de sécurité.

    !!! example "Exemples de format d'en-tête"
        En-têtes personnalisés vers les serveurs backend :
        ```
        REVERSE_PROXY_HEADERS: "X-Real-IP $remote_addr;X-Forwarded-For $proxy_add_x_forwarded_for;X-Forwarded-Proto $scheme"
        ```

        En-têtes personnalisés vers les clients :
        ```
        REVERSE_PROXY_HEADERS_CLIENT: "X-Powered-By BunkerWeb;X-Frame-Options SAMEORIGIN"
        ```

=== "Authentification"

    **Configuration de l'authentification externe**

    Intégrez avec des systèmes d'authentification externes pour centraliser la logique d'autorisation à travers vos applications.

    !!! success "Bénéfices"
        - **Authentification centralisée :** Mettez en œuvre un point d'authentification unique pour plusieurs applications
        - **Sécurité cohérente :** Appliquez des politiques d'authentification uniformes sur différents services
        - **Contrôle amélioré :** Transmettez les détails d'authentification aux applications backend via des en-têtes ou des variables

    | Paramètre                               | Défaut | Contexte  | Multiple | Description                                                                                               |
    | --------------------------------------- | ------ | --------- | -------- | --------------------------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_AUTH_REQUEST`            |        | multisite | yes      | **Requête d'authentification :** Active l'authentification via un fournisseur externe.                    |
    | `REVERSE_PROXY_AUTH_REQUEST_SIGNIN_URL` |        | multisite | yes      | **URL de connexion :** Redirige les clients vers l'URL de connexion en cas d'échec de l'authentification. |
    | `REVERSE_PROXY_AUTH_REQUEST_SET`        |        | multisite | yes      | **Variables d'authentification :** Variables à définir à partir du fournisseur d'authentification.        |

    !!! tip "Intégration de l'authentification"
        - La fonctionnalité de requête d'authentification permet la mise en œuvre de microservices d'authentification centralisés
        - Votre service d'authentification doit renvoyer un code de statut 200 pour une authentification réussie ou 401/403 en cas d'échec
        - Utilisez la directive auth_request_set pour extraire et transmettre des informations du service d'authentification

=== "Configuration avancée"

    **Options de configuration supplémentaires**

    Ces paramètres offrent une personnalisation plus poussée du comportement du reverse proxy pour des scénarios spécialisés.

    !!! success "Bénéfices"
        - **Personnalisation :** Incluez des extraits de configuration supplémentaires pour des exigences complexes
        - **Optimisation des performances :** Affinez la gestion des requêtes pour des cas d'usage spécifiques
        - **Flexibilité :** Adaptez-vous aux exigences uniques de l'application avec des configurations spécialisées

    | Paramètre                         | Défaut | Contexte  | Multiple | Description                                                                                                                                                                                                                |
    | --------------------------------- | ------ | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_INCLUDES`          |        | multisite | yes      | **Configurations supplémentaires :** Incluez des configurations additionnelles dans le bloc location.                                                                                                                      |
    | `REVERSE_PROXY_PASS_REQUEST_BODY` | `yes`  | multisite | yes      | **Passer le corps de la requête :** Active ou désactive la transmission du corps de la requête.                                                                                                                            |
    | `REVERSE_PROXY_MODSECURITY`       | `yes`  | multisite | yes      | **ModSecurity (par location) :** Mettez à `no` pour émettre `modsecurity off;` dans cette location ; contourne le WAF sur les points de terminaison de gros téléversements afin d'éviter un OOM (voir la note ci-dessous). |
    | `REVERSE_PROXY_MAX_CLIENT_SIZE`   |        | multisite | yes      | **Taille maximale du corps (par location) :** Taille maximale du corps pour cette location (`0` pour illimité). Si vide, le `MAX_CLIENT_SIZE` du service s'applique.                                                       |
    | `REVERSE_PROXY_SEND_PROXY_PROTOCOL` | `auto` | multisite | non | **Envoyer le protocole PROXY :** Envoie l'en-tête du protocole PROXY à l'upstream stream. `auto` suit le paramètre global `USE_PROXY_PROTOCOL`, ce que BunkerWeb faisait avant l'existence de ce paramètre ; `yes` et `no` décident indépendamment du listener entrant. Services stream (TCP/UDP) uniquement. |

    !!! warning "Considérations de sécurité"
        Soyez prudent lorsque vous incluez des extraits de configuration personnalisés car ils peuvent outrepasser les paramètres de sécurité de BunkerWeb ou introduire des vulnérabilités s'ils ne sont pas correctement configurés.

    !!! warning "Recommandation de sécurité pour les gros téléversements"
        ModSecurity met en mémoire tampon le corps complet de la requête et ne peut pas le plafonner pour les téléversements de plusieurs Go, ce qui peut provoquer un OOM du worker. Si, **et seulement si**, une URL de reverse proxy est utilisée *exclusivement* pour les téléversements de fichiers (par exemple un point de terminaison `/upload` dédié), définissez `REVERSE_PROXY_MODSECURITY_N: "no"` sur cette URL. Ne le désactivez pas sur des URL à usage mixte : vous perdriez la couverture WAF sur tout ce qui est servi par cette location.

        Pour conserver une protection des téléversements après le contournement de ModSecurity, associez cela à un plugin d'analyse de fichiers comme [ClamAV](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) ou [VirusTotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal) ; ils inspectent le fichier téléversé lui-même plutôt que le corps brut de la requête.

    !!! tip "Taille du corps par URL"
        `REVERSE_PROXY_MAX_CLIENT_SIZE_N` plafonne le corps pour une seule URL, de sorte qu'un point de terminaison de téléversement dédié peut accepter de gros fichiers tandis que le reste du service conserve le `MAX_CLIENT_SIZE` plus strict. Cela définit également la limite ModSecurity du corps de la requête pour cette location, en remplaçant aussi bien la valeur du service qu'un `MODSECURITY_SEC_REQUEST_BODY_LIMIT` explicite, si bien que le téléversement n'est pas rejeté par le WAF et que chaque autre URL conserve sa propre limite. Deux limites ne bougent pas : les corps JSON, XML et encodés en formulaire restent plafonnés par `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` (`131072` par défaut, `400` au-delà), et `0` désactive la limite ModSecurity dans cette location, qui met alors en tampon un corps de taille quelconque. ModSecurity lit l'intégralité du corps avant que la requête soit relayée, réglez donc la valeur sur ce dont le point de terminaison a réellement besoin.

=== "Configuration du cache"

    **Paramètres de mise en cache des réponses**

    Améliorez les performances en mettant en cache les réponses des serveurs backend, réduisant ainsi la charge et améliorant les temps de réponse.

    !!! success "Bénéfices"
        - **Performance :** Réduisez la charge sur les serveurs backend en servant du contenu mis en cache
        - **Latence réduite :** Temps de réponse plus rapides pour le contenu fréquemment demandé
        - **Économies de bande passante :** Minimisez le trafic réseau interne en mettant en cache les réponses
        - **Personnalisation :** Configurez exactement quoi, quand et comment le contenu est mis en cache

    | Paramètre                    | Défaut                             | Contexte  | Multiple | Description                                                                                                      |
    | ---------------------------- | ---------------------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------- |
    | `USE_PROXY_CACHE`            | `no`                               | multisite | no       | **Activer le cache :** Mettre à `yes` pour activer la mise en cache des réponses du backend.                     |
    | `PROXY_CACHE_PATH_LEVELS`    | `1:2`                              | global    | no       | **Niveaux de chemin du cache :** Comment structurer la hiérarchie du répertoire de cache.                        |
    | `PROXY_CACHE_PATH_ZONE_SIZE` | `10m`                              | global    | no       | **Taille de la zone de cache :** Taille de la zone de mémoire partagée utilisée pour les métadonnées du cache.   |
    | `PROXY_CACHE_PATH_PARAMS`    | `max_size=100m`                    | global    | no       | **Paramètres du chemin de cache :** Paramètres supplémentaires pour le chemin de cache.                          |
    | `PROXY_CACHE_METHODS`        | `GET HEAD`                         | multisite | no       | **Méthodes de cache :** Méthodes HTTP qui peuvent être mises en cache.                                           |
    | `PROXY_CACHE_MIN_USES`       | `2`                                | multisite | no       | **Utilisations min. pour cache :** Nombre minimum de requêtes avant qu'une réponse ne soit mise en cache.        |
    | `PROXY_CACHE_KEY`            | `$scheme$host$request_uri`         | multisite | no       | **Clé de cache :** La clé utilisée pour identifier de manière unique une réponse mise en cache.                  |
    | `PROXY_CACHE_VALID`          | `200=24h 301=1h 302=24h`           | multisite | no       | **Validité du cache :** Durée de mise en cache pour des codes de réponse spécifiques.                            |
    | `PROXY_NO_CACHE`             | `$http_pragma $http_authorization` | multisite | no       | **Pas de cache :** Conditions pour ne pas mettre en cache les réponses même si elles sont normalement cachables. |
    | `PROXY_CACHE_BYPASS`         | `0`                                | multisite | no       | **Contournement du cache :** Conditions sous lesquelles contourner le cache.                                     |

    !!! tip "Bonnes pratiques de mise en cache"
        - Ne mettez en cache que le contenu qui ne change pas fréquemment ou qui n'est pas personnalisé
        - Utilisez des durées de cache appropriées en fonction du type de contenu (les ressources statiques peuvent être mises en cache plus longtemps)
        - Configurez `PROXY_NO_CACHE` pour éviter de mettre en cache du contenu sensible ou personnalisé
        - Surveillez les taux de réussite du cache et ajustez les paramètres en conséquence

    !!! warning "La mise en cache exige la mise en tampon des réponses"
        La mise en cache du proxy ne fonctionne que sur les emplacements où la mise en tampon des réponses est active. Avec `USE_PROXY_CACHE=yes`, définissez `REVERSE_PROXY_BUFFERING=yes` pour chaque emplacement à mettre en cache, y compris pour les paramètres numérotés comme `REVERSE_PROXY_BUFFERING_1`. Tant que la mise en tampon des réponses est désactivée, les nouvelles réponses ne sont pas mises en cache, sauf si l'upstream l'active via `X-Accel-Buffering`. Les réponses déjà en cache peuvent encore être servies. `REVERSE_PROXY_REQUEST_BUFFERING` contrôle les corps de requête et n'active pas la mise en cache des réponses. BunkerWeb journalise un avertissement lorsqu'il génère une configuration où la mise en cache du proxy est activée sur un emplacement dont la mise en tampon des réponses est désactivée.

!!! danger "Utilisateurs de Docker Compose - Variables NGINX"
    Lorsque vous utilisez Docker Compose avec des variables NGINX dans vos configurations, vous devez échapper le signe dollar (`$`) en utilisant des doubles signes dollar (`$$`). Cela s'applique à tous les paramètres contenant des variables NGINX comme `$remote_addr`, `$proxy_add_x_forwarded_for`, etc.

    Sans cet échappement, Docker Compose essaiera de substituer ces variables par des variables d'environnement, qui n'existent généralement pas, ce qui entraînera des valeurs vides dans votre configuration NGINX.

### Exemples de configuration

=== "Proxy HTTP de base"

    Une configuration simple pour proxifier les requêtes HTTP vers un serveur d'application backend :

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"
    REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
    REVERSE_PROXY_SEND_TIMEOUT: "60s"
    REVERSE_PROXY_READ_TIMEOUT: "60s"
    ```

=== "Application WebSocket"

    Configuration optimisée pour une application WebSocket avec des délais d'attente plus longs :

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://websocket-app:8080"
    REVERSE_PROXY_URL: "/"
    REVERSE_PROXY_WS: "yes"
    REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
    REVERSE_PROXY_SEND_TIMEOUT: "300s"
    REVERSE_PROXY_READ_TIMEOUT: "300s"
    ```

=== "Emplacements multiples"

    Configuration pour router différents chemins vers différents services backend :

    ```yaml
    USE_REVERSE_PROXY: "yes"

    # Backend API
    REVERSE_PROXY_HOST: "http://api-server:8080"
    REVERSE_PROXY_URL: "/api/"

    # Backend Admin
    REVERSE_PROXY_HOST_2: "http://admin-server:8080"
    REVERSE_PROXY_URL_2: "/admin/"

    # Application Frontend
    REVERSE_PROXY_HOST_3: "http://frontend:3000"
    REVERSE_PROXY_URL_3: "/"
    ```

=== "Configuration du cache"

    Configuration avec mise en cache du proxy activée pour de meilleures performances :

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"
    USE_PROXY_CACHE: "yes"
    PROXY_CACHE_VALID: "200=24h 301=1h 302=24h"
    PROXY_CACHE_METHODS: "GET HEAD"
    PROXY_NO_CACHE: "$http_authorization"
    ```

=== "Gestion avancée des en-têtes"

    Configuration avec manipulation personnalisée des en-têtes :

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"

    # En-têtes personnalisés vers le backend
    REVERSE_PROXY_HEADERS: "X-Real-IP $remote_addr;X-Forwarded-For $proxy_add_x_forwarded_for;X-Forwarded-Proto $scheme"

    # En-têtes personnalisés vers le client
    REVERSE_PROXY_HEADERS_CLIENT: "X-Powered-By BunkerWeb;X-Frame-Options SAMEORIGIN"
    ```

=== "Intégration de l'authentification"

    Configuration avec authentification externe :

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"

    # Configuration de l'authentification
    REVERSE_PROXY_AUTH_REQUEST: "/auth"
    REVERSE_PROXY_AUTH_REQUEST_SIGNIN_URL: "https://login.example.com"
    REVERSE_PROXY_AUTH_REQUEST_SET: "$auth_user $upstream_http_x_user;$auth_role $upstream_http_x_role"

    # Backend du service d'authentification
    REVERSE_PROXY_HOST_2: "http://auth-service:8080"
    REVERSE_PROXY_URL_2: "/auth"
    ```

## Reverse scan

Prise en charge STREAM :white_check_mark:

Le plugin Reverse Scan protège contre les tentatives de contournement via proxy en scannant certains ports côté client pour détecter des proxys/serveurs ouverts. Il aide à identifier et bloquer les clients qui tentent de masquer leur identité ou leur origine.

Comment ça marche :

1. À la connexion d’un client, BunkerWeb tente de scanner des ports spécifiques sur l’IP du client.
2. Les ports de proxy courants (80, 443, 8080, etc.) sont vérifiés.
3. Si des ports ouverts sont détectés (signe d’un proxy), la connexion est refusée.
4. Cela ajoute une couche contre bots/outils automatisés et utilisateurs malveillants.

!!! success "Avantages clés"

      1. **Détection de proxy :** identifie les clients qui exposent des ports de proxy courants.
      2. **Protection contre le contournement :** limite les tentatives de masquage d’origine via proxys ouverts.
      3. **Configuration flexible :** personnalisez les ports et délais selon votre modèle de menace.
      4. **Défense automatisée :** bloque les clients suspects sans vérification manuelle.
      5. **Intégration transparente :** fonctionne avec vos couches de sécurité existantes.

### Comment l’utiliser

1. Activer : mettez le paramètre `USE_REVERSE_SCAN` à `yes`.
2. Ports : personnalisez `REVERSE_SCAN_PORTS`.
3. Timeout : ajustez `REVERSE_SCAN_TIMEOUT` pour l’équilibre sécurité/performance.
4. Suivi : consultez les logs et la [web UI](web-ui.md).

### Paramètres

| Paramètre              | Défaut                     | Contexte  | Multiple | Description                                 |
| ---------------------- | -------------------------- | --------- | -------- | ------------------------------------------- |
| `USE_REVERSE_SCAN`     | `no`                       | multisite | non      | Activer l’analyse des ports côté client.    |
| `REVERSE_SCAN_PORTS`   | `22 80 443 3128 8000 8080` | multisite | non      | Ports à vérifier (séparés par des espaces). |
| `REVERSE_SCAN_TIMEOUT` | `500ms`                    | multisite | non      | Délai max par port en millisecondes. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en millisecondes. |

!!! warning "Performance"
    Scanner de nombreux ports ajoute de la latence. Limitez la liste et adaptez le timeout.

!!! info "Ports de proxy courants"
    La configuration par défaut inclut 80, 443, 8080, 3128 et SSH (22). Adaptez selon votre modèle de menace.

### Exemples

=== "Basique"

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "500"
    REVERSE_SCAN_PORTS: "80 443 8080"
    ```

=== "Approfondi"

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "1000"
    REVERSE_SCAN_PORTS: "22 80 443 3128 8080 8000 8888 1080 3333 8081"
    ```

=== "Optimisé performance"

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "250"
    REVERSE_SCAN_PORTS: "80 443 8080"
    ```

=== "Haute sécurité"

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "1500"
    REVERSE_SCAN_PORTS: "22 25 80 443 1080 3128 3333 4444 5555 6588 6666 7777 8000 8080 8081 8800 8888 9999"
    ```

## Robots.txt

Prise en charge STREAM :white_check_mark:

Le plugin Robots.txt gère le fichier [robots.txt](https://www.robotstxt.org/) de votre site, indiquant aux robots les zones autorisées/interdites.

Comment ça marche :

Activé, BunkerWeb génère dynamiquement `/robots.txt` à la racine. Les règles sont agrégées dans l’ordre :

1. [DarkVisitors](https://darkvisitors.com/) (si `ROBOTSTXT_DARKVISITORS_TOKEN`) : bloque des bots/IA connus selon les types d’agents et chemins interdits configurés.
2. Listes communautaires (`ROBOTSTXT_COMMUNITY_LISTS`).
3. URLs personnalisées (`ROBOTSTXT_URLS`).
4. Règles manuelles définies via les variables `ROBOTSTXT_RULE`.

Ensuite, les règles à ignorer (`ROBOTSTXT_IGNORE_RULE[_N]`, PCRE) sont filtrées. S’il ne reste rien, un `User-agent: *` + `Disallow: /` par défaut est appliqué. Des sitemaps (`ROBOTSTXT_SITEMAP[_N]`) peuvent être ajoutés.

### Contournement dynamique des bots avec l’API DarkVisitors

[DarkVisitors](https://darkvisitors.com/) fournit un `robots.txt` dynamique pour bloquer des bots/IA. Inscrivez‑vous sur [darkvisitors.com](https://darkvisitors.com/docs/robots-txt) et obtenez un bearer token.

### Comment l’utiliser

1. Activer : mettez le paramètre `USE_ROBOTSTXT` à `yes`.
2. Règles : choisissez une ou plusieurs méthodes pour définir vos règles `robots.txt` :
    - **API DarkVisitors :** fournissez `ROBOTSTXT_DARKVISITORS_TOKEN` et, si nécessaire, `ROBOTSTXT_DARKVISITORS_AGENT_TYPES` et `ROBOTSTXT_DARKVISITORS_DISALLOW`.
    - **Listes communautaires :** indiquez `ROBOTSTXT_COMMUNITY_LISTS` (IDs séparés par des espaces).
    - **URLs personnalisées :** fournissez `ROBOTSTXT_URLS` (URLs séparées par des espaces).
    - **Règles manuelles :** utilisez `ROBOTSTXT_RULE` pour une règle individuelle (plusieurs règles peuvent être précisées avec `ROBOTSTXT_RULE_N`).
3. Filtrer (optionnel) : utilisez `ROBOTSTXT_IGNORE_RULE` (ou `ROBOTSTXT_IGNORE_RULE_N`) pour ignorer des règles selon un motif PCRE.
4. Sitemaps (optionnel) : utilisez `ROBOTSTXT_SITEMAP` (ou `ROBOTSTXT_SITEMAP_N`) pour ajouter des URLs de sitemap.
5. Accès : `http(s)://votre-domaine/robots.txt`.

### Paramètres

| Paramètre                            | Défaut | Contexte  | Multiple | Description                                                          |
| ------------------------------------ | ------ | --------- | -------- | -------------------------------------------------------------------- |
| `USE_ROBOTSTXT`                      | `no`   | multisite | non      | Active/désactive la fonctionnalité.                                  |
| `ROBOTSTXT_DARKVISITORS_TOKEN`       |        | multisite | non      | Jeton Bearer pour l’API DarkVisitors.                                |
| `ROBOTSTXT_DARKVISITORS_AGENT_TYPES` |        | multisite | non      | Types d’agents (séparés par virgules) à inclure depuis DarkVisitors. |
| `ROBOTSTXT_DARKVISITORS_DISALLOW`    | `/`    | multisite | non      | Valeur du champ Disallow envoyée à l’API DarkVisitors.               |
| `ROBOTSTXT_COMMUNITY_LISTS`          |        | multisite | non      | IDs de listes communautaires (séparés par espaces).                  |
| `ROBOTSTXT_URLS`                     |        | multisite | non      | URLs supplémentaires (supporte `file://` et auth basique).           |
| `ROBOTSTXT_RULE`                     |        | multisite | oui      | Règle individuelle `robots.txt`.                                     |
| `ROBOTSTXT_HEADER`                   |        | multisite | oui      | En‑tête (peut être encodé Base64).                                   |
| `ROBOTSTXT_FOOTER`                   |        | multisite | oui      | Pied de page (peut être encodé Base64).                              |
| `ROBOTSTXT_IGNORE_RULE`              |        | multisite | oui      | Motif PCRE d’ignorance de règles.                                    |
| `ROBOTSTXT_SITEMAP`                  |        | multisite | oui      | URL de sitemap.                                                      |

### Exemples

Basique (manuel)

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_RULE: "User-agent: *"
ROBOTSTXT_RULE_1: "Disallow: /private"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

Sources dynamiques (DarkVisitors + liste)

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_DARKVISITORS_TOKEN: "your-darkvisitors-token-here"
ROBOTSTXT_DARKVISITORS_AGENT_TYPES: "AI Data Scraper"
ROBOTSTXT_COMMUNITY_LISTS: "robots-disallowed"
ROBOTSTXT_IGNORE_RULE: "User-agent: Googlebot-Image"
```

Combiné

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_DARKVISITORS_TOKEN: "your-darkvisitors-token-here"
ROBOTSTXT_COMMUNITY_LISTS: "ai-robots-txt"
ROBOTSTXT_URLS: "https://example.com/my-custom-rules.txt"
ROBOTSTXT_RULE: "User-agent: MyOwnBot"
ROBOTSTXT_RULE_1: "Disallow: /admin"
ROBOTSTXT_IGNORE_RULE: "User-agent: Googlebot-Image"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

En‑tête/Pied de page

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_HEADER: "# This is a custom header"
ROBOTSTXT_RULE: "User-agent: *"
ROBOTSTXT_RULE_1: "Disallow: /private"
ROBOTSTXT_FOOTER: "# This is a custom footer"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

Pour en savoir plus : [documentation robots.txt](https://www.robotstxt.org/robotstxt.html).

## SAML <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#saml-pro).

Prise en charge STREAM :x:

SAML 2.0 authentication, identity forwarding and attribute-based access control.

| Paramètre                       | Valeur par défaut | Contexte  | Multiple | Description                                                                                                                                                |
| -------------------------------- | ---------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `USE_SAML`                      | `no`             | multisite | non      | Enable SAML authentication                                                                                                                                 |
| `SAML_SP_ENTITY_ID`             |                  | multisite | non      | Service provider entity ID                                                                                                                                 |
| `SAML_SP_BASE_URL`              |                  | multisite | non      | Public HTTPS origin of this service                                                                                                                        |
| `SAML_IDP_ENTITY_ID`            |                  | multisite | non      | Identity provider entity ID                                                                                                                                |
| `SAML_IDP_SSO_URL`              |                  | multisite | non      | Identity provider HTTPS SSO URL                                                                                                                            |
| `SAML_IDP_SLO_URL`              |                  | multisite | non      | Identity provider HTTPS logout URL (empty uses SSO URL)                                                                                                    |
| `SAML_SP_CERT`                  |                  | multisite | non      | Service provider certificate (PEM)                                                                                                                         |
| `SAML_SP_PRIVATE_KEY`           |                  | multisite | non      | Service provider private key (PEM, unencrypted)                                                                                                            |
| `SAML_IDP_CERT`                 |                  | multisite | non      | Trusted identity provider signing certificate (PEM)                                                                                                        |
| `SAML_ACS_PATH`                 | `/saml/acs`      | multisite | non      | Assertion consumer path                                                                                                                                    |
| `SAML_LOGOUT_PATH`              | `/saml/logout`   | multisite | non      | Local logout path                                                                                                                                          |
| `SAML_SLS_PATH`                 | `/saml/sls`      | multisite | non      | Single logout callback path                                                                                                                                |
| `SAML_METADATA_PATH`            | `/saml/metadata` | multisite | non      | SP metadata path                                                                                                                                           |
| `SAML_LOGOUT_REDIRECT`          | `/`              | multisite | non      | Local path after logout                                                                                                                                    |
| `SAML_CLOCK_SKEW`               | `60`             | multisite | non      | Allowed clock skew (seconds)                                                                                                                               |
| `SAML_SESSION_IDLE_TIMEOUT`     | `900`            | multisite | non      | Session idle timeout (seconds)                                                                                                                             |
| `SAML_SESSION_ABSOLUTE_TIMEOUT` | `3600`           | multisite | non      | Absolute session timeout (seconds)                                                                                                                         |
| `SAML_USER_HEADER`              | `X-User`         | multisite | non      | User identity header (empty disables)                                                                                                                      |
| `SAML_USER_ATTRIBUTE`           | `NameID`         | multisite | non      | SAML attribute for user (NameID uses the subject identifier)                                                                                               |
| `SAML_EMAIL_HEADER`             |                  | multisite | non      | Email identity header (empty disables)                                                                                                                     |
| `SAML_EMAIL_ATTRIBUTE`          | `email`          | multisite | non      | SAML attribute for email (NameID uses the subject identifier)                                                                                              |
| `SAML_GROUPS_HEADER`            |                  | multisite | non      | Groups identity header (empty disables)                                                                                                                    |
| `SAML_GROUPS_ATTRIBUTE`         | `groups`         | multisite | non      | SAML attribute for groups (NameID uses the subject identifier)                                                                                             |
| `SAML_NAME_HEADER`              |                  | multisite | non      | Name identity header (empty disables)                                                                                                                      |
| `SAML_NAME_ATTRIBUTE`           | `name`           | multisite | non      | SAML attribute for name (NameID uses the subject identifier)                                                                                               |
| `SAML_GROUPS_SEPARATOR`         | `,`              | multisite | non      | Separator for multivalued identity attributes                                                                                                              |
| `SAML_ACL_RULE_COUNT`           |                  | multisite | non      | Number of rules in an explicit ACL list (0 clears the list). Leave empty to discover numbered rules. Managed automatically by the SAML configuration page. |
| `SAML_USE_ACL`                  | `no`             | multisite | non      | Enable attribute-based access control                                                                                                                      |
| `SAML_ACL_MATCH_MODE`           | `all`            | multisite | non      | How access-control rules are combined                                                                                                                      |
| `SAML_ACL_DENIED_URL`           |                  | multisite | non      | Redirect after ACL denial (empty returns the deny status)                                                                                                  |
| `SAML_ACL_ATTRIBUTE`            |                  | multisite | oui      | Attribute name to check (NameID uses the subject identifier)                                                                                               |
| `SAML_ACL_VALUE`                |                  | multisite | oui      | Required attribute value                                                                                                                                   |
| `SAML_REPLAY_DICT_SIZE`         | `10m`            | global    | non      | Shared-memory capacity for single-instance replay protection                                                                                               |

## Workflows de sécurité

Prise en charge STREAM :x:

Le plugin Workflows ajoute une couche de politiques entre les paramètres individuels et les protections Lua : des règles réutilisables et ordonnées, attachées aux services, associant chacune un arbre de conditions à une action.

Une règle exprime une condition que les paramètres individuels ne peuvent pas représenter seuls :

> **Si** la requête vient de France **et** cible `/login`, **et** dépasse 10 requêtes par minute, **alors** afficher un défi hCaptcha.

Les workflows **orchestrent** les protections existantes. Une action `challenge` confie la requête à Antibot ; un seuil de débit utilise le même compteur que Limit. Vos paramètres existants continuent de fonctionner.

### Évaluation d'une règle

Les workflows attachés à un service sont évalués dans l'ordre d'attachement, puis leurs règles dans l'ordre choisi. **La première règle qui correspond effectivement l'emporte** et exécute son unique action ; les suivantes ne sont pas évaluées.

Une condition est un arbre de nœuds `ALL` / `ANY` / `NOT` portant sur :

| Condition | Critère |
| --------- | ------- |
| IP / CIDR | IP effective du client après résolution Real-IP |
| Pays | Pays ISO obtenu depuis GeoIP |
| ASN | Numéro de système autonome de l'IP du client |
| URI | Chemin normalisé : exact, préfixe ou expression régulière |
| Méthode HTTP | Méthode de la requête |
| Groupe de ressources | Groupe d'IP, de pays ou d'ASN maintenu séparément et référencé par son identifiant |
| Verdict CrowdSec | Décision de CrowdSec : source (`appsec` ou `lapi`) et remédiation demandée (`ban` ou `captcha`) |

Les conditions ont **trois valeurs** : vrai, faux ou *inconnu* si l'information nécessaire manque, par exemple si GeoIP est indisponible. Une règle ne correspond que lorsque son arbre vaut vrai : une base défaillante cesse de produire des correspondances au lieu d'en créer accidentellement.

Une condition **verdict CrowdSec** est indéterminée si CrowdSec n'a pas évalué le service, et fausse si CrowdSec a évalué la requête sans rien lui reprocher. Aucun de ces cas ne correspond. Pour qu'un workflow réponde *à la place* de CrowdSec, définissez `CROWDSEC_DEFER_TO_WORKFLOWS=yes` sur le service : CrowdSec transmet son verdict sans l'appliquer. Si aucune règle ne correspond, ce verdict est appliqué tel quel.

### Les seuils de débit conditionnent la correspondance

Une règle peut porter un seuil. Il décide **si la règle correspond**, sans être une action de limitation. Sous le seuil, l'évaluation continue avec la règle suivante.

Deux règles ordonnées avec les mêmes conditions permettent ainsi d'exprimer « au-delà de 10 requêtes par minute, répondre 429 ; sinon afficher un défi » : la première porte le seuil et bloque, la deuxième n'a pas de seuil.

Le compteur est propre au service, à la règle et à l'IP du client ; il n'interfère pas avec les compteurs `LIMIT_REQ_*`.

### Actions

- **challenge** — afficher un fournisseur Antibot précis (`captcha`, `hcaptcha`, `turnstile`, …), même avec `USE_ANTIBOT=no`. Cette action ignore les listes d'exclusion d'Antibot : placez les exceptions dans les conditions de la règle. Les identifiants du fournisseur doivent déjà être configurés sur le service.
- **block** — répondre avec le code de refus de l'instance, ou `429` pour une règle limitant le débit.
- **redirect** — rediriger le client vers une URL fixe avec un code 301/302/303/307/308.

### Mode détection

`SECURITY_MODE=detect` évalue les mêmes arbres, dans le même ordre et avec les mêmes compteurs, sans appliquer d'action. L'action qui *aurait* été appliquée figure dans les rapports, afin de mesurer une politique sur du trafic réel avant son activation.

### Comportement en cas d'échec

Une instance qui n'a pas reçu la politique compilée (premier démarrage ou envoi manquant) journalise une erreur et conserve ses protections ordinaires. Une politique que le plan de contrôle ne peut pas compiler n'est jamais distribuée : l'envoi est abandonné et les instances conservent leur politique précédente. La suppression d'un groupe de ressources référencé par une règle est refusée tant que cette règle existe.

### Budget d'expressions régulières

| Paramètre | Défaut | Contexte | Multiple | Description |
| --------- | ------ | -------- | -------- | ----------- |
| `WORKFLOWS_REGEX_BUDGET` | `512` | global | no | **Budget regex :** nombre maximal d'expressions régulières distinctes compilées pour toutes les règles. Le cache regex de NGINX étant partagé entre plugins, les règles dépassant ce budget sont désactivées pour éviter de dégrader silencieusement toute l'instance. |

La compilation parcourt les workflows par identifiant trié et consomme le budget progressivement. Si celui-ci est épuisé au milieu d'un artefact, les règles restantes sont désactivées, selon un ordre déterministe : deux instances chargeant le même artefact désactivent les mêmes règles.

### Gestion des workflows

Utilisez la page **Workflows** de l'interface Web ou les routes API `/workflows`. Les règles sont stockées de manière centralisée puis compilées en un artefact unique, distribué aux instances avec la configuration habituelle.

## Security.txt

Prise en charge STREAM :white_check_mark:

Le plugin Security.txt met en œuvre le standard [Security.txt](https://securitytxt.org/) ([RFC 9116](https://www.rfc-editor.org/rfc/rfc9116)) sur votre site. Il facilite l’accès aux politiques de sécurité et fournit un moyen standardisé de signaler des vulnérabilités.

Comment ça marche :

1. Une fois activé, BunkerWeb expose `/.well-known/security.txt` à la racine du site.
2. Le fichier contient vos politiques, contacts et informations pertinentes.
3. Les chercheurs en sécurité et outils automatisés le trouvent à l’emplacement standard.
4. Le contenu est défini via des paramètres simples (contacts, clés de chiffrement, politiques, remerciements…).
5. BunkerWeb formate automatiquement selon la RFC 9116.

### Comment l’utiliser

1. Activer : mettez le paramètre `USE_SECURITYTXT` à `yes`.
2. Contacts : précisez au moins un moyen de contact via `SECURITYTXT_CONTACT`.
3. Informations additionnelles : configurez expiration, chiffrement, remerciements, URL de politique…
4. Laisser BunkerWeb faire le reste : une fois configuré, BunkerWeb crée et sert automatiquement le fichier security.txt à l’emplacement standard.

### Paramètres

| Paramètre                      | Défaut                      | Contexte  | Multiple | Description                                                 |
| ------------------------------ | --------------------------- | --------- | -------- | ----------------------------------------------------------- |
| `USE_SECURITYTXT`              | `no`                        | multisite | non      | Activer le fichier security.txt.                            |
| `SECURITYTXT_URI`              | `/.well-known/security.txt` | multisite | non      | URI d’accès au fichier.                                     |
| `SECURITYTXT_CONTACT`          |                             | multisite | oui      | Moyens de contact (ex. `mailto:security@example.com`).      |
| `SECURITYTXT_EXPIRES`          |                             | multisite | non      | Date d’expiration (format ISO 8601).                        |
| `SECURITYTXT_ENCRYPTION`       |                             | multisite | oui      | URL de clés de chiffrement pour échanges sécurisés.         |
| `SECURITYTXT_ACKNOWLEDGEMENTS` |                             | multisite | oui      | URL de remerciements pour les chercheurs.                   |
| `SECURITYTXT_POLICY`           |                             | multisite | oui      | URL de la politique de sécurité (procédure de signalement). |
| `SECURITYTXT_HIRING`           |                             | multisite | oui      | URL d’offres d’emploi sécurité.                             |
| `SECURITYTXT_CANONICAL`        |                             | multisite | oui      | URL canonique du fichier security.txt.                      |
| `SECURITYTXT_PREFERRED_LANG`   | `en`                        | multisite | non      | Langue préférée (code ISO 639‑1).                           |
| `SECURITYTXT_CSAF`             |                             | multisite | oui      | Lien vers le provider-metadata.json du fournisseur CSAF.    |

!!! warning "Expiration requise"
    Le champ `Expires` est obligatoire. Si `SECURITYTXT_EXPIRES` est absent, BunkerWeb définit par défaut une expiration à un an.

!!! info "Contacts essentiels"
    Fournissez au moins un moyen de contact : email, formulaire, téléphone, etc.

!!! warning "HTTPS obligatoire"
    Toutes les URLs (sauf `mailto:` et `tel:`) DOIVENT utiliser HTTPS. BunkerWeb convertit les URL non‑HTTPS pour la conformité.

### Exemples

=== "Basique"

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    ```

=== "Complet"

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_CONTACT_2: "https://example.com/security-contact-form"
    SECURITYTXT_EXPIRES: "2023-12-31T23:59:59+00:00"
    SECURITYTXT_ENCRYPTION: "https://example.com/pgp-key.txt"
    SECURITYTXT_ACKNOWLEDGEMENTS: "https://example.com/hall-of-fame"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    SECURITYTXT_HIRING: "https://example.com/jobs/security"
    SECURITYTXT_CANONICAL: "https://example.com/.well-known/security.txt"
    SECURITYTXT_PREFERRED_LANG: "en"
    SECURITYTXT_CSAF: "https://example.com/provider-metadata.json"
    ```

=== "Contacts multiples"

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_CONTACT_2: "tel:+1-201-555-0123"
    SECURITYTXT_CONTACT_3: "https://example.com/security-form"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    SECURITYTXT_EXPIRES: "2024-06-30T23:59:59+00:00"
    ```

## Self-signed certificate

Prise en charge STREAM :white_check_mark:

Le plugin Certificat auto‑signé génère et gère automatiquement des certificats SSL/TLS directement dans BunkerWeb, pour activer HTTPS sans autorité de certification externe. Idéal en développement, réseaux internes ou déploiements rapides d’HTTPS.

Comment ça marche :

1. Une fois activé, BunkerWeb génère un certificat auto‑signé pour vos domaines configurés.
2. Le certificat inclut tous les noms de serveurs définis, assurant une validation correcte.
3. Les certificats sont stockés de façon sécurisée et chiffrent tout le trafic HTTPS.
4. Le renouvellement est automatique avant expiration.

!!! warning "Avertissements navigateurs"
    Les navigateurs afficheront des alertes de sécurité car un certificat auto‑signé n’est pas émis par une AC de confiance. En production, préférez [Let’s Encrypt](#lets-encrypt).

### Comment l’utiliser

1. Activer : mettez le paramètre `GENERATE_SELF_SIGNED_SSL` à `yes`.
2. Algorithme : choisissez via `SELF_SIGNED_SSL_ALGORITHM`.
3. Validité : durée en jours via `SELF_SIGNED_SSL_EXPIRY`.
4. Sujet : champ subject via `SELF_SIGNED_SSL_SUBJ`.
5. Laisser BunkerWeb faire le reste : une fois configurés, les certificats sont générés et appliqués automatiquement à vos domaines.

!!! tip "Mode stream"
    En mode stream, configurez `LISTEN_STREAM_PORT_SSL` pour définir le port d’écoute SSL/TLS.

### Paramètres

| Paramètre                   | Défaut                 | Contexte  | Multiple | Description                                                           |
| --------------------------- | ---------------------- | --------- | -------- | --------------------------------------------------------------------- |
| `GENERATE_SELF_SIGNED_SSL`  | `no`                   | multisite | non      | Activer la génération automatique de certificats auto‑signés.         |
| `SELF_SIGNED_SSL_ALGORITHM` | `ec-prime256v1`        | multisite | non      | Algorithme : `ec-prime256v1`, `ec-secp384r1`, `rsa-2048`, `rsa-4096`. |
| `SELF_SIGNED_SSL_EXPIRY`    | `1y`                   | multisite | non      | Validité (jours). Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en jours. |
| `SELF_SIGNED_SSL_SUBJ`      | `/CN=www.example.com/` | multisite | non      | Sujet du certificat (identifiant le domaine).                         |

!!! tip "Environnements de développement"
    Les certificats auto-signés conviennent aux environnements de développement et de test où vous pouvez contrôler les certificats de confiance des clients. En production publique, utilisez plutôt une autorité de certification reconnue.

!!! info "Informations du certificat"
    Le certificat généré inclut les noms de serveur configurés et utilise l’algorithme configuré. Ajustez le sujet du certificat pour refléter le domaine principal.

### Exemples

=== "Basique"

    ```yaml
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "ec-prime256v1"
    SELF_SIGNED_SSL_EXPIRY: "365"
    SELF_SIGNED_SSL_SUBJ: "/CN=mysite.local/"
    ```

=== "Certificats courte durée"

    ```yaml
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "ec-prime256v1"
    SELF_SIGNED_SSL_EXPIRY: "90"
    SELF_SIGNED_SSL_SUBJ: "/CN=dev.example.com/"
    ```

=== "Test en RSA"

    ```yaml
    SERVER_NAME: "test.example.com"
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "rsa-4096"
    SELF_SIGNED_SSL_EXPIRY: "365"
    SELF_SIGNED_SSL_SUBJ: "/CN=test.example.com/"
    ```

## Sessions

Prise en charge STREAM :white_check_mark:

Le plugin Sessions fournit une gestion robuste des sessions HTTP dans BunkerWeb pour suivre de manière sécurisée et fiable les sessions utilisateur entre les requêtes. Cette fonctionnalité centrale est essentielle pour maintenir l’état utilisateur, la persistance d’authentification et les autres fonctions qui nécessitent une continuité d’identité, comme la protection [antibot](#antibot) et les systèmes d’authentification utilisateur.

**Comment ça marche :**

1. Lorsqu’un utilisateur interagit pour la première fois avec votre site, BunkerWeb crée un identifiant de session unique.
2. Cet identifiant est stocké de manière sécurisée dans un cookie du navigateur de l’utilisateur.
3. Lors des requêtes suivantes, BunkerWeb récupère l’identifiant de session depuis le cookie et l’utilise pour accéder aux données de session de l’utilisateur.
4. Les données de session peuvent être stockées localement ou dans [Redis](#redis) pour les environnements distribués comportant plusieurs instances BunkerWeb.
5. Les sessions sont gérées automatiquement avec des délais configurables, ce qui garantit la sécurité tout en conservant une bonne ergonomie.
6. La sécurité cryptographique des sessions est assurée par une clé secrète utilisée pour signer les cookies de session.

### Comment l’utiliser

Suivez ces étapes pour configurer et utiliser la fonctionnalité Sessions :

1. **Configurer la sécurité des sessions :** définissez un `SESSIONS_SECRET` fort et unique pour empêcher la falsification des cookies de session. (La valeur par défaut est "random", ce qui amène BunkerWeb à générer une clé secrète aléatoire.)
2. **Choisir un nom de session :** personnalisez éventuellement `SESSIONS_NAME` pour définir le nom du cookie de session dans le navigateur. (La valeur par défaut est "random", ce qui amène BunkerWeb à générer un nom aléatoire.)
3. **Définir les délais d’expiration :** configurez la durée de validité des sessions avec les paramètres (`SESSIONS_IDLING_TIMEOUT`, `SESSIONS_ROLLING_TIMEOUT`, `SESSIONS_ABSOLUTE_TIMEOUT`).
4. **Partager le cookie entre sous-domaines (optionnel, par serveur) :** par défaut, le cookie de session est limité à l’hôte. Si un serveur donné héberge plusieurs sous-domaines d’un même domaine enregistrable (par exemple `a.example.com` et `b.example.com`) et que vous voulez partager l’état antibot/défi, définissez `SESSIONS_DOMAIN` sur le domaine parent (`example.com`) **sur ce serveur uniquement**. `SESSIONS_DOMAIN` est un paramètre multisite : configurez-le par serveur afin que des tenants non liés sur une même instance BunkerWeb ne reçoivent jamais un attribut `Domain` partagé entre tenants.
5. **Configurer l’intégration Redis :** pour les environnements distribués, définissez `USE_REDIS` sur "yes" et configurez votre [connexion Redis](#redis) afin de partager les données de session entre plusieurs nœuds BunkerWeb.
6. **Laisser BunkerWeb gérer le reste :** une fois configurée, la gestion des sessions est assurée automatiquement pour votre site.

### Paramètres de configuration

| Paramètre                   | Défaut   | Contexte  | Multiple | Description                                                                                                                                                                                                                                  |
| --------------------------- | -------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SESSIONS_SECRET`           | `random` | global    | non      | **Secret de session :** clé cryptographique utilisée pour signer les cookies de session. Elle doit être une chaîne forte, aléatoire et propre à votre site.                                                                                |
| `SESSIONS_NAME`             | `random` | global    | non      | **Nom du cookie :** nom du cookie qui stockera l’identifiant de session.                                                                                                                                                                      |
| `SESSIONS_DOMAIN`           |          | multisite | non      | **Domaine du cookie :** attribut `Domain` optionnel appliqué au cookie de session (par exemple `example.com`). Laissez vide pour conserver un cookie limité à l’hôte. Définissez-le par serveur pour partager l’état de session entre sous-domaines frères d’un même domaine enregistrable. |
| `SESSIONS_IDLING_TIMEOUT`   | `30m`    | global    | non      | **Délai d’inactivité :** durée maximale (en secondes) d’inactivité avant invalidation de la session. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes.                                         |
| `SESSIONS_ROLLING_TIMEOUT`  | `1h`     | global    | non      | **Délai glissant :** durée maximale (en secondes) avant qu’une session doive être renouvelée. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes.                                                |
| `SESSIONS_ABSOLUTE_TIMEOUT` | `1d`     | global    | non      | **Délai absolu :** durée maximale (en secondes) avant qu’une session soit détruite quelle que soit l’activité. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes.                               |
| `SESSIONS_CHECK_IP`         | `yes`    | global    | non      | **Vérification IP :** lorsqu’il vaut `yes`, détruit la session si l’adresse IP du client change.                                                                                                                                             |
| `SESSIONS_CHECK_USER_AGENT` | `yes`    | global    | non      | **Vérification User-Agent :** lorsqu’il vaut `yes`, détruit la session si le User-Agent du client change.                                                                                                                                    |

!!! warning "Considérations de sécurité"
    Le paramètre `SESSIONS_SECRET` est critique pour la sécurité. En production :

    1. Utilisez une valeur forte et aléatoire (au moins 32 caractères)
    2. Gardez cette valeur confidentielle
    3. Utilisez exactement la même valeur sur toutes les instances BunkerWeb d’un cluster
    4. Envisagez des variables d’environnement ou un gestionnaire de secrets pour éviter de stocker cette valeur en clair

    Un `SESSIONS_SECRET` défini à la main doit comporter au moins 16 caractères, ou rester à `random`. Une valeur plus courte est acceptée et un avertissement est consigné au démarrage.

!!! tip "Environnements en cluster"
    Si vous exécutez plusieurs instances BunkerWeb derrière un répartiteur de charge :

    1. Définissez `USE_REDIS` sur `yes` et configurez votre connexion Redis
    2. Assurez-vous que toutes les instances utilisent exactement le même `SESSIONS_SECRET` et `SESSIONS_NAME`
    3. Cela garantit que les utilisateurs conservent leur session quelle que soit l’instance BunkerWeb qui traite leurs requêtes

!!! info "Révocation des sessions"
    Sans Redis, les données de session résident dans le cookie lui-même : détruire une session ne l’effaçait donc que du navigateur, et le cookie signé restait valide jusqu’à son expiration. BunkerWeb conserve une liste de refus des identifiants de session détruits en mémoire partagée, si bien qu’un cookie détruit est rejeté à sa prochaine utilisation.

    - Ne s’applique que lorsque les données de session sont stockées dans le cookie. Avec `USE_REDIS` à `yes`, les données sont côté serveur et la destruction les supprime déjà.
    - La liste de refus est locale à chaque instance BunkerWeb. Utilisez Redis pour révoquer les sessions à l’échelle d’un cluster.
    - Sa taille se règle avec `SESSIONS_REVOCATION_MEMORY_SIZE`. Si le stockage est saturé ou indisponible, la session est considérée comme valide et un avertissement est journalisé.

### Exemples de configuration

=== "Configuration de base"

    Une configuration simple pour une instance BunkerWeb unique :

    ```yaml
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "myappsession"
    SESSIONS_IDLING_TIMEOUT: "1800"
    SESSIONS_ROLLING_TIMEOUT: "3600"
    SESSIONS_ABSOLUTE_TIMEOUT: "86400"
    ```

=== "Sécurité renforcée"

    Configuration avec des réglages de sécurité renforcés :

    ```yaml
    SESSIONS_SECRET: "your-very-strong-random-secret-key-here"
    SESSIONS_NAME: "securesession"
    SESSIONS_IDLING_TIMEOUT: "900"  # 15 minutes
    SESSIONS_ROLLING_TIMEOUT: "1800"  # 30 minutes
    SESSIONS_ABSOLUTE_TIMEOUT: "43200"  # 12 heures
    SESSIONS_CHECK_IP: "yes"
    SESSIONS_CHECK_USER_AGENT: "yes"
    ```

=== "Environnement en cluster avec Redis"

    Configuration pour plusieurs instances BunkerWeb partageant les données de session :

    ```yaml
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "clustersession"
    SESSIONS_IDLING_TIMEOUT: "1800"
    SESSIONS_ROLLING_TIMEOUT: "3600"
    SESSIONS_ABSOLUTE_TIMEOUT: "86400"
    USE_REDIS: "yes"
    # Assurez-vous que la connexion Redis est correctement configurée
    ```

=== "Sessions longue durée"

    Configuration pour les applications nécessitant une persistance de session étendue :

    ```yaml
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "persistentsession"
    SESSIONS_IDLING_TIMEOUT: "86400"  # 1 jour
    SESSIONS_ROLLING_TIMEOUT: "172800"  # 2 jours
    SESSIONS_ABSOLUTE_TIMEOUT: "604800"  # 7 jours
    ```

=== "Sessions inter-sous-domaines (tenant unique)"

    Partagez le cookie de session entre tous les sous-domaines de `example.com` afin que l’état antibot/défi ne doive être résolu qu’une seule fois pour tout le site :

    ```yaml
    SERVER_NAME: "app.example.com api.example.com shop.example.com"
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "crossdomainsession"
    # SESSIONS_DOMAIN est un paramètre multisite : préfixez-le avec le nom du serveur pour qu’il ne s’applique qu’aux hôtes correspondants
    app.example.com_SESSIONS_DOMAIN: "example.com"
    api.example.com_SESSIONS_DOMAIN: "example.com"
    shop.example.com_SESSIONS_DOMAIN: "example.com"
    USE_ANTIBOT: "turnstile"
    ```

=== "Sessions inter-sous-domaines (tenants mixtes)"

    Lorsque la même instance BunkerWeb héberge plusieurs domaines enregistrables non liés, limitez `SESSIONS_DOMAIN` aux seuls serveurs qui doivent partager le cookie. Les serveurs non configurés conservent le cookie limité à l’hôte par défaut, de sorte que les tenants restent isolés :

    ```yaml
    SERVER_NAME: "app.example.com api.example.com billing.acme.org www.unrelated.io"
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "tenantsession"
    # Partagez le cookie uniquement entre les sous-domaines example.com
    app.example.com_SESSIONS_DOMAIN: "example.com"
    api.example.com_SESSIONS_DOMAIN: "example.com"
    # billing.acme.org et www.unrelated.io restent volontairement limités à l’hôte
    USE_ANTIBOT: "turnstile"
    ```

    !!! note
        `SESSIONS_DOMAIN` doit toujours être un domaine parent du serveur auquel il s’applique. Par exemple, `example.com` est valide à la fois pour `example.com` et pour n’importe quel hôte `*.example.com`, et un point initial (`.example.com`) reste toléré pour compatibilité historique. Le définir sur un domaine enregistrable non lié fera rejeter le cookie par les navigateurs.

## SSL

Prise en charge STREAM :white_check_mark:

Le plugin SSL fournit un chiffrement SSL/TLS robuste pour vos sites protégés par BunkerWeb. Il permet des connexions HTTPS sécurisées en configurant protocoles, suites cryptographiques et paramètres associés.

Comment ça marche :

1. Lors d’une connexion HTTPS, BunkerWeb gère la négociation SSL/TLS selon vos réglages.
2. Le plugin impose des protocoles modernes et des suites fortes, et désactive les options vulnérables.
3. Des paramètres de session optimisés améliorent les performances sans sacrifier la sécurité.
4. La présentation des certificats suit les bonnes pratiques pour compatibilité et sécurité.

!!! success "Avantages de sécurité"
    - **Protection des données :** chiffre les données en transit et empêche l’écoute ou les attaques de l’homme du milieu.
    - **Authentification :** vérifie l’identité de votre serveur auprès des clients.
    - **Intégrité :** garantit que les données n’ont pas été altérées pendant la transmission.
    - **Standards modernes :** configuration alignée sur les bonnes pratiques et standards de sécurité du secteur.

### Comment l’utiliser

1. Protocoles : choisissez les versions via `SSL_PROTOCOLS`.
2. Suites : sélectionnez un niveau via `SSL_CIPHERS_LEVEL` ou des suites personnalisées via `SSL_CIPHERS_CUSTOM`.
3. Redirections : configurez la redirection HTTP→HTTPS avec `AUTO_REDIRECT_HTTP_TO_HTTPS` et/ou `REDIRECT_HTTP_TO_HTTPS`.

### Paramètres

| Paramètre                     | Défaut            | Contexte  | Multiple | Description                                                                                    |
| ----------------------------- | ----------------- | --------- | -------- | ---------------------------------------------------------------------------------------------- |
| `REDIRECT_HTTP_TO_HTTPS`      | `no`              | multisite | non      | Rediriger tout HTTP vers HTTPS.                                                                |
| `AUTO_REDIRECT_HTTP_TO_HTTPS` | `yes`             | multisite | non      | Redirection auto si HTTPS détecté.                                                             |
| `SSL_PROTOCOLS`               | `TLSv1.2 TLSv1.3` | multisite | non      | Protocoles SSL/TLS supportés (séparés par des espaces).                                        |
| `SSL_CIPHERS_LEVEL`           | `modern`          | multisite | non      | Niveau de sécurité des suites (`modern`, `intermediate`, `old`).                               |
| `SSL_CIPHERS_CUSTOM`          |                   | multisite | non      | Suites personnalisées (liste séparée par `:`) qui remplacent le niveau.                        |
| `SSL_ECDH_CURVE`              | `auto`            | multisite | non      | **Courbes ECDH SSL :** Liste séparée par `:` des courbes ECDH (groupes TLS) ou `auto` pour une sélection intelligente (PQC avec OpenSSL 3.5+). |
| `SSL_SESSION_CACHE_SIZE`      | `10m`             | multisite | non      | Taille du cache de session SSL (ex. `10m`, `512k`). Définir à `off` ou `none` pour désactiver. |

!!! tip "Test SSL Labs"
    Testez votre configuration via [Qualys SSL Labs](https://www.ssllabs.com/ssltest/). Une configuration BunkerWeb bien réglée atteint généralement A+.

!!! warning "Protocoles anciens"
    SSLv3, TLSv1.0 et TLSv1.1 sont désactivés par défaut (vulnérabilités connues). Activez‑les uniquement si nécessaire pour clients hérités.

### Échange de clés post-quantique

Avec la valeur par défaut `SSL_ECDH_CURVE=auto`, BunkerWeb propose le groupe hybride `X25519MLKEM768` (X25519 plus ML-KEM-768) avant les groupes classiques, tant que l’OpenSSL qui génère la configuration l’accepte. Un échange hybride conserve la protection de X25519 et y ajoute une part post-quantique : le trafic enregistré reste protégé face à un futur ordinateur quantique. Il n’est négocié qu’en TLS 1.3 et seulement avec les clients qui le proposent ; les autres clients se replient sur un groupe classique.

Comment `auto` choisit :

- Lors de la génération de la configuration, BunkerWeb demande à l’OpenSSL local, avec le même appel que NGINX utilise pour appliquer `ssl_ecdh_curve`, lesquels de `X25519MLKEM768`, `X25519`, `prime256v1`, `secp384r1`, `secp521r1` et `X448` il accepte, et écrit les groupes acceptés dans cet ordre. Un OpenSSL en mode FIPS qui rejette X25519 et X448 aboutit aux seuls groupes NIST.
- Si aucun groupe n’est accepté, `prime256v1:secp384r1` est écrit et un avertissement est journalisé.
- Toute valeur autre que `auto` est écrite telle quelle.

Le test s’exécute sur l’hôte qui génère la configuration (le scheduler), pas sur l’hôte qui sert le trafic, et la valeur générée est envoyée à toutes les instances. Dans les images Docker, les deux utilisent OpenSSL 3.5. Avec les paquets Linux, un scheduler sur une distribution plus récente peut générer un groupe qu’une instance sur une distribution plus ancienne ne connaît pas, et NGINX refuse alors la configuration. Gardez le scheduler et ses instances sur la même génération d’OpenSSL, ou définissez vous-même `SSL_ECDH_CURVE`.

| Cible | OpenSSL | `X25519MLKEM768` proposé par `auto` |
| --- | --- | --- |
| Images BunkerWeb, scheduler et all-in-one (base Debian 13) | 3.5.x | Oui |
| Debian 13 | 3.5.x | Oui |
| Debian 12 | 3.0.x | Non |
| Ubuntu 26.04 | 3.5.x | Oui |
| Ubuntu 24.04 | 3.0.x | Non |
| Ubuntu 22.04 | 3.0.x | Non |
| Fedora 44 | 3.5.x | Oui |
| RHEL 10 | 3.5.x | Oui |
| RHEL 9 | 3.5.x | À vérifier |
| RHEL 8 | 1.1.1 | Non |

RHEL 9 fournit OpenSSL 3.5 depuis la 9.7, mais Red Hat garde les groupes hybrides en option dans la politique cryptographique du système (`update-crypto-policies --set DEFAULT:PQ`). Vérifiez le groupe négocié comme indiqué plus bas. Les paquets Linux utilisent l’OpenSSL de l’hôte.

!!! warning "Figer une valeur retire le groupe hybride"
    Une valeur comme `SSL_ECDH_CURVE=X25519:prime256v1:secp384r1`, courante dans les guides de durcissement, est écrite telle quelle : `X25519MLKEM768` n’est donc plus proposé. Pour figer votre propre liste en gardant le groupe hybride, commencez-la par `X25519MLKEM768`, uniquement sur les hôtes dont l’OpenSSL l’accepte.

Pour vérifier ce qu’un serveur négocie, exécutez ceci depuis une machine avec OpenSSL 3.5 ou plus récent. La ligne `Negotiated TLS1.3 group: X25519MLKEM768` confirme l’échange hybride :

```bash
openssl s_client -connect example.com:443 -tls1_3 -groups X25519MLKEM768 </dev/null 2>&1 | grep 'Negotiated TLS1.3 group'
```

### Exemples

=== "Sécurité moderne (défaut)"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "Sécurité maximale"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "yes"
    ```

=== "Compatibilité héritée"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "old"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "Suites personnalisées"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_CUSTOM: "ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    ```

## Templates

Prise en charge STREAM :white_check_mark:

Le plugin Templates permet d'installer des modèles de service réutilisables — un ensemble de paramètres, de configurations personnalisées et de valeurs par défaut applicables à un service en une seule étape. Les modèles sont fournis avec BunkerWeb, proviennent du catalogue communautaire, ou peuvent être exportés et importés depuis l'interface web et l'API ; le seul paramètre de ce plugin télécharge des modèles directement depuis une URL au démarrage.

Le modèle `low` définit `CROSS_ORIGIN_EMBEDDER_POLICY` sur `unsafe-none` pour autoriser les ressources interorigines sans accord explicite.

### Paramètres de configuration

| Paramètre                | Défaut | Contexte | Multiple | Description                                                                                                                                                                                                                                                                                             |
| ------------------------- | ------ | -------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `EXTERNAL_TEMPLATE_URLS`  |        | global   | non      | Liste d'URL de modèles de service à télécharger et installer, séparées par des espaces. Chaque URL correspond à un modèle : un paquet JSON `bunkerweb-template/1`, ou une archive `.zip`/`.tar.gz` contenant `<id>/template.json` et ses configurations. Seuls `https://` et `file:///` sont acceptés, au maximum 1 Mio par URL. Ajoutez `#sha256=<digest>` à une URL pour épingler son contenu. Un modèle dont l'URL est retirée est supprimé, sauf si un service l'utilise encore. |

## UI

Prise en charge STREAM :x:

Integrate easily the BunkerWeb UI.

|Paramètre|Valeur par défaut|Contexte |Multiple|                Description                 |
|---------|-----------------|---------|--------|--------------------------------------------|
|`USE_UI` |`no`             |multisite|non     |Use UI                                      |
|`UI_HOST`|                 |global   |non     |Address of the web UI used for initial setup|

## UI Single Sign-On <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#ui-single-sign-on-pro).

Prise en charge STREAM :x:

Enable SSO authentication for the BunkerWeb web interface by reading headers set by upstream authentication proxies (Authentik, Authelia, Keycloak, Traefik Forward Auth, etc.)

| Paramètre                         | Valeur par défaut   | Contexte | Multiple | Description                                                                                                                                 |
| --------------------------------- | ------------------- | -------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_UI_SSO`                      | `no`                | global   | non      | Enable or disable UI Single Sign-On authentication for the web interface                                                                    |
| `UI_SSO_PROVIDER`                 | `custom`            | global   | non      | Select your SSO provider to auto-configure headers and group parsing. Use 'Custom' for manual header configuration.                         |
| `UI_SSO_HEADER_USERNAME`          | `X-User`            | global   | non      | HTTP header containing the authenticated username                                                                                           |
| `UI_SSO_HEADER_EMAIL`             | `X-Email`           | global   | non      | HTTP header containing the user's email address                                                                                             |
| `UI_SSO_HEADER_GROUPS`            | `X-Groups`          | global   | non      | HTTP header containing the user's groups (comma or space separated)                                                                         |
| `UI_SSO_HEADER_NAME`              | `X-Name`            | global   | non      | HTTP header containing the user's display name                                                                                              |
| `UI_SSO_TRUSTED_IPS`              | `127.0.0.1,::1`     | global   | non      | Comma-separated list of trusted IP addresses or CIDR ranges that are allowed to send SSO headers                                            |
| `UI_SSO_AUTO_CREATE_USERS`        | `yes`               | global   | non      | Automatically create new users when they authenticate via SSO for the first time                                                            |
| `UI_SSO_DEFAULT_ROLE`             | `reader`            | global   | non      | Default role assigned to new SSO users when no group mapping matches                                                                        |
| `UI_SSO_GROUP_ADMIN`              |                     | global   | non      | Group name that grants admin role (highest priority)                                                                                        |
| `UI_SSO_GROUP_WRITER`             |                     | global   | non      | Group name that grants writer role                                                                                                          |
| `UI_SSO_GROUP_READER`             |                     | global   | non      | Group name that grants reader role                                                                                                          |
| `UI_SSO_FALLBACK_TO_LOGIN`        | `yes`               | global   | non      | Allow users to fall back to normal login when SSO headers are not present                                                                   |
| `UI_SSO_UPDATE_USER_ON_LOGIN`     | `yes`               | global   | non      | Update user information (email) from SSO headers on each login                                                                              |
| `UI_SSO_SYNC_ROLES`               | `no`                | global   | non      | Synchronize user roles from SSO group mappings on each login when the groups header is present and at least one group mapping is configured |
| `UI_SSO_SYNC_ROLES_PROTECT_ADMIN` | `yes`               | global   | non      | Prevent SSO role sync from downgrading users who currently have the admin role                                                              |
| `UI_SSO_ACCOUNT_LINKING`          | `username_or_email` | global   | non      | How to match incoming SSO users to local accounts                                                                                           |
| `UI_SSO_LOGOUT_REDIRECT_URL`      |                     | global   | non      | URL to redirect users to after logout (e.g., SSO provider logout endpoint)                                                                  |

## User Manager <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/EIohiUf9Fg4' title='User Manager' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#user-manager-pro).

Prise en charge STREAM :x:

Add the possibility to manage users on the web interface

| Paramètre           | Valeur par défaut | Contexte | Multiple | Description                                     |
| ------------------- | ----------------- | -------- | -------- | ----------------------------------------------- |
| `USERS_REQUIRE_2FA` | `no`              | global   | non      | Require two-factor authentication for all users |

## Whitelist

Prise en charge STREAM :warning:

Le plugin Whitelist vous permet de définir une liste d'adresses IP de confiance qui contournent les autres filtres de sécurité.
Pour bloquer plutôt des clients indésirables, consultez le [plugin Blacklist](#blacklist).

Le plugin Whitelist fournit une approche complète pour autoriser explicitement l'accès à votre site web selon différents attributs client. Cette fonctionnalité agit comme un mécanisme de sécurité : les visiteurs correspondant à des critères précis obtiennent un accès immédiat, tandis que tous les autres doivent passer les contrôles de sécurité habituels.

**Comment ça marche :**

1. Vous définissez les critères des visiteurs à placer en "whitelist" (*adresses IP, réseaux, rDNS, ASN, User-Agent ou motifs d'URI*).
2. Lorsqu'un visiteur tente d'accéder à votre site, BunkerWeb vérifie s'il correspond à l'un de ces critères de whitelist.
3. Si un visiteur correspond à une règle de whitelist (et ne correspond à aucune règle d'ignore), l'accès à votre site lui est accordé et il **contourne tous les autres contrôles de sécurité**. [mTLS](#mutual-tls) exige toujours le certificat client. Un visiteur placé en liste blanche n'est pas compté par les [limites de connexions](#limit) en HTTP ; les services TCP/UDP le comptent toujours, et un visiteur reconnu uniquement par DNS inverse est compté à sa première requête (à chaque requête pour une règle composite avec un terme `rdns:`). Les limites de taille de corps (`MAX_CLIENT_SIZE`) s'appliquent à tous.
4. Si un visiteur ne correspond à aucun critère de whitelist, il passe normalement par tous les contrôles de sécurité habituels.
5. Les whitelists peuvent être automatiquement mises à jour depuis des sources externes selon une planification régulière.

### Comment l'utiliser

Suivez ces étapes pour configurer et utiliser la fonctionnalité Whitelist :

1. **Activer la fonctionnalité :** La fonctionnalité Whitelist est désactivée par défaut. Mettez le paramètre `USE_WHITELIST` à `yes` pour l'activer.
2. **Configurer les règles d'autorisation :** Définissez les IP, réseaux, motifs rDNS, ASN, User-Agents ou URI à placer en whitelist.
3. **Définir les règles d'ignore :** Indiquez les exceptions qui doivent contourner les contrôles de whitelist.
4. **Ajouter des sources externes :** Configurez des URL pour télécharger et mettre à jour automatiquement les données de whitelist.
5. **Surveiller l'accès :** Consultez l'[interface web](web-ui.md) pour voir quels visiteurs sont autorisés ou refusés.

!!! info "mode stream"
    En mode stream, seuls les contrôles IP, rDNS et ASN sont effectués.

!!! info "rDNS et première requête"
    Une correspondance rDNS n'est appliquée qu'à partir de la phase d'accès : lorsque le cache de la whitelist est vide (après un rechargement, une modification appliquée sans rechargement ou l'expiration d'une entrée), la première requête d'un client placé en whitelist par rDNS peut donc encore être bloquée par ModSecurity.

### Paramètres de configuration

**Général**

| Paramètre       | Défaut | Contexte  | Multiple | Description                                                           |
| --------------- | ------ | --------- | -------- | --------------------------------------------------------------------- |
| `USE_WHITELIST` | `no`   | multisite | non      | **Activer Whitelist :** Mettre à `yes` pour activer la fonctionnalité whitelist. |
| `WHITELIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | non | **Intervalle d’actualisation des URL :** Âge minimal du cache avant un nouveau téléchargement. Accepte des secondes sans unité ou un suffixe de durée (`ms`, `s`, `m`, `h`, `d`, `w`, `M`, `y`). |

=== "Adresse IP"
    **Ce que cela fait :** Place les visiteurs en whitelist selon leur adresse IP ou leur réseau. Ces visiteurs contourneront tous les contrôles de sécurité.

    | Paramètre                  | Défaut | Contexte  | Multiple | Description                                                                                                   |
    | -------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------- |
    | `WHITELIST_IP`             |        | multisite | non      | **Whitelist IP :** Liste d'adresses IP ou de réseaux (notation CIDR) à autoriser, séparés par des espaces.    |
    | `WHITELIST_IGNORE_IP`      |        | multisite | non      | **Liste d'ignore IP :** Liste d'adresses IP ou de réseaux qui doivent contourner les contrôles de whitelist IP. |
    | `WHITELIST_IP_URLS`        |        | multisite | non      | **URL de whitelist IP :** Liste d'URL contenant des adresses IP ou réseaux à placer en whitelist, séparées par des espaces. |
    | `WHITELIST_IGNORE_IP_URLS` |        | multisite | non      | **URL de liste d'ignore IP :** Liste d'URL contenant des adresses IP ou réseaux à ignorer.                    |
    !!! info "Formats des listes"
        Les listes d’URL peuvent contenir une entrée par ligne (les lignes commençant par `#` ou `;` sont des commentaires et seul le premier mot de chaque ligne est lu), du CSV, un document JSON ou du JSON Lines. Dans les listes d’IP, les virgules séparent aussi les champs, et les listes JSON conservent chaque chaîne qui correspond à une adresse IP ou à un réseau. Ajoutez un fragment pour ne conserver qu’une partie d’une liste JSON : `#key` conserve les valeurs sous `key`, `#key=value` conserve les objets dont la propriété `key` est égale à `value` ou contient `value`, et `&` combine les termes. Exemple : `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. Une URL avec un fragment ne conserve que les éléments sélectionnés par celui-ci ; si la liste n’est pas au format JSON, elle ne conserve rien.


=== "DNS inverse"
    **Ce que cela fait :** Place les visiteurs en whitelist selon leur nom de domaine inversé. C'est utile pour autoriser l'accès à des visiteurs de certaines organisations ou de certains réseaux via leur domaine.

    | Paramètre                    | Défaut | Contexte  | Multiple | Description                                                                                                  |
    | ---------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------ |
    | `WHITELIST_RDNS`             |        | multisite | non      | **Whitelist rDNS :** Liste de suffixes DNS inversés à autoriser, séparés par des espaces.                    |
    | `WHITELIST_RDNS_GLOBAL`      | `yes`  | multisite | non      | **rDNS global seulement :** Effectue les contrôles de whitelist rDNS uniquement sur les adresses IP globales lorsque défini à `yes`. |
    | `WHITELIST_IGNORE_RDNS`      |        | multisite | non      | **Liste d'ignore rDNS :** Liste de suffixes DNS inversés qui doivent contourner les contrôles de whitelist rDNS. |
    | `WHITELIST_RDNS_URLS`        |        | multisite | non      | **URL de whitelist rDNS :** Liste d'URL contenant des suffixes DNS inversés à placer en whitelist, séparées par des espaces. |
    | `WHITELIST_IGNORE_RDNS_URLS` |        | multisite | non      | **URL de liste d'ignore rDNS :** Liste d'URL contenant des suffixes DNS inversés à ignorer.                  |

=== "ASN"
    **Ce que cela fait :** Place les visiteurs de fournisseurs réseau précis en whitelist à l'aide des numéros de système autonome. Les ASN identifient le fournisseur ou l'organisation auquel appartient une IP.

    | Paramètre                   | Défaut | Contexte  | Multiple | Description                                                                                  |
    | --------------------------- | ------ | --------- | -------- | -------------------------------------------------------------------------------------------- |
    | `WHITELIST_ASN`             |        | multisite | non      | **Whitelist ASN :** Liste de numéros de système autonome à autoriser, séparés par des espaces. |
    | `WHITELIST_IGNORE_ASN`      |        | multisite | non      | **Liste d'ignore ASN :** Liste d'ASN qui doivent contourner les contrôles de whitelist ASN.   |
    | `WHITELIST_ASN_URLS`        |        | multisite | non      | **URL de whitelist ASN :** Liste d'URL contenant des ASN à placer en whitelist, séparées par des espaces. |
    | `WHITELIST_IGNORE_ASN_URLS` |        | multisite | non      | **URL de liste d'ignore ASN :** Liste d'URL contenant des ASN à ignorer.                     |

=== "User Agent"
    **Ce que cela fait :** Place les visiteurs en whitelist selon le navigateur ou l'outil qu'ils déclarent utiliser. C'est efficace pour autoriser l'accès à des outils ou services connus précis.

    | Paramètre                          | Défaut | Contexte  | Multiple | Description                                                                                              |
    | ---------------------------------- | ------ | --------- | -------- | -------------------------------------------------------------------------------------------------------- |
    | `WHITELIST_USER_AGENT`             |        | multisite | non      | **Whitelist User-Agent :** Liste de motifs User-Agent (regex PCRE) à autoriser, séparés par des espaces. |
    | `WHITELIST_IGNORE_USER_AGENT`      |        | multisite | non      | **Liste d'ignore User-Agent :** Liste de motifs User-Agent qui doivent contourner les contrôles de whitelist User-Agent. |
    | `WHITELIST_USER_AGENT_URLS`        |        | multisite | non      | **URL de whitelist User-Agent :** Liste d'URL contenant des motifs User-Agent à placer en whitelist.      |
    | `WHITELIST_IGNORE_USER_AGENT_URLS` |        | multisite | non      | **URL de liste d'ignore User-Agent :** Liste d'URL contenant des motifs User-Agent à ignorer.             |

=== "URI"
    **Ce que cela fait :** Place en whitelist les requêtes vers des URL précises de votre site. C'est utile pour autoriser l'accès à certains endpoints indépendamment des autres facteurs.

    | Paramètre                   | Défaut | Contexte  | Multiple | Description                                                                                   |
    | --------------------------- | ------ | --------- | -------- | --------------------------------------------------------------------------------------------- |
    | `WHITELIST_URI`             |        | multisite | non      | **Whitelist URI :** Liste de motifs d'URI (regex PCRE) à autoriser, séparés par des espaces.  |
    | `WHITELIST_IGNORE_URI`      |        | multisite | non      | **Liste d'ignore URI :** Liste de motifs d'URI qui doivent contourner les contrôles de whitelist URI. |
    | `WHITELIST_URI_URLS`        |        | multisite | non      | **URL de whitelist URI :** Liste d'URL contenant des motifs d'URI à placer en whitelist, séparées par des espaces. |
    | `WHITELIST_IGNORE_URI_URLS` |        | multisite | non      | **URL de liste d'ignore URI :** Liste d'URL contenant des motifs d'URI à ignorer.              |

=== "Règles composites (AND)"
    **Fonctionnement :** exiger plusieurs critères *simultanément*. Les listes simples ci-dessus fonctionnent en OU : une seule correspondance suffit pour que le visiteur soit placé en liste blanche. Une règle fonctionne en ET : tous ses termes doivent correspondre. Cela permet de cibler précisément un comportement.

    | Paramètre | Défaut | Contexte | Multiple | Description |
    | --------- | ------ | -------- | -------- | ----------- |
    | `WHITELIST_RULE` | | multisite | yes | **Règle de liste blanche :** termes reliés par ` AND ` ; tous doivent correspondre. |

    Les termes sont séparés par le texte littéral ` AND `, en majuscules, avec exactement une espace de chaque côté :

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` est un alias de `ua`. Une `<value>` peut être un jeton de groupe de ressources comme `@office`, résolu selon le type du terme. Les règles utilisent les suffixes numériques habituels : `WHITELIST_RULE_1`, `WHITELIST_RULE_2`, etc.

    ```yaml
    USE_WHITELIST: "yes"
    # the monitoring probe, but only from the monitoring network
    WHITELIST_RULE_1: "ip:10.20.0.0/16 AND ua:^HealthCheck/"
    # the office network, except the guest VLAN's ASN
    WHITELIST_RULE_2: "ip:@office AND NOT asn:64500"
    ```

    !!! warning "OU entre les règles, ET au sein d'une règle"
        **Les règles sont reliées par OU**, entre elles et avec les listes simples : un visiteur correspondant à `WHITELIST_IP` ou à une seule règle est placé en liste blanche. **Les termes d'une règle sont reliés par ET** : tous doivent correspondre. Deux critères écrits dans deux règles forment un OU ; les mêmes critères écrits dans une seule règle forment un ET.

    !!! info "Limites"
        - Un terme dont la requête ne fournit pas le sujet est **inconnu** : une règle contenant ce terme ne correspond jamais, même avec `NOT`. `ua:` et `uri:` sont toujours inconnus en mode stream ; `ua:` l'est aussi sans en-tête `User-Agent`. Une recherche échouée (base GeoIP absente, erreur de résolution) produit également un résultat inconnu. Une IP privée, en revanche, n'a explicitement aucun ASN et son pays est `local` : `NOT asn:…` peut donc lui correspondre.
        - Une règle contenant `ua:` ou `uri:` ne peut pas correspondre à un service stream. Elle n'est pas refusée, car la même configuration peut aussi servir du HTTP, mais un avertissement nommant la règle apparaît au chargement.
        - Une règle composée uniquement de termes `NOT` est valide, mais correspond à presque toutes les requêtes ; elle produit le même type d'avertissement.
        - Il n'existe pas de syntaxe d'échappement. Une regex `ua:` ou `uri:` ne peut pas contenir « and » entouré d'espaces, quelle que soit la casse : la règle serait refusée à l'enregistrement.
        - Un terme `rdns:` fait l'objet d'une confirmation directe, comme `WHITELIST_RDNS` : le nom PTR correspondant est résolu et le terme n'est vrai que si cette résolution renvoie l'IP du client.

    !!! warning "Une règle saute les vérifications suivantes sans désactiver ModSecurity"
        Une règle de liste blanche saute les vérifications BunkerWeb **suivantes**, comme une liste simple. Elle ne désactive **pas** ModSecurity.

        ModSecurity consulte la variable `is_whitelisted` dans sa règle de phase 1 `ctl:ruleEngine=Off`. Cette variable est écrite pendant la phase `set`, avant ModSecurity, uniquement à partir du **cache** de liste blanche du visiteur. Cette phase n'évalue rien elle-même, car elle ne peut pas suspendre son exécution alors qu'un terme `rdns:` exige une résolution. Une correspondance de liste simple remplit ce cache et atteint donc ModSecurity dès la deuxième requête. Le verdict d'une règle n'est jamais mis en cache (seul le résultat de chaque terme l'est, dans son propre espace de noms) : une requête autorisée **uniquement** par une règle traverse intégralement ModSecurity et OWASP CRS à chaque fois.

        Une règle précise maintient ainsi le WAF pour le trafic autorisé. Utilisez une liste simple si vous avez besoin du comportement des listes simples.

=== "En-tête"
    **Ce que cela fait :** Place en whitelist les requêtes portant un en-tête donné, identifié par son nom et, éventuellement, par une regex PCRE sur sa valeur. Utile pour une sonde ou une passerelle de confiance capable d’envoyer un secret partagé.

    | Paramètre                | Défaut | Contexte  | Multiple | Description                                                                                                                                          |
    | ------------------------ | ------ | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `WHITELIST_HEADER_NAME`  |        | multisite | oui      | Nom d’en-tête : nom d’un en-tête de requête permettant à la requête de être mise en liste blanche. Paires numérotées : `_NAME_1` va avec `_VALUE_1`. |
    | `WHITELIST_HEADER_VALUE` |        | multisite | oui      | Valeur d’en-tête : expression régulière PCRE que la valeur de l’en-tête doit satisfaire. Laisser vide pour ne tester que la présence de l’en-tête.   |

    !!! warning "Une règle d’en-tête est un secret partagé"
        N’importe quel client peut envoyer un en-tête : une règle d’en-tête est donc un jeton porteur, pas un contrôle réseau. À servir uniquement en HTTPS, avec une regex ancrée par `^` et `$` (la recherche n’est pas ancrée par défaut, `abc` correspond aussi à `xabcx`), et une valeur à faire tourner. Si BunkerWeb est derrière un proxy, ce proxy doit écraser toute copie de l’en-tête envoyée par le client. Ces règles ne valent qu’en HTTP : un service stream ne transporte aucun en-tête de requête, rien n’y correspond donc. Elle ne lève pas non plus un bannissement en cours : une IP bannie est rejetée avant l’exécution de la whitelist.

!!! info "Prise en charge du format d'URL"
    Tous les paramètres `*_URLS` prennent en charge les URL HTTP/HTTPS ainsi que les chemins de fichiers locaux avec le préfixe `file:///`. L'authentification basique est prise en charge avec le format `http://user:pass@url`.

!!! tip "Mises à jour régulières"
    La tâche s’exécute toutes les heures. `WHITELIST_URLS_REFRESH_INTERVAL` définit l’âge minimal d’une URL en cache avant un nouveau téléchargement (défaut : `1h`). Utilisez `24h` pour les fournisseurs autorisant au plus un téléchargement par jour, ou `0` pour télécharger à chaque exécution. Les caches récents et les téléchargements échoués conservent les dernières entrées valides. Au sein de ce plugin, les services partagent les caches d’URL : l’intervalle le plus court peut déclencher un téléchargement. Utilisez donc le même intervalle sur tous les services partageant une URL soumise à une limite du fournisseur.

!!! warning "Contournement de sécurité"
    Les visiteurs en whitelist **contourneront complètement tous les autres contrôles de sécurité** de BunkerWeb, y compris les règles WAF, la limitation de débit, la détection des mauvais bots et tout autre mécanisme de sécurité. Utilisez la whitelist uniquement pour des sources de confiance dont vous êtes absolument certain.


### Exemples de configuration

=== "Accès d'organisation de base"

    Configuration simple qui place en whitelist les IP des bureaux de l'entreprise :

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_IP: "192.168.1.0/24 10.0.0.0/8 203.0.113.42"
    ```

=== "Configuration avancée"

    Configuration plus complète avec plusieurs critères de whitelist :

    ```yaml
    USE_WHITELIST: "yes"

    # Ressources de l'entreprise et des partenaires de confiance
    WHITELIST_IP: "192.168.1.0/24 203.0.113.0/24"
    WHITELIST_RDNS: ".company.com .partner-company.org"
    WHITELIST_ASN: "12345 67890"  # ASN de l'entreprise et du partenaire
    WHITELIST_USER_AGENT: "(?:\b)CompanyBot(?:\b) (?:\b)PartnerCrawler(?:\b)"

    # Sources externes de confiance
    WHITELIST_IP_URLS: "https://example.com/trusted-networks.txt"
    WHITELIST_USER_AGENT_URLS: "https://example.com/trusted-crawlers.txt"
    ```

=== "Utilisation de fichiers locaux"

    Configuration utilisant des fichiers locaux pour les whitelists :

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_IP_URLS: "file:///path/to/ip-whitelist.txt"
    WHITELIST_RDNS_URLS: "file:///path/to/rdns-whitelist.txt"
    WHITELIST_ASN_URLS: "file:///path/to/asn-whitelist.txt"
    WHITELIST_USER_AGENT_URLS: "file:///path/to/user-agent-whitelist.txt"
    WHITELIST_URI_URLS: "file:///path/to/uri-whitelist.txt"
    ```

=== "Motif d'accès API"

    Configuration centrée sur l'autorisation d'accès à certains endpoints d'API uniquement :

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_URI: "^/api/v1/public/ ^/api/v1/status"
    WHITELIST_IP: "192.168.1.0/24"  # Réseau interne pour tous les endpoints
    ```

=== "Robots d'exploration connus"

    Configuration qui place en whitelist les robots d'exploration courants des moteurs de recherche et réseaux sociaux :

    ```yaml
    USE_WHITELIST: "yes"

    # Vérification par DNS inverse pour plus de sécurité
    WHITELIST_RDNS: ".googlebot.com .search.msn.com .crawl.yahoo.net .yandex.com .baidu.com .facebook.com"
    WHITELIST_RDNS_GLOBAL: "yes"  # Vérifier uniquement les IP globales
    ```

    Cette configuration permet aux robots d'exploration légitimes d'indexer votre site sans être soumis à la limitation de débit ou à d'autres mesures de sécurité susceptibles de les bloquer. Les contrôles rDNS aident à vérifier que les robots proviennent bien des entreprises qu'ils déclarent.

### Travailler avec des fichiers de listes locaux

Les paramètres `*_URLS` fournis par les plugins Whitelist, Greylist et Blacklist utilisent le même téléchargeur. Lorsque vous référencez une URL `file:///` :

- Le chemin est résolu dans le conteneur du **scheduler** (dans un déploiement Docker il s'agit généralement de `bunkerweb-scheduler`). Montez-y vos fichiers et vérifiez que l'utilisateur scheduler possède un accès en lecture.
- Chaque fichier est un texte encodé en UTF-8 avec une entrée par ligne. Les lignes vides sont ignorées et les commentaires doivent commencer par `#` ou `;`. Les commentaires `//` ne sont pas pris en charge.
- Valeur attendue selon le type de liste :
  - **Listes IP** acceptent des adresses IPv4/IPv6 ou des réseaux CIDR (par exemple `192.0.2.10` ou `2001:db8::/48`).
  - **Listes rDNS** attendent un suffixe sans espaces (par exemple `.search.msn.com`). Les valeurs sont automatiquement converties en minuscules.
  - **Listes ASN** peuvent contenir uniquement le numéro (`32934`) ou le numéro préfixé par `AS` (`AS15169`).
  - **Listes User-Agent** sont traitées comme des motifs PCRE et la ligne complète est conservée (espaces compris). Placez vos commentaires sur une ligne séparée pour éviter qu'ils ne soient interprétés comme motif.
  - **Listes URI** doivent commencer par `/` et peuvent utiliser des jetons PCRE tels que `^` ou `$`.

Exemples de fichiers conformes :

```text
# /etc/bunkerweb/lists/ip-whitelist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-whitelist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## Wildcard <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Pour un guide plus détaillé, consultez la documentation des [utilisations avancées](advanced.md#wildcard-pro).

Prise en charge STREAM :x:

Adds wildcard server_name support (*.domain) for services, and serves the matching certificate to all sub-domains.

| Paramètre      | Valeur par défaut | Contexte  | Multiple | Description                                                                                       |
| -------------- | ----------------- | --------- | -------- | ------------------------------------------------------------------------------------------------- |
| `USE_WILDCARD` | `no`              | multisite | non      | Enable wildcard server_name for this service (adds *.domain for the first domain in SERVER_NAME). |
