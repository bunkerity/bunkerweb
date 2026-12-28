# API

## Rôle de l’API

L’API BunkerWeb est le plan de contrôle pour gérer instances, services, bans, plugins, jobs et configurations personnalisées. Elle tourne en FastAPI derrière Gunicorn et doit rester sur un réseau de confiance. Docs interactives : `/docs` (ou `<API_ROOT_PATH>/docs`) ; schéma OpenAPI : `/openapi.json`.

!!! warning "Gardez-la privée"
    Ne l’exposez pas directement à Internet. Gardez-la en réseau interne, restreignez les IP sources et imposez l’authentification.

!!! info "En bref"
    - Endpoints de santé : `GET /ping` et `GET /health`
    - Chemin racine : définissez `API_ROOT_PATH` en reverse proxy sur un sous-chemin pour que docs et OpenAPI fonctionnent
    - Auth obligatoire : tokens Biscuit, Basic admin ou Bearer de secours
    - Liste blanche IP par défaut sur les plages RFC1918 (`API_WHITELIST_IPS`) ; ne désactivez que si l’upstream contrôle l’accès
    - Liste blanche optionnelle sur l’en-tête `Host` (`API_ALLOWED_HOSTS`), désactivée par défaut
    - Rate limiting activé par défaut ; `/auth` a toujours son propre plafond

## Checklist sécurité

- Réseau : gardez le trafic interne ; liez sur loopback ou interface interne et restreignez les IP sources avec `API_WHITELIST_IPS` (activé par défaut).
- Auth présente : définissez `API_TOKEN` (le scheduler, le worker, autoconf et l’UI s’authentifient avec), ainsi que `API_USERNAME`/`API_PASSWORD` (admin) et, si besoin, `API_ACL_BOOTSTRAP_FILE` pour d’autres utilisateurs/ACL.
- Portées ACL : les permissions d’**écriture** sur config, service, plugin et global settings sont équivalentes admin (leur contenu est rendu tel quel en NGINX/Lua, donc exécution de code) : ne les accordez qu’à des utilisateurs pleinement fiables. `instances_create` et `instances_update` le sont aussi, par une autre voie : tout appel vers une instance enregistrée transporte l’override admin `API_TOKEN`, et le scheduler pousse la configuration générée et le cache (clés privées TLS comprises) vers chaque instance enregistrée. Voir [Permissions et ACL](#permissions-et-acl).
- Masquage de chemin : en reverse proxy, choisissez un `API_ROOT_PATH` peu devinable et reflétez-le côté proxy.
- Rate limiting : laissez activé sauf si une autre couche impose des limites équivalentes ; `/auth` est toujours limité.
- En-tête Host : si l’API n’est joignable que sous des noms connus, listez-les dans `API_ALLOWED_HOSTS` pour qu’une requête portant un autre `Host` soit refusée avant l’authentification. Voir [Liste blanche sur l’en-tête Host](#host-header-allowlist).
- TLS : terminez au proxy ou activez `API_SSL_ENABLED=yes` avec chemins de cert/clé.

## Exécution

Choisissez la saveur adaptée à votre environnement.

=== "Docker"

    Compose minimal avec l’API derrière BunkerWeb. Ajustez versions et mots de passe avant usage.

    ```yaml
    x-bw-env: &bw-env
      # On utilise une ancre pour éviter de répéter les mêmes réglages
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Renseignez la plage IP correcte pour que le scheduler envoie la config à l’instance (API interne BunkerWeb)
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      API_URL: "http://bw-api:8888"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Mettez un mot de passe DB plus solide

    services:
      bunkerweb:
        # Nom utilisé par le scheduler pour identifier l’instance
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Pour QUIC / HTTP3
        environment:
          <<: *bw-env # Réutilisation de l’ancre pour éviter les duplications
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Assurez-vous de mettre le bon nom d’instance
          SERVER_NAME: "api.example.com"
          MULTISITE: "yes"
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
          DISABLE_DEFAULT_SERVER: "yes"
          AUTO_LETS_ENCRYPT: "yes"
          api.example.com_USE_TEMPLATE: "api"
          api.example.com_USE_REVERSE_PROXY: "yes"
          api.example.com_REVERSE_PROXY_URL: "/"
          api.example.com_REVERSE_PROXY_HOST: "http://bw-api:8888"
        volumes:
          - bw-storage:/data # Persiste le cache et les sauvegardes
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        environment:
          <<: *bw-env
          API_USERNAME: "admin"
          API_PASSWORD: "Str0ng&P@ss!"
          FORWARDED_ALLOW_IPS: "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16" # Attention : à n’utiliser que si le reverse proxy est l’unique accès
          API_ROOT_PATH: "/"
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
        # Max allowed packet plus élevé pour éviter les problèmes de grosses requêtes
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Mettez un mot de passe DB plus solide
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      redis: # Redis pour persister reports/bans/stats
        image: redis:8-alpine
        command: >
          redis-server
          --maxmemory 256mb
          --maxmemory-policy volatile-lru
          --save 60 1000
          --appendonly yes
        volumes:
          - redis-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe

    volumes:
      bw-data:
      bw-worker-storage:
      bw-jobs-broker-data:
      bw-storage:
      redis-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # Renseignez la plage IP correcte pour que le scheduler envoie la config à l’instance
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "All-in-One"

    ```bash
    docker run -d \
      --name bunkerweb-aio \
      -e SERVICE_API=yes \
      -e API_WHITELIST_IPS="127.0.0.0/8" \
      -p 80:8080/tcp -p 443:8443/tcp -p 443:8443/udp \
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

=== "Linux"

    Les paquets DEB/RPM livrent `bunkerweb-api.service`, géré via `/usr/share/bunkerweb/scripts/bunkerweb-api.sh`.

    - Activer/démarrer : `sudo systemctl enable --now bunkerweb-api.service`
    - Recharger : `sudo systemctl reload bunkerweb-api.service`
    - Logs : journal plus `/var/log/bunkerweb/api.log`
    - Écoute par défaut : `127.0.0.1:8888` avec `API_WHITELIST_IPS=127.0.0.1`
    - Fichiers de config : `/etc/bunkerweb/api.env` (créé au premier démarrage avec des defaults commentés) et `/etc/bunkerweb/api.yml`
    - Sources d’environnement : `api.env`, `variables.env`, `/run/secrets/<VAR>`, puis exportées dans le processus Gunicorn

    Modifiez `/etc/bunkerweb/api.env` pour définir `API_USERNAME`/`API_PASSWORD`, la liste blanche, TLS, les limites ou `API_ROOT_PATH`, puis `systemctl restart bunkerweb-api`.

## Authentification et autorisation

- `/auth` émet des Biscuit. Les identifiants peuvent venir de Basic auth, champs de formulaire, corps JSON ou d’un header Bearer égal à `API_TOKEN` (override admin).
- Les admins peuvent aussi appeler les routes protégées en Basic HTTP direct (sans Biscuit). Chaque requête qui porte des identifiants Basic est comptée dans `API_RATE_LIMIT_AUTH` (voir [Limitation de débit](#rate-limiting)) : un script qui appelle de nombreuses routes doit donc appeler `POST /auth` une seule fois et envoyer le jeton.
- `POST /auth` répond avec `Cache-Control: no-store` et `Pragma: no-cache` : aucun navigateur, proxy ou cache ne conserve le jeton.
- Si le Bearer correspond à `API_TOKEN`, l’accès est total/admin. Sinon, la garde Biscuit applique les ACL. L’API journalise un avertissement au démarrage lorsque `API_TOKEN` fait moins de 16 caractères ; rien n’est refusé, mais utilisez une valeur aléatoire longue.
- Le payload Biscuit inclut utilisateur, heure, IP cliente, host, version, un rôle large `role("api_user", ["read", "write"])` et soit `admin(true)`, soit des permissions fines `api_perm(resource_type, resource_id|*, permission)`.
- TTL : `API_BISCUIT_TTL_SECONDS` (0/off désactive l’expiration). Les clés sont sous `/var/lib/bunkerweb/.api_biscuit_private_key` et `.api_biscuit_public_key`, sauf si fournies via `BISCUIT_PRIVATE_KEY`/`BISCUIT_PUBLIC_KEY`.
- Pour effectuer la rotation des clés, définissez `BISCUIT_PRIVATE_KEY` et `BISCUIT_PUBLIC_KEY` (les chaînes `ed25519-private/…` et `ed25519/…` d’une même paire de clés) et redémarrez l’API : elles remplacent les fichiers de clés, et tout jeton signé avec l’ancienne clé est alors refusé avec `401`. Définir une seule des deux, ou deux clés qui ne correspondent pas, arrête le démarrage avec une erreur dans le journal. Sans aucune des deux, les fichiers de clés existants restent utilisés.
- Les endpoints d’auth ne sont exposés que lorsqu’au moins un utilisateur API existe en base.

!!! tip "Démarrage auth"
    1. Définissez `API_USERNAME` et `API_PASSWORD` (et `OVERRIDE_API_CREDS=yes` si vous devez réamorcer).
    2. Appelez `POST /auth` en Basic ; lisez `.token` dans la réponse.
    3. Utilisez `Authorization: Bearer <token>` pour les appels suivants.

## Permissions et ACL

- Rôle grossier : GET/HEAD/OPTIONS requièrent `read` ; les verbes d’écriture requièrent `write`.
- L’ACL fine s’applique quand les routes déclarent des permissions ; `admin(true)` contourne les vérifications.
- Types de ressources : `instances`, `global_config`, `services`, `configs`, `plugins`, `cache`, `bans`, `jobs`.
- Noms de permissions :
  - `instances_*` : `instances_read`, `instances_update`, `instances_delete`, `instances_create`, `instances_execute`
  - `global_config_*` : `global_config_read`, `global_config_update`
  - `services` : `service_read`, `service_create`, `service_update`, `service_delete`, `service_convert`, `service_export`
  - `configs` : `configs_read`, `config_read`, `config_create`, `config_update`, `config_delete`
  - `plugins` : `plugin_read`, `plugin_create`, `plugin_delete`
  - `cache` : `cache_read`, `cache_delete`
  - `bans` : `ban_read`, `ban_update`, `ban_delete`, `ban_created`, plus `crowdsec_read` et `crowdsec_delete` pour les routes `/crowdsec` (une permission peut être limitée à une seule connexion CrowdSec via son id comme `resource_id`)
  - `jobs` : `job_read`, `job_run`
- `resource_id` est généralement le deuxième composant de chemin (ex. `/services/{id}`) ; "*" donne un accès global.
- Changer l'emplacement d'une ressource exige aussi une permission sur la destination. `PATCH /configs/{service}/{type}/{name}` (et `.../upload`) avec un `service` différent exige `config_update` sur le service de destination en plus du service source, et un corps sans `service` laisse la configuration dans son service actuel. Rattacher ou détacher une redirection, un pool d'upstream, un certificat ou un workflow, et nommer des services cibles lors de la création de l'un d'eux (`service_ids`, `services`), exige `service_update` sur chaque service cible, en plus de la permission sur la ressource elle-même. Un appelant qui ne l'a pas reçoit `403`.
- Bootstrap des utilisateurs non admin et des permissions via `API_ACL_BOOTSTRAP_FILE` ou un `/var/lib/bunkerweb/api_acl_bootstrap.json` monté. Chaque utilisateur prend un `password` en clair ou un `password_hash`/`password_bcrypt` pré-haché (voir l'astuce ci-dessous).
- Le fichier liste des droits à ajouter, en plus de ceux accordés via l’API ; ce n’est pas l’état complet souhaité. À chaque démarrage, une permission à `true` est accordée et une permission à `false` (`"config_update": false`, ou `"granted": false` dans la forme liste) est révoquée. Seul un `true` JSON accorde et seul un `false` JSON révoque : toute autre valeur (`0`, `null`, `"false"`, `"no"`, `1`, `"true"`) est ignorée, avec un avertissement dans les logs de l’API. Une permission que le fichier ne mentionne pas reste telle quelle.
- Un `false` ne retire que le droit qu’il nomme : un droit global (`"*"`) couvre toujours tous les identifiants de ressource, et un droit limité à un identifiant continue de fonctionner après la révocation du droit global. Révoquez les deux pour retirer tout accès.
- `"admin": false` sur un admin existant retire son indicateur admin ; l’absence de la clé `admin` ne change rien, et `"admin": true` ne promeut jamais un utilisateur existant. La rétrogradation via le fichier est à sens unique. Pour transmettre le rôle d’admin, listez l’utilisateur à rétrograder avant le nouvel admin : le fichier ne crée le nouvel utilisateur comme admin que tant qu’aucun admin n’existe, sinon comme non-admin, et l’installation reste sans admin.

!!! warning "Les permissions révoquées et les rétrogradations ne valent que pour les nouveaux jetons"
    Un jeton émis avant une révocation ou une rétrogradation conserve ses permissions (ou `admin(true)`) jusqu’à son expiration (`API_BISCUIT_TTL_SECONDS`) ou jusqu’à la rotation des clés Biscuit.

!!! danger "Ces permissions d’écriture sont équivalentes à celles d’un administrateur"
    Accorder l’une des permissions suivantes revient à accorder un accès administratif complet. Le contenu qu’elles écrivent — configurations personnalisées, variables de service (par ex. `REVERSE_PROXY_URL`), plug-ins téléversés et paramètres globaux — est intégré **tel quel** dans une configuration brute NGINX / OpenResty Lua exécutée sur les workers et le scheduler BunkerWeb. Un token qui en détient une peut donc exécuter n’importe quel code avec l’utilisateur du processus BunkerWeb. Les portées d’écriture des instances sont équivalentes à des droits d’administrateur pour une autre raison : chaque appel à une instance enregistrée porte la surcharge administrateur `API_TOKEN`, et le scheduler pousse la configuration générée ainsi que le cache (y compris les clés privées TLS) vers chaque instance de la base de données ; l’enregistrement d’un seul endpoint permet donc de tout collecter :

    - `instances`: `instances_create`, `instances_update`
    - `configs`: `config_create`, `config_update`, `config_delete` (and `POST /configs/upload`)
    - `services`: `service_create`, `service_update`, `service_convert`
    - `plugins`: `plugin_create`
    - `global_config`: `global_config_update`

    Traitez-les exactement comme des droits d’administrateur : **ne les accordez jamais à une partie à laquelle vous ne feriez pas confiance comme à un administrateur.** Réservez les portées de lecture (`*_read`, `service_export`, `cache_read`, …) aux tokens limités ou d’automatisation. Accorder l’une de ces permissions à un utilisateur non administrateur émet un avertissement dans les journaux de l’API.

!!! tip "Mots de passe de bootstrap pré-hachés"
    Remplacez le `password` en clair d'un utilisateur par un **hash bcrypt** via `password_hash` (ou `password_bcrypt`) afin que les identifiants ne figurent jamais en clair dans le fichier. Le hash doit être un hash bcrypt valide (`$2a$`/`$2b$`/`$2y$`) dont le coût est d'au moins `10` (`12`+ recommandé). Un hash mal formé ou trop faible est **ignoré** : le chargeur se rabat sur le `password` en clair de l'utilisateur s'il est présent ; sinon, un nouvel utilisateur reçoit un mot de passe aléatoire sécurisé que vous ne connaîtrez pas, et un utilisateur existant conserve le sien. Un `password` en clair fait l'objet d'un contrôle de robustesse (8 caractères ou plus avec majuscule/minuscule/chiffre/caractère spécial). La variable d'environnement `API_PASSWORD` de l'admin accepte uniquement du texte en clair — le pré-hachage s'applique à ces utilisateurs de l'ACL.

    Générer un hash :

    ```bash
    python3 -c "import bcrypt; print(bcrypt.hashpw(b'Str0ng&P@ss!', bcrypt.gensalt(rounds=13)).decode())"
    ```

    Utilisez-le ensuite dans le fichier de bootstrap à la place de `password` :

    ```json
    "password_hash": "$2b$13$replace-with-the-hash-printed-above"
    ```

??? example "Bootstrap ACL minimal"
    ```json
    {
      "users": {
        "ci": {
          "admin": false,
          "password": "Str0ng&P@ss!",
          "permissions": {
            "services": { "*": { "service_read": true } },
            "configs": { "*": { "config_read": true, "config_update": true } }
          }
        }
      }
    }
    ```

!!! warning "L’exemple ci-dessus accorde une portée équivalente à celle d’un administrateur"
    `config_update` permet l’exécution de code ; l’utilisateur `ci` dispose donc des mêmes pouvoirs qu’un administrateur pour les écritures de configuration — ne délivrez un tel token qu’à une automatisation à laquelle vous faites entièrement confiance. Pour une intégration en lecture seule, supprimez `config_update` et conservez uniquement les portées `*_read`.

## Identifiants par instance et épinglage TLS

Chaque enregistrement d’instance peut remplacer le `API_TOKEN` global utilisé pour les appels du plan de contrôle. Définissez `credential` avec `POST /instances` ou `PATCH /instances/{hostname}`. L’API le stocke avec le trousseau AES-256-GCM partagé et ne renvoie jamais sa valeur en clair : `GET /instances` expose uniquement `credential_set` et `credential_updated_at`. L’identifiant par instance est prioritaire pour les appels API distribués, les actions des Workers, les envois de configuration et de cache, ainsi que le `API_TOKEN` écrit dans la configuration générée de cette instance. Envoyez un `credential` vide dans un PATCH pour revenir au token global.

Les intégrations automatisées peuvent déclarer les mêmes champs avec des variables d’environnement groupées. Commencez un groupe avec `BUNKERWEB_INSTANCE_HOST`, puis utilisez `BUNKERWEB_INSTANCE_API_TOKEN`, `BUNKERWEB_INSTANCE_LISTEN_HTTPS`, `BUNKERWEB_INSTANCE_HTTPS_PORT`, `BUNKERWEB_INSTANCE_SERVER_NAME`, `BUNKERWEB_INSTANCE_TLS_MODE` et `BUNKERWEB_INSTANCE_TLS_FINGERPRINT`. Ajoutez le même suffixe numérique à chaque clé pour les instances suivantes, par exemple `_1` et `_2`. L’ancienne liste `BUNKERWEB_INSTANCES` continue d’utiliser les réglages API globaux pour chaque hôte.

La confiance TLS est également stockée par instance :

- `tls_mode: "off"` conserve le comportement de compatibilité. Une instance avec `listen_https: true` utilise HTTPS sans vérifier le certificat et réessaie en HTTP non chiffré après une erreur de connexion TLS.
- `tls_mode: "pinned"` compare le certificat feuille à l’empreinte SHA-256 de `tls_fingerprint`. Les deux-points et les caractères hexadécimaux en majuscules sont acceptés puis normalisés. Une empreinte absente ou différente fait échouer l’appel, et BunkerWeb ne rétrograde jamais cette instance vers HTTP.

!!! warning "L’épinglage est le seul mode TLS vérifié"
    Il n’existe aucun mode de validation par CA propre à une instance. `off` ne vérifie pas le certificat, même avec un endpoint HTTPS. `pinned` sur un endpoint HTTP ne dispose d’aucun certificat à vérifier : associez-le à `listen_https: true`. Mettez à jour l’empreinte stockée lors de la rotation du certificat de l’instance, sinon les appels du plan de contrôle vers cette instance échoueront. `POST` et `PATCH /instances` répondent `422` à `tls_mode: "pinned"` sans `listen_https: true`. Une instance déclarée dans l'environnement avec cette paire est enregistrée en HTTPS, et le conflit est journalisé.

### Enrôlement : une alternative à la définition manuelle de `credential` {#enrollment-an-alternative-to-setting-credential-by-hand}

Une instance créée par l'interface Web, l'API ou l'environnement (`method="manual"`) peut être **enrôlée**. L'opérateur émet un code à usage unique et limité dans le temps via `POST /instances/{hostname}/enroll`. Le code n'est affiché qu'une fois ; `ttl_seconds` est facultatif, vaut 900 secondes par défaut et ne peut pas dépasser 3600 secondes. L'instance l'échange au démarrage via `POST /instances/enroll`, avec le corps `{hostname, code}`. Cette route n'a pas de garde d'authentification puisque l'instance ne possède pas encore d'identifiant : elle est protégée par l'usage unique, l'expiration et le hachage SHA-512 au repos du code, ainsi que par le limiteur de débit partagé et la liste blanche IP de l'API.

L'instance conserve ensuite son identifiant propre et ne répond qu'à celui-ci, sans que l'opérateur ait à le voir ou à le définir. `POST /instances/{hostname}/rotate` et `/revoke` permettent sa rotation ou sa révocation ; toute connexion du plan de contrôle refuse une instance révoquée. Si l'instance perd son *fichier* d'identifiant, elle refuse de démarrer au lieu de reprendre l'`API_TOKEN` global. Une recréation sans volume de données échappe à cette protection, car le marqueur disparaît avec l'identifiant. L'enrôlement et un `credential` explicite sont deux mécanismes indépendants : choisissez selon votre méthode de provisionnement.

## Limitation de débit {#rate-limiting}

Activée par défaut avec deux chaînes : `API_RATE_LIMIT` (global, défaut `100r/m`) et `API_RATE_LIMIT_AUTH` (défaut `10r/m` ou `off`). Formats acceptés : notation style NGINX (`3r/s`, `40r/m`, `200r/h`) ou formes verbeuses (`100/minute`, `200 per 30 minutes`). Une requête qui porte des identifiants HTTP Basic est aussi comptée dans `API_RATE_LIMIT_AUTH` sur n’importe quelle route, dans un budget unique par client partagé par toutes les routes, en plus de la limite de la route ; une règle explicite ne le lève pas. Les scripts qui envoient des identifiants Basic à chaque appel atteignent `10r/m` au lieu de `100r/m` : augmentez `API_RATE_LIMIT_AUTH`, ou appelez `POST /auth` une seule fois et envoyez le jeton renvoyé en `Bearer`. Configurez via :

- `API_RATE_LIMIT`, `API_RATE_LIMIT_AUTH`
- `API_RATE_LIMIT_ENABLED`, `API_RATE_LIMIT_HEADERS_ENABLED`
- `API_RATE_LIMIT_RULES` (string CSV/JSON/YAML ou chemin de fichier)
- `API_RATE_LIMIT_STRATEGY`, `API_RATE_LIMIT_KEY`, `API_RATE_LIMIT_EXEMPT_IPS`
- Stockage en mémoire ou Redis/Valkey avec `USE_REDIS=yes` plus réglages `REDIS_*` (Sentinel supporté).

Les requêtes authentifiées avec le `API_TOKEN` administrateur sont exemptées, quels que soient les plafonds configurés. Ce token accorde déjà un accès administrateur complet. Les composants BunkerWeb (Web UI, Scheduler et Worker) l’utilisent depuis le même réseau ; une limite par IP compterait donc tout le plan de contrôle comme un seul client. Un autre token Bearer reste limité comme tout autre appelant.

Stratégies (propulsées par `limits`) :

- `fixed-window` (défaut) : le bucket se réinitialise à chaque borne d’intervalle ; le plus léger et suffisant pour des plafonds grossiers.
- `moving-window` : vraie fenêtre glissante avec horodatages précis ; plus douce mais plus coûteuse en opérations de stockage.
- `sliding-window-counter` : hybride qui lisse avec des comptes pondérés de la fenêtre précédente ; plus léger que moving et plus doux que fixed.

Plus de détails et compromis : [https://limits.readthedocs.io/en/stable/strategies.html](https://limits.readthedocs.io/en/stable/strategies.html)

??? example "CSV en ligne"
    ```
    API_RATE_LIMIT_RULES='POST /auth 10r/m, GET /instances* 200r/m, POST|PATCH /services* 40r/m'
    ```

??? example "Fichier YAML"
    ```yaml
    API_RATE_LIMIT: 200r/m
    API_RATE_LIMIT_AUTH: 15r/m
    API_RATE_LIMIT_RULES:
      - path: "/auth"
        methods: "POST"
        rate: "10r/m"
      - path: "/instances*"
        methods: "GET|POST"
        rate: "100r/m"
    ```

## Sources de configuration et priorité

1. Variables d’environnement (y compris `environment:` Docker/Compose)
2. Secrets dans `/run/secrets/<VAR>` (Docker)
3. YAML sous `/etc/bunkerweb/api.yml`
4. Fichier env sous `/etc/bunkerweb/api.env`
5. Valeurs par défaut intégrées

### Runtime et fuseau horaire

| Setting | Description                                                                                                | Valeurs acceptées                             | Défaut                                     |
| ------- | ---------------------------------------------------------------------------------------------------------- | --------------------------------------------- | ------------------------------------------ |
| `TZ`    | Fuseau horaire pour les logs API et les claims basés sur le temps (ex. TTL Biscuit et horodatages de logs) | Nom de la base TZ (ex. `UTC`, `Europe/Paris`) | unset (défaut conteneur, généralement UTC) |

Désactivez docs ou schéma en mettant leurs URLs à `off|disabled|none|false|0`. Activez `API_SSL_ENABLED=yes` avec `API_SSL_CERTFILE` et `API_SSL_KEYFILE` pour terminer TLS dans l’API. En reverse proxy, fixez `API_FORWARDED_ALLOW_IPS` aux IPs du proxy pour que Gunicorn fasse confiance aux `X-Forwarded-*`.

### Référence de configuration (power users)

#### Surface & docs

| Setting                                            | Description                                                                                   | Valeurs acceptées             | Défaut                             |
| -------------------------------------------------- | --------------------------------------------------------------------------------------------- | ----------------------------- | ---------------------------------- |
| `API_DOCS_URL`, `API_REDOC_URL`, `API_OPENAPI_URL` | Chemins Swagger, ReDoc et schéma OpenAPI ; mettre `off/disabled/none/false/0` pour désactiver | Chemin ou `off`               | `/docs`, `/redoc`, `/openapi.json` |
| `API_ROOT_PATH`                                    | Préfixe de montage en reverse proxy                                                           | Chemin (ex. `/api`)           | vide                               |
| `API_FORWARDED_ALLOW_IPS`                          | IPs proxy de confiance pour `X-Forwarded-*`                                                   | IPs/CIDR séparées par virgule | `127.0.0.1,::1` (défaut paquet)    |
| `API_PROXY_ALLOW_IPS`                              | IPs proxy de confiance pour le protocole PROXY                                                | IPs/CIDR séparées par virgule | `FORWARDED_ALLOW_IPS`              |

#### Auth, ACL, Biscuit

| Setting                                     | Description                                   | Valeurs acceptées                                           | Défaut                   |
| ------------------------------------------- | --------------------------------------------- | ----------------------------------------------------------- | ------------------------ |
| `API_USERNAME`, `API_PASSWORD`              | Utilisateur admin initial                     | Chaînes ; mot de passe fort requis hors debug               | unset                    |
| `OVERRIDE_API_CREDS`                        | Réappliquer les creds admin au démarrage      | `yes/no/on/off/true/false/0/1`                              | `no`                     |
| `API_TOKEN`                                 | Bearer d’override admin                       | Chaîne opaque                                               | unset                    |
| `API_ACL_BOOTSTRAP_FILE`                    | Chemin JSON pour utilisateurs/permissions     | Chemin ou `/var/lib/bunkerweb/api_acl_bootstrap.json` monté | unset                    |
| `BISCUIT_PRIVATE_KEY`, `BISCUIT_PUBLIC_KEY` | Clés Biscuit (hex) si pas de fichiers         | Chaînes hex                                                 | auto-générées/persistées |
| `API_BISCUIT_TTL_SECONDS`                   | Durée de vie du token ; `0/off` désactive     | Secondes entières ou `off/disabled`                         | `3600`                   |
| `CHECK_PRIVATE_IP`                          | Lier le Biscuit à l’IP cliente (hors privées) | `yes/no/on/off/true/false/0/1`                              | `yes`                    |

#### Liste blanche

| Setting                 | Description                           | Valeurs acceptées              | Défaut                 |
| ----------------------- | ------------------------------------- | ------------------------------ | ---------------------- |
| `API_WHITELIST_ENABLED` | Activer/désactiver le middleware d’IP | `yes/no/on/off/true/false/0/1` | `yes`                  |
| `API_WHITELIST_IPS`     | IPs/CIDR séparées par espace/virgule  | IPs/CIDR                       | Plages RFC1918 en code |

#### Liste blanche sur l’en-tête Host {#host-header-allowlist}

| Setting             | Description                                                                   | Valeurs acceptées                                                                       | Défaut            |
| ------------------- | ------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------- | ------------------ |
| `API_ALLOWED_HOSTS` | Valeurs d’en-tête `Host` auxquelles l’API répond ; vide désactive le contrôle | Noms d’hôte séparés par espace/virgule ; un joker uniquement en `*` ou `*.example.com` | vide (désactivé) |

Quand ce paramètre est défini, une requête dont l’en-tête `Host` n’est pas dans la liste reçoit `400 Invalid host header` (texte brut) avant toute vérification de route ou de token. Seule exception : si `www.example.com` est listé mais pas `example.com`, une requête pour `example.com` reçoit une redirection `307` vers celui-ci. Le nom interne utilisé par le scheduler et les instances pour joindre l’API (`API_SERVER_NAME`, `bwapi` par défaut) est toujours ajouté à la liste, donc activer ce contrôle ne peut pas couper le plan de contrôle. L’API journalise `API Host header allowlist enabled: [...]` au démarrage. Une entrée avec un joker mal placé, comme `api.*.com` ou `*example.com`, désactive toute la liste blanche plutôt que de n’en appliquer qu’une partie, et l’API journalise `Invalid API_ALLOWED_HOSTS entries [...] (wildcards must be like '*.example.com'); host allowlist NOT enabled` au niveau `ERROR` : vérifiez cette ligne après avoir modifié le paramètre.

#### Limite de taille de téléversement des certificats

`POST /customcert/certificates/upload` accepte un corps de requête d’au plus 2 Mio plus 64 Kio de surcharge multipart. Une requête plus grande est refusée avec `413` et `{"status": "error", "message": "Certificate upload exceeds the 2 MiB request limit"}` avant que le téléversement ne soit analysé : le `Content-Length` déclaré est vérifié en premier, et un corps qui s’avère plus grand pendant le flux est coupé de la même façon. À l’intérieur de cette enveloppe, le fichier de certificat et le fichier de clé privée doivent chacun faire au plus 1 Mio, sinon le endpoint répond `422`. La limite est fixe et n’a pas de paramètre ; les autres endpoints n’en sont pas affectés.

#### Limitation

| Setting                          | Description                                  | Valeurs acceptées                                         | Défaut         |
| -------------------------------- | -------------------------------------------- | --------------------------------------------------------- | -------------- |
| `API_RATE_LIMIT`                 | Limite globale (chaîne style NGINX)          | `3r/s`, `100/minute`, `500 per 30 minutes`                | `100r/m`       |
| `API_RATE_LIMIT_AUTH`            | Limite de `/auth`, et des requêtes à identifiants Basic sur toute route (ou `off`) | idem ou `off/disabled/none/false/0`                       | `10r/m`        |
| `API_RATE_LIMIT_ENABLED`         | Activer le limiteur                          | `yes/no/on/off/true/false/0/1`                            | `yes`          |
| `API_RATE_LIMIT_HEADERS_ENABLED` | Injecter les headers de limite               | idem                                                      | `yes`          |
| `API_RATE_LIMIT_RULES`           | Règles par chemin (CSV/JSON/YAML ou fichier) | Chaîne ou chemin                                          | unset          |
| `API_RATE_LIMIT_STRATEGY`        | Algorithme                                   | `fixed-window`, `moving-window`, `sliding-window-counter` | `fixed-window` |
| `API_RATE_LIMIT_KEY`             | Sélectionneur de clé                         | `ip`, `header:<Name>`                                     | `ip`           |
| `API_RATE_LIMIT_EXEMPT_IPS`      | Exempter ces IPs/CIDR des limites (en plus du `API_TOKEN` administrateur, toujours exempté) | Séparées par espace/virgule                               | unset          |
| `API_RATE_LIMIT_STORAGE_OPTIONS` | JSON fusionné dans la config de stockage     | Chaîne JSON                                               | unset          |

#### Redis/Valkey (pour les limites)

| Setting                                              | Description              | Valeurs acceptées              | Défaut             |
| ---------------------------------------------------- | ------------------------ | ------------------------------ | ------------------ |
| `USE_REDIS`                                          | Activer le backend Redis | `yes/no/on/off/true/false/0/1` | `no`               |
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_DATABASE`         | Détails de connexion     | Host, int, int                 | unset, `6379`, `0` |
| `REDIS_USERNAME`, `REDIS_PASSWORD`                   | Auth                     | Chaînes                        | unset              |
| `REDIS_SSL`, `REDIS_SSL_VERIFY`                      | TLS et vérification      | `yes/no/on/off/true/false/0/1` | `no`, `yes`        |
| `REDIS_TIMEOUT`                                      | Timeout (ms)             | Entier                         | `1000`             |
| `REDIS_KEEPALIVE_POOL`                               | Keepalive du pool        | Entier                         | `10`               |
| `REDIS_SENTINEL_HOSTS`                               | Hôtes Sentinel           | `host:port` séparés par espace | unset              |
| `REDIS_SENTINEL_MASTER`                              | Nom du master Sentinel   | Chaîne                         | unset              |
| `REDIS_SENTINEL_USERNAME`, `REDIS_SENTINEL_PASSWORD` | Auth Sentinel            | Chaînes                        | unset              |

!!! info "Redis fourni par la BD"
    Si la configuration BunkerWeb en base contient Redis/Valkey, l’API la réutilise automatiquement pour le rate limiting même sans `USE_REDIS` dans l’environnement. Surcharger via variables d’environnement si nécessaire.

!!! warning "Sans Redis, la limite s’applique par Worker"
    Le stockage de secours réside dans la mémoire du processus de chaque Worker Gunicorn. Chaque Worker applique donc le plafond séparément : avec `MAX_WORKERS=4` et `API_RATE_LIMIT_AUTH=10r/m`, un client réparti entre les Workers peut obtenir jusqu’à 40 tentatives par minute. Utilisez Redis/Valkey ou un seul Worker lorsque la limite sert de contrôle de sécurité.

#### Listener & TLS

| Setting                               | Description                        | Valeurs acceptées              | Défaut                              |
| ------------------------------------- | ---------------------------------- | ------------------------------ | ----------------------------------- |
| `API_LISTEN_ADDR`, `API_LISTEN_PORT`  | Adresse/port de bind pour Gunicorn | IP ou hostname, int            | `127.0.0.1`, `8888` (script paquet) |
| `API_SSL_ENABLED`                     | Activer TLS dans l’API             | `yes/no/on/off/true/false/0/1` | `no`                                |
| `API_SSL_CERTFILE`, `API_SSL_KEYFILE` | Certificat et clé PEM              | Chemins de fichier             | unset                               |
| `API_SSL_CA_CERTS`                    | CA/chaîne optionnelle              | Chemin de fichier              | unset                               |

#### Logging & runtime (défauts paquet)

| Setting                         | Description                                                                    | Valeurs acceptées                               | Défaut                                                    |
| ------------------------------- | ------------------------------------------------------------------------------ | ----------------------------------------------- | --------------------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Niveau de base / override                                                      | `debug`, `info`, `warning`, `error`, `critical` | `info`                                                    |
| `LOG_TYPES`                     | Destinations                                                                   | `stderr`/`file`/`syslog` séparés par espaces    | `stderr`                                                  |
| `LOG_FILE_PATH`                 | Chemin du log (utilisé si `LOG_TYPES` contient `file` ou `CAPTURE_OUTPUT=yes`) | Chemin de fichier                               | `/var/log/bunkerweb/api.log` si file/capture, sinon unset |
| `LOG_SYSLOG_ADDRESS`            | Cible syslog (`udp://host:514`, `tcp://host:514`, socket)                      | Host:port, host préfixé protocole ou socket     | unset                                                     |
| `LOG_SYSLOG_TAG`                | Tag syslog                                                                     | Chaîne                                          | `bw-api`                                                  |
| `MAX_WORKERS`, `MAX_THREADS`    | Workers/threads Gunicorn                                                       | Entier ou unset pour auto                       | unset                                                     |
| `MAX_REQUESTS`                  | Requêtes avant recyclage du worker Gunicorn (évite la fuite mémoire)           | Entier                                          | `1000`                                                    |
| `CAPTURE_OUTPUT`                | Rediriger stdout/stderr Gunicorn vers les handlers configurés                  | `yes` ou `no`                                   | `no`                                                      |

## Surface API (carte des capacités) {#api-surface-capability-map}

- **Core**
  - `GET /ping`, `GET /health` : vérifications de vivacité de l’API.
- **Auth**
  - `POST /auth` : émettre des Biscuit ; accepte Basic, formulaire, JSON ou Bearer override si `API_TOKEN` correspond.
- **Instances**
  - `GET /instances` : lister les instances avec metadata de création/dernière vue.
  - `POST /instances` : enregistrer une instance (hostname/port/server_name/method). Le nom et le server_name comptent au plus 256 caractères, les ports vont de 1 à 65535 ; toute autre valeur est refusée avant l’écriture.
  - `GET/PATCH/DELETE /instances/{hostname}` : inspecter, mettre à jour les champs mutables ou supprimer les instances gérées par l’API.
  - `DELETE /instances` : suppression en masse des instances gérées par l’API ; celles hors API sont ignorées.
  - Santé/actions : `GET /instances/ping`, `GET /instances/{hostname}/ping`, `GET /instances/{hostname}/health`, `POST /instances/reload?test=yes|no`, `POST /instances/{hostname}/reload`, `POST /instances/stop`, `POST /instances/{hostname}/stop`. Un appel visant une instance (ping, health, reload, stop, rotation d'identifiant) dont le port d'API enregistré est inutilisable répond `409` et la nomme.
  - `GET /instances/{hostname}/health` relaie l’état annoncé par l’instance : `ok`, `loading` ou `reloading`. `ping` indique seulement si elle est joignable. Après un redémarrage, une instance reste en `loading` jusqu’à la réception d’une configuration ; ses plugins temporisés sont désactivés dans cet état. Le Scheduler utilise cette information pour décider d’un nouvel envoi. Les deux routes exigent `instances_read`.
  - Un reload contre une instance occupée est retenté plutôt que signalé en échec, si bien que la latence dans le pire cas de `POST /instances/{hostname}/reload` (et du `POST /instances/reload` pour toute la flotte) est d’environ 54s, et non les ~35s que suggérerait un verrou à durée fixe — un appelant avec un timeout plus court peut voir un reload signalé en échec alors qu’il est seulement lent.
  - Les routes de reload dimensionnent l'attente de l'instance à partir du nombre de services (30 secondes jusqu'à 10 services, puis 3 secondes par service, 120 secondes au plus) et la déclarent à l'instance (`read_timeout`), qui répond dans ce délai moins 5 secondes ; une configuration volumineuse n'est donc pas refusée parce que `nginx -t` est lent. Chaque tentative attend au plus ce délai.
  - `PUT /instances/bulk` : réconcilier les instances par `method` (autoconf). Refuse `method="ui"` et `method="manual"`, car supprimer puis recréer ces lignes effacerait les identifiants émis lors de l'enrôlement.
  - Enrôlement : `POST /instances/{hostname}/enroll` (`instances_enroll`) émet un code à usage unique affiché une seule fois, avec `ttl_seconds` facultatif. `POST /instances/enroll`, corps `{hostname, code}`, est l'unique route de ce routeur sans `Depends(guard)` ; l'instance échange elle-même le code au démarrage. Usage unique, expiration, hachage, limiteur de débit et liste blanche IP protègent cet échange. L'instance refuse ensuite l'`API_TOKEN` global. `POST /instances/{hostname}/rotate` et `POST /instances/{hostname}/revoke` (`instances_rotate`) font pivoter ou révoquent l'identifiant. La rotation comporte deux phases et renvoie `502` si l'instance est injoignable ; toute connexion ultérieure refuse une instance révoquée.
  - `PATCH /instances/{hostname}/status` : définir directement l'état `up`/`down`/`failover`, utilisé par les contrôles de santé du scheduler.
- **Global settings**
  - `GET /global_settings` : par défaut uniquement les non-defaults ; ajoutez `full=true` pour tous les réglages, `methods=true` pour la provenance. Les réglages secrets (mots de passe, clés privées, jetons, identifiants dans une URL) sont masqués en `********` pour un appelant qui ne peut pas les modifier.
  - `PATCH /global_settings` : upsert des globals détenus par l’API ; les clés read-only sont rejetées. Un réglage détenu par une autre source (`scheduler`, c’est-à-dire une variable d’environnement, ainsi que `autoconf`, `manual` ou `wizard`) ne peut pas être repris : la requête entière est rejetée avec `409` et indique chaque clé et son propriétaire. Renvoyer la valeur déjà détenue par une clé externe ne crée pas de conflit. Seules les clés envoyées sont écrites : les valeurs enregistrées depuis l’UI web ou l’assistant sont conservées. Si un autre enregistrement survient pendant l’application de la requête et que le verrou d’écriture ne peut pas être pris, l’appel répond `409` et n’enregistre rien. Une valeur qui enfreint la règle de son réglage est refusée avec `400` en nommant la clé, mais seulement si elle change : une valeur enregistrée renvoyée telle que lue n’est pas refusée. `API_HTTP_PORT` et `API_HTTPS_PORT` doivent valoir 1–65535. Le masque `********` renvoyé pour un réglage secret est refusé avec `400` : le secret enregistré n’est jamais écrasé.
  - `GET /global_config`, `PATCH /global_config` : alias rétrocompatibles de `GET`/`PATCH /global_settings`.
  - `POST /global_settings/validate` : valider un nom de paramètre et éventuellement sa valeur avec `is_valid_setting`, sans rien enregistrer.
  - `GET /global_settings/config_token` : la version de la configuration UI et API enregistrée, sous la forme `{"status": "success", "token": "..."}`. Exige un accès en écriture à la configuration globale (`403` sinon), car l'empreinte couvre des valeurs qu'un appelant en lecture seule ne doit pas connaître. Lisez-le avant de lire la configuration à partir de laquelle vous construisez un `PUT`, et renvoyez-le en `config_token`.
  - `PUT /global_settings/config` : remplacer l'environnement de configuration complet (autoconf et éditeur de configuration UI). Le corps représente tout l'état souhaité : toute clé omise dans le périmètre est supprimée. Une configuration empêchant le défi http-01 d'un service est refusée (`400`), sauf avec `method="autoconf"` : le conflit est alors journalisé et la configuration enregistrée pour ne pas bloquer le reste de la flotte. Le `config_token` facultatif (voir `GET /global_settings/config_token`) fait répondre `409` à l'enregistrement si la configuration a changé depuis la lecture du jeton : rien n'est enregistré et la requête peut être renvoyée sans risque avec un jeton récent. Sans jeton, le comportement est inchangé. Il refuse aussi (`400`) un ID de service qui partage un préfixe de paramètres avec un autre, et un service laissé avec un fournisseur de défi sélectionné et ses clés manquantes (voir `POST /services`), sauf avec `method="autoconf"` envoyé avec l'`API_TOKEN` partagé : le conflit est alors journalisé et la configuration enregistrée.
- **Services**
  - `GET /services` : lister les services (brouillons inclus par défaut).
  - `GET /services/{service}` : récupérer les non-defaults ou la config complète (`full=true`) ; `methods=true` inclut la provenance. Les réglages secrets sont masqués en `********` pour un appelant qui ne peut pas les modifier, comme pour `GET /global_settings`.
  - `POST /services` : créer un service (draft ou online), définir des variables et mettre à jour `SERVER_NAME` de façon atomique. Répond `400` lorsque le nouvel ID partage un préfixe de paramètres avec un ID existant (`app` et `app_api`, dans un sens comme dans l'autre). Un `PATCH` qui renomme un service vers un ID en conflit, et un `PUT /global_settings/config` qui en ajoute un, répondent aussi `400`.
  - `POST /services`, `PATCH /services/{service}`, `POST /configs` et `POST /resource_groups` acceptent un `method` facultatif, `ui` ou `api` (`api` par défaut). `ui` n'est enregistré que pour une requête faite avec `API_TOKEN`, qu'utilise l'interface web ; tout autre identifiant enregistre `api`. Une autre valeur est refusée avec `422`.
  - `PATCH /services/{service}` : renommer, mettre à jour les variables, basculer le draft. Un renommage répond `400` lorsque le nouvel ID partage un préfixe de paramètres avec un autre service, comme `POST`.
  - `DELETE /services/{service}` : supprimer le service et les clés dérivées de config.
  - `POST /services/{service}/convert?convert_to=online|draft&mode=standard|redirect_only` : bascule draft/online et/ou déclare le mode du service — les deux axes sont indépendants, au moins un est requis, et un appel ne portant ni l'un ni l'autre renvoie `400` (auparavant `422`, quand `convert_to` était un paramètre requis). `mode=redirect_only` renvoie `409` avec un tableau `reasons` si le service porte encore quelque chose que la liste redirect-only interdit ; `mode=standard` est toujours accepté. Refusé avec `403` pour le `default-server` réservé, comme toute autre conversion sur lui.
  - `POST`, `PATCH`, `DELETE` et `convert` sur `/services` répondent `409` lorsque la configuration a changé entre le moment où ils l'ont lue et celui où ils l'enregistrent : rien n'a été enregistré et la requête peut être renvoyée sans risque. L'API fait d'abord jusqu'à trois tentatives d'enregistrement : sur un MariaDB ou MySQL chargé, la réponse peut donc prendre jusqu'à trois attentes de verrou.
  - `POST /services`, `PATCH /services/{service}`, `POST /services/{service}/convert?convert_to=online`, `PATCH /global_settings` et `PUT /global_settings/config` répondent `400`, en nommant les services et les paramètres manquants, lorsque l'enregistrement laisse un service (y compris un draft qui passe en ligne) avec un fournisseur de défi (reCAPTCHA, hCaptcha, Turnstile, mCaptcha ou Cap.js) sélectionné et ses clés manquantes. Un service dont l'enregistrement ne change pas les paramètres antibot continue de s'enregistrer, et `PUT /global_settings/config` ne juge pas une valeur visant une clé de `draft_settings`.
  - `GET /services/redirect-candidates` (nécessite `service_read`) : chaque service non-brouillon autre que le `default-server` réservé et pas encore déclaré `redirect_only`, avec `would_qualify` et `blocking_reasons` (vide si éligible), sous la forme `{"status": "success", "candidates": [{"service": ..., "would_qualify": ..., "blocking_reasons": [...]}]}`. Lecture seule : ne change rien et ne facture rien.
  - Le service réservé `default-server` apparaît dans `GET /services` avec `reserved: true` **uniquement si `MULTISITE=yes`**. Avec `MULTISITE=no`, il n'existe pas et le serveur par défaut conserve le comportement 1.6. Il répond aux noms d'hôte inconnus ou aux accès par IP, avec son propre certificat, ses paramètres TLS, en-têtes et pages d'erreur. Il est permanent : le créer avec `POST /services`, le supprimer avec `DELETE /services/default-server`, le renommer (ou renommer un autre service ainsi), le passer en brouillon avec `PATCH` ou `POST /services/default-server/convert?convert_to=draft` renvoie `403` avec le motif. Configurez-le avec `PATCH /services/default-server` et `variables`. Il ne compte jamais dans le quota PRO. Deux clés sont refusées avec `400` : `SERVER_TYPE`, quelle que soit sa valeur, même inchangée, car ce service n'a pas de bloc `server{}` à convertir (retirez-la d'un corps relu puis renvoyé), et un port de `DEFAULT_SERVER_STREAM_PORTS_SSL` absent de `DEFAULT_SERVER_STREAM_PORTS`.
- **Custom configs**
  - `GET /configs` : lister les snippets (service par défaut `global`) ; `with_data=true` intègre le contenu imprimable.
  - `POST /configs`, `POST /configs/upload` : créer des snippets via JSON ou upload de fichier.
  - `GET /configs/{service}/{type}/{name}` : récupérer un snippet ; `with_data=true` pour le contenu.
  - `PATCH /configs/{service}/{type}/{name}`, `PATCH .../upload` : mettre à jour ou déplacer les snippets gérés par l’API.
  - `DELETE /configs` ou `DELETE /configs/{service}/{type}/{name}` : supprimer les snippets gérés par l’API ; ceux gérés par template sont ignorés.
  - Types supportés : `http`, `server_http`, `default_server_http`, `modsec`, `modsec_crs`, `stream`, `server_stream`, hooks CRS/plugin.
  - `PUT /configs/bulk` : remplacer toutes les configurations portant un même `method` (synchronisation autoconf). Un simple avertissement après enregistrement renvoie `200` ; un véritable refus renvoie `400`, jamais `500`, dont le client HTTP supprimerait le corps.
- **Bans**
  - `GET /bans` : lister les bans actifs de la base de données, qui constitue la liste durable. **Changement en 1.7** : cette route agrégeait auparavant les bans en mémoire des instances, ce qui sous-estimait la liste après un redémarrage. Chaque ligne porte un `kind` : `crowdsec_lease` pour un ban créé par BunkerWeb à partir d'une décision CrowdSec (motif `crowdsec`, voir [Débannir un ban CrowdSec](#unbanning-a-crowdsec-ban)), `ban` pour tous les autres bans.
  - `GET /bans/instances` : conserver l’ancien comportement dans un endpoint distinct et montrer ce que chaque instance applique actuellement.
  - `POST /bans` ou `/bans/ban` : appliquer un ou plusieurs bans ; le payload peut être un objet, un tableau ou du JSON sérialisé. Le ban est stocké puis envoyé aux instances.
  - `POST /bans/unban` ou `DELETE /bans` : lever les bans globalement ou par service. Une révocation qui ne peut pas être stockée est refusée, car une instance qui ne l’a pas reçue pourrait réintroduire le ban dans la flotte. Débannir un ban CrowdSec passe par un aperçu et une confirmation, voir [Débannir un ban CrowdSec](#unbanning-a-crowdsec-ban).
  - `GET /bans/timeseries?start=...&end=...&bucket=hour` : nombre de bannissements actifs par intervalle sur `[start, end)`. `bw_bans` conserve une ligne par `(ip, ban_scope, service_id)` et un nouveau bannissement réécrit `created_at` : il s'agit d'un comptage à un instant donné, pas d'un historique de créations ou d'événements.
- **CrowdSec** (enquête et gestion des décisions, relayées via le plugin `crowdsec` des instances enregistrées)
  - `GET /crowdsec` (nécessite `crowdsec_read`) : chaque connexion CrowdSec signalée par les instances enregistrées, avec un `id` opaque, son `instance` et les services couverts, plus une map `errors` nommant chaque instance illisible. Une instance marquée `down` est signalée ici plutôt qu'interrogée.
  - `GET /crowdsec/{connection}/decisions?ip=&origin=&scenario=&offset=&limit=` (nécessite `crowdsec_read`) : les décisions actives lues directement sur ce moteur CrowdSec, 50 par page par défaut et 200 au maximum.
  - `GET /crowdsec/{connection}/ips/{ip}` (nécessite `crowdsec_read`) : une IP investiguée à travers les décisions et alertes du moteur, les reports et bans propres à BunkerWeb pour les services couverts par la connexion, et les listes blanches du moteur. Une partie illisible est listée sous `errors`, le reste est quand même renvoyé.
  - `GET /crowdsec/{connection}/alerts/{alert_id}`, `GET /crowdsec/{connection}/allowlists`, `GET /crowdsec/{connection}/allowlists/check?ip=` (nécessitent `crowdsec_read`) : preuves d'alerte et listes blanches. Ces routes interrogent le moteur via un compte machine de gestion et répondent `403` tant que `CROWDSEC_MANAGEMENT_LOGIN` et `CROWDSEC_MANAGEMENT_PASSWORD` ne sont pas définis ; les décisions ne nécessitent que la clé bouncer.
  - `DELETE /crowdsec/{connection}/decisions/{decision_id}` (nécessite `crowdsec_delete`, que `ban_delete` n'implique pas) : supprime une décision sur le moteur CrowdSec. Le corps `{"scope": "Ip"|"Range", "value": "...", "decision_type": "..."}` doit réaffirmer la décision supprimée, et une portée qui ne correspond pas à la valeur (une plage sans `/`, une IP avec un `/`) est refusée. La suppression s'applique à chaque bouncer de ce moteur ; chaque suppression qui atteint le moteur est journalisée avec l'appelant, la connexion, la décision et le résultat.
- **Plugins (UI)**
  - `GET /plugins` : lister les plugins ; `with_data=true` inclut les bytes packagés quand dispo.
  - `POST /plugins/upload` : installer des plugins UI depuis `.zip`, `.tar.gz`, `.tar.xz`. Une archive tar est acceptée quel que soit le préfixe de ses membres (`plugin.json`, `bundle/plugin.json`, `./plugin.json`, `./bundle/plugin.json`) ; seul un membre nommé exactement `plugin.json` est lu comme manifeste. `replace=true` écrase un plugin existant de même id, en abandonnant les paramètres que le nouveau `plugin.json` ne déclare plus — seul un plugin installé via `ui` (téléversement ou installation depuis le catalogue) peut être remplacé ainsi ; tout autre id existant répond `409`. C'est ainsi que le catalogue met à jour un plugin.
  - `DELETE /plugins/{id}` : supprimer un plugin par ID.
  - `PUT /plugins/external` : remplacer en masse les plugins externes/PRO (`delete_missing` supprime les absents), avec archives encodées en base64 dans le JSON.
  - `GET /plugins/{id}/page` : archive `tar.gz` de la page UI du plugin ; `404` si absente.
  - `GET /plugins/{id}/icon` : fichier d'icône pour un marqueur `@file/<name>` ; un nom d'asset statique, une classe boxicon ou une icône absente renvoie `404`. La réponse porte `Content-Security-Policy: default-src 'none'; sandbox`, `X-Content-Type-Options: nosniff` et un `Content-Disposition: inline` entre guillemets pour empêcher l'exécution de scripts SVG en navigation directe. Un fichier de plus de 512 Ko renvoie `413`.
- **Cache (artefacts de jobs)**
  - `GET /cache` : lister les fichiers de cache avec filtres (`service`, `plugin`, `job_name`) ; `with_data=true` intègre le contenu imprimable.
  - `GET /cache/{service}/{plugin}/{job}/{file}` : récupérer/télécharger un fichier de cache spécifique (`download=true`).
  - `DELETE /cache` ou `DELETE /cache/{service}/{plugin}/{job}/{file}` : supprimer des fichiers de cache et notifier le scheduler.
  - Entrées sensibles (nom stocké `secret` ou se terminant par `.secret`, plus des entrées du cœur contenant des clés privées ou des identifiants : clés privées de certificats, identifiants des fournisseurs DNS et archive Let's Encrypt, clés clientes mTLS vers l’upstream, configuration CrowdSec et archive de sauvegarde de failover) : `GET /cache/{service}/{plugin}/{job}/{file}` renvoie `403` et `GET /cache?with_data=true` omet `data` et `printable` (les métadonnées restent), sauf si l’appelant utilise HTTP Basic comme administrateur de l’API ou l’`API_TOKEN`. Un jeton Biscuit est refusé même s’il a été émis pour un administrateur. Le `403` est aussi renvoyé pour un nom sensible qui n’existe pas. L’interface web applique la même règle à sa page de cache : l’affichage et le téléchargement renvoient `403` sauf pour un super administrateur. `DELETE` est inchangé et exige toujours `cache_delete`. Voir [Entrées sensibles du cache des jobs](plugins.md#sensitive-job-cache-entries).
- **Jobs**
  - `GET /jobs` : lister jobs, plannings et résumés de cache.
  - `POST /jobs/run` : marquer des plugins comme modifiés pour déclencher les jobs associés.

  - `GET /jobs/{name}/last-run` : dernière exécution persistée d'un job.
  - `POST /jobs/dispatch` : envoyer les jobs directement aux workers Celery, sans passer par le déclenchement du scheduler ; `503` si aucun broker n'est configuré. Le `run_id` de chaque job sert à corréler les journaux, dont il préfixe les lignes. Aucun endpoint ne permet de consulter son résultat : l'application n'utilise pas de backend de résultats Celery. Chaque objet job accepte un champ optionnel `env` (16 entrées au plus) que le worker applique par-dessus son propre environnement pour cette exécution. Seuls `DISABLE_CONFIGURATION_TESTING` et `IGNORE_FAIL_SENDING_CONFIG` (`yes` ou `no`) ainsi que `RELOAD_MIN_TIMEOUT` (une durée de 1 à 120 secondes ; une valeur plus grande est ramenée à 120) sont conservés : tout autre nom et toute valeur invalide sont ignorés et consignés dans le journal. Le scheduler le renseigne à partir de ses propres paramètres, car le worker tourne dans un conteneur distinct. L'endpoint exige la même authentification que les autres endpoints `/jobs`. Un utilisateur sans le rôle admin a besoin de la permission `job_run` sur `*`.
  - `GET /jobs/queue` : état des files des workers Celery (`503` sans broker).
- **Cache Web**
  - `GET /web-cache/status`, `GET /web-cache/metrics` : état et métriques du cache reverse proxy par service.
  - `POST /web-cache/purge` : purger une URL ou tout le cache d'un service.
- **Système**
  - `GET /system/readonly` : état lecture seule/bascule de la base. Un appelant qui n'obtient pas de réponse (l'API redémarre, un `5xx`) traite l'état comme inconnu, et non comme lecture seule : le scheduler attend une réponse au démarrage, et l'interface web et Autoconf refusent les écritures jusqu'à ce qu'une réponse arrive.
  - `POST /system/checked-changes` : acquitter les indicateurs de changement traités.
- **Utilisateurs** (comptes UI, pas clients API)
  - `GET/POST /users`, `GET/PATCH /users/{username}` : gérer les comptes. `POST /users` crée un `reader` sauf si `roles` est fourni. Dans un chemin, un `~` de `{username}` s'écrit `~0` et un `/` s'écrit `~1`, avant l'encodage pourcent. Pour les noms `.`, `..` et `webauthn-credentials`, chaque `.` s'écrit en plus `~2` et chaque `-` `~3`.
  - `GET/DELETE /users/{username}/sessions`, `POST /users/{username}/login` : lister/révoquer les sessions et se connecter.
  - `POST /users/{username}/recovery-codes/refresh|use` : codes de récupération TOTP.
  - `POST /users/{username}/totp/use` : consommer un compteur TOTP une seule fois pour empêcher le rejeu sur un autre worker UI. Un refus de rejeu se distingue d'une panne par une réponse `200` avec `consumed: false`.
  - `GET/POST /users/{username}/webauthn-credentials`, `GET /users/webauthn-credentials/{id}`, `PATCH/DELETE /users/{username}/webauthn-credentials/{id}` : identifiants passkey/WebAuthn.
  - `GET/PATCH /users/{username}/preferences/{key}`, `POST /users/{username}/access`, `GET /users/{username}/permissions` : préférences clé-valeur et introspection des droits.
- **Modèles**
  - `GET /templates`, `GET /templates/{id}` : lister/lire les modèles de service réutilisables.
  - `POST /templates`, `PATCH /templates/{id}`, `DELETE /templates/{id}` : créer, modifier ou supprimer un modèle.
  - `GET /templates/{id}/export` : n'importe quel modèle, y compris un modèle possédé par un plugin, sous forme de paquet `bunkerweb-template/1` — le corps attendu par `POST /templates/import`. La propriété ne fait pas partie du paquet : un import est toujours attribué à l'UI.
  - `POST /templates/import` : créer un modèle à partir d'un paquet `bunkerweb-template/1` ; `replace=true` écrase un modèle UI existant de même id (`409` sans cela). Un modèle possédé par un plugin ou géré autrement n'est jamais remplacé ainsi, même avec `replace=true`.
- **Groupes de ressources**
  - `GET /resource_groups`, `GET /resource_groups/{id}`, `GET /resource_groups/{id}/references` : lister/lire un alias de liste typée et inspecter ses références avant suppression.
  - `POST /resource_groups`, `PATCH /resource_groups/{id}`, `DELETE /resource_groups/{id}`, `POST /resource_groups/{id}/clone` : gérer un groupe.
- **Métadonnées**
  - `GET /metadata`, `PATCH /metadata` : état de licence PRO et indicateurs du scheduler. Ne permet pas d'écraser le trousseau de chiffrement des certificats/identifiants.
- **Certificats**
  - `GET /certificates`, `GET /certificates/sources`, `GET /certificates/{id}`, `GET /certificates/{id}/download` : inventaire central et sources déclarées par les plugins.
  - `PATCH /certificates/{id}`, `POST /certificates/{id}/revoke`, `DELETE /certificates/{id}` : cycle de vie d'un certificat.
  - `POST /certificates/{id}/attachments`, `DELETE /certificates/{id}/attachments/{service}` : attacher/détacher un certificat à un service.
- **Redirections** / **Upstreams**, ressources réutilisables et attachables
  - `GET/POST /redirects`, `GET/PATCH/DELETE /redirects/{id}`, `POST/DELETE /redirects/{id}/attachments[/{service}]` : règles de redirection HTTP partagées entre services.
  - `GET/POST /upstreams`, `GET/PATCH/DELETE /upstreams/{id}`, `POST/DELETE /upstreams/{id}/attachments[/{service}]` : pools HTTP, gRPC ou stream attachables à un chemin reverse proxy ou à un service stream entier.
- **Métriques**
  - `GET /metrics/timings` : durées agrégées par plugin et phase sur les instances (`METRICS_COLLECT_TIMINGS`).
  - `GET /metrics/requests`, `GET /metrics/requests/timeseries`, `GET /metrics/requests/top-offenders`, `GET /metrics/requests/top-rules` : rapports persistés alimentant l'UI, filtrables notamment par `protocol` (`http`, `tcp`, `udp`).
  - `GET /metrics/threatmap` : trafic bloqué en quasi temps réel pour la Threatmap personnelle.
- **Sources de certificats** (fournies par les plugins)
  - `GET /bunkernet/effectiveness`, `GET /bunkernet/stats` : efficacité et statistiques du renseignement communautaire BunkerNet.
  - `POST /customcert/certificates/upload` : enregistrer un certificat fourni par l'opérateur.
  - `POST /letsencrypt/certificates`, `POST /letsencrypt/certificates/renew-due`, `GET /letsencrypt/certificates/orphans` : émettre, renouveler les certificats arrivant à échéance et lister les orphelins.
  - `POST /selfsigned/certificates`, `POST /selfsigned/certificates/renew-due`, `POST /selfsigned/certificates/{certificate_id}/renew` : émettre, renouveler en masse ou par identifiant.
- **Workflows** (fournis par un plugin, sous `/workflows`)
  - `GET /workflows`, `POST /workflows`, `GET/PATCH/DELETE /workflows/{id}`, `POST /workflows/{id}/clone` : chaînes de règles conditionnelles de sécurité.
  - `GET/PUT /workflows/{id}/definition` : lire/remplacer la définition compilée d'un workflow.
  - `POST /workflows/validate`, `POST /workflows/{id}/test` : valider ou simuler une définition sur une requête avant enregistrement.
  - `POST /workflows/{id}/attachments`, `DELETE /workflows/{id}/attachments/{service}` : attacher/détacher un workflow.

## Débannir un ban CrowdSec {#unbanning-a-crowdsec-ban}

Un ban créé par BunkerWeb à partir d'une décision CrowdSec (motif `crowdsec`, affiché comme `kind: "crowdsec_lease"` dans `GET /bans`) revient à la requête suivante si seul le ban est retiré, car les décisions CrowdSec qui le fondent s'appliquent toujours. Le débannir supprime donc aussi ces décisions, après une revue. BunkerWeb cherche un tel ban sur les instances en cours d'exécution (et dans Redis lorsqu'il est activé) : la requête n'indique pas si le ban en est un.

`POST /bans/unban` et `DELETE /bans` acceptent un objet ou une liste d'objets. `ip` (chaîne, obligatoire) et `service` (chaîne, facultatif) restent inchangés. Trois champs facultatifs pilotent le cas CrowdSec :

| Champ | Type | Signification |
| --- | --- | --- |
| `remove_crowdsec_decisions` | booléen, `false` par défaut | Supprimer les décisions de ban CrowdSec de cette IP sur chaque connexion CrowdSec qui la dessert. |
| `confirmed` | booléen, `false` par défaut | L'appelant a examiné les décisions qui seront supprimées. |
| `decision_keys` | tableau de chaînes | La `key` de chaque décision de l'aperçu, telle que renvoyée par la réponse `409`. Le débannissement ne s'exécute que si elles correspondent toujours aux décisions actives. |

**409 Conflict.** Une requête portant sur un ban CrowdSec qui ne contient pas les trois champs, ou dont les `decision_keys` ne correspondent plus aux décisions actives, ne change rien et répond `409` :

```json
{"status": "error", "message": "…", "preview": {"lease": {"ip": "203.0.113.7", "ban_scope": "global", "service": null, "exp": 25},
  "leases": [{"lease_id": "…", "source": "bw-1", "exp": 25}],
  "decisions": [{"key": "<connection>:<id>", "connection_id": "…", "id": 7, "scope": "Ip", "value": "203.0.113.7", "type": "ban", "origin": "crowdsec", "scenario": "crowdsecurity/ssh-bf", "remediation": "ban"}],
  "warnings": {"list_origin": false, "range": false}, "unavailable": [], "connections": ["…"]},
 "previews": [{"ip": "…", "ban_scope": "…", "service": null, "preview": {}}]}
```

Renvoyez la requête avec `remove_crowdsec_decisions: true`, `confirmed: true` et `decision_keys` réglé sur les clés de l'aperçu. `warnings.list_origin` est positionné lorsqu'une décision provient d'une source communautaire ou d'une liste (elle reviendra à l'actualisation de la liste) ; `warnings.range` lorsqu'une décision couvre un réseau. Avec plusieurs éléments, `409` est renvoyé dès que l'un d'eux demande une confirmation, et rien n'est modifié.

**Permissions.** En plus de `ban_delete`, l'appelant a besoin de `crowdsec_delete` sur **chaque** connexion CrowdSec que l'aperçu nomme (ou sur toutes, avec `*`) ; sans cela, la réponse est `403` et aucun aperçu n'est renvoyé. Débannir un ban CrowdSec avec le seul `ban_delete` n'est donc pas possible.

**Résultat.** `200` avec `{"status": "success", "results": [{"kind": "crowdsec_lease", "ip": …, "status": "success", "deleted": […], "already_absent": […], "refreshed": […], "lease_removed": ["bw-1"], …}]}` lorsque tout a réussi. `502` avec les mêmes `results` et `status: "partial"` (une étape a échoué : les décisions sont supprimées en premier, le ban est ensuite retiré de chaque instance, et son enregistrement en base de données est révoqué en dernier) ou `"changed"` (le ban a été renouvelé, ou remplacé par un ban explicite, pendant la requête : rien n'a été retiré, recommencez). Seul le ban CrowdSec est retiré : un ban explicite sur la même IP, quelle que soit sa portée, reste intact. Chaque appel est écrit dans le journal de l'API avec l'appelant.

**Changements associés.** `DELETE /crowdsec/{connection}/decisions/{id}` répond `200` avec `"already_absent": true` et `"removed": false` lorsque la décision n'existe plus (elle répondait auparavant `409`). Les décisions listées par `/crowdsec/{connection}/decisions` portent `remediation` (`ban`, `captcha`, ou absent lorsque le bouncer ignore la décision).

## Diffusions aux instances {#broadcasts-to-the-instances}

Ces routes envoient une requête à chaque instance enregistrée. Quand une instance n'est pas atteinte, la réponse ajoute `unreachable` (les noms d'hôte) et `message`. Une instance n'est pas atteinte quand la requête échoue, ou quand son port d'API enregistré est inutilisable.

| Routes | Réponse quand une instance n'est pas atteinte |
| --- | --- |
| `GET /instances/ping`, `GET /bans/instances` | `502`. La réponse reste une table par nom d'hôte, et un hôte non atteint indique `{"status": "error", "msg": "Instance not reached"}`. |
| `POST /instances/reload`, `POST /instances/stop`, `POST /bans` (`/bans/ban`), `POST /bans/unban`, `DELETE /bans` | `502` avec `status: "error"`. |
| `GET /web-cache/status`, `GET /web-cache/metrics`, `GET /metrics/timings` | `207` quand certaines instances ont répondu, `503` quand aucune. |
| `POST /web-cache/purge` | `207` quand certaines instances ont réussi, `503` quand aucune. Un hôte non atteint compte dans `skipped`. |

Avec une liste d'instances vide, aucune instance n'est atteinte : les deux premières lignes répondent `502`, les autres `503`. Un ban ou un débannissement est enregistré dans la base de données avant l'envoi, et la synchronisation des bans l'applique ensuite aux instances qui ne l'ont pas reçu.

`POST /instances/reload` et `POST /instances/{hostname}/reload` répondent `409` au lieu de `502`, avec `Not reloaded on <hosts>: a configuration push is running, try again` (ou `a configuration swap is in progress`), quand toutes les instances non rechargées étaient seulement occupées. La configuration n'est pas en cause : renvoyez la demande.

## Comportement opérationnel

- Réponses d’erreur normalisées en `{"status": "error", "message": "..."}` avec les codes HTTP adéquats.
- Les écritures sont persistées en base partagée ; les instances consomment les changements via sync scheduler ou après un reload.
- `API_ROOT_PATH` doit correspondre au chemin reverse proxy pour que `/docs` et les liens fonctionnent.
- Le démarrage échoue s’il n’existe aucun chemin d’auth (pas de clés Biscuit, pas d’admin, pas de `API_TOKEN`) ; les erreurs sont loggées dans `/var/tmp/bunkerweb/api.error`.

Un octet NUL reçoit une réponse `400`, et une valeur plus longue ou plus grande que ce que la base de données peut contenir reçoit une réponse `422`.
