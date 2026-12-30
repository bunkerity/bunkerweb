# Guide de démarrage rapide

!!! info "Prérequis"

    Nous supposons que vous connaissez déjà les [concepts de base](concepts.md) et que vous avez suivi les [instructions d'intégration](integrations.md) pour votre environnement.

    Ce guide de démarrage rapide suppose que BunkerWeb est accessible depuis Internet et que vous avez configuré au moins deux domaines : un pour l'interface Web et un pour votre service web.

    **Exigences système**

    Les spécifications minimales recommandées pour BunkerWeb sont une machine avec 2 (v)CPU et 8 Go de RAM. Notez que cela suffit généralement pour des environnements de test ou des déploiements avec très peu de services.

    Pour des environnements de production avec de nombreux services à protéger, nous recommandons au moins 4 (v)CPU et 16 Go de RAM. Ajustez les ressources en fonction de votre cas d'utilisation, du trafic réseau et des éventuelles attaques DDoS que vous pourriez subir.

    Il est fortement recommandé d'activer le chargement global des règles CRS (en définissant le paramètre `USE_MODSECURITY_GLOBAL_CRS` sur `yes`) si vous êtes dans des environnements à RAM limitée ou en production avec de nombreux services. Plus de détails sont disponibles dans la section [utilisations avancées](advanced.md#running-many-services-in-production) de la documentation.

Ce guide de démarrage rapide vous aidera à installer rapidement BunkerWeb et à sécuriser un service Web à l'aide de l'interface utilisateur Web.

Protéger les applications web existantes déjà accessibles avec le protocole HTTP(S) est l'objectif principal de BunkerWeb : il agira comme un [proxy inverse classique](https://en.wikipedia.org/wiki/Reverse_proxy) avec des fonctionnalités de sécurité supplémentaires.

Consultez le [dossier examples](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/examples) du dépôt pour obtenir des exemples concrets.

## Utiliser un agent IA

### Skills BunkerWeb sur skills.sh

Si vous utilisez un agent de programmation IA, installez la [skill officielle BunkerWeb sur skills.sh](https://skills.sh/bunkerity/bunkerweb-skills/bunkerweb) pour vous aider à déployer et configurer BunkerWeb. Suivez les [instructions d'installation](https://github.com/bunkerity/bunkerweb-skills#installation) pour votre agent.

### Documentation BunkerWeb avec Context7

Vous pouvez aussi connecter votre agent à [Context7](https://context7.com/docs) pour consulter la [documentation BunkerWeb](https://context7.com/bunkerity/bunkerweb) pendant la configuration. Précisez votre version de BunkerWeb et votre intégration dans votre demande pour que l'agent utilise les paramètres et exemples adaptés.

Exemple de demande :

```text
Aide-moi à configurer BunkerWeb <version> avec <intégration> pour protéger mon application. use context7
```

## Configuration de base

!!! warning "La page de configuration reste ouverte tant qu'aucun administrateur n'existe"

    Tant qu'aucun compte administrateur n'existe, la première personne qui valide le formulaire de `/setup` devient administrateur, sans se connecter. Restreignez l'accès au serveur (pare-feu, réseau privé) avant de démarrer BunkerWeb et jusqu'à la fin de l'assistant. Vous pouvez aussi définir à la fois `ADMIN_USERNAME` et `ADMIN_PASSWORD` avant le premier démarrage de l'interface web : sur le conteneur `bw-ui`, sur le conteneur All-In-One, ou dans `/etc/bunkerweb/ui.env` sous Linux (le paquet démarre l'interface web pendant l'installation, créez donc le fichier au préalable). L'assistant demande alors de vous connecter avec ces identifiants avant de créer le service.
    {: #protect-the-setup-wizard }

=== "Tout-en-un"

    Pour déployer le conteneur tout-en-un, exécutez la commande suivante :

    ```shell
    docker run -d \
      --name bunkerweb-aio \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    Par défaut, le conteneur expose :

    * 8080/tcp pour HTTP
    * 8443/tcp pour HTTPS
    * 8443/udp pour QUIC
    * 7000/tcp pour l'accès à l'interface utilisateur web sans BunkerWeb en façade (non recommandé en production)

    L'image tout-en-un inclut plusieurs services intégrés, contrôlables via des variables d'environnement. Pour plus d'informations, consultez la section [Image tout-en-un (AIO)](integrations.md#all-in-one-aio-image) de la page des intégrations.

=== "Linux"

    Utilisez le script d'installation Easy Install pour configurer BunkerWeb sur les distributions Linux prises en charge. Il installe et configure automatiquement NGINX, ajoute le dépôt BunkerWeb et met en place les services requis.

    ```bash
    # Download the script and its checksum
    curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.7.0-alpha/install-bunkerweb.sh
    curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.7.0-alpha/install-bunkerweb.sh.sha256

    # Verify the checksum
    sha256sum -c install-bunkerweb.sh.sha256

    # If the check is successful, run the script
    chmod +x install-bunkerweb.sh
    sudo ./install-bunkerweb.sh
    ```

    !!! danger "Avis de sécurité"
        Vérifiez toujours l'intégrité du script avec la somme de contrôle fournie avant de l'exécuter.

    #### Points forts d'Easy Install

    - Détecte votre distribution Linux et l'architecture CPU en amont et avertit si vous sortez de la matrice supportée avant toute modification.
    - Les invites interactives utilisent une TUI en ligne via [gum](https://github.com/charmbracelet/gum) — menus à flèches avec curseur `❯`, champs de mot de passe masqués. À la première exécution interactive, le script télécharge le binaire `gum` officiel depuis la [release GitHub](https://github.com/charmbracelet/gum/releases) (SHA256 épinglé, signature cosign vérifiée si cosign est installé), l'exécute depuis un répertoire temporaire et supprime ce répertoire à la fin du script — **aucun paquet système n'est installé, aucune source apt/dnf n'est ajoutée, aucun binaire ne reste sur le système**. Si gum ne peut pas être obtenu, l'installateur utilise un `whiptail` déjà présent sur le système ; à défaut, il utilise des invites en texte brut.
    - Deux drapeaux contrôlent la TUI : `--no-tui` (ou `BW_INSTALL_TUI=no`) saute tous les niveaux de TUI et utilise les invites en texte brut ; `--tui` exige une TUI fonctionnelle et abandonne si gum ne peut pas être récupéré et qu'aucun whiptail existant n'est disponible.
    - Lorsque l'installateur est lancé en pipe (`curl … | bash`) ou que stdin n'est pas un TTY, il sort avec une erreur claire au lieu d'accepter silencieusement chaque valeur par défaut. Utilisez `--yes` avec les drapeaux `--*` / variables d'environnement `*_INPUT` appropriés pour les installations non interactives.
    - Le flux interactif vous laisse choisir le profil d'installation (Full Stack, Manager, Worker, etc.) ; le mode Manager lie l'écouteur de l'API interne à `0.0.0.0`, désactive l'assistant et demande l'IP à autoriser (passez-la avec `--manager-ip` en mode non interactif), tandis que le mode Worker exige les IP du Manager pour sa liste blanche.
    - Les installations Manager peuvent toujours décider si le service Web UI doit démarrer, même si l'assistant reste désactivé.
    - Le récapitulatif indique si le service FastAPI sera lancé. Il l'est toujours là où tourne le Scheduler, qui passe par lui, sauf avec `--no-api` pour utiliser une API sur un autre hôte.
    - CrowdSec est proposé en mode interactif uniquement pour les installations Full Stack. En CLI, `--crowdsec` et `--crowdsec-appsec` sont valides pour Full Stack et Manager ; les modes Worker, Scheduler-only, UI-only et API-only les refusent.

    Pour des méthodes d'installation avancées (gestionnaire de paquets, types d'installation, options non interactives, intégration CrowdSec, etc.), consultez l'[intégration Linux](integrations.md#linux).

=== "Docker"

    Voici le fichier docker-compose complet que vous pouvez utiliser ; veuillez noter que nous connecterons ultérieurement le service web au réseau `bw-services` :

    ```yaml
    x-bw-env: &bw-env
      # We use an anchor to avoid repeating the same settings for every service
      API_URL: "http://bw-api:8888"
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database

    services:
      bunkerweb:
        # This is the name that will be used to identify the instance in the Scheduler
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # For QUIC / HTTP3 support
        environment:
          <<: *bw-env # We use the anchor to avoid repeating the same settings for all services
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Make sure to set the correct IP range so the scheduler can send the configuration to the instance
        volumes:
          - bw-instance-data:/data # Needed to detect a lost credential after enrolling this instance, see Instances in the web UI documentation
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Make sure to set the correct instance name
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Make sure to set the correct IP range so the scheduler can send the configuration to the instance
          SERVER_NAME: ""
          MULTISITE: "yes"
          UI_HOST: "http://bw-ui:7000" # Change it if needed
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        restart: "unless-stopped"
        environment:
          <<: *bw-env
          API_USERNAME: "changeme"
          API_PASSWORD: "Ch@ngeme1234"
        networks:
          - bw-universe
          - bw-db

      bw-worker:
        image: bunkerity/bunkerweb-worker:1.7.0-alpha
        restart: "unless-stopped"
        depends_on:
          - bw-api
          - bw-jobs-broker
        volumes:
          # Its own volume, not the scheduler's: this /data holds the recovery copy of every
          # instance (all its services' settings, private keys included). Keep it across
          # recreations, and treat it and its backups as secret.
          - bw-worker-storage:/data
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb"
        networks:
          - bw-universe
          - bw-db

      bw-jobs-broker:
        image: valkey/valkey:8-alpine
        # noeviction on purpose: a broker that evicts under memory pressure drops queued
        # jobs on the floor, and nothing upstream would notice.
        # appendonly on purpose: a broker restart must not vaporise queued jobs.
        # AOF, not RDB ("--save" stays empty) -- a 60s RDB loss window on a job queue
        # means silently dropped work, which is what the at-least-once acks exist to stop.
        command:
          [
            "valkey-server",
            "--save",
            "",
            "--appendonly",
            "yes",
            "--maxmemory",
            "256mb",
            "--maxmemory-policy",
            "noeviction",
          ]
        volumes:
          - bw-jobs-broker-data:/data
        healthcheck:
          test: ["CMD", "valkey-cli", "ping"]
          interval: 5s
          timeout: 3s
          retries: 10
          start_period: 5s
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.7.0-alpha
        environment:
          <<: *bw-env
        volumes:
          - bw-ui-data:/data # This is used to persist the UI secrets (Flask secret, TOTP encryption keys, Biscuit keys)
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-db:
        image: mariadb:11
        # We set the max allowed packet size to avoid issues with large queries
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Remember to set a stronger password for the database
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      redis: # Redis service for the persistence of reports/bans/stats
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
      bw-worker-storage:
      bw-jobs-broker-data:
      redis-data:
      bw-ui-data:
      bw-instance-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # Make sure to set the correct IP range so the scheduler can send the configuration to the instance
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

    !!! info "Le volume `bw-ui-data` n'est pas facultatif"
        Il contient les clés qui déchiffrent les secrets TOTP stockés. Sans lui, la 2FA est perdue à la prochaine recréation du conteneur — voir [La 2FA disparaît après une recréation du conteneur](web-ui.md).

    !!! warning "Définissez votre propre jeton d'API"
        `API_TOKEN` est le secret que chaque composant utilise pour s'authentifier auprès de l'API. L'exemple n'en fournit aucun : `BW_API_TOKEN` est obligatoire, donc Compose refuse de démarrer la stack tant que vous n'avez pas exporté votre propre valeur aléatoire, par exemple `export BW_API_TOKEN="$(openssl rand -hex 32)"`. Ne le versionnez pas (Compose le lit aussi dans un fichier `.env` placé à côté du fichier Compose).

    !!! warning "Conservez le volume `bw-worker-storage` et traitez-le comme un secret"
        Pour chaque instance, le worker conserve une copie de récupération de la dernière configuration acceptée par cette instance, et la remet en place quand l'instance refuse un rechargement ou qu'un envoi échoue en cours de route. Ces copies contiennent les paramètres de chaque service, clés privées comprises. Conservez le volume lors des recréations, et traitez-le, ainsi que ses sauvegardes, comme un secret.

        **Quand un redémarrage n'est pas sûr.** NGINX sert sa dernière configuration acceptée depuis la mémoire, mais le disque de l'instance peut contenir des fichiers qu'elle n'a jamais acceptés, et un redémarrage avec la valeur par défaut de `KEEP_CONFIG_ON_RESTART` charge ce qui se trouve sur le disque. C'est le cas après :

        - un rechargement refusé sur une instance dont le worker ne détient pas de copie de récupération (première installation, volume du worker perdu ou recréé vide, ou premier passage après une mise à jour depuis une version qui n'en conservait pas) : rien n'est remis en place. Le worker journalise `This worker holds no recovery copy of <instance>` avant l'envoi ;
        - un envoi qui a échoué en cours de route alors que la remise en place n'a pas pu atteindre l'instance : `Left with an incomplete tree after the failed push: <instance>` ;
        - une remise en place, après un rechargement refusé, qui a elle-même échoué : `Failover restore failed for <instance>; marking them as failover` ;
        - un worker tué en plein envoi (mémoire saturée, arrêt de conteneur qui dépasse son délai de grâce) : il ne peut rien remettre en place ni journaliser l'échec, si bien que les instances déjà atteintes gardent les fichiers à moitié envoyés jusqu'à ce que la prochaine exécution de l'envoi livre le changement ou les restaure ;
        - un envoi de cache lancé par une tâche (par exemple un renouvellement de certificat) dont le rechargement a été refusé ou jamais confirmé sur une instance. Le disque de l'instance n'est revenu sur son dernier cache accepté que si le worker a journalisé `Put the last accepted cache back on <instance>: its reload was not confirmed`. S'il a journalisé à la place une ligne d'échec, comme `Could not put the last accepted cache back on <instance>` ou `<instance> reads this worker's own cache directory` (la remise en place n'est jamais faite sur une instance située sur l'hôte même du worker, comme en all-in-one ou sous Linux, ni sur une instance dont le worker ne sait pas résoudre le nom), le cache refusé est toujours sur le disque de cette instance et un redémarrage le charge. Il en va de même quand le worker ne détient aucune copie de récupération de l'instance, quand la copie ne contient pas de cache, ou quand la remise en place a levé une erreur : chaque cas journalise sa propre ligne, et le cache refusé reste jusqu'au prochain envoi. Il en va de même pour chaque instance citée après `their disk holds a cache no reload confirmed`, que le worker journalise quand il perd son verrou de rechargement après avoir envoyé le cache : aucun rechargement n'a été demandé.

        Dans chaque cas, l'exécution échoue (ou ne se termine pas), le changement n'est pas acquitté et reste en attente, et l'instance peut apparaître en failover sur la page des instances. Cette marque disparaît dès que l'instance répond à un contrôle de santé : fiez-vous aux lignes du journal, pas à la marque.

        **Que faire.** Ne redémarrez pas encore cette instance. Enregistrez à nouveau et attendez `Push and reload completed successfully` (ou `Push completed successfully, applied without a reload`) dans le journal du worker : le disque de l'instance contient alors exactement ce qu'elle a accepté, et un redémarrage n'est sûr qu'ensuite. Le worker construit sa copie de récupération dans une étape distincte, exécutée après cette ligne, et cette étape peut échouer. Si le journal du worker affiche `Could not keep the confirmed state` juste après, l'enregistrement a réussi et un redémarrage reste sûr, mais le worker n'a aucune copie de récupération pour cette instance : le prochain rechargement refusé n'aura rien à remettre en place (le premier cas ci-dessus) jusqu'à un enregistrement ultérieur qui se termine sans cet avertissement.

        **BunkerWeb rétablit lui-même les copies manquantes.** Une livraison échouée ou non confirmée peut laisser des instances sans copie de secours utilisable. Le worker demande alors un envoi complet : 1 minute plus tard, puis après 5 et après 15 minutes de plus, jusqu'à ce que les copies soient de nouveau utilisables. Si trois tentatives ne les rétablissent pas, il journalise `stays without a recovery copy`, et un rechargement refusé n'a rien à remettre en place sur ces instances tant qu'un envoi n'a pas réussi. Pendant un envoi, une instance refuse un rechargement demandé par son API (voir plus bas) ; ne la rechargez pas non plus par un autre moyen pendant un envoi (`systemctl reload bunkerweb`, un `HUP` au conteneur).

        **Sauvegarde conservée sur l'instance.** Quand l'erreur d'un envoi indique `swap failed and the restore failed too`, l'instance conserve au plus deux copies par destination : `/var/tmp/bunkerweb/backup_<name>.first` (la plus ancienne) et `/var/tmp/bunkerweb/backup_<name>.last` (la dernière). Copiez ce qu'il vous faut, puis supprimez-les : elles peuvent contenir des clés privées. Si l'erreur indique `until a push succeeds`, ou si le journal de l'instance indique `an earlier push to <path> never finished` (un worker NGINX s'est arrêté au milieu d'un envoi), le contenu d'avant cet envoi se trouve dans `/var/tmp/bunkerweb/backup_<name>.unfinished`. Le prochain envoi réussi vers ce dossier le supprime : copiez-le avant si vous en avez besoin. Il peut lui aussi contenir des clés privées.

        **Rechargement refusé pendant un envoi.** Du premier fichier d'un envoi jusqu'au rechargement fait par cet envoi, une instance refuse les autres rechargements et l'API répond `409` avec `a configuration push is running, try again`. La configuration n'est pas en cause : renvoyez la demande après l'envoi. Si le worker s'est arrêté ou a perdu le réseau pendant l'envoi, l'instance accepte de nouveau les rechargements 5 minutes après le dernier fichier reçu.

=== "Docker autoconf"

    Voici le fichier docker-compose complet que vous pouvez utiliser ; veuillez noter que nous connecterons ultérieurement le service web au réseau `bw-services` :

    ```yaml
    x-ui-env: &bw-ui-env
      # We anchor the environment variables to avoid duplication
      AUTOCONF_MODE: "yes"
      API_URL: "http://bw-api:8888"
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # For QUIC / HTTP3 support
        labels:
          - "bunkerweb.INSTANCE=yes" # We set the instance label to allow the autoconf to detect the instance
        environment:
          <<: *bw-ui-env
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
        volumes:
          - bw-instance-data:/data # Needed to detect a lost credential after enrolling this instance, see Instances in the web UI documentation
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-ui-env
          BUNKERWEB_INSTANCES: ""
          SERVER_NAME: ""
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
          MULTISITE: "yes"
          UI_HOST: "http://bw-ui:7000" # Change it if needed
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
        depends_on:
          - bw-docker
        environment:
          <<: *bw-ui-env
          DOCKER_HOST: "tcp://bw-docker:2375"
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-docker
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        restart: "unless-stopped"
        environment:
          <<: *bw-ui-env
          API_USERNAME: "changeme"
          API_PASSWORD: "Ch@ngeme1234"
        networks:
          - bw-universe
          - bw-db

      bw-worker:
        image: bunkerity/bunkerweb-worker:1.7.0-alpha
        restart: "unless-stopped"
        depends_on:
          - bw-api
          - bw-jobs-broker
        volumes:
          # Its own volume, not the scheduler's: this /data holds the recovery copy of every
          # instance (all its services' settings, private keys included). Keep it across
          # recreations, and treat it and its backups as secret.
          - bw-worker-storage:/data
        environment:
          <<: *bw-ui-env
        networks:
          - bw-universe
          - bw-db

      bw-jobs-broker:
        image: valkey/valkey:8-alpine
        # noeviction on purpose: a broker that evicts under memory pressure drops queued
        # jobs on the floor, and nothing upstream would notice.
        # appendonly on purpose: a broker restart must not vaporise queued jobs.
        # AOF, not RDB ("--save" stays empty) -- a 60s RDB loss window on a job queue
        # means silently dropped work, which is what the at-least-once acks exist to stop.
        command:
          [
            "valkey-server",
            "--save",
            "",
            "--appendonly",
            "yes",
            "--maxmemory",
            "256mb",
            "--maxmemory-policy",
            "noeviction",
          ]
        volumes:
          - bw-jobs-broker-data:/data
        healthcheck:
          test: ["CMD", "valkey-cli", "ping"]
          interval: 5s
          timeout: 3s
          retries: 10
          start_period: 5s
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-docker:
        image: tecnativa/docker-socket-proxy:nightly
        volumes:
          - /var/run/docker.sock:/var/run/docker.sock:ro
        environment:
          CONTAINERS: "1"
          LOG_LEVEL: "warning"
        networks:
          - bw-docker

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.7.0-alpha
        environment:
          <<: *bw-ui-env
          TOTP_ENCRYPTION_KEYS: "mysecret" # Remember to set a stronger secret key (see the Prerequisites section)
        volumes:
          - bw-ui-data:/data # This is used to persist the UI secrets (Flask secret, TOTP encryption keys, Biscuit keys)
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-db:
        image: mariadb:11
        # We set the max allowed packet size to avoid issues with large queries
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Remember to set a stronger password for the database
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      redis: # Redis service for the persistence of reports/bans/stats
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
      bw-worker-storage:
      bw-jobs-broker-data:
      redis-data:
      bw-ui-data:
      bw-instance-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24
      bw-services:
        name: bw-services
      bw-docker:
        name: bw-docker
      bw-db:
        name: bw-db
    ```

    !!! warning "Définissez votre propre jeton d'API et conservez le volume du worker"
        Comme dans l'onglet Docker, exportez votre propre `BW_API_TOKEN` (`export BW_API_TOKEN="$(openssl rand -hex 32)"`) avant de démarrer la stack, et conservez le volume `bw-worker-storage` lors des recréations : il contient la copie de récupération de chaque instance, clés privées comprises, donc traitez-le, ainsi que ses sauvegardes, comme un secret. La limite qui s'applique quand un worker n'a pas de copie de récupération est décrite sous l'onglet Docker.

=== "Kubernetes"

    La méthode recommandée pour installer Kubernetes est d'utiliser le chart Helm disponible à l'adresse `https://repo.bunkerweb.io/charts` :

    ```shell
    helm repo add bunkerweb https://repo.bunkerweb.io/charts
    ```

    Vous pouvez ensuite utiliser le chart Helm `bunkerweb` depuis ce dépôt :

    ```shell
    helm install mybw bunkerweb/bunkerweb --namespace bunkerweb --create-namespace
    ```

    Une fois installé, vous pouvez obtenir l'adresse IP du `LoadBalancer` pour configurer vos domaines :

    ```shell
    kubectl -n bunkerweb get svc mybw-bunkerweb-external -o=jsonpath='{.status.loadBalancer.ingress[0].ip}'
    ```

=== "Swarm"

    Docker Swarm est de nouveau pris en charge dans la 1.7. La pile de référence — avec les services API, Worker et le courtier de jobs dont un déploiement Swarm a besoin, plus les exigences d'étiquetage de nœuds, `mode: global` et `mode: host` propres à Swarm — se trouve dans la [section d'intégration Swarm](integrations.md#swarm), pas ici : elle ne rentre pas dans le format court de cette page de démarrage rapide, et la dupliquer à deux endroits les laisserait diverger. Déployez-la avec `docker stack deploy`, pas `docker compose up`.

## Terminer l'assistant de configuration {#complete-the-setup-wizard}

!!! tip "Accès à l'assistant de configuration"

    Vous pouvez accéder à l'assistant de configuration en ouvrant l'URI `https://your-fqdn-or-ip-addresss/setup` de votre serveur.

### Créer un compte administrateur

Vous devriez voir une page de configuration comme celle-ci :
<figure markdown>
  ![Page d'accueil de l'assistant d'installation](assets/img/ui-wizard-step1.png){ align=center }
  <figcaption>Page d'accueil de l'assistant de configuration</figcaption>
</figure>

Une fois que vous êtes sur la page de configuration, vous pouvez entrer le nom d'utilisateur, l'**adresse e-mail et le mot de passe de l'administrateur** et cliquer sur le bouton "Suivant".

### Configurer le proxy inverse, HTTPS et d'autres paramètres avancés

=== "Configuration de base"

    La prochaine étape vous demandera de saisir le **nom du serveur** (domaine/FQDN) que l'interface web utilisera.

    Vous pouvez également choisir d'activer [Let's Encrypt](features.md#lets-encrypt).

    <figure markdown>
      ![Assistant d'installation étape 2](assets/img/ui-wizard-step2.png){ align=center }
      <figcaption>Assistant d'installation étape 2</figcaption>
    </figure>

=== "Configuration avancée"

    L'étape suivante vous demandera de saisir le **nom du serveur** (domaine/FQDN) que l'interface web utilisera.

    Vous pouvez également choisir d'activer [Let's Encrypt](features.md#lets-encrypt).

    Si vous développez la section **Avancé**, vous pouvez aussi configurer les options suivantes :

    * **Proxy inverse** : ajustez les paramètres du proxy inverse pour l'interface d'administration (par exemple, si vous souhaitez utiliser un chemin personnalisé).
    * [**IP réelle**](features.md#real-ip) : configurez les paramètres d'IP réelle pour identifier correctement l'adresse IP du client (par exemple, si vous êtes derrière un équilibreur de charge ou un CDN).
    * [**Certificat personnalisé**](features.md#custom-ssl-certificate) : téléversez un certificat TLS personnalisé si vous ne souhaitez pas utiliser Let's Encrypt.

    <figure markdown>
      ![Assistant d'installation étape 2](assets/img/ui-wizard-step2-advanced.png){ align=center }
      <figcaption>Assistant d'installation étape 2 (avancé)</figcaption>
    </figure>

### Activation PRO

Si vous avez une licence PRO, vous pouvez l'activer en saisissant votre clé de licence à l'étape **Passer à PRO**. Cela activera les fonctionnalités PRO de BunkerWeb.

<figure markdown>
  ![Assistant d'installation PRO step](assets/img/ui-wizard-step3.png){ align=center }
  <figcaption>Étape de l'assistant d'installation PRO</figcaption>
</figure>

### Vue d'ensemble de vos paramètres

La dernière étape vous donnera un aperçu des paramètres que vous avez saisis. Vous pouvez cliquer sur le bouton **Terminer la configuration** pour terminer la configuration.

<figure markdown>
  ![Étape finale de l'assistant d'installation](assets/img/ui-wizard-step4.png){ align=center }
  <figcaption>Étape finale de l'assistant d'installation</figcaption>
</figure>


## Accès à l'interface web

Vous pouvez maintenant accéder à l'interface Web en accédant au domaine que vous avez configuré à l'étape précédente et à l'URI si vous l'avez modifié (par défaut ). `https://your-domain/`

<figure markdown>
  ![Page de connexion à l'interface Web](assets/img/ui-login.png){ align=center }
  <figcaption>Page de connexion de l'interface web</figcaption>
</figure>

Vous pouvez maintenant vous connecter avec le compte administrateur que vous avez créé lors de l'assistant d'installation.

<figure markdown>
  ![Interface web home](assets/img/ui-home.png){ align=center }
  <figcaption>Accueil de l'interface Web</figcaption>
</figure>

## Création d'un nouveau service

=== "Interface utilisateur Web"

    Vous pouvez créer un nouveau service en vous rendant dans la section **Services** de l'interface web et en cliquant sur le bouton **Nouveau service**.

    Le bouton ouvre une page en quatre étapes :

    1. **Service** : saisissez le **Nom du serveur** (un ou plusieurs domaines séparés par des espaces ; le premier donne son nom au service). Vous pouvez aussi choisir un **Upstream** existant, vers lequel les requêtes sont relayées sur `/` (créez-le d'abord dans **Configurer → Upstreams**), et des **Redirections**.
    2. **Modèles** : cliquez sur **Ajouter une couche** pour chaque modèle à appliquer, ou laissez la liste vide.
    3. **Certificat** : choisissez **Existant**, **Automatique** (Let's Encrypt ou ZeroSSL), **Téléverser** ou **Aucun**.
    4. **Vérification** : vérifiez le service, puis cliquez sur **Créer le brouillon**.

    Le nouveau brouillon s'ouvre sur sa page de service. Si vous n'avez pas choisi d'upstream, indiquez la destination des requêtes dans l'un des modes ci-dessous. Cliquez ensuite sur **Mettre en ligne** et confirmez.

    !!! tip "Service brouillon"

        Un nouveau service est toujours créé en brouillon : il ne reçoit aucun trafic tant que vous ne l'avez pas mis en ligne, vous pouvez donc y revenir plus tard. **Passer en brouillon**, sur la page du service, le remet hors ligne.

    !!! info "L'entrée fixe `Serveur par défaut`"

        Avec `MULTISITE=yes`, la première ligne de la liste n'est pas l'un de vos services : c'est le **Serveur par défaut** réservé, qui répond aux requêtes ne correspondant à aucun service configuré. Ouvrez-le pour définir le certificat, le TLS, les en-têtes et les pages d'erreur qu'il utilise. Il n'offre ni suppression, ni clonage, ni brouillon — voir [Configurer le serveur par défaut](features.md#miscellaneous). Avec `MULTISITE=no`, cette ligne n'existe pas et la liste commence par vos propres services.

    === "Mode facile"

        Ce mode affiche une par une les étapes des modèles du service. Il est disponible lorsqu'un modèle du service comporte des étapes.

        <figure markdown>
          ![Interface web — création de service (mode facile)](assets/img/ui-create-service-easy.png){ align=center }
          <figcaption>Interface web — création de service (mode facile)</figcaption>
        </figure>

        * Remplissez les champs et passez d'une étape à l'autre avec les boutons **Suivant** et **Précédent**.
        * Une fois terminé, cliquez sur le bouton **Enregistrer et appliquer** pour enregistrer la configuration.

    === "Mode Composer"

        Ce mode, celui par défaut, liste les plugins pour que vous puissiez les activer ou les désactiver.

        <figure markdown>
          ![Interface web — création de service (mode Composer)](assets/img/ui-create-service-advanced.png){ align=center }
          <figcaption>Interface web — création de service (mode Composer)</figcaption>
        </figure>

        * Pour ouvrir les paramètres d'un plugin, cliquez sur la flèche au bout de sa ligne. Par exemple, le plugin **Reverse proxy** définit le backend de votre application.
        * Chaque paramètre comporte une petite information qui vous aidera à comprendre ce qu'il fait.
        * Une fois terminé, cliquez sur le bouton **Enregistrer et appliquer** pour enregistrer la configuration.

    === "Mode brut"

        Dans ce mode, vous pouvez saisir la configuration directement, comme si vous éditiez le fichier `variables.env`.

        <figure markdown>
          ![Interface web — création de service (mode brut)](assets/img/ui-create-service-raw.png){ align=center }
          <figcaption>Interface web — création de service (mode brut)</figcaption>
        </figure>

        * Une fois que vous avez terminé de configurer le service, cliquez sur le bouton **Enregistrer** pour enregistrer la configuration.

    🚀 Une fois le service en ligne et la configuration appliquée, BunkerWeb le sert.

    <figure markdown>
      ![Page de services d'interface Web](assets/img/ui-services.png){ align=center }
      <figcaption>Page des services d'interface Web</figcaption>
    </figure>

    Si vous souhaitez modifier le service, vous pouvez cliquer sur le nom du service ou sur le bouton **Configurer le service** de sa ligne.

=== "Tout-en-un"

    Lors de l'utilisation de l'image Tout-en-un, les nouveaux services sont configurés en ajoutant des variables d'environnement à la commande docker run du conteneur bunkerweb-aio. Si le conteneur est déjà en cours d'exécution, vous devez l'arrêter et le supprimer, puis le relancer avec les variables d'environnement mises à jour.

    Supposons que vous souhaitiez protéger une application myapp (exécutée dans un autre conteneur et accessible depuis BunkerWeb à l'adresse http://myapp:8080) et la rendre disponible sur www.example.com. Vous devez ajouter ou modifier les variables d'environnement suivantes dans votre commande docker run :

    ```shell
    # First, stop and remove the existing container if it's running:
    # docker stop bunkerweb-aio
    # docker rm bunkerweb-aio

    # Then, re-run the bunkerweb-aio container with additional/updated environment variables:
    docker run -d \
      --name bunkerweb-aio \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
      # --- Add/modify these environment variables for your new service ---
      -e MULTISITE=yes \
      -e SERVER_NAME="www.example.com" \
      -e "www.example.com_USE_REVERSE_PROXY=yes" \
      -e "www.example.com_REVERSE_PROXY_HOST=http://myapp:8080" \
      -e "www.example.com_REVERSE_PROXY_URL=/" \
      # --- Include any other existing environment variables for UI, Redis, CrowdSec, etc. ---
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    Votre conteneur d'application (`myapp`) et le conteneur `bunkerweb-aio` doivent être sur le même réseau Docker pour que BunkerWeb puisse y accéder en utilisant le nom d'hôte `myapp`.

    Exemple de configuration réseau :
    ```shell
    # 1. Create a custom Docker network (if you haven't already):
    docker network create my-app-network

    # 2. Run your application container on this network:
    docker run -d --name myapp --network my-app-network your-app-image

    # 3. Add --network my-app-network to the bunkerweb-aio docker run command:
    docker run -d \
      --name bunkerweb-aio \
      --network my-app-network \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
    #   ... (all other relevant environment variables as shown in the main example above) ...
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    Assurez-vous de remplacer `myapp` par le nom réel ou l'adresse IP de votre conteneur d'application et `http://myapp:8080` par son adresse et son port corrects.

=== "Fichier Linux variables.env"

    Nous supposons que vous avez suivi la [Configuration de base](#__tabbed_1_2) et que l'intégration Linux est en cours d'exécution sur votre machine.

    Vous pouvez créer un nouveau service en modifiant le fichier `variables.env` situé dans le répertoire `/etc/bunkerweb/`.

    ```shell
    nano /etc/bunkerweb/variables.env
    ```

    Vous pouvez ensuite ajouter la configuration suivante :

    ```shell
    SERVER_NAME=www.example.com
    MULTISITE=yes
    www.example.com_USE_REVERSE_PROXY=yes
    www.example.com_REVERSE_PROXY_URL=/
    www.example.com_REVERSE_PROXY_HOST=http://myapp:8080
    ```

    Vous pouvez ensuite recharger le service `bunkerweb-scheduler` pour appliquer les modifications.

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

=== "Docker"

    Nous supposons que vous avez suivi la [Configuration de base](#__tabbed_1_3) et que l'intégration Docker fonctionne sur votre machine.

    Vous devez disposer d'un réseau nommé `bw-services` afin de pouvoir connecter votre application existante et configurer BunkerWeb :

    ```yaml
    services:
      myapp:
          image: bunkerity/bunkerweb-hello:v1.0
          networks:
            - bw-services

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

    Ensuite, vous pouvez ajouter manuellement le service dans le fichier docker compose que vous avez créé à l'étape précédente :

    ```yaml
    ...

    services:
      ...
      bw-scheduler:
        ...
        environment:
          ...
          SERVER_NAME: "www.example.com" # When using the Docker integration, you can set the configuration directly in the scheduler, make sure to set the correct domain name
          MULTISITE: "yes" # Enable multisite mode so you can add multiple services
          www.example.com_USE_REVERSE_PROXY: "yes"
          www.example.com_REVERSE_PROXY_URL: "/"
          www.example.com_REVERSE_PROXY_HOST: "http://myapp:8080"
          ...
    ```

    Vous pouvez ensuite redémarrer le service `bw-scheduler` pour appliquer les modifications.

    ```shell
    docker compose down bw-scheduler && docker compose up -d bw-scheduler
    ```

=== "Étiquettes Docker autoconf"

    Nous supposons que vous avez suivi la [Configuration de base](#__tabbed_1_4) et que l'intégration Docker autoconf est en cours d'exécution sur votre machine.

    Vous devez disposer d'un réseau nommé `bw-services` afin de pouvoir connecter votre application existante et configurer BunkerWeb à l'aide d'étiquettes :

    ```yaml
    services:
      myapp:
          image: bunkerity/bunkerweb-hello:v1.0
          networks:
            - bw-services
          labels:
            - "bunkerweb.SERVER_NAME=www.example.com"
            - "bunkerweb.USE_REVERSE_PROXY=yes"
            - "bunkerweb.REVERSE_PROXY_URL=/"
            - "bunkerweb.REVERSE_PROXY_HOST=http://myapp:8080"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

    Cela créera automatiquement un nouveau service en utilisant les étiquettes fournies comme configuration.

=== "Annotations Kubernetes"

    Nous supposons que vous avez suivi la [Configuration de base](#__tabbed_1_5) et que la stack Kubernetes est en cours d'exécution sur votre cluster.

    Supposons que vous disposiez d'un Deployment typique avec un Service pour accéder à l'application web depuis l'intérieur du cluster :

    ```yaml
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: app
      labels:
        app: app
    spec:
      replicas: 1
      selector:
        matchLabels:
          app: app
      template:
        metadata:
          labels:
            app: app
        spec:
          containers:
          - name: app
            image: bunkerity/bunkerweb-hello:v1.0
            ports:
            - containerPort: 8080
    ---
    apiVersion: v1
    kind: Service
    metadata:
      name: svc-app
    spec:
      selector:
        app: app
      ports:
        - protocol: TCP
          port: 80
          targetPort: 8080
    ```

    Voici la définition Ingress correspondante pour servir et protéger l'application web :

    ```yaml
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: ingress
      annotations:
        bunkerweb.io/DUMMY_SETTING: "value"
    spec:
      rules:
        - host: www.example.com
          http:
            paths:
              - path: /
                pathType: Prefix
                backend:
                  service:
                  name: svc-app
                  port:
                    number: 80
    ```

=== "Étiquettes Swarm"

      Nous supposons que vous avez suivi la [Configuration de base](#__tabbed_1_5) et que la stack Swarm est en cours d'exécution sur votre cluster et connectée à un réseau nommé `bw-services` afin de pouvoir connecter votre application existante et configurer BunkerWeb à l'aide d'étiquettes :

    ```yaml
    services:
      myapp:
        image: bunkerity/bunkerweb-hello:v1.0
        networks:
          - bw-services
        deploy:
          placement:
            constraints:
              - "node.role==worker"
          labels:
          - "bunkerweb.SERVER_NAME=www.example.com"
          - "bunkerweb.USE_REVERSE_PROXY=yes"
          - "bunkerweb.REVERSE_PROXY_URL=/"
          - "bunkerweb.REVERSE_PROXY_HOST=http://myapp:8080"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

## Aller plus loin

Félicitations! Vous venez d'installer BunkerWeb et de sécuriser votre premier service web. Veuillez noter que BunkerWeb offre beaucoup plus, tant en termes de sécurité que d'intégrations avec d'autres systèmes et solutions. Voici une liste de ressources et d'actions qui peuvent vous aider à continuer d'approfondir vos connaissances sur la solution :

- Rejoignez la communauté Bunker : [Discord](https://discord.com/invite/fTf46FmtyD), [LinkedIn](https://www.linkedin.com/company/bunkerity/), [GitHub](https://github.com/bunkerity), [X (anciennement Twitter)](https://x.com/bunkerity)
- Consultez le [blog officiel](https://www.bunkerweb.io/blog?utm_campaign=self&utm_source=doc)
- Explorez  des [cas d'utilisation avancés](advanced.md) dans la documentation
- [Contactez-nous](https://panel.bunkerweb.io/contact.php?language=french&utm_campaign=self&utm_source=doc) pour discuter des besoins de votre organisation
