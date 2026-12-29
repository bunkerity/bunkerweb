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
    - Rate limiting activé par défaut ; `/auth` a toujours son propre plafond

## Checklist sécurité

- Réseau : gardez le trafic interne ; liez sur loopback ou interface interne et restreignez les IP sources avec `API_WHITELIST_IPS` (activé par défaut).
- Auth présente : définissez `API_USERNAME`/`API_PASSWORD` (admin) et, si besoin, `API_ACL_BOOTSTRAP_FILE` pour d’autres utilisateurs/ACL ; conservez un `API_TOKEN` uniquement pour le break-glass.
- Portées ACL : les permissions d’**écriture** sur config, service, plugin et global settings sont équivalentes admin (leur contenu est rendu tel quel en NGINX/Lua, donc exécution de code) : ne les accordez qu’à des utilisateurs pleinement fiables. `instances_create` et `instances_update` le sont aussi, par une autre voie : tout appel vers une instance enregistrée transporte l’override admin `API_TOKEN`, et le scheduler pousse la configuration générée et le cache (clés privées TLS comprises) vers chaque instance enregistrée. Voir [Permissions et ACL](#permissions-et-acl).
- Masquage de chemin : en reverse proxy, choisissez un `API_ROOT_PATH` peu devinable et reflétez-le côté proxy.
- Rate limiting : laissez activé sauf si une autre couche impose des limites équivalentes ; `/auth` est toujours limité.
- TLS : terminez au proxy ou activez `API_SSL_ENABLED=yes` avec chemins de cert/clé.

## Exécution

Choisissez la saveur adaptée à votre environnement.

=== "Docker"

    Compose minimal avec l’API derrière BunkerWeb. Ajustez versions et mots de passe avant usage.

    ```yaml
    x-bw-env: &bw-env
      # On utilise une ancre pour éviter de répéter les mêmes réglages
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Renseignez la plage IP correcte pour que le scheduler envoie la config à l’instance (API interne BunkerWeb)
      # Optionnel : définir un token API et le refléter dans les deux conteneurs (API interne BunkerWeb)
      API_TOKEN: ""
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Mettez un mot de passe DB plus solide

    services:
      bunkerweb:
        # Nom utilisé par le scheduler pour identifier l’instance
        image: bunkerity/bunkerweb:1.6.21-rc1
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
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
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
        image: bunkerity/bunkerweb-api:1.6.21-rc1
        environment:
          <<: *bw-env
          API_USERNAME: "admin"
          API_PASSWORD: "Str0ng&P@ss!"
          # API_TOKEN: "admin-override-token" # optionnel
          FORWARDED_ALLOW_IPS: "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16" # Attention : à n’utiliser que si le reverse proxy est l’unique accès
          API_ROOT_PATH: "/"
        networks:
          - bw-universe
          - bw-db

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

=== "Tout-en-un"

    ```bash
    docker run -d \
      --name bunkerweb-aio \
      -e SERVICE_API=yes \
      -e API_WHITELIST_IPS="127.0.0.0/8" \
      -p 80:8080/tcp -p 443:8443/tcp -p 443:8443/udp \
      bunkerity/bunkerweb-all-in-one:1.6.21-rc1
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
- Les admins peuvent aussi appeler les routes protégées en Basic HTTP direct (sans Biscuit).
- Si le Bearer correspond à `API_TOKEN`, l’accès est total/admin. Sinon, la garde Biscuit applique les ACL.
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
  - `global_config` : `global_config_read`, `global_config_update`
  - `services` : `service_read`, `service_create`, `service_update`, `service_delete`, `service_convert`, `service_export`
  - `configs` : `configs_read`, `config_read`, `config_create`, `config_update`, `config_delete`
  - `plugins` : `plugin_read`, `plugin_create`, `plugin_delete`
  - `cache` : `cache_read`, `cache_delete`
  - `bans` : `ban_read`, `ban_update`, `ban_delete`, `ban_created`
  - `jobs` : `job_read`, `job_run`
- `resource_id` est généralement le deuxième composant de chemin (ex. `/services/{id}`) ; "*" donne un accès global.
- Bootstrap des utilisateurs non admin et des permissions via `API_ACL_BOOTSTRAP_FILE` ou un `/var/lib/bunkerweb/api_acl_bootstrap.json` monté. Chaque utilisateur prend un `password` en clair ou un `password_hash`/`password_bcrypt` pré-haché (voir l'astuce ci-dessous).
- Le fichier liste des droits à ajouter, en plus de ceux accordés via l’API ; ce n’est pas l’état complet souhaité. À chaque démarrage, une permission à `true` est accordée et une permission à `false` (`"config_update": false`, ou `"granted": false` dans la forme liste) est révoquée. Seul un `true` JSON accorde et seul un `false` JSON révoque : toute autre valeur (`0`, `null`, `"false"`, `"no"`, `1`, `"true"`) est ignorée, avec un avertissement dans les logs de l’API. Une permission que le fichier ne mentionne pas reste telle quelle.
- Un `false` ne retire que le droit qu’il nomme : un droit global (`"*"`) couvre toujours tous les identifiants de ressource, et un droit limité à un identifiant continue de fonctionner après la révocation du droit global. Révoquez les deux pour retirer tout accès.
- `"admin": false` sur un admin existant retire son indicateur admin ; l’absence de la clé `admin` ne change rien, et `"admin": true` ne promeut jamais un utilisateur existant. La rétrogradation via le fichier est à sens unique. Pour transmettre le rôle d’admin, listez l’utilisateur à rétrograder avant le nouvel admin : le fichier ne crée le nouvel utilisateur comme admin que tant qu’aucun admin n’existe, sinon comme non-admin, et l’installation reste sans admin.

!!! warning "Les permissions révoquées et les rétrogradations ne valent que pour les nouveaux jetons"
    Un jeton émis avant une révocation ou une rétrogradation conserve ses permissions (ou `admin(true)`) jusqu’à son expiration (`API_BISCUIT_TTL_SECONDS`) ou jusqu’à la rotation des clés Biscuit.

!!! danger "Ces autorisations d’écriture équivalent à des droits d’administrateur"
    Accorder l’une des autorisations suivantes revient à accorder un accès administratif complet. Le contenu qu’elles écrivent — configurations personnalisées, variables de service (par ex. `REVERSE_PROXY_URL`), plugins téléversés et paramètres globaux — est rendu **tel quel** en configuration brute NGINX / OpenResty Lua, exécutée sur les workers et le scheduler BunkerWeb. Un jeton qui en détient une peut donc exécuter du code arbitraire avec les droits du processus BunkerWeb. Les permissions d’écriture sur les instances sont équivalentes aux droits d’administrateur pour une autre raison : chaque appel à une instance enregistrée utilise le contournement administrateur `API_TOKEN`, et le scheduler transmet la configuration générée et le cache (clés privées TLS comprises) à chaque instance de la base de données ; enregistrer un seul endpoint permet donc de tout récupérer :

    - `instances`: `instances_create`, `instances_update`
    - `configs`: `config_create`, `config_update`, `config_delete` (and `POST /configs/upload`)
    - `services`: `service_create`, `service_update`, `service_convert`
    - `plugins`: `plugin_create`
    - `global_config`: `global_config_update`

    Traitez-les comme des droits d’administrateur : **ne les accordez jamais à un tiers auquel vous ne feriez pas confiance en tant qu’administrateur.** Réservez les droits de lecture (`*_read`, `service_export`, `cache_read`, …) aux jetons limités ou d’automatisation. L’attribution de l’une de ces permissions à un utilisateur non administrateur génère un avertissement dans les journaux de l’API.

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
    `config_update` est une permission capable d’exécuter du code (voir la note de danger ci-dessus) : cet utilisateur `ci` est donc aussi puissant qu’un administrateur pour écrire la configuration. N’émettez un tel jeton que pour une automatisation en laquelle vous avez entièrement confiance. Pour une intégration en lecture seule, retirez `config_update` et gardez uniquement les portées `*_read`.

## Limitation de débit

Activée par défaut avec deux chaînes : `API_RATE_LIMIT` (global, défaut `100r/m`) et `API_RATE_LIMIT_AUTH` (défaut `10r/m` ou `off`). Formats acceptés : notation style NGINX (`3r/s`, `40r/m`, `200r/h`) ou formes verbeuses (`100/minute`, `200 per 30 minutes`). Une requête portant des identifiants HTTP Basic est aussi comptée dans `API_RATE_LIMIT_AUTH`, sur n’importe quelle route, avec un seul budget par client. Configurez via :

- `API_RATE_LIMIT`, `API_RATE_LIMIT_AUTH`
- `API_RATE_LIMIT_ENABLED`, `API_RATE_LIMIT_HEADERS_ENABLED`
- `API_RATE_LIMIT_RULES` (string CSV/JSON/YAML ou chemin de fichier)
- `API_RATE_LIMIT_STRATEGY`, `API_RATE_LIMIT_KEY`, `API_RATE_LIMIT_EXEMPT_IPS`
- Stockage en mémoire ou Redis/Valkey avec `USE_REDIS=yes` plus réglages `REDIS_*` (Sentinel supporté).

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

| Setting                                     | Description                                                                     | Valeurs acceptées                                               | Défaut                   |
| ------------------------------------------- | ------------------------------------------------------------------------------- | --------------------------------------------------------------- | ------------------------ |
| `API_USERNAME`, `API_PASSWORD`              | Utilisateur admin initial                                                       | Chaînes ; mot de passe fort requis hors debug                   | unset                    |
| `OVERRIDE_API_CREDS`                        | Réappliquer les creds admin au démarrage                                        | `yes/no/on/off/true/false/0/1`                                  | `no`                     |
| `API_TOKEN`                                 | Bearer d’override admin                                                         | Chaîne opaque                                                   | unset                    |
| `API_ACL_BOOTSTRAP_FILE`                    | Chemin JSON pour utilisateurs/permissions                                       | Chemin ou `/var/lib/bunkerweb/api_acl_bootstrap.json` monté     | unset                    |
| `BISCUIT_PRIVATE_KEY`, `BISCUIT_PUBLIC_KEY` | Paire de clés Biscuit ; remplace les fichiers de clés si les deux sont définies | Les chaînes `ed25519-private/…` et `ed25519/…` d’une même paire | auto-générées/persistées |
| `API_BISCUIT_TTL_SECONDS`                   | Durée de vie du token ; `0/off` désactive                                       | Secondes entières ou `off/disabled`                             | `3600`                   |
| `CHECK_PRIVATE_IP`                          | Lier le Biscuit à l’IP cliente (hors privées)                                   | `yes/no/on/off/true/false/0/1`                                  | `yes`                    |

#### Liste blanche

| Setting                 | Description                           | Valeurs acceptées              | Défaut                 |
| ----------------------- | ------------------------------------- | ------------------------------ | ---------------------- |
| `API_WHITELIST_ENABLED` | Activer/désactiver le middleware d’IP | `yes/no/on/off/true/false/0/1` | `yes`                  |
| `API_WHITELIST_IPS`     | IPs/CIDR séparées par espace/virgule  | IPs/CIDR                       | Plages RFC1918 en code |

#### Limitation

| Setting                          | Description                                  | Valeurs acceptées                                         | Défaut         |
| -------------------------------- | -------------------------------------------- | --------------------------------------------------------- | -------------- |
| `API_RATE_LIMIT`                 | Limite globale (chaîne style NGINX)          | `3r/s`, `100/minute`, `500 per 30 minutes`                | `100r/m`       |
| `API_RATE_LIMIT_AUTH`            | Limite de `/auth` et des requêtes Basic (ou `off`)| idem ou `off/disabled/none/false/0`                       | `10r/m`        |
| `API_RATE_LIMIT_ENABLED`         | Activer le limiteur                          | `yes/no/on/off/true/false/0/1`                            | `yes`          |
| `API_RATE_LIMIT_HEADERS_ENABLED` | Injecter les headers de limite               | idem                                                      | `yes`          |
| `API_RATE_LIMIT_RULES`           | Règles par chemin (CSV/JSON/YAML ou fichier) | Chaîne ou chemin                                          | unset          |
| `API_RATE_LIMIT_STRATEGY`        | Algorithme                                   | `fixed-window`, `moving-window`, `sliding-window-counter` | `fixed-window` |
| `API_RATE_LIMIT_KEY`             | Sélectionneur de clé                         | `ip`, `header:<Name>`                                     | `ip`           |
| `API_RATE_LIMIT_EXEMPT_IPS`      | Exempter ces IPs/CIDR des limites            | Séparées par espace/virgule                               | unset          |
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

## Surface API (carte des capacités)

- **Core**
  - `GET /ping`, `GET /health` : vérifications de vivacité de l’API.
- **Auth**
  - `POST /auth` : émettre des Biscuit ; accepte Basic, formulaire, JSON ou Bearer override si `API_TOKEN` correspond.
- **Instances**
  - `GET /instances` : lister les instances avec metadata de création/dernière vue.
  - `POST /instances` : enregistrer une instance (hostname/port/server_name/method).
  - `GET/PATCH/DELETE /instances/{hostname}` : inspecter, mettre à jour les champs mutables ou supprimer les instances gérées par l’API.
  - `DELETE /instances` : suppression en masse des instances gérées par l’API ; celles hors API sont ignorées.
  - Limites : `name` et `server_name` sont limités à 256 caractères, et un `port` ou `https_port` hors de 1 à 65535 est refusé, les deux avec `422` sur `POST /instances` et `PATCH /instances/{hostname}`.
  - Santé/actions : `GET /instances/ping`, `GET /instances/{hostname}/ping`, `POST /instances/reload?test=yes|no`, `POST /instances/{hostname}/reload`, `POST /instances/stop`, `POST /instances/{hostname}/stop`.
- **Global settings**
  - `GET /global_settings` : par défaut uniquement les non-defaults ; ajoutez `full=true` pour tous les réglages, `methods=true` pour la provenance. Les réglages secrets (mots de passe, clés privées, jetons, identifiants dans les URL) sont masqués en `********` pour un appelant qui n'a pas le droit de les écrire.
  - `PATCH /global_settings` : upsert des globals détenus par l’API ; les clés read-only sont rejetées. Si une autre opération détient le verrou de configuration, l’API renvoie `409`. Aucun changement n’a été enregistré et la requête peut être renvoyée.
- **Services**
  - `GET /services` : lister les services (brouillons inclus par défaut).
  - `GET /services/{service}` : récupérer les non-defaults ou la config complète (`full=true`) ; `methods=true` inclut la provenance. Les réglages secrets sont masqués en `********` pour un appelant qui n'a pas le droit de les écrire, comme pour `GET /global_settings`.
  - `POST /services` : créer un service (draft ou online), définir des variables et mettre à jour `SERVER_NAME` de façon atomique. Si la configuration change entre sa lecture et son enregistrement, `POST`, `PATCH`, `DELETE` et `convert` sur `/services` font jusqu’à trois tentatives d’enregistrement avant de renvoyer `409`. Dans ce cas, aucun changement n’a été enregistré et la requête peut être renvoyée. Si MariaDB ou MySQL est sous forte charge, chacune des trois tentatives peut attendre la libération du verrou.
  - `PATCH /services/{service}` : renommer, mettre à jour les variables, basculer le draft. Un renommage déplace dans la même opération les configurations personnalisées, les paramètres par service et le cache des jobs vers le nouveau nom. Les permissions d'API limitées à l'ancien nom ne sont pas déplacées, et un service défini en dehors de l'API (environnement, autoconf, assistant) ne peut pas être renommé ici.
  - `DELETE /services/{service}` : supprimer le service et les clés dérivées de config.
  - `POST /services/{service}/convert?convert_to=online|draft` : bascule rapide draft/online.
  - Valeurs des paramètres : `PATCH /global_settings` et `POST /services` répondent `400`, et `PATCH /services/{service}` répond `422`, lorsqu’une valeur ne correspond pas à son paramètre. La réponse nomme la clé, pas la valeur. Seules les valeurs modifiées sont vérifiées : une valeur stockée renvoyée telle quelle n’est pas refusée. `API_HTTP_PORT` et `API_HTTPS_PORT` doivent être un port de 1 à 65535. Une écriture qui envoie `********` pour un réglage dont la valeur est masquée en lecture est refusée avec `400` sur les trois routes : envoyez la vraie valeur ou omettez la clé.
- **Custom configs**
  - `GET /configs` : lister les snippets (service par défaut `global`) ; `with_data=true` intègre le contenu imprimable.
  - `POST /configs`, `POST /configs/upload` : créer des snippets via JSON ou upload de fichier.
  - `GET /configs/{service}/{type}/{name}` : récupérer un snippet ; `with_data=true` pour le contenu.
  - `PATCH /configs/{service}/{type}/{name}`, `PATCH .../upload` : mettre à jour ou déplacer les snippets gérés par l’API. Un déplacement exige aussi `config_update` sur le service de destination (`global` compte comme un service) ; un corps JSON sans `service` conserve le service actuel.
  - `DELETE /configs` ou `DELETE /configs/{service}/{type}/{name}` : supprimer les snippets gérés par l’API ; ceux gérés par template sont ignorés.
  - Types supportés : `http`, `server_http`, `default_server_http`, `modsec`, `modsec_crs`, `stream`, `server_stream`, hooks CRS/plugin.
- **Bans**
  - `GET /bans` : agréger les bans actifs depuis les instances.
  - `POST /bans` ou `/bans/ban` : appliquer un ou plusieurs bans ; le payload peut être objet, tableau ou JSON sérialisé.
  - `POST /bans/unban` ou `DELETE /bans` : lever les bans globalement ou par service. Pour un ban CrowdSec (`kind: "crowdsec_lease"`), envoyez aussi `remove_crowdsec_decisions: true`, `confirmed: true` et `decision_keys` (les clés de l'aperçu `409`) pour supprimer les décisions CrowdSec qui en sont à l'origine ; l'appel exige `crowdsec_delete` sur chaque connexion concernée, répond `409` si la sélection a changé et `502` en cas de résultat partiel.
- **Plugins (UI)**
  - `GET /plugins` : lister les plugins ; `with_data=true` inclut les bytes packagés quand dispo.
  - `POST /plugins/upload` : installer des plugins UI depuis `.zip`, `.tar.gz`, `.tar.xz`.
  - `DELETE /plugins/{id}` : supprimer un plugin par ID.
- **Cache (artefacts de jobs)**
  - `GET /cache` : lister les fichiers de cache avec filtres (`service`, `plugin`, `job_name`) ; `with_data=true` intègre le contenu imprimable.
  - `GET /cache/{service}/{plugin}/{job}/{file}` : récupérer/télécharger un fichier de cache spécifique (`download=true`).
  - `DELETE /cache` ou `DELETE /cache/{service}/{plugin}/{job}/{file}` : supprimer des fichiers de cache. Le scheduler n’est notifié que pour un plugin dont une ligne a réellement été supprimée ; un `plugin` qui ne possède pas le job est refusé et rien n’est supprimé.
  - Entrées sensibles (nom stocké `secret` ou se terminant par `.secret`, plus quelques entrées du cœur contenant des clés privées ou des identifiants, comme les clés clientes mTLS vers l’upstream, l’archive de sauvegarde de failover, les identifiants DNS et l’archive de certificats de Let's Encrypt, l’archive ACME de PRO et la paire de clés de l’exportateur Prometheus de PRO) : `GET /cache/{service}/{plugin}/{job}/{file}` renvoie `403` et `GET /cache?with_data=true` omet `data` et `printable` (les métadonnées restent), sauf si l’appelant utilise HTTP Basic comme administrateur de l’API ou l’`API_TOKEN`. Un jeton Biscuit est refusé même s’il a été émis pour un administrateur. Le `403` est aussi renvoyé pour un nom sensible qui n’existe pas. `DELETE` est inchangé et exige toujours `cache_delete`. Voir [Entrées sensibles du cache des jobs](plugins.md#entrees-sensibles-du-cache-des-jobs).
- **Jobs**
  - `GET /jobs` : lister jobs, plannings et résumés de cache.
  - `POST /jobs/run` : marquer des plugins comme modifiés pour déclencher les jobs associés.

## Comportement opérationnel

- Réponses d’erreur normalisées en `{"status": "error", "message": "..."}` avec les codes HTTP adéquats.
- Les écritures sont persistées en base partagée ; les instances consomment les changements via sync scheduler ou après un reload.
- `API_ROOT_PATH` doit correspondre au chemin reverse proxy pour que `/docs` et les liens fonctionnent.
- Le démarrage échoue s’il n’existe aucun chemin d’auth (pas de clés Biscuit, pas d’admin, pas de `API_TOKEN`) ; les erreurs sont loggées dans `/var/tmp/bunkerweb/api.error`.
