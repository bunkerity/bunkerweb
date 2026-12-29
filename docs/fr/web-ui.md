# Interface Web

## Rôle de l’Interface Web

L’interface Web est le plan de contrôle visuel de BunkerWeb. Elle gère services, paramètres globaux, bannissements, plugins, tâches, cache, journaux et mises à niveau sans passer par la CLI. Elle s’appuie sur Flask + Gunicorn et se place généralement derrière un reverse proxy BunkerWeb.

!!! warning "Gardez-la derrière BunkerWeb"
    L’UI peut modifier la configuration, lancer des tâches et déployer des snippets personnalisés. Placez-la sur un réseau de confiance, faites-la transiter par BunkerWeb et protégez-la par des identifiants forts et du 2FA.

!!! info "En bref"
    - Écoute par défaut : `0.0.0.0:7000` en conteneur, `127.0.0.1:7000` en paquet (changez via `UI_LISTEN_ADDR`/`UI_LISTEN_PORT`)
    - Reverse proxy : respecte `X-Forwarded-*` via `UI_FORWARDED_ALLOW_IPS` ; réglez `PROXY_NUMBERS` si plusieurs proxies empilent les en-têtes
    - Auth : compte admin local (politique de mot de passe imposée), rôles optionnels, 2FA TOTP chiffré par `TOTP_ENCRYPTION_KEYS`
    - Sessions : signées par `FLASK_SECRET`, durée 12 h par défaut, liées à l’IP et au User-Agent ; `ALWAYS_REMEMBER` contrôle les cookies persistants
    - Journaux : `/var/log/bunkerweb/ui.log` (+ access log si capturé), UID/GID 101 dans le conteneur
    - Santé : `GET /healthcheck` optionnel avec `ENABLE_HEALTHCHECK=yes`
    - Dépendances : partage la base BunkerWeb et dialogue avec l’API pour recharger, bannir ou interroger les instances

## Checklist sécurité

- Placez l’UI derrière BunkerWeb sur un réseau interne ; choisissez un `REVERSE_PROXY_URL` difficile à deviner et limitez les IP sources.
- Définissez des `ADMIN_USERNAME` / `ADMIN_PASSWORD` solides ; activez `OVERRIDE_ADMIN_CREDS=yes` uniquement si vous voulez vraiment les réinitialiser.
- Activez le TOTP sur les comptes admin et gardez les codes de récupération en sécurité. Les clés de chiffrement sont générées au premier démarrage : `TOTP_ENCRYPTION_KEYS` ne sert que si vous ne pouvez pas persister le volume de l’UI.
- Utilisez le TLS (terminé sur BunkerWeb ou via `UI_SSL_ENABLED=yes` avec chemins cert/clé) ; définissez `UI_FORWARDED_ALLOW_IPS` sur vos proxies de confiance.
- Persistez les secrets : en conteneur, montez un volume sur `/data` (`/var/lib/bunkerweb` est un lien symbolique vers `/data/lib` dans les images) pour conserver `FLASK_SECRET`, les clés Biscuit et les clés de chiffrement TOTP. Sans ce volume, recréer le conteneur de l’UI efface toutes les inscriptions 2FA.
- Gardez `CHECK_PRIVATE_IP=yes` (par défaut) pour lier les sessions à l’IP ; laissez `ALWAYS_REMEMBER=no` sauf besoin explicite de cookies longue durée.
- Assurez-vous que `/var/log/bunkerweb` est lisible par l’UID/GID 101 (ou l’UID mappé en rootless) pour que l’UI puisse lire les journaux.

## Mise en route

L’UI attend que le scheduler/l’API BunkerWeb/le redis/la base soient accessibles.

=== "Démarrage rapide (assistant)"

    Utilisez les images publiées et le layout du [guide de démarrage rapide](quickstart-guide.md#__tabbed_1_3) pour monter la stack, puis terminez la configuration dans le navigateur.

    Ouvrez le nom d’hôte du scheduler (par ex. `https://www.example.com/changeme`) et lancez l’assistant `/setup` pour configurer l’UI, le scheduler et l’instance.

    Tant qu'aucun administrateur n'existe, toute personne qui atteint `/setup` peut créer ce compte : voir [comment protéger l'assistant de configuration](quickstart-guide.md#protect-the-setup-wizard).

=== "Avancé (variables pré-semées)"

    Contournez l’assistant en renseignant identifiants et réseau dès le départ ; exemple Compose avec sidecar syslog :

    ```yaml
    x-service-env: &service-env
      # On ancre les variables d'environnement pour éviter les doublons
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Pensez à définir un mot de passe plus robuste pour la base de données
      LOG_TYPES: "stderr syslog" # Journaux de service des composants de support
      LOG_SYSLOG_ADDRESS: "udp://bw-syslog:514"

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # QUIC
        environment:
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
          # Jeton d'API optionnel pour sécuriser l'accès à l'API
          API_TOKEN: "" # Vérifiez qu'il correspond à celui défini dans le scheduler
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *service-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Pensez à définir le bon nom d'instance
          SERVER_NAME: "www.example.com"
          MULTISITE: "yes"
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
          # Jeton d'API optionnel pour sécuriser l'accès à l'API
          API_TOKEN: "" # Vérifiez qu'il correspond à celui défini dans le service bunkerweb
          ACCESS_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb_access"
          ERROR_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb"
          DISABLE_DEFAULT_SERVER: "yes"
          www.example.com_USE_TEMPLATE: "ui"
          www.example.com_USE_REVERSE_PROXY: "yes"
          www.example.com_REVERSE_PROXY_URL: "/changeme" # Remplacez-la par une URI difficile à deviner
          www.example.com_REVERSE_PROXY_HOST: "http://bw-ui:7000"
        volumes:
          - bw-storage:/data # Sert à conserver le cache et d'autres données comme les sauvegardes
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.6.21-rc1
        environment:
          <<: *service-env
          ADMIN_USERNAME: "admin"
          ADMIN_PASSWORD: "Str0ng&P@ss!" # Pensez à définir un mot de passe plus robuste pour l'utilisateur admin
          # TOTP_ENCRYPTION_KEYS: "changeme" # Optionnel : générée dans le volume bw-ui-data si absente ; une clé fait 43 caractères
          UI_FORWARDED_ALLOW_IPS: "10.20.30.0/24"
        volumes:
          - bw-logs:/var/log/bunkerweb # Volume utilisé pour stocker les journaux
          - bw-ui-data:/data # Sert à conserver les secrets de l'interface web (secret Flask, clés de chiffrement TOTP, clés Biscuit)
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-db:
        image: mariadb:11
        # On fixe la taille maximale des paquets pour éviter les problèmes avec les requêtes volumineuses
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Pensez à définir un mot de passe plus robuste pour la base de données
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      bw-syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # Lier les ports bas
          - NET_BROADCAST  # Envoyer des broadcasts
          - NET_RAW  # Utiliser des sockets bruts
          - DAC_READ_SEARCH  # Lire des fichiers en contournant les permissions
          - DAC_OVERRIDE  # Outrepasser les permissions des fichiers
          - CHOWN  # Changer le propriétaire
          - SYSLOG  # Écrire dans les journaux système
        volumes:
          - bw-logs:/var/log/bunkerweb # Volume utilisé pour stocker les journaux
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # Fichier de configuration de syslog-ng
        restart: "unless-stopped"
        networks:
          - bw-universe

    volumes:
      bw-data:
      bw-storage:
      bw-logs:
      bw-ui-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Docker autoconf"

    Ajoutez `bunkerweb-autoconf` et appliquez des labels sur le conteneur UI au lieu d’un `BUNKERWEB_INSTANCES` explicite. Le scheduler reverse-proxie toujours l’UI via le template `ui` et un `REVERSE_PROXY_URL` secret.

=== "Linux"

    Le paquet installe un service systemd `bunkerweb-ui`. Il est activé automatiquement via l’easy-install (l’assistant démarre aussi par défaut). Pour ajuster ou reconfigurer, éditez `/etc/bunkerweb/ui.env`, puis :

    ```bash
    sudo systemctl enable --now bunkerweb-ui
    sudo systemctl restart bunkerweb-ui  # après modifications
    ```

    Placez-le derrière BunkerWeb (template `ui`, `REVERSE_PROXY_URL=/changeme`, upstream `http://127.0.0.1:7000`). Montez `/var/lib/bunkerweb` et `/var/log/bunkerweb` pour persister secrets et journaux.

### Spécificités Linux vs Docker

- Liens par défaut : images Docker sur `0.0.0.0:7000` ; paquets Linux sur `127.0.0.1:7000`. Changez via `UI_LISTEN_ADDR` / `UI_LISTEN_PORT`.
- En-têtes proxy : `UI_FORWARDED_ALLOW_IPS` vaut `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` par défaut ; `UI_PROXY_ALLOW_IPS` reprend par défaut la valeur de `FORWARDED_ALLOW_IPS`. En Linux, réglez-les sur vos IP de proxy pour un durcissement immédiat.
- Secrets et état : `/var/lib/bunkerweb` contient `FLASK_SECRET`, les clés Biscuit et les clés de chiffrement TOTP. En conteneur, ce chemin est un lien symbolique vers `/data/lib` : montez donc un volume sur `/data` ; sur Linux, le répertoire est géré par les scripts du paquet.
- Journaux : `/var/log/bunkerweb` doit être lisible par l’UID/GID 101 (ou l’UID mappé en rootless). Les paquets créent le chemin ; les conteneurs requièrent un volume avec les bons droits.
- Comportement de l’assistant : l’easy-install Linux démarre automatiquement l’UI et l’assistant ; en Docker, on accède à l’assistant via l’URL reverse-proxifiée sauf si vous pré-semez les variables d’environnement.

## Authentification et sessions

- Compte admin : créé via l’assistant ou via `ADMIN_USERNAME` / `ADMIN_PASSWORD`. Mot de passe requis : minuscule, majuscule, chiffre, caractère spécial. `OVERRIDE_ADMIN_CREDS=yes` force le réensemencement même si un compte existe.
- Limite de longueur du mot de passe : bcrypt n'utilise que les **72 premiers octets** d'un secret ; les mots de passe sont donc limités à 72 octets partout où ils sont définis (assistant de configuration, page de profil, `ADMIN_PASSWORD` / `API_PASSWORD`). Une valeur plus longue est rejetée avec une erreur ou un journal explicite au lieu d'être tronquée silencieusement. Notez que les caractères non ASCII (accents, emoji) consomment plusieurs octets chacun ; une phrase secrète de "72 caractères" composée de tels caractères peut donc dépasser la limite. Les valeurs bcrypt pré-hachées sont exemptées (le hash encode déjà cette limite).
- Rôles : `admin`, `writer` et `reader` sont créés automatiquement ; les comptes sont stockés en base. L'interface open source n'autorise que sur la lecture et l'écriture, donc `admin` et `writer` ont les mêmes capacités et `reader` est le seul rôle restreint. Un `reader` voit `[REDACTED]` à la place des valeurs des réglages secrets sur les pages de réglages et dans l’export du service. Une séparation plus fine, notamment pour limiter qui peut gérer les utilisateurs et les réglages de sécurité, arrive avec le plugin PRO `user_manager`, documenté dans les [utilisations avancées](advanced.md#user-manager-pro).
- Secrets : `FLASK_SECRET` est enregistré dans `/var/lib/bunkerweb/.flask_secret` ; les clés Biscuit sont à côté. Comme pour l’API, une paire `BISCUIT_PUBLIC_KEY` / `BISCUIT_PRIVATE_KEY` de l’environnement remplace les fichiers de clés : définir les deux est la façon de faire une rotation. N’en définir qu’une, ou deux clés qui ne correspondent pas, arrête le démarrage avec une erreur. Sans aucune des deux, les fichiers de clés existants continuent d’être utilisés.
- 2FA : les secrets TOTP sont stockés en base, chiffrés avec des clés conservées dans `/var/lib/bunkerweb/.totp_encryption_keys.json`. L’UI les génère au premier démarrage : rien n’est requis tant que ce fichier est persisté. Définissez `TOTP_ENCRYPTION_KEYS` (clés séparées par des espaces ou map JSON) pour fournir les vôtres ; chaque clé doit alors faire exactement **43 caractères**, toute autre valeur est écartée avec un avertissement `Invalid TOTP secret for key` et remplacée par une clé aléatoire. Générer une clé :

    ```bash
    python3 -c "from passlib import totp; print(totp.generate_secret())"
    ```

    Les codes de récupération sont affichés une seule fois dans l’UI ; perdre les clés de chiffrement rend les secrets TOTP stockés illisibles (voir l’avertissement ci-dessous pour retrouver l’accès).
- Sessions : durée d’inactivité par défaut 12 h (`SESSION_LIFETIME_HOURS`), rafraîchie à chaque requête. Un plafond absolu est imposé par `SESSION_ABSOLUTE_HOURS` (par défaut `168` = 7 jours) — au-delà, les utilisateurs sont déconnectés quelle que soit leur activité. Rotation optionnelle de l’identifiant de session (`SESSION_ROLLING_HOURS`, par défaut `0` = désactivée) régénère le SID à cet intervalle. Sessions liées à l’IP et au User-Agent ; `CHECK_PRIVATE_IP=no` relâche le contrôle d’IP pour les plages privées uniquement. `ALWAYS_REMEMBER=yes` force les cookies persistants.
- Stockage des sessions : les sessions vivent dans Redis quand `USE_REDIS=yes`, sinon dans un cache local sous `/var/lib/bunkerweb`. Un Redis qui cesse de répondre, ou qui refuse les écritures parce qu'il a atteint `maxmemory`, ne casse plus l'interface : les sessions concernées basculent sur ce cache local, lu avant Redis afin qu'une modification ou une suppression jamais parvenue à Redis ne soit pas masquée par l'ancienne copie que Redis détient encore, et sont réconciliées vers Redis dès qu'il répond de nouveau. Une déconnexion ou une rotation de l'identifiant de session pendant l'indisponibilité n'est pas non plus annulée par la reprise, même si la session elle-même n'a pas pu être lue pendant que Redis était indisponible. Chaque révocation est enregistrée dans les deux stockages afin de s'appliquer dans les deux cas. Une éviction n'est pas couverte, Redis signalant un succès et cessant simplement de détenir la clé, donc dimensionnez `maxmemory` pour les clés que vous conservez. Quand Redis refuse une mise à jour, la session concernée passe au stockage local et la copie que Redis détenait encore est supprimée immédiatement, afin que la modification ne soit pas masquée par l'ancienne version et qu'un parcours en plusieurs étapes comme la 2FA ne boucle pas sur son état antérieur. Ce cache local est propre à chaque hôte, ce qui compte si vous exécutez plusieurs réplicas de l'interface : les autres réplicas cessent de voir une session passée dans le cache local d'un réplica tant que ce réplica ne l'a pas réconciliée vers Redis, une révocation émise pendant une indisponibilité de Redis n'est appliquée que par le réplica qui l'a émise, et un réplica qui sert déjà une session depuis son propre cache local peut continuer à le faire jusqu'à `SESSION_LIFETIME_HOURS` après qu'un autre réplica a supprimé cette session via Redis. `UI_USE_REDIS=no` retire l'interface de Redis à elle seule, contrairement au `USE_REDIS` global qui cesse aussi de partager les bannissements et les rapports entre instances.
- TLS Redis : l’UI lit les réglages globaux `REDIS_SSL` et `REDIS_SSL_VERIFY`, comme le WAF, pour toutes ses connexions TLS vers Redis. `REDIS_SSL_VERIFY` vaut `no` par défaut. Pour vérifier un Redis ou un Sentinel derrière une CA privée, définissez `REDIS_SSL_VERIFY=yes` et faites en sorte que l’UI fasse confiance à la CA émettrice.
- Limitation des connexions : les échecs de connexion (mot de passe, code TOTP ou code de récupération incorrect) sont comptés par IP cliente et par nom d'utilisateur dans la base de données, donc chaque worker et chaque réplique de l'UI partage le compte. `LOGIN_MAX_ATTEMPTS` échecs (défaut `5`) en `LOGIN_WINDOW_MINUTES` minutes (défaut `15`) verrouillent cette IP, ou ce nom d'utilisateur, jusqu'à `LOGIN_LOCKOUT_MINUTES` minutes (défaut `15`) après son dernier échec. Une tentative verrouillée reçoit un `429` avec le message générique d'identifiants invalides et le délai d'attente, sans vérifier le mot de passe. Une connexion complète efface le compte de ce nom d'utilisateur. Les noms inconnus sont comptés aussi : un verrouillage ne révèle donc jamais si un compte existe, mais n'importe qui peut verrouiller un nom connu en échouant dessus. L'IP cliente est celle déduite de `X-Forwarded-*` via `PROXY_NUMBERS` : si les utilisateurs accèdent à l'UI directement, sans proxy devant, réglez `PROXY_NUMBERS=0`, sinon un client peut falsifier son IP et seule la limite par nom d'utilisateur tient. `LOGIN_THROTTLE=no` désactive la limitation. Sur une base en lecture seule, les échecs ne peuvent pas être enregistrés : aucun nouveau verrouillage n'apparaît.
- Pensez à régler `PROXY_NUMBERS` si plusieurs proxies ajoutent des `X-Forwarded-*`.

!!! warning "Le 2FA disparaît après une recréation du conteneur"
    Les secrets TOTP sont stockés chiffrés en base, et les clés qui permettent de les déchiffrer vivent **sur le disque**, pas en base. À chaque démarrage, l’UI prend la première source disponible : `/var/lib/bunkerweb/.totp_encryption_keys.json`, puis `TOTP_ENCRYPTION_KEYS` (alias `TOTP_SECRETS`). Si aucune n’est définie, elle génère un nouveau jeu aléatoire : les secrets stockés ne sont plus déchiffrables, l’inscription de l’admin est supprimée de la base et chaque utilisateur doit se réinscrire.

    Redémarrer un conteneur est sans risque. Ce qui perd les clés, c’est la perte du système de fichiers du conteneur : `docker compose down` puis `up`, une recréation après un changement d’image ou d’environnement, `docker rm`, ou un nouveau pod. Monter un volume persistant sur `/data` dans le conteneur `bw-ui` suffit, et tous les exemples de cette page le font : les clés sont générées au premier démarrage et conservées dans `/data/lib`, ce qui rend `TOTP_ENCRYPTION_KEYS` optionnel.

    Ne définissez la variable vous-même que si ce volume ne peut pas être persisté, ou pour maîtriser la rotation. Dans ce cas, attention à la longueur : un espace réservé comme `changeme` n’est **pas** une clé valide — les clés font 43 caractères, comme celles produites par `generate_secret()` de `passlib`. Une valeur invalide est écartée et remplacée par une clé aléatoire ; contrairement à une variable absente, elle ne supprime pas l’inscription de l’admin, mais les secrets stockés restent illisibles et les codes TOTP sont refusés tant que les clés d’origine ne sont pas revenues. Restaurez-les si vous les avez encore. Sinon, connectez-vous avec un code de récupération. Dans le profil, renouvelez les codes de récupération avec votre mot de passe actuel (aucun code n’est demandé), désactivez la double authentification avec le mot de passe et un code neuf, puis inscrivez-vous de nouveau. Une [réinitialisation manuelle](troubleshooting.md#web-ui) n’est nécessaire que si vous ne pouvez ni restaurer les clés ni vous connecter. La rotation est possible via une map JSON : gardez les anciennes clés à côté de la nouvelle et les inscriptions existantes restent valides.

!!! tip "Mot de passe administrateur pré-haché"
    `ADMIN_PASSWORD` accepte un **hash bcrypt** (`$2a$`/`$2b$`/`$2y$`) et le stocke tel quel : le texte en clair ne reste pas dans vos fichiers d’environnement ni secrets. La politique de robustesse est ignorée (vous êtes responsable du mot de passe source), mais un facteur de coût inférieur à `10` est **rejeté** ; `10`–`11` émet un avertissement (`12`+ recommandé). Uniquement en création par environnement et `OVERRIDE_ADMIN_CREDS` ; l’assistant et le profil exigent toujours du texte en clair.

    Générer un hash :

    ```bash
    python3 -c "import bcrypt; print(bcrypt.hashpw(b'Str0ng&P@ss!', bcrypt.gensalt(rounds=13)).decode())"
    ```

!!! warning "Un hash incorrect vous verrouille"
    N’utilisez un hash que si vous connaissez son texte en clair. Un hash valide mais incorrect à la première création est irréversible et un redémarrage ne le corrige pas. Récupérez avec un `ADMIN_PASSWORD` différent et `OVERRIDE_ADMIN_CREDS=yes`.

## Sources de configuration et priorité

1. Variables d’environnement (y compris `environment:` Docker/Compose)
2. Secrets dans `/run/secrets/<VAR>` (Docker)
3. Fichier env `/etc/bunkerweb/ui.env` (paquets Linux)
4. Valeurs par défaut intégrées

## Brouillons dans l'éditeur RAW

L'éditeur RAW d'un service ou des paramètres globaux peut conserver un paramètre en **brouillon** : la valeur est enregistrée mais pas appliquée, et la valeur effective reste la valeur héritée (globale) ou par défaut. Placez le curseur au début d'une ligne `KEY=value` et appuyez sur `#` pour basculer l'état de brouillon, ou sur `Retour arrière` sur une ligne en brouillon pour l'activer, puis enregistrez. Les lignes en brouillon sont surlignées et conservent leur valeur d'un enregistrement à l'autre, ce qui permet de préparer une modification et de l'activer plus tard en un seul enregistrement. Un paramètre non modifiable depuis l'interface (géré par autoconf, ou une valeur par défaut de plugin non surchargeable) ne peut pas changer d'état de brouillon.

## Référence de configuration

### Runtime et fuseau

| Paramètre | Description                                       | Valeurs acceptées                  | Défaut                                |
| --------- | ------------------------------------------------- | ---------------------------------- | ------------------------------------- |
| `TZ`      | Fuseau pour les journaux UI et actions planifiées | Nom TZ (ex. `UTC`, `Europe/Paris`) | non défini (UTC conteneur en général) |

### Écoute et TLS

| Paramètre                           | Description                                  | Valeurs acceptées                    | Défaut                                                |
| ----------------------------------- | -------------------------------------------- | ------------------------------------ | ----------------------------------------------------- |
| `UI_LISTEN_ADDR`                    | Adresse d’écoute de l’UI                     | IP ou hostname                       | `0.0.0.0` (Docker) / `127.0.0.1` (paquet)             |
| `UI_LISTEN_PORT`                    | Port d’écoute de l’UI                        | Entier                               | `7000`                                                |
| `LISTEN_ADDR`, `LISTEN_PORT`        | Substituts si les variables UI manquent      | IP/hostname, entier                  | `0.0.0.0`, `7000`                                     |
| `UI_SSL_ENABLED`                    | Activer le TLS dans le conteneur UI          | `yes` ou `no`                        | `no`                                                  |
| `UI_SSL_CERTFILE`, `UI_SSL_KEYFILE` | Chemins cert/clé PEM si TLS activé           | Chemins de fichier                   | non définis                                           |
| `UI_SSL_CA_CERTS`                   | CA/chaîne optionnelle                        | Chemin de fichier                    | non défini                                            |
| `UI_FORWARDED_ALLOW_IPS`            | Proxies de confiance pour `X-Forwarded-*`    | IP/CIDR séparés par espaces/virgules | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `UI_PROXY_ALLOW_IPS`                | Proxies de confiance pour le protocole PROXY | IP/CIDR séparés par espaces/virgules | `FORWARDED_ALLOW_IPS`                                 |

### Auth, sessions et cookies

| Paramètre                                   | Description                                                                                                              | Valeurs acceptées                                               | Défaut                    |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------- | ------------------------- |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD`          | Initialiser le compte admin (politique de mot de passe ; `ADMIN_PASSWORD` accepte aussi un hash bcrypt, stocké tel quel) | Chaînes / hash bcrypt                                           | non définis               |
| `OVERRIDE_ADMIN_CREDS`                      | Forcer la mise à jour des identifiants admin depuis l’env                                                                | `yes` ou `no`                                                   | `no`                      |
| `FLASK_SECRET`                              | Secret de signature de session (persisté dans `/var/lib/bunkerweb/.flask_secret`)                                        | Chaîne hex/base64/opacité                                       | généré automatiquement    |
| `TOTP_ENCRYPTION_KEYS` (`TOTP_SECRETS`)     | Clés de chiffrement TOTP (espaces ou map JSON)                                                                           | Chaînes / JSON                                                  | générées si absent        |
| `BISCUIT_PUBLIC_KEY`, `BISCUIT_PRIVATE_KEY` | Paire de clés Biscuit facultative pour les tokens UI ; si les deux sont définies, elles remplacent les fichiers de clés| Les chaînes `ed25519-private/…` et `ed25519/…` d’une même paire | auto-générées et stockées |
| `SESSION_LIFETIME_HOURS`                    | Durée d’inactivité de session (TTL glissante, rafraîchie à chaque requête)                                               | Nombre (heures)                                                 | `12`                      |
| `SESSION_ABSOLUTE_HOURS`                    | Plafond absolu de session indépendant de l’activité                                                                      | Nombre (heures)                                                 | `168`                     |
| `SESSION_ROLLING_HOURS`                     | Intervalle de rotation du SID (`0` désactive la rotation)                                                                | Nombre (heures)                                                 | `0`                       |
| `ALWAYS_REMEMBER`                           | Toujours activer le cookie “remember me”                                                                                 | `yes` ou `no`                                                   | `no`                      |
| `CHECK_PRIVATE_IP`                          | Lier la session à l’IP (relâchement sur plages privées si `no`)                                                          | `yes` ou `no`                                                   | `yes`                     |
| `PROXY_NUMBERS`                             | Nombre de sauts proxy à faire confiance pour `X-Forwarded-*`                                                             | Entier                                                          | `1`                       |
| `LOGIN_THROTTLE`                            | Compter les échecs de connexion et verrouiller une IP ou un nom d'utilisateur qui échoue trop                            | `yes` ou `no`                                                   | `yes`                     |
| `LOGIN_MAX_ATTEMPTS`                        | Échecs dans la fenêtre qui verrouillent une IP ou un nom d'utilisateur                                                   | Entier                                                          | `5`                       |
| `LOGIN_WINDOW_MINUTES`                      | Fenêtre dans laquelle les échecs sont comptés                                                                            | Entier (minutes)                                                | `15`                      |
| `LOGIN_LOCKOUT_MINUTES`                     | Durée du verrouillage, comptée depuis le dernier échec                                                                   | Entier (minutes)                                                | `15`                      |
| `UI_USE_REDIS`                              | Retire l'interface web de Redis sans toucher au `USE_REDIS` global                                                       | `yes` ou `no`                                                   | `yes`                     |

### Journalisation

| Paramètre                       | Description                                                   | Valeurs acceptées                               | Défaut                                         |
| ------------------------------- | ------------------------------------------------------------- | ----------------------------------------------- | ---------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Niveau de log de base / override                              | `debug`, `info`, `warning`, `error`, `critical` | `info`                                         |
| `LOG_TYPES`                     | Destinations                                                  | `stderr`/`file`/`syslog` séparés par espaces    | `stderr`                                       |
| `LOG_FILE_PATH`                 | Chemin pour les logs fichier (`file` ou `CAPTURE_OUTPUT=yes`) | Chemin de fichier                               | `/var/log/bunkerweb/ui.log` si fichier/capture |
| `CAPTURE_OUTPUT`                | Envoyer stdout/stderr Gunicorn vers les handlers              | `yes` ou `no`                                   | `no`                                           |
| `LOG_SYSLOG_ADDRESS`            | Cible syslog (`udp://host:514`, `tcp://host:514`, socket)     | Host:port / URL / socket                        | non défini                                     |
| `LOG_SYSLOG_TAG`                | Tag/ident syslog                                              | Chaîne                                          | `bw-ui`                                        |

### Divers runtime

| Paramètre                       | Description                                                          | Valeurs acceptées                           | Défaut                                                |
| ------------------------------- | -------------------------------------------------------------------- | ------------------------------------------- | ----------------------------------------------------- |
| `MAX_WORKERS`, `MAX_THREADS`    | Workers/threads Gunicorn                                             | Entier                                      | `cpu_count()-1` (min 1), `workers*2`                  |
| `MAX_REQUESTS`                  | Requêtes avant recyclage du worker Gunicorn (évite la fuite mémoire) | Entier                                      | `200`                                                 |
| `UI_MAX_REQUESTS`               | Idem, pour l'interface web seule (prioritaire sur `MAX_REQUESTS`)    | Entier                                      | `200`                                                 |
| `UI_LIMIT_REQUEST_FIELD_SIZE` | Taille maximale en octets d’un champ d’en-tête de requête HTTP (analyseur Gunicorn) | Entier | `32768` |
| `ENABLE_HEALTHCHECK`            | Exposer `GET /healthcheck`                                           | `yes` ou `no`                               | `no`                                                  |
| `FORWARDED_ALLOW_IPS`           | Alias pour la liste des proxies                                      | IP/CIDR                                     | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `PROXY_ALLOW_IPS`               | Alias pour la liste PROXY                                            | IP/CIDR                                     | `FORWARDED_ALLOW_IPS`                                 |
| `DISABLE_CONFIGURATION_TESTING` | Sauter les reloads de test lors des push config                      | `yes` ou `no`                               | `no`                                                  |
| `IGNORE_REGEX_CHECK`            | Ignorer la validation regex des paramètres                           | `yes` ou `no`                               | `no`                                                  |
| `MAX_CONTENT_LENGTH`            | Taille maximale d'upload (Flask `MAX_CONTENT_LENGTH`)                | Taille avec unité (`50M`, `1G`, `52428800`) | `50MB`                                                |

## Accès aux journaux

L’UI lit les journaux NGINX/services depuis `/var/log/bunkerweb`. Alimentez ce répertoire via un démon syslog ou un volume :

- L’UID/GID du conteneur est 101. Sur l’hôte, rendez les fichiers lisibles : `chown root:101 bw-logs && chmod 770 bw-logs` (adaptez en rootless).
- Envoyez les access/error logs BunkerWeb via `ACCESS_LOG` / `ERROR_LOG` vers le sidecar syslog ; envoyez les logs des composants avec `LOG_TYPES=syslog`.

Exemple `syslog-ng.conf` pour écrire des journaux par programme :

```conf
@version: 4.10

# Source pour recevoir les journaux des conteneurs Docker
source s_net {
  udp(
    ip("0.0.0.0")
  );
};

# Modèle pour formater les messages de journal
template t_imp {
  template("$MSG\n");
  template_escape(no);
};

# Destination pour écrire les journaux dans des fichiers nommés dynamiquement
destination d_dyna_file {
  file(
    "/var/log/bunkerweb/${PROGRAM}.log"
    template(t_imp)
    owner("101")
    group("101")
    dir_owner("root")
    dir_group("101")
    perm(0440)
    dir_perm(0770)
    create_dirs(yes)
    logrotate(
      enable(yes),
      size(100MB),
      rotations(7)
    )
  );
};

# Chemin de journalisation vers les fichiers nommés dynamiquement
log {
  source(s_net);
  destination(d_dyna_file);
};
```

## Capacités

- Tableau de bord pour requêtes, bannissements, cache et tâches ; redémarrage/rechargement d’instances.
- Création/mise à jour/suppression de services et paramètres globaux avec validation sur les schémas de plugins.
- Téléversement et gestion de configs personnalisées (NGINX/ModSecurity) et de plugins (externes ou PRO).
- Rechercher des rapports et inspecter les artefacts du cache. À partir de la version 1.6.19, seuls les super-administrateurs peuvent consulter, suivre en direct ou télécharger les journaux.
- Gestion des utilisateurs UI, rôles, sessions et TOTP avec codes de récupération.
- Mise à niveau vers BunkerWeb PRO et visualisation du statut de licence via la page dédiée.

## Mise à niveau vers PRO {#upgrade-to-pro}

!!! tip "Essai gratuit BunkerWeb PRO"
    Essayez gratuitement BunkerWeb PRO pendant 30 jours depuis le [Panel BunkerWeb](https://panel.bunkerweb.io/store/bunkerweb-pro?language=french&utm_campaign=self&utm_source=doc) : commandez une offre, puis gardez **Free 30 Days Trial** comme mode de paiement lors de la commande ([guide pas à pas](index.md#pro-version)).

Collez votre clé PRO dans la page **PRO** de l’UI (ou pré-renseignez `PRO_LICENSE_KEY` pour l’assistant). Les mises à niveau sont téléchargées en arrière-plan par le scheduler ; vérifiez l’UI pour l’expiration et les limites de services une fois appliquées.

<figure markdown>
  ![PRO upgrade](assets/img/ui-pro.png){ align=center, width="700" }
  <figcaption>Informations de licence PRO</figcaption>
</figure>

## Traductions (i18n)

L’interface Web est disponible en plusieurs langues grâce aux contributions de la communauté. Les traductions sont stockées dans des fichiers JSON par langue (par exemple `en.json`, `fr.json`, …). Pour chaque langue, l’origine de la traduction est clairement documentée (manuelle ou générée par IA), ainsi que son statut de relecture.

### Langues disponibles et contributeurs

| Langue                 | Locale | Créée par                     | Relue par                |
| ---------------------- | ------ | ----------------------------- | ------------------------ |
| Arabe                  | `ar`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Bengali                | `bn`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Breton                 | `br`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Allemand               | `de`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Anglais                | `en`   | Manuel (@TheophileDiot)       | Manuel (@TheophileDiot)  |
| Espagnol               | `es`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Français               | `fr`   | Manuel (@TheophileDiot)       | Manuel (@TheophileDiot)  |
| Hindi                  | `hi`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Italien                | `it`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Coréen                 | `ko`   | Manuel (@rayshoo)             | Manuel (@rayshoo)        |
| Polonais               | `pl`   | Manuel (@tomkolp) via Weblate | Manuel (@tomkolp)        |
| Portugais              | `pt`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Russe                  | `ru`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Turc                   | `tr`   | Manuel (@wiseweb-works)       | Manuel (@wiseweb-works)  |
| Chinois (Traditionnel) | `tw`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Ourdou                 | `ur`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |
| Chinois (Simplifié)    | `zh`   | IA (Google:Gemini-2.5-pro)    | IA (Google:Gemini-3-pro) |

> 💡 Certaines traductions peuvent être partielles. Une relecture manuelle est fortement recommandée, en particulier pour les éléments critiques de l’interface.

### Comment contribuer

Les contributions aux traductions suivent le workflow de contribution standard de BunkerWeb :

1. **Créer ou mettre à jour le fichier de traduction**
   - Copier `src/ui/app/static/locales/en.json` et le renommer avec le code de la langue cible (par exemple `de.json`).
   - Traduire **uniquement les valeurs** ; les clés ne doivent pas être modifiées.

2. **Enregistrer la langue**
   - Ajouter ou mettre à jour l’entrée correspondante dans `src/ui/app/lang_config.py` (code de langue, nom affiché, drapeau, nom anglais).
     Ce fichier constitue la source de vérité pour les langues supportées.

3. **Mettre à jour la documentation et la provenance**
   - `src/ui/app/static/locales/README.md` → ajouter la nouvelle langue dans la table de provenance (créée par / relue par).
   - `README.md` → mettre à jour la documentation générale du projet pour refléter la nouvelle langue supportée.
   - `docs/web-ui.md` → mettre à jour la documentation de l’interface Web (cette section Traductions).
   - `docs/*/web-ui.md` → mettre à jour les versions traduites de la documentation de l’interface Web avec la même section Traductions.

4. **Ouvrir une pull request**
   - Indiquer clairement si la traduction a été réalisée manuellement ou à l’aide d’un outil d’IA.
   - Pour les changements non triviaux (nouvelle langue ou mises à jour importantes), il est recommandé d’ouvrir au préalable une issue afin d’en discuter.

En contribuant aux traductions, vous aidez à rendre BunkerWeb accessible à un public international plus large.
