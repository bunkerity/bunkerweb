# Utilisations avancées

De nombreux exemples de cas d'utilisation concrets sont disponibles dans le dossier [examples](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/examples) du dépôt GitHub.

Nous fournissons également de nombreux modèles standard, tels que des fichiers YAML pour diverses intégrations et types de bases de données. Ceux-ci sont disponibles dans le dossier [misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations).

Cette section se concentre uniquement sur les utilisations avancées et le réglage de la sécurité, consultez la [section fonctionnalités](features.md) de la documentation pour voir tous les paramètres disponibles.

!!! tip "Tester"
    Pour effectuer des tests rapides lorsque le mode multisite est activé (et si vous n'avez pas les bonnes entrées DNS configurées pour les domaines), vous pouvez utiliser curl avec l'en-tête HTTP Host de votre choix :
    ```shell
    curl -H "Host: app1.example.com" http://ip-or-fqdn-of-server
    ```

    Si vous utilisez HTTPS, vous devrez configurer le SNI :
    ```shell
    curl -H "Host: app1.example.com" --resolve example.com:443:ip-of-server https://example.com
    ```

## Derrière l'équilibreur de charge ou le proxy inverse {#behind-load-balancer-or-reverse-proxy}

!!! info "Real IP"

    Lorsque BunkerWeb se trouve lui‑même derrière un équilibreur de charge ou un proxy inverse, vous devez le configurer afin qu'il puisse récupérer la véritable adresse IP des clients. **Si vous ne le faites pas, les fonctionnalités de sécurité bloqueront l'adresse IP de l'équilibreur de charge ou du proxy inverse au lieu de celle du client.**

BunkerWeb prend en fait en charge deux méthodes pour récupérer l'adresse IP réelle du client :

- À l'aide du `PROXY protocol`
- À l'aide d'un en-tête HTTP tel que `X-Forwarded-For`

Les paramètres suivants peuvent être utilisés :

- `USE_REAL_IP` : activer/désactiver la récupération d'IP réelle
- `USE_PROXY_PROTOCOL` : activer/désactiver la prise en charge du protocole PROXY.
- `REAL_IP_FROM` : liste d'adresses IP/réseau de confiance autorisées pour nous envoyer la "vraie IP"
- `REAL_IP_HEADER` : l'en-tête HTTP contenant l'IP réelle ou la valeur spéciale `proxy_protocol` lors de l'utilisation du protocole PROXY

Vous trouverez plus de paramètres sur l'IP réelle dans la [section des fonctionnalités](features.md#real-ip) de la documentation.

=== "En-tête HTTP"

    Nous supposerons ce qui suit concernant les équilibreurs de charge ou les proxies inverses (vous devrez mettre à jour les paramètres en fonction de votre configuration) :

    - Ils utilisent l'en-tête `X-Forwarded-For` pour définir l'adresse IP réelle
    - Ils ont des adresses IP dans les réseaux `1.2.3.0/24` et `100.64.0.0/10`

    === "Interface utilisateur Web"

        Accédez à la page **Config Globale**, sélectionnez le plugin **Real IP** et renseignez les paramètres suivants :

        <figure markdown>![Paramètres Real IP (en-tête) via l'interface Web](assets/img/advanced-proxy1.png){ align=center }<figcaption>Paramètres Real IP (en-tête) via l'interface Web</figcaption></figure>

        Veuillez noter qu'il est recommandé de redémarrer BunkerWeb lorsque vous modifiez des paramètres liés à la récupération de la vraie adresse IP.

    === "Linux"

        Vous devrez ajouter ces paramètres au fichier /etc/bunkerweb/variables.env :

        ```conf
        ...
        USE_REAL_IP=yes
        REAL_IP_FROM=1.2.3.0/24 100.64.0.0/16
        REAL_IP_HEADER=X-Forwarded-For
        ...
        ```

        Veuillez noter qu'il est recommandé de redémarrer plutôt que de recharger le service lorsque vous modifiez les paramètres liés à la récupération de la vraie adresse IP :

        ```shell
        sudo systemctl restart bunkerweb && \
        sudo systemctl restart bunkerweb-scheduler
        ```

    === "Tout-en-un"

        Vous devrez ajouter ces paramètres aux variables d'environnement lors de l'exécution du conteneur All-in-one :

        ```bash
        docker run -d \
            --name bunkerweb-aio \
            -v bw-storage:/data \
            -e USE_REAL_IP="yes" \
            -e REAL_IP_FROM="1.2.3.0/24 100.64.0.0/10" \
            -e REAL_IP_HEADER="X-Forwarded-For" \
            -p 80:8080/tcp \
            -p 443:8443/tcp \
            -p 443:8443/udp \
            bunkerity/bunkerweb-all-in-one:1.6.21-rc1
        ```

        Veuillez noter que si votre conteneur existe déjà, vous devrez le supprimer et le recréer afin que les nouvelles variables d'environnement soient prises en compte.

    === "Docker"

        Vous devrez ajouter ces paramètres aux variables d'environnement des conteneurs BunkerWeb et du Scheduler :

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        ```

        Veuillez noter que si votre conteneur existe déjà, vous devrez le supprimer et le recréer afin que les nouvelles variables d'environnement soient prises en compte.

    === "Docker autoconf"

        Vous devrez ajouter ces paramètres aux variables d'environnement des conteneurs BunkerWeb et du Scheduler :

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        ```

        Veuillez noter que si votre conteneur existe déjà, vous devrez le supprimer et le recréer afin que les nouvelles variables d'environnement soient prises en compte.

    === "Kubernetes"

        Vous devrez ajouter ces paramètres aux variables d'environnement des pods BunkerWeb et du Scheduler.

        Voici la partie correspondante de votre fichier `values.yaml` que vous pouvez utiliser :

        ```yaml
        bunkerweb:
          extraEnvs:
            - name: USE_REAL_IP
              value: "yes"
            - name: REAL_IP_FROM
              value: "1.2.3.0/24 100.64.0.0/10"
            - name: REAL_IP_HEADER
              value: "X-Forwarded-For"
        scheduler:
          extraEnvs:
            - name: USE_REAL_IP
              value: "yes"
            - name: REAL_IP_FROM
              value: "1.2.3.0/24 100.64.0.0/10"
            - name: REAL_IP_HEADER
              value: "X-Forwarded-For"
        ```

    === "Swarm"

        !!! warning "Obsolète"
            L'intégration Swarm est obsolète et sera supprimée dans une future version. Veuillez envisager d'utiliser l'[intégration Kubernetes](integrations.md#kubernetes) à la place.

            **Plus d'informations sont disponibles dans la [documentation de l'intégration Swarm](integrations.md#swarm).**

        Vous devrez ajouter ces paramètres aux variables d'environnement des services BunkerWeb et scheduler :

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        ```

        Veuillez noter que si votre conteneur existe déjà, vous devrez le supprimer et le recréer afin que les nouvelles variables d'environnement soient prises en compte.

=== "Protocole proxy"

    !!! warning "Lire attentivement"

      N'utilisez le protocole `PROXY protocol` que si vous êtes certain que votre équilibreur de charge ou proxy inverse l'envoie. **Si vous l'activez et qu'il n'est pas utilisé, vous obtiendrez des erreurs**.

    Nous supposerons ce qui suit concernant les équilibreurs de charge ou les proxies inverses (vous devrez adapter les paramètres en fonction de votre configuration) :

    - Ils utilisent le `PROXY protocol` v1 ou v2 pour définir l'adresse IP réelle
    - Ils ont des adresses IP dans les réseaux `1.2.3.0/24` et `100.64.0.0/10`

    === "Interface utilisateur Web"

        Accédez à la page **Config Globale**, sélectionnez le plugin **Real IP** et renseignez les paramètres suivants :

        <figure markdown>![Paramètres Real IP (protocole PROXY) via l'interface Web](assets/img/advanced-proxy2.png){ align=center }<figcaption>Paramètres Real IP (protocole PROXY) via l'interface Web</figcaption></figure>

        Veuillez noter qu'il est recommandé de redémarrer BunkerWeb lorsque vous modifiez des paramètres liés à la récupération de la vraie adresse IP.

    === "Linux"

        Vous devrez ajouter ces paramètres au fichier /etc/bunkerweb/variables.env :

        ```conf
        ...
        USE_REAL_IP=yes
        USE_PROXY_PROTOCOL=yes
        REAL_IP_FROM=1.2.3.0/24 100.64.0.0/16
        REAL_IP_HEADER=proxy_protocol
        ...
        ```

        Veuillez noter qu'il est recommandé de redémarrer plutôt que de recharger le service lors de la configuration des paramètres liés au protocole PROXY :

        ```shell
        sudo systemctl restart bunkerweb && \
        sudo systemctl restart bunkerweb-scheduler
        ```

    === "Tout-en-un"

        Vous devrez ajouter ces paramètres aux variables d'environnement lors de l'exécution du conteneur All-in-one :

        ```bash
        docker run -d \
            --name bunkerweb-aio \
            -v bw-storage:/data \
            -e USE_REAL_IP="yes" \
            -e USE_PROXY_PROTOCOL="yes" \
            -e REAL_IP_FROM="1.2.3.0/24 100.64.0.0/10" \
            -e REAL_IP_HEADER="proxy_protocol" \
            -p 80:8080/tcp \
            -p 443:8443/tcp \
            -p 443:8443/udp \
            bunkerity/bunkerweb-all-in-one:1.6.21-rc1
        ```

        Veuillez noter que si votre conteneur existe déjà, vous devrez le supprimer et le recréer afin que les nouvelles variables d'environnement soient prises en compte.

    === "Docker"

        Vous devrez ajouter ces paramètres aux variables d'environnement des conteneurs BunkerWeb et du Scheduler :

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ```

        Veuillez noter que si votre conteneur existe déjà, vous devrez le supprimer et le recréer afin que les nouvelles variables d'environnement soient prises en compte.

    === "Docker autoconf"

        Vous devrez ajouter ces paramètres aux variables d'environnement des conteneurs BunkerWeb et du Scheduler :

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ```

        Veuillez noter que si votre conteneur existe déjà, vous devrez le supprimer et le recréer afin que les nouvelles variables d'environnement soient prises en compte.

    === "Kubernetes"

        Vous devrez ajouter ces paramètres aux variables d'environnement des pods BunkerWeb et du Scheduler.

        Voici la partie correspondante de votre fichier `values.yaml` que vous pouvez utiliser :

        ```yaml
        bunkerweb:
          extraEnvs:
            - name: USE_REAL_IP
              value: "yes"
            - name: USE_PROXY_PROTOCOL
              value: "yes"
            - name: REAL_IP_FROM
              value: "1.2.3.0/24 100.64.0.0/10"
            - name: REAL_IP_HEADER
              value: "proxy_protocol"
        scheduler:
          extraEnvs:
            - name: USE_REAL_IP
              value: "yes"
            - name: USE_PROXY_PROTOCOL
              value: "yes"
            - name: REAL_IP_FROM
              value: "1.2.3.0/24 100.64.0.0/10"
            - name: REAL_IP_HEADER
              value: "proxy_protocol"
        ```

    === "Swarm"

        !!! warning "Obsolète"
            L'intégration Swarm est obsolète et sera supprimée dans une future version. Veuillez envisager d'utiliser l'[intégration Kubernetes](integrations.md#kubernetes) à la place.

            **Plus d'informations sont disponibles dans la [documentation de l'intégration Swarm](integrations.md#swarm).**

        Vous devrez ajouter ces paramètres aux variables d'environnement des services BunkerWeb et scheduler :

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ```

        Veuillez noter que si votre conteneur existe déjà, vous devrez le supprimer et le recréer afin que les nouvelles variables d'environnement soient prises en compte.

## Haute disponibilité et répartition de charge

Pour garantir la disponibilité de vos applications même si un serveur tombe, vous pouvez déployer BunkerWeb en cluster **HA**. Cette architecture comporte un **Manager** (Scheduler) qui orchestre la configuration et plusieurs **Workers** (instances BunkerWeb) qui traitent le trafic.

```mermaid
flowchart LR

  %% ================ Styles =================
  classDef manager     fill:#eef2ff,stroke:#4c1d95,stroke-width:1px,rx:6px,ry:6px;
  classDef component     fill:#f9fafb,stroke:#6b7280,stroke-width:1px,rx:4px,ry:4px;
  classDef lb            fill:#e0f2fe,stroke:#0369a1,stroke-width:1px,rx:6px,ry:6px;
  classDef database fill:#d1fae5,stroke:#059669,stroke-width:1px,rx:4px,ry:4px;
  classDef datastore     fill:#fee2e2,stroke:#b91c1c,stroke-width:1px,rx:4px,ry:4px;
  classDef backend       fill:#ede9fe,stroke:#7c3aed,stroke-width:1px,rx:4px,ry:4px;
  classDef client        fill:#e5e7eb,stroke:#4b5563,stroke-width:1px,rx:4px,ry:4px;

  %% Container styles
  style CLUSTER fill:#f3f4f6,stroke:#d1d5db,stroke-width:1px,stroke-dasharray:6 3;
  style WORKERS fill:none,stroke:#9ca3af,stroke-width:1px,stroke-dasharray:4 2;

  %% ============== Outside left =============
  Client["Client"]:::client
  LB["Load Balancer"]:::lb

  %% ============== Cluster ==================
  subgraph CLUSTER[" "]
    direction TB

    %% ---- Top row: Manager + Redis ----
    subgraph TOP["Manager & Data Stores"]
      direction LR
      Manager["Manager<br/>(Scheduler)"]:::manager
      BDD["BDD"]:::database
      Redis["Redis/Valkey"]:::datastore
      UI["Interface Web"]:::manager
    end

    %% ---- Middle: Workers ----
    subgraph WORKERS["Workers (BunkerWeb)"]
      direction TB
      Worker1["Worker 1"]:::component
      WorkerN["Worker N"]:::component
    end

    %% ---- Bottom: App ----
    App["App"]:::backend
  end

  %% ============ Outside right ============
  Admin["Admin"]:::client

  %% ============ Traffic & control ===========
  %% Manager / control plane
  Manager -->|API 5000| Worker1
  Manager -->|API 5000| WorkerN
  Manager -->|bwcli| Redis
  Manager -->|Config| BDD

  %% User interface (UI)
  UI -->|Config| BDD
  UI -->|Reports / Bans| Redis
  BDD --- UI
  Redis --- UI
  linkStyle 6 stroke-width:0px;
  linkStyle 7 stroke-width:0px;

  %% Workers <-> Redis
  Worker1 -->|Cache partagé| Redis
  WorkerN -->|Cache partagé| Redis

  %% Workers -> App
  Worker1 -->|Trafic légitime| App
  WorkerN -->|Trafic légitime| App

  %% Client (right side) -> Load balancer -> Workers -> App
  Client -->|Requête| LB
  LB -->|HTTP/TCP| Worker1
  LB -->|HTTP/TCP| WorkerN

  %% Admin -> UI
  UI --- Admin
  Admin -->|HTTP| UI
  linkStyle 15 stroke-width:0px;
```

!!! info "Comprendre les API BunkerWeb"
    BunkerWeb s'appuie sur deux notions d'API différentes :

    - Une **API interne** qui connecte automatiquement managers et workers pour l'orchestration. Elle est toujours activée et ne nécessite aucune configuration manuelle.
    - Un **service API** optionnel (`bunkerweb-api`) qui expose une interface REST publique pour les outils d'automatisation (bwcli, CI/CD, etc.). Il est désactivé par défaut sur les installations Linux et est indépendant des communications internes manager↔worker.

### Prérequis

Avant de mettre en place un cluster, assurez-vous de disposer de :

- **Au moins 2 hôtes Linux** avec accès root/sudo.
- **Connectivité réseau** entre les hôtes (en particulier sur le port TCP 5000 pour l'API interne).
- **L'IP ou le nom d'hôte** de l'application à protéger.
- *(Optionnel)* **Équilibreur de charge** (par ex. HAProxy) pour répartir le trafic entre les workers.

### 1. Installer le Manager

Le Manager est le cerveau du cluster. Il exécute le Scheduler, la base de données et, optionnellement, l'interface Web.

!!! warning "Sécurité de l'interface Web"
    L'interface Web écoute sur un port dédié (7000 par défaut) et ne doit être accessible qu'aux administrateurs. Si vous prévoyez de l'exposer à Internet, nous **recommandons fortement** de la protéger avec une instance BunkerWeb en frontal.

=== "Linux"

    1. **Télécharger et lancer l'installateur** sur l'hôte manager :

        ```bash
        # Télécharger le script et sa somme
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

        # Vérifier l'empreinte
        sha256sum -c install-bunkerweb.sh.sha256

        # Exécuter l'installateur
        chmod +x install-bunkerweb.sh
        sudo ./install-bunkerweb.sh
        ```

        !!! danger "Avis de sécurité"
            Vérifiez toujours l'intégrité du script avec la somme fournie avant de l'exécuter.

    2. **Sélectionnez Manager** au menu du type d'installation (utilisez ↑/↓ puis Entrée), puis suivez les invites :

        | Invite                       | Action                                                                                                                                                                                          |
        | :--------------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
        | **Instances BunkerWeb**      | Saisissez éventuellement les IP de vos nœuds worker séparées par des espaces (ex : `192.168.10.11 192.168.10.12`), ou laissez vide et ajoutez les workers plus tard.                            |
        | **Whitelist IP**             | Acceptez l'IP détectée, ou saisissez une seule adresse IPv4 locale (ex : `192.168.10.5`), pour autoriser l'accès à l'API interne.                                                               |
        | **Résolveurs DNS**           | Choisissez les fournisseurs dans la liste : **DNS4EU** et **Cloudflare** sont présélectionnés, **Quad9**, **Google** et **Custom** sont facultatifs. Enregistré dans `DNS_RESOLVERS`.           |
        | **HTTPS pour l'API interne** | **Recommandé :** choisissez **Oui** pour générer automatiquement des certificats et sécuriser les échanges manager-worker.                                                                      |
        | **Service Web UI**           | Choisissez **Oui** pour activer l'interface Web (fortement recommandé).                                                                                                                         |
        | **Utilisateur admin Web UI** | Créez un utilisateur administrateur initial lorsque l'assistant est désactivé. Le mode Manager désactive l'assistant, c'est donc recommandé sauf si vous configurez les identifiants autrement. |
        | **HTTPS Web UI**             | Générez éventuellement un certificat auto-signé pour l'écouteur de l'UI du Manager.                                                                                                             |
        | **Service API**              | Choisissez **Non** sauf besoin d'API REST publique pour des outils externes.                                                                                                                    |

        !!! note "Interface des invites"
            L'installateur utilise la TUI [gum](https://github.com/charmbracelet/gum). Au premier lancement interactif, il télécharge le binaire `gum` officiel depuis la release GitHub (SHA256 épinglé), l'exécute depuis un répertoire temporaire et supprime ce répertoire à la fin — aucun paquet système n'est installé. Utilisez les flèches + Entrée pour répondre aux invites. Passez `--no-tui` si vous préférez les invites en texte brut.

    #### Sécuriser et exposer l'UI

    Si vous avez activé l'interface Web, ne la rendez accessible qu'aux administrateurs. L'installateur peut créer l'utilisateur administrateur initial et affiche à la fin de l'exécution tout mot de passe généré. L'UI du Manager écoute par défaut sur `127.0.0.1:7000` ; exposez-la via un reverse proxy ou un tunnel SSH, ou modifiez `LISTEN_ADDR` volontairement.

    === "Hébergée sur le Manager"

        1. Si vous avez ignoré la création de l'administrateur pendant l'installation, éditez `/etc/bunkerweb/ui.env` pour définir des identifiants forts. Ne définissez `LISTEN_ADDR=0.0.0.0` que si vous exposez volontairement l'UI directement :

        ```ini
        # OVERRIDE_ADMIN_CREDS=no
        ADMIN_USERNAME=admin
        ADMIN_PASSWORD=changeme
        # FLASK_SECRET=changeme
        # TOTP_ENCRYPTION_KEYS=changeme
        LISTEN_ADDR=0.0.0.0
        # LISTEN_PORT=7000
        FORWARDED_ALLOW_IPS=127.0.0.1,::1
        # ENABLE_HEALTHCHECK=no
        ```

        !!! warning "Utilisez de vrais identifiants"
            Remplacez le nom d'utilisateur et le mot de passe d'exemple avant de démarrer le service UI en production.

        2. Redémarrez l'UI :

        ```bash
        sudo systemctl restart bunkerweb-ui
        ```

    === "Hôte externe"

        Pour plus d'isolation, installez l'UI sur un nœud séparé.

        1. Lancez l'installateur et sélectionnez le type d'installation **Web UI Only**.
        2. Éditez `/etc/bunkerweb/ui.env` pour pointer vers la base du Manager :

            ```ini
            # Configuration base de données (doit correspondre à celle du Manager)
            DATABASE_URI=mariadb+pymysql://bunkerweb:changeme@db-host:3306/bunkerweb
            # Pour PostgreSQL : postgresql://bunkerweb:changeme@db-host:5432/bunkerweb
            # Pour MySQL : mysql+pymysql://bunkerweb:changeme@db-host:3306/bunkerweb

            # Configuration Redis (si Redis/Valkey est utilisé pour la persistance)
            # Si non fourni, il est automatiquement pris depuis la base de données
            # REDIS_HOST=redis-host

            # Identifiants de sécurité
            ADMIN_USERNAME=admin
            ADMIN_PASSWORD=changeme

            # Réglages réseau
            LISTEN_ADDR=0.0.0.0
            # LISTEN_PORT=7000
            ```

        3. Redémarrez le service :

            ```bash
            sudo systemctl restart bunkerweb-ui
            ```

        !!! tip "Configuration du pare-feu"
            Assurez-vous que l'hôte UI peut joindre la base et Redis. Vous devrez peut-être ajuster les règles sur l'hôte UI ainsi que sur les hôtes base/Redis.

=== "Docker"

    Créez un fichier `docker-compose.yml` sur l'hôte manager :

    ```yaml title="docker-compose.yml"
    x-ui-env: &bw-ui-env
      # Nous ancrons les variables d'environnement pour éviter les duplications
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Pensez à mettre un mot de passe plus fort

    services:
      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-ui-env
          BUNKERWEB_INSTANCES: "192.168.1.11 192.168.1.12" # Remplacez par les IPs de vos workers
          API_WHITELIST_IP: "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16" # Autoriser les réseaux locaux
          # API_LISTEN_HTTPS: "yes" # Recommandé pour sécuriser l'API interne
          # API_TOKEN: "my_secure_token" # Optionnel : définir un token supplémentaire
          SERVER_NAME: ""
          MULTISITE: "yes"
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
        volumes:
          - bw-storage:/data # Persistance du cache et des sauvegardes
        restart: "unless-stopped"
        networks:
          - bw-db
          - bw-redis

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.6.21-rc1
        ports:
          - "7000:7000" # Exposer le port de l'UI
        environment:
          <<: *bw-ui-env
          ADMIN_USERNAME: "changeme"
          ADMIN_PASSWORD: "changeme" # Remplacez par un mot de passe plus fort
          # TOTP_ENCRYPTION_KEYS: "changeme" # Optionnel : générée dans le volume bw-ui-data si absente ; une clé fait 43 caractères
        volumes:
          - bw-ui-data:/data # Sert à conserver les secrets de l'interface web (secret Flask, clés de chiffrement TOTP, clés Biscuit)
        restart: "unless-stopped"
        networks:
          - bw-db
          - bw-redis

      bw-db:
        image: mariadb:11
        # Nous fixons la taille max des paquets pour éviter les soucis de grosses requêtes
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Remplacez par un mot de passe plus fort
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      redis: # Redis pour la persistance des rapports/bannissements/stats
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
          - bw-redis

    volumes:
      bw-data:
      bw-storage:
      redis-data:
      bw-ui-data:

    networks:
      bw-db:
        name: bw-db
      bw-redis:
        name: bw-redis
    ```

    Démarrez la pile manager :

    ```bash
    docker compose up -d
    ```

### 2. Installer les Workers

Les workers sont les nœuds qui traitent le trafic entrant.

=== "Linux"

    1. **Lancez l'installateur** sur chaque worker (mêmes commandes que pour le Manager).
    2. **Choisissez l'option 3) Worker** et répondez :

        | Invite                       | Action                                              |
        | :--------------------------- | :-------------------------------------------------- |
        | **IP du Manager**            | Saisissez l'IP du Manager (ex : `192.168.10.10`).   |
        | **HTTPS pour l'API interne** | Doit correspondre au choix du Manager (`Y` ou `N`). |

    Le worker s'enregistrera automatiquement auprès du Manager.

=== "Docker"

    Créez un fichier `docker-compose.yml` sur chaque worker :

    ```yaml title="docker-compose.yml"
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Support QUIC / HTTP3
          - "5000:5000/tcp" # Port de l'API interne
        environment:
          API_WHITELIST_IP: "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
          # API_LISTEN_HTTPS: "yes" # Recommandé pour sécuriser l'API interne (doit correspondre au Manager)
          # API_TOKEN: "my_secure_token" # Optionnel : token supplémentaire (doit correspondre au Manager)
        restart: "unless-stopped"
    ```

    Démarrez le worker :

    ```bash
    docker compose up -d
    ```

### 3. Gérer les Workers

Vous pouvez ajouter d'autres workers plus tard via l'interface Web ou la CLI.

=== "Via l'interface Web"

    1. **Ouvrez l'onglet Instances**.
    2. **Cliquez sur Add instance**.
    3. **Renseignez l'IP/hostname du worker** puis enregistrez.

    <div class="grid grid-2" markdown style="display:grid; align-items:center;">
    <figure markdown style="display:flex; flex-direction:column; justify-content:center; align-items:center; height:100%;">
      ![BunkerWeb UI - Création d'instance](assets/img/ui-ha-create-instance.webp){ width="100%" }
      <figcaption>BunkerWeb UI - Création d'instance</figcaption>
    </figure>
    <figure markdown style="display:flex; flex-direction:column; justify-content:center; align-items:center; height:100%;">
      ![BunkerWeb UI - Formulaire de création](assets/img/ui-ha-create-instance-form.webp){ width="100%" }
      <figcaption>BunkerWeb UI - Formulaire de création</figcaption>
    </figure>
    </div>

=== "Via la configuration"

    === "Linux"

        1. **Modifiez** `/etc/bunkerweb/variables.env` sur le Manager :

            ```bash
            BUNKERWEB_INSTANCES=192.168.10.11 192.168.10.12 192.168.10.13
            ```

        2. **Redémarrez le Scheduler** :

            ```bash
            sudo systemctl restart bunkerweb-scheduler
            ```

    === "Docker"

        1. **Modifiez** le fichier `docker-compose.yml` sur le Manager pour mettre à jour `BUNKERWEB_INSTANCES`.

        2. **Recréez le conteneur du Scheduler** :

            ```bash
            docker compose up -d bw-scheduler
            ```

### 4. Vérifier l'installation

=== "Linux"

    1. **Vérifier le statut** : connectez-vous à l'UI (`http://<ip-manager>:7000`) et ouvrez l'onglet **Instances**. Tous les workers doivent être **Up**.
    2. **Tester le basculement** : arrêtez BunkerWeb sur un worker (`sudo systemctl stop bunkerweb`) et vérifiez que le trafic continue de passer.

=== "Docker"

    1. **Vérifier le statut** : connectez-vous à l'UI (`http://<ip-manager>:7000`) et ouvrez l'onglet **Instances**. Tous les workers doivent être **Up**.
    2. **Tester le basculement** : arrêtez BunkerWeb sur un worker (`docker compose stop bunkerweb`) et vérifiez que le trafic continue de passer.

### 5. Répartition de charge

Pour répartir le trafic entre vos workers, utilisez un équilibreur de charge. Nous recommandons un équilibreur de couche 4 (TCP) qui supporte le **PROXY protocol** pour préserver l'IP client.

=== "HAProxy - Couche 4 (TCP)"

    Exemple de configuration **HAProxy** qui passe le trafic (mode TCP) tout en conservant l'IP client via le **PROXY protocol**.

    ```cfg title="haproxy.cfg"
    defaults
        timeout connect 5s
        timeout client 5s
        timeout server 5s

    frontend http_front
        mode tcp
        bind *:80
        default_backend http_back

    frontend https_front
        mode tcp
        bind *:443
        default_backend https_back

    backend http_back
        mode tcp
        balance roundrobin
        server worker01 192.168.10.11:80 check send-proxy-v2
        server worker02 192.168.10.12:80 check send-proxy-v2

    backend https_back
        mode tcp
        balance roundrobin
        server worker01 192.168.10.11:443 check send-proxy-v2
        server worker02 192.168.10.12:443 check send-proxy-v2
    ```

=== "HAProxy - Couche 7 (HTTP)"

    Exemple de configuration **HAProxy** pour la répartition en couche 7 (HTTP). Elle ajoute l'en-tête `X-Forwarded-For` pour que BunkerWeb récupère l'IP client.

    ```cfg title="haproxy.cfg"
    defaults
        timeout connect 5s
        timeout client 5s
        timeout server 5s

    frontend http_front
        mode http
        bind *:80
        default_backend http_back

    frontend https_front
        mode http
        bind *:443
        default_backend https_back

    backend http_back
        mode http
        balance roundrobin
        option forwardfor
        server worker01 192.168.10.11:80 check
        server worker02 192.168.10.12:80 check

    backend https_back
        mode http
        balance roundrobin
        option forwardfor
        server worker01 192.168.10.11:443 check
        server worker02 192.168.10.12:443 check
    ```

Rechargez HAProxy une fois la configuration enregistrée :

```bash
sudo systemctl restart haproxy
```

Pour plus d'informations, consultez la [documentation officielle HAProxy](http://docs.haproxy.org/).

!!! tip "Configurer l'IP réelle"
    N'oubliez pas de configurer BunkerWeb pour récupérer la véritable IP client (via PROXY protocol ou l'en-tête X-Forwarded-For).

    Reportez-vous à la section [Derrière l'équilibreur de charge ou le proxy inverse](#behind-load-balancer-or-reverse-proxy) pour vérifier que vous utilisez la bonne IP client.

    Consultez `/var/log/bunkerweb/access.log` sur chaque worker pour confirmer que les requêtes proviennent du réseau PROXY protocol et que les deux workers se partagent la charge. Votre cluster BunkerWeb est maintenant prêt pour la production avec haute disponibilité.

### 6. IP flottante avec keepalived (sans équilibreur de charge)

Sans équilibreur de charge, vous pouvez exécuter les workers en mode actif/passif avec [keepalived](https://www.keepalived.org/). Une adresse IP virtuelle (VIP) bascule entre les workers via VRRP, le DNS pointe vers la VIP et seul le worker qui la détient traite le trafic. C'est une alternative à la [section 5](#5-repartition-de-charge) : le trafic n'est pas réparti entre les workers, mais un worker en panne est remplacé en quelques secondes.

Les exemples ci-dessous utilisent la VIP `192.168.10.100`, `worker01` (`192.168.10.11`, master) et `worker02` (`192.168.10.12`, backup).

**Installer keepalived** sur chaque worker :

```bash
# Debian / Ubuntu
sudo apt install keepalived
# RHEL / Fedora
sudo dnf install keepalived
```

Le script de vérification d'état de BunkerWeb, appelé avec l'argument `ok`, renvoie le code `0` lorsque l'instance répond `ok` sur `http://127.0.0.1:6000/healthz`. `ok` signifie que NGINX fonctionne et que l'instance a reçu sa configuration, y compris pendant l'application d'une nouvelle configuration alors qu'elle sert encore la précédente (à partir de la version 1.6.16). Le script renvoie le code `1` tant que l'instance est en état `loading` ou que NGINX est arrêté. Sans argument, le script accepte également `loading`. N'utilisez donc pas cette forme ici : un worker qui vient de démarrer prendrait la VIP et afficherait la page « Generating... ».

=== "Linux"

    ```bash
    /usr/share/bunkerweb/helpers/healthcheck.sh ok
    ```

=== "Docker"

    ```bash
    /usr/bin/docker compose -f /path/to/docker-compose.yml exec -T bunkerweb /usr/share/bunkerweb/helpers/healthcheck.sh ok
    ```

**Configurer keepalived.** Créez le fichier `/etc/keepalived/keepalived.conf` sur chaque worker. Adaptez `interface` à l'interface réseau (voir `ip addr`) et utilisez les mêmes valeurs pour `virtual_router_id` et `auth_pass` sur les deux workers. Dans l'onglet Docker, remplacez la ligne `script` par la commande `docker compose` ci-dessus (keepalived avertit si le binaire n'est pas indiqué avec son chemin complet).

=== "worker01 (master)"

    ```cfg title="/etc/keepalived/keepalived.conf"
    global_defs {
        enable_script_security
        script_user root
    }

    vrrp_script chk_bunkerweb {
        script "/usr/share/bunkerweb/helpers/healthcheck.sh ok"
        interval 2
        fall 2
        rise 2
    }

    vrrp_instance VI_BUNKERWEB {
        state MASTER
        interface eth0
        virtual_router_id 51
        priority 110
        advert_int 1
        authentication {
            auth_type PASS
            auth_pass changeme
        }
        virtual_ipaddress {
            192.168.10.100/24
        }
        track_script {
            chk_bunkerweb
        }
    }
    ```

=== "worker02 (backup)"

    ```cfg title="/etc/keepalived/keepalived.conf"
    global_defs {
        enable_script_security
        script_user root
    }

    vrrp_script chk_bunkerweb {
        script "/usr/share/bunkerweb/helpers/healthcheck.sh ok"
        interval 2
        fall 2
        rise 2
    }

    vrrp_instance VI_BUNKERWEB {
        state BACKUP
        interface eth0
        virtual_router_id 51
        priority 100
        advert_int 1
        authentication {
            auth_type PASS
            auth_pass changeme
        }
        virtual_ipaddress {
            192.168.10.100/24
        }
        track_script {
            chk_bunkerweb
        }
    }
    ```

Le contrôle n'a pas de `weight` : deux échecs consécutifs (environ 4 secondes) font passer le nœud à l'état `FAULT` et lui font libérer la VIP. `script_user root` est nécessaire pour exécuter `docker compose exec`. `enable_script_security` accepte le script parce que les fichiers BunkerWeb ne sont pas modifiables par les autres utilisateurs. Le `auth_pass` VRRP est transmis en clair et protège uniquement contre les erreurs de configuration ; gardez donc les workers sur un réseau de confiance.

!!! note "BunkerWeb 1.6.15"
    Avec la version 1.6.15, `/healthz` répond `loading` sur tous les workers pendant environ 5 secondes à chaque rechargement. Utilisez `fall 4` et `interval 2` au lieu de `fall 2` pour qu'un rechargement ne place pas les deux workers en état `FAULT`.

Démarrez keepalived sur les deux workers :

```bash
sudo systemctl enable --now keepalived
```

!!! info "Pare-feu"
    VRRP utilise le protocole IP `112` (ce n'est ni un port TCP ni UDP). Autorisez ce protocole entre les workers, ainsi que les ports `80` et `443` vers les clients.

!!! tip "IP réelle"
    Les clients se connectent directement à la VIP : aucune configuration du PROXY protocol ou de `X-Forwarded-For` n'est nécessaire. Par défaut, BunkerWeb voit l'adresse IP réelle du client.

**Vérifier le basculement :**

1. Sur `worker01`, exécutez `ip addr show eth0`. La VIP `192.168.10.100` doit apparaître.
2. Arrêtez BunkerWeb sur `worker01` : `sudo systemctl stop bunkerweb` (Linux) ou `docker compose stop bunkerweb` (Docker).
3. Après quelques secondes, la VIP disparaît de `worker01` et apparaît sur `worker02`. Lors de nos tests, les clients ont récupéré en environ 4 secondes à l'arrêt du conteneur et en environ 7 secondes lorsque seul le contrôle d'état échouait.
4. Redémarrez BunkerWeb. `worker01` ne reprend la VIP qu'une fois son contrôle réussi ; il ne traite donc jamais le trafic pendant son chargement.
5. Suivez les changements d'état avec `sudo journalctl -u keepalived -f`.

### Points de vigilance

- **Sidecar Docker.** Si keepalived s'exécute dans un conteneur avec `network_mode: "service:bunkerweb"`, il perd son interface réseau au redémarrage du conteneur BunkerWeb et ne récupère jamais la VIP. Ajouter `depends_on: { bunkerweb: { condition: service_started, restart: true } }` au service keepalived ne couvre que les redémarrages effectués par Compose (`docker compose restart` ou `up`). Cela ne couvre ni un redémarrage automatique dû à la politique de redémarrage Docker (crash, manque de mémoire), ni un simple `docker restart`. Dans ces cas, redémarrez ensemble les conteneurs keepalived et BunkerWeb, ou exécutez keepalived sur l'hôte comme dans l'onglet Docker ci-dessus.
- **Manager indisponible.** Les workers qui ont déjà leur configuration continuent de répondre `ok` et conservent la VIP. Un worker qui redémarre pendant l'indisponibilité du manager reste en état `loading` et ne détient donc pas la VIP. Si les deux redémarrent, aucun worker n'est éligible et le service reste indisponible jusqu'au retour du manager.
- **Configuration.** Le manager envoie la configuration aux deux workers quel que soit l'état de la VIP ; le worker de secours dispose donc déjà des derniers réglages lorsqu'il prend le relais.
- **État partagé.** Les bannissements, compteurs et sessions sont propres à chaque worker. Un client banni sur `worker01` ne l'est pas sur `worker02` après un basculement. Activez Redis (`USE_REDIS=yes`, voir les paramètres Redis/Valkey) et utilisez la même instance Redis pour les deux workers afin de partager les bannissements et les compteurs. Redis seul ne permet pas de conserver les sessions d'un worker à l'autre : `SESSIONS_SECRET` et `SESSIONS_NAME` valent `random` par défaut et sont générés pour chaque instance. Définissez des valeurs fixes identiques pour les deux workers sur le manager (ce sont des paramètres globaux transmis aux deux workers).
- **Let's Encrypt.** Le jeton de challenge HTTP est envoyé à chaque instance enregistrée dans le manager ; les deux workers peuvent donc y répondre.

## Utilisation de mécanismes de résolution DNS personnalisés

La configuration NGINX de BunkerWeb peut être personnalisée pour utiliser différents résolveurs DNS en fonction de vos besoins. Cela peut être particulièrement utile dans divers scénarios :

1. Pour respecter les entrées de votre `/etc/hosts` fichier local
2. Lorsque vous devez utiliser des serveurs DNS personnalisés pour certains domaines
3. Pour s'intégrer à des solutions de mise en cache DNS locales

### Utilisation de systemd-resolved

De nombreux systèmes Linux modernes utilisent `systemd-resolved` la résolution DNS. Si vous souhaitez que BunkerWeb respecte le contenu de votre `/etc/hosts` fichier et utilise le mécanisme de résolution DNS du système, vous pouvez le configurer pour utiliser le service DNS local résolu par systemd.

Pour vérifier que systemd-resolved est en cours d'exécution sur votre système, vous pouvez utiliser :

```bash
systemctl status systemd-resolved
```

Pour activer systemd-resolved comme résolveur DNS dans BunkerWeb, définissez le `DNS_RESOLVERS` paramètre sur `127.0.0.53`, qui est l'adresse d'écoute par défaut pour systemd-resolved :

=== "Interface utilisateur Web"

    Accédez à la page **Config Globale** et définissez les résolveurs DNS sur `127.0.0.53`

    <figure markdown>![Paramètres des résolveurs DNS via l'interface Web](assets/img/advanced-dns-resolvers.png){ align=center }<figcaption>Paramètres des résolveurs DNS via l'interface Web</figcaption></figure>

=== "Linux"

    Vous devrez modifier le fichier /etc/bunkerweb/variables.env :

    ```conf
    ...
    DNS_RESOLVERS=127.0.0.53
    ...
    ```

    Après avoir effectué cette modification, rechargez le Scheduler pour appliquer la configuration :

    ```shell
    sudo systemctl reload bunkerweb-scheduler
    ```

### Utilisation de dnsmasq

[dnsmasq](http://www.thekelleys.org.uk/dnsmasq/doc.html) est un serveur DNS, DHCP et TFTP léger qui est couramment utilisé pour la mise en cache et la personnalisation du DNS local. C'est particulièrement utile lorsque vous avez besoin de plus de contrôle sur votre résolution DNS que celui fourni par systemd-resolved.

=== "Linux"

    Tout d'abord, installez et configurez dnsmasq sur votre système Linux :

    === "Debian/Ubuntu"

        ```bash
        # Installer dnsmasq
        sudo apt-get update && sudo apt-get install dnsmasq

        # Configurer dnsmasq pour qu'il écoute uniquement sur localhost
        echo "listen-address=127.0.0.1" | sudo tee -a /etc/dnsmasq.conf
        echo "bind-interfaces" | sudo tee -a /etc/dnsmasq.conf

        # Ajouter des entrées DNS personnalisées si nécessaire
        echo "address=/custom.example.com/192.168.1.10" | sudo tee -a /etc/dnsmasq.conf

        # Redémarrer dnsmasq
        sudo systemctl restart dnsmasq
        sudo systemctl enable dnsmasq
        ```

    === "RHEL/Fedora"

        ```bash
        # Installer dnsmasq
        sudo dnf install dnsmasq

        # Configurer dnsmasq pour qu'il écoute uniquement sur localhost
        echo "listen-address=127.0.0.1" | sudo tee -a /etc/dnsmasq.conf
        echo "bind-interfaces" | sudo tee -a /etc/dnsmasq.conf

        # Ajouter des entrées DNS personnalisées si nécessaire
        echo "address=/custom.example.com/192.168.1.10" | sudo tee -a /etc/dnsmasq.conf

        # Redémarrer dnsmasq
        sudo systemctl restart dnsmasq
        sudo systemctl enable dnsmasq
        ```

    Ensuite, configurez BunkerWeb pour utiliser dnsmasq en définissant `DNS_RESOLVERS` sur `127.0.0.1` :

    === "Web UI"

        Accédez à la page **Config Globale** et sélectionnez le plugin **NGINX**, puis définissez les résolveurs DNS sur `127.0.0.1`.

        <figure markdown>![Paramètres des résolveurs DNS via l'interface Web](assets/img/advanced-dns-resolvers2.png){ align=center }<figcaption>Paramètres des résolveurs DNS via l'interface Web</figcaption></figure>

    === "Linux"

        Vous devrez modifier le fichier `/etc/bunkerweb/variables.env` :

        ```conf
        ...
        DNS_RESOLVERS=127.0.0.1
        ...
        ```

        Après avoir effectué cette modification, rechargez le Scheduler pour appliquer la configuration :

        ```shell
        sudo systemctl reload bunkerweb-scheduler
        ```

=== "Tout-en-un"

    Lorsque vous utilisez l'image All-in-one, exécutez dnsmasq dans un conteneur séparé et configurez BunkerWeb pour l'utiliser :

    ```bash
    # Créer un réseau dédié à la communication DNS
    docker network create bw-dns

    # Lancer dnsmasq avec le résolveur intégré de Docker (127.0.0.11) en amont, pour que les noms de conteneurs restent résolus
    # DNS2 est vidé car l'image définit un résolveur public par défaut
    docker run -d \
        --name dnsmasq \
        --network bw-dns \
        -e DNS1="127.0.0.11" \
        -e DNS2="" \
        -e CACHE_SIZE="10000" \
        --cap-add=NET_ADMIN \
        --restart=always \
        dockurr/dnsmasq

    # Lancer BunkerWeb All-in-one avec dnsmasq comme résolveur DNS
    # Les conteneurs de vos applications doivent aussi rejoindre bw-dns
    docker run -d \
        --name bunkerweb-aio \
        --network bw-dns \
        -v bw-storage:/data \
        -e DNS_RESOLVERS="dnsmasq" \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        -p 443:8443/udp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

=== "Docker"

    Ajoutez un service dnsmasq à votre fichier docker-compose et configurez BunkerWeb pour l'utiliser :

    ```yaml
    services:
      dnsmasq:
        image: dockurr/dnsmasq
        container_name: dnsmasq
        environment:
          # Résolveur intégré de Docker en amont, pour que les noms de conteneurs restent résolus
          DNS1: "127.0.0.11"
          # Vidé car l'image définit un résolveur public par défaut
          DNS2: ""
          CACHE_SIZE: "10000"
        cap_add:
          - NET_ADMIN
        restart: always
        networks:
          - bw-dns
          - bw-services # Nécessaire pour résoudre les noms de vos applications

      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ...
        environment:
          DNS_RESOLVERS: "dnsmasq"
        ...
        networks:
          - bw-universe
          - bw-services
          - bw-dns

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        ...
        environment:
          DNS_RESOLVERS: "dnsmasq"
        ...
        networks:
          - bw-universe
          - bw-dns

    networks:
      # ...réseaux existants...
      bw-dns:
        name: bw-dns
    ```

!!! warning "Ne publiez pas le port 53"
    BunkerWeb joint dnsmasq par le réseau Docker. Publier le port 53 sur un hôte public crée un résolveur ouvert.

## DNS inverse et performances DNS {#reverse-dns-performance}

Certaines règles d'accès identifient un client par le nom d'hôte derrière son adresse. Trouver ce nom est une requête DNS (une résolution inverse, ou PTR) qui s'exécute pendant que la requête du client attend. Un résolveur lent ou injoignable se traduit donc par des premières requêtes lentes.

### Quand BunkerWeb effectue une résolution inverse

| Fonction  | Paramètre             | Valeur par défaut                                | Adresses publiques seulement    |
| --------- | --------------------- | ------------------------------------------------ | ------------------------------- |
| Whitelist | `WHITELIST_RDNS`      | Une liste de moteurs de recherche et de services | `WHITELIST_RDNS_GLOBAL` (`yes`) |
| Blacklist | `BLACKLIST_RDNS`      | `.shodan.io .censys.io`                          | `BLACKLIST_RDNS_GLOBAL` (`yes`) |
| Greylist  | `GREYLIST_RDNS`       | Vide                                             | `GREYLIST_RDNS_GLOBAL` (`yes`)  |
| Antibot   | `ANTIBOT_IGNORE_RDNS` | Vide                                             | `ANTIBOT_RDNS_GLOBAL` (`yes`)   |

Avec les paramètres par défaut, BunkerWeb recherche le nom de chaque nouvelle adresse cliente publique, car les listes de la whitelist et de la blacklist ne sont pas vides.

- Un plugin n'envoie aucune requête pour une adresse qui correspond à sa propre liste d'IP (`WHITELIST_IP`, `BLACKLIST_IP`, `GREYLIST_IP`, `ANTIBOT_IGNORE_IP`, ou les `*_IP_URLS` correspondantes pour les trois premières). `BLACKLIST_IGNORE_IP` n'empêche pas la requête.
- Une réponse sert à tous les plugins et services de l'instance pendant une heure, quel que soit le TTL de l'enregistrement. Chaque service retient aussi son verdict pour une adresse pendant 24 heures au maximum.
- Un rechargement vide ces caches. Avec `USE_REDIS=yes`, les réponses DNS restent dans Redis et survivent au rechargement.
- Lorsque le nom se termine par l'un de vos suffixes, BunkerWeb résout aussi ce nom pour confirmer qu'il renvoie bien au client, ce qui protège contre les enregistrements PTR falsifiés. La liste de blocage de la blacklist ne vérifie que le nom.

### Ce que cela coûte

BunkerWeb envoie chaque requête une fois et attend une seconde. Une résolution en échec (délai dépassé, `SERVFAIL`, `REFUSED`) est retenue pendant `DNS_FAILURE_CACHE_TIME` secondes (`60` par défaut, de `1` à `3600`) : une durée plus longue protège les requêtes pendant une panne et retarde le rétablissement. Plusieurs premières requêtes simultanées d'une même adresse peuvent chacune envoyer la requête DNS. Une adresse sans enregistrement PTR est une réponse normale, mise en cache une heure comme un nom.

Le plugin DNSBL, activé par défaut, envoie une requête par liste de `DNSBL_LIST` pour chaque nouvelle adresse publique, en plus de la résolution inverse.

### Retrouver les résolutions dans les journaux

Les échecs apparaissent au niveau par défaut `LOG_LEVEL=notice` et nomment le résolveur :

```text
error while doing reverse DNS query for 203.0.113.10 : failed to receive reply from UDP server 192.0.2.53:53: timeout
```

Les décisions prises à partir d'un nom aussi :

```text
denied access from blacklist : IP is blacklisted (info : rDNS .shodan.io)
whitelist returned status 0 : IP is whitelisted (info : rDNS .googlebot.com)
```

Avec `LOG_LEVEL=info`, vous voyez aussi les lectures de cache pour `rdns_<address>`. Pour voir chaque requête avec son temps de réponse, activez la journalisation des requêtes sur votre résolveur.

### Choisir vos résolveurs

`DNS_RESOLVERS` (`127.0.0.11` par défaut) est utilisé par NGINX et par les plugins de sécurité.

- **Une seconde adresse n'est pas un secours.** Chaque résolution d'un plugin de sécurité choisit un résolveur dans la liste et n'en essaie pas un autre en l'absence de réponse. Avec un résolveur en panne sur deux, attendez-vous à un délai dépassé pour environ la moitié des résolutions.
- **Toutes les entrées doivent donner les mêmes réponses.** Ne mélangez pas un résolveur qui connaît vos noms internes avec un résolveur public.
- **Autorisez aussi TCP sur le port 53.** Les réponses volumineuses sont redemandées en TCP.
- **Pensez à la vie privée.** Les résolutions inverses et DNSBL envoient les adresses de vos visiteurs au résolveur. Les résolveurs configurés par l'installation Linux sont publics.
- **Pensez aux fournisseurs DNSBL.** Spamhaus refuse les requêtes de plusieurs résolveurs publics, et la liste `DNSBL_LIST` par défaut contient deux zones Spamhaus. BunkerWeb ne considère pas un refus comme une inscription et ne journalise rien : ces listes ne bloquent alors rien. Testez avec `dig +short 2.0.0.127.zen.spamhaus.org @<resolver>` : un résolveur fonctionnel renvoie des adresses commençant par `127.0.0.`. Voir les [codes de retour Spamhaus](https://www.spamhaus.org/resource-hub/dnsbl/using-our-public-mirrors-check-your-return-codes-now/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs).

### Faire tourner un résolveur cache à côté de BunkerWeb

Un résolveur cache n'accélère pas la première résolution d'une adresse. Il aide quand la même question revient : après un rechargement, après l'heure du cache propre à BunkerWeb, ou depuis une seconde instance.

- **Docker et All-in-one :** suivez [Utilisation de dnsmasq](#utilisation-de-dnsmasq). Ses exemples gardent le résolveur intégré de Docker en amont.
- **Linux :** suivez [Utilisation de dnsmasq](#utilisation-de-dnsmasq), puis ajoutez `cache-size=10000` à `/etc/dnsmasq.conf` (150 entrées par défaut) et redémarrez dnsmasq.
- **Kubernetes :** gardez `DNS_RESOLVERS` sur le Service DNS du cluster. [NodeLocal DNSCache](https://kubernetes.io/docs/tasks/administer-cluster/nodelocaldns/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) ajoute un cache sur chaque nœud, et sa page indique quand les clients doivent utiliser à la place l'adresse locale au nœud. Son manifeste standard conserve les réponses inverses 30 secondes au maximum.

### Utiliser des listes d'IP plutôt que des noms

Plusieurs opérateurs de robots publient leurs plages d'adresses en JSON. Le scheduler télécharge ces fichiers grâce aux paramètres `*_IP_URLS`, et la comparaison d'une adresse ne demande aucune requête DNS.

| Opérateur        | Plages publiées                                                                                                                                                                                                                                                                                                                                                                           | Remplace le suffixe                           |
| ---------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------- |
| Robots de Google | [common-crawlers.json](https://developers.google.com/static/crawling/ipranges/common-crawlers.json), [special-crawlers.json](https://developers.google.com/static/crawling/ipranges/special-crawlers.json) ([comment vérifier](https://developers.google.com/crawling/docs/crawlers-fetchers/verify-google-requests?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs)) | `.googlebot.com`, une partie de `.google.com` |
| Bing             | [bingbot.json](https://www.bing.com/toolbox/bingbot.json) (IPv4)                                                                                                                                                                                                                                                                                                                          | `.search.msn.com`                             |
| Yahoo            | [common-crawlers.json](https://s.yimg.com/bo/crawling/ipranges/common-crawlers.json) (IPv4)                                                                                                                                                                                                                                                                                               | `.crawl.yahoo.net`                            |
| OpenAI           | [gptbot.json](https://openai.com/gptbot.json), [searchbot.json](https://openai.com/searchbot.json), [chatgpt-user.json](https://openai.com/chatgpt-user.json) (IPv4)                                                                                                                                                                                                                      | Aucun                                         |
| Anthropic        | [bots.json](https://claude.com/crawling/bots.json) (IPv4)                                                                                                                                                                                                                                                                                                                                 | Aucun                                         |
| Perplexity       | [perplexitybot.json](https://www.perplexity.ai/perplexitybot.json), [perplexity-user.json](https://www.perplexity.ai/perplexity-user.json) (IPv4)                                                                                                                                                                                                                                         | Aucun                                         |

Le fragment `#ipv4Prefix&ipv6Prefix` ne conserve que les valeurs placées sous ces deux clés :

```conf
WHITELIST_IP_URLS=https://developers.google.com/static/crawling/ipranges/common-crawlers.json#ipv4Prefix&ipv6Prefix https://developers.google.com/static/crawling/ipranges/special-crawlers.json#ipv4Prefix&ipv6Prefix https://www.bing.com/toolbox/bingbot.json#ipv4Prefix&ipv6Prefix https://s.yimg.com/bo/crawling/ipranges/common-crawlers.json#ipv4Prefix&ipv6Prefix
WHITELIST_URLS_REFRESH_INTERVAL=24h
```

!!! warning "Une adresse en liste blanche saute les contrôles de sécurité"
    N'ajoutez que les plages de clients que vous voulez laisser passer sans aucun contrôle. N'ajoutez ni le fichier `goog.json` de Google ni ceux des fetchers déclenchés par les utilisateurs : ils couvrent bien plus que les robots.

Pour Censys, ses [systèmes autonomes publiés](https://docs.censys.com/docs/opt-out-of-data-collection?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) remplacent le nom sans aucune requête DNS : `BLACKLIST_ASN=398324 398705 398722`. Pour Shodan, il n'y a pas de plages à donner ici : le blocage repose donc sur `.shodan.io`.

Les listes d'IP seules n'arrêtent pas les résolutions : une adresse absente de toutes les listes est encore résolue tant que la liste de DNS inverse du plugin n'est pas vide.

### Désactiver le DNS inverse

Si les résolutions coûtent plus que ce que les règles vous apportent, videz les listes sur tous les services : une seule liste non vide suffit à envoyer la requête.

```conf
WHITELIST_RDNS=
BLACKLIST_RDNS=
```

Laissez aussi vides `GREYLIST_RDNS`, `ANTIBOT_IGNORE_RDNS` et les paramètres `*_RDNS_URLS`. Vous perdez :

- la mise en liste blanche automatique des moteurs de recherche et services par défaut. Ils ne sont pas bloqués, mais passent désormais par vos contrôles de sécurité comme n'importe quel client. Google, Bing et Yahoo peuvent être rétablis avec les listes d'IP ci-dessus, et `WHITELIST_ASN` garde son entrée par défaut ;
- le blocage de Shodan par nom, et celui de Censys sauf si vous définissez `BLACKLIST_ASN`.

## Configurations personnalisées {#custom-configurations}

Pour personnaliser et ajouter des configurations personnalisées à BunkerWeb, vous pouvez profiter de sa base NGINX. Des configurations NGINX personnalisées peuvent être ajoutées dans différents contextes NGINX, y compris des configurations pour le pare-feu d'applications Web (WAF) ModSecurity, qui est un composant central de BunkerWeb. Vous trouverez plus de détails sur les configurations de ModSecurity [ici](features.md#custom-configurations).

Voici les types de configurations personnalisées disponibles :

- **http** : Configurations au niveau HTTP de NGINX.
- **server-http** : configurations au niveau HTTP/Server de NGINX.
- **default-server-http**: configurations au niveau du serveur de NGINX, en particulier pour le "serveur par défaut" lorsque le nom de client fourni ne correspond à aucun nom de serveur dans `SERVER_NAME`.
- **modsec-crs**: Configurations appliquées avant le chargement de l'ensemble de règles de base OWASP.
- **modsec**: configurations appliquées après le chargement de l'ensemble de règles de base OWASP ou utilisées lorsque l'ensemble de règles de base n'est pas chargé.
- **crs-plugins-before**: Configurations pour les plugins CRS, appliquées avant le chargement des plugins CRS.
- **crs-plugins-after**: Configurations pour les plugins CRS, appliquées après le chargement des plugins CRS.
- **stream** : Configurations au niveau du flux de NGINX.
- **server-stream** : Configurations au niveau Stream/Server de NGINX.

Les configurations personnalisées peuvent être appliquées globalement ou spécifiquement pour un serveur particulier, en fonction du contexte applicable et de l'activation ou non du [mode multisite](features.md#multisite-mode) .

La méthode d'application des configurations personnalisées dépend de l'intégration utilisée. Cependant, le processus sous-jacent implique l'ajout de fichiers avec le `.conf` suffixe à des dossiers spécifiques. Pour appliquer une configuration personnalisée à un serveur spécifique, le fichier doit être placé dans un sous-dossier nommé d'après le nom du serveur principal.

Certaines intégrations offrent des moyens plus pratiques d'appliquer des configurations, par exemple à l'aide de [Configs](https://docs.docker.com/engine/swarm/configs/) dans Docker Swarm ou de [ConfigMap](https://kubernetes.io/docs/concepts/configuration/configmap/) dans Kubernetes. Ces options offrent des approches plus simples pour la gestion et l'application des configurations.

!!! info "Fichiers manuels et marqueur `.bw-managed`"
    Le scheduler enregistre en base de données les fichiers `.conf` trouvés dans le dossier source manuel (`/etc/bunkerweb/configs`) et y crée un fichier marqueur caché `.bw-managed`. Conservez ce marqueur avec le dossier ou le volume :

    - Avec le marqueur, un scan complet qui ne trouve aucun fichier `.conf` supprime de la base la dernière configuration personnalisée manuelle : supprimer à la main le dernier fichier fonctionne.
    - Sans le marqueur, un dossier vide ou absent n'est pas interprété comme une suppression : le scheduler restaure les fichiers depuis la base de données.
    - Un scan qui échoue ou qui ne peut pas lire une partie du dossier ne modifie rien : les fichiers et les lignes de la base restent en l'état.

    Lorsque `USE_MODSECURITY_GLOBAL_CRS=yes`, les fichiers `modsec-crs`, `crs-plugins-before` et `crs-plugins-after` placés dans un sous-dossier de service ne sont pas chargés. Le scheduler les conserve sur le disque et en base de données, inactifs, et les recharge dès que vous désactivez le CRS global.

!!! info "Vos seuils d'anomalie l'emportent sur les modèles de niveau de sécurité"
    Les modèles `low`, `medium` et `high` ne remplacent que la valeur par défaut du Core Rule Set. Un seuil de score d'anomalie, ou avec `high` un niveau de paranoïa de détection, que vous définissez dans une configuration personnalisée `modsec-crs`, `modsec` ou `crs-plugins-*`, ou via un plugin CRS, l'emporte. Les seuils entrant et sortant sont indépendants : celui que vous ne définissez pas conserve la valeur du modèle.

    Un cas ne peut pas être distingué de « non défini » : une configuration `modsec` chargée avant celle du modèle (une globale, ou une de service dont le nom est classé avant `anomaly_score`), ou sans CRS global une `crs-plugins-after`, qui fixe exactement la valeur par défaut du CRS, soit un seuil entrant de 5, un seuil sortant de 4 ou un niveau de paranoïa de détection de 1. Le modèle la remplace quand même. Définissez une telle valeur dans une configuration `modsec-crs`, ou dans une configuration `modsec` de service nommée `anomaly_score`, qui remplace le fichier du modèle.

    Les ID de règle des modèles `low`, `medium` et `high` ont changé : 900110 et 900001 sont devenus 9803000 à 9803003 (`low` : 9803000 et 9803001, `high` : 9803002 et 9803003, `medium` n'a plus de règle). Un `SecRuleRemoveById` existant doit nommer les nouveaux ID.

=== "Interface utilisateur Web"

    Accédez à la page **Configs**, cliquez sur **Create new custom config**, puis choisissez s'il s'agit d'une configuration globale ou spécifique à un service, le type de configuration et le nom de la configuration :

    <figure markdown>![Configurations personnalisées via l'interface Web](assets/img/advanced-config.png){ align=center }<figcaption>Configurations personnalisées via l'interface Web</figcaption></figure>

    N'oubliez pas de cliquer sur le bouton `💾 Enregistrer`.

=== "Linux"

    Lorsque vous utilisez l'intégration [Linux](integrations.md#linux), les configurations personnalisées doivent être écrites dans le dossier `/etc/bunkerweb/configs`.

    Voici un exemple pour server-http/hello-world.conf :

    ```nginx
    location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }
    ```

    Comme BunkerWeb s'exécute en tant qu'utilisateur non privilégié (nginx:nginx), vous devrez modifier les permissions :

    ```shell
    chown -R root:nginx /etc/bunkerweb/configs && \
    chmod -R 770 /etc/bunkerweb/configs
    ```

    Vérifions maintenant l'état du Scheduler :

    ```shell
    systemctl status bunkerweb-scheduler
    ```

    S'ils sont déjà en cours d'exécution, nous pouvons le recharger :

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

    Sinon, nous devrons le démarrer :

    ```shell
    systemctl start bunkerweb-scheduler
    ```

    !!! info "Le rechargement relit le dossier"
        Un rechargement relit `/etc/bunkerweb/configs` : les fichiers qui y sont créés, modifiés ou supprimés sont appliqués et enregistrés en base de données. Une configuration appartenant à l'interface web ou à l'API conserve son propriétaire, seul son contenu est actualisé depuis le fichier.

    **D'où NGINX inclut chaque type**

    NGINX inclut les fichiers directement depuis les sous-dossiers de `/etc/bunkerweb/configs` ; BunkerWeb ne les copie pas dans `/etc/nginx`. Le Scheduler écrit dans ces mêmes dossiers les configurations créées dans l'interface web ou via l'API. En mode multisite, un fichier qui ne concerne qu'un service va dans un sous-dossier supplémentaire portant le premier nom du `SERVER_NAME` de ce service, par exemple `server-http/www.example.com/hello-world.conf`.

    | Type                  | Dossier dans `/etc/bunkerweb/configs` | Inclus dans                                                                                      | Sous-dossier par service |
    | --------------------- | ------------------------------------- | ------------------------------------------------------------------------------------------------ | ------------------------ |
    | `http`                | `http/`                               | bloc `http` de `nginx.conf`, après les configurations du cœur et des plugins                     | Non                      |
    | `stream`              | `stream/`                             | bloc `stream` de `nginx.conf`, après les configurations du cœur et des plugins                   | Non                      |
    | `default-server-http` | `default-server-http/`                | serveur par défaut (`default-server-http.conf`), après les configurations du cœur et des plugins | Non                      |
    | `server-http`         | `server-http/`                        | chaque bloc `server` HTTP (`server.conf`)                                                        | Oui                      |
    | `server-stream`       | `server-stream/`                      | chaque bloc `server` stream (`server-stream.conf`)                                               | Oui                      |
    | `modsec`              | `modsec/`                             | règles ModSecurity, après le Core Rule Set                                                       | Oui                      |
    | `modsec-crs`          | `modsec-crs/`                         | règles ModSecurity, avant les règles du Core Rule Set                                            | Oui, voir la note        |
    | `crs-plugins-before`  | `crs-plugins-before/`                 | règles ModSecurity, avant les plugins du CRS                                                     | Oui, voir la note        |
    | `crs-plugins-after`   | `crs-plugins-after/`                  | règles ModSecurity, après les plugins du CRS                                                     | Oui, voir la note        |

    `modsec-crs` n'est lu que si `USE_MODSECURITY_CRS=yes`. `crs-plugins-before` et `crs-plugins-after` exigent en plus `USE_MODSECURITY_CRS_PLUGINS=yes` et une version du Core Rule Set autre que la 3. Avec `USE_MODSECURITY_GLOBAL_CRS=yes`, ces trois types sont chargés une seule fois pour tous les services : seul le dossier de premier niveau est lu et un sous-dossier de service est ignoré. `modsec` garde son sous-dossier de service.

    **Vérifier qu'un fichier est actif**

    Utilisez `nginx -T` pour vérifier que NGINX inclut votre fichier depuis le disque et que les chemins d'inclusion sont corrects. Cette commande teste et affiche les fichiers de configuration actuels sur le disque, pas la configuration chargée par les processus workers en cours d'exécution. NGINX signale chaque fichier inclus par une ligne `# configuration file <chemin>:` :

    ```shell
    sudo nginx -T 2>&1 | grep -A 3 "configuration file /etc/bunkerweb/configs/server-http/hello-world.conf"
    ```

    Si rien ne s'affiche, vérifiez le dossier, le suffixe `.conf` et les permissions, puis rechargez à nouveau le Scheduler.

    Pour confirmer que le fichier est appliqué, vérifiez que le journal du Scheduler (`journalctl -u bunkerweb-scheduler`) indique un rechargement réussi et que l'interface web ne signale pas d'application partielle. Envoyez ensuite une requête qui utilise cette configuration et vérifiez le résultat attendu. Pour l'exemple `/hello` ci-dessus, remplacez `www.example.com` par le nom de votre service et vérifiez que le corps de la réponse est `world` :

    ```shell
    curl -i http://www.example.com/hello
    ```

    !!! warning "Une configuration rejetée conserve la précédente"
        Chaque nom d'`upstream` doit être unique parmi toutes les configurations personnalisées. Deux blocs `upstream` portant le même nom font que NGINX refuse la nouvelle configuration et que le rechargement échoue. Les instances qui la rejettent continuent d'exécuter la dernière configuration fonctionnelle, et l'interface web indique que les changements ont été appliqués à certaines instances seulement (ou à aucune). Les journaux du Scheduler (`journalctl -u bunkerweb-scheduler`) en donnent la cause.

=== "Tout-en-un"

    Lorsque vous utilisez l'image [Tout-en-un](integrations.md#all-in-one-aio-image), vous avez deux options pour ajouter des configurations personnalisées :

    - Utilisation de paramètres spécifiques `*_CUSTOM_CONF_*` comme variables d'environnement lors de l'exécution du conteneur (recommandé).
    - Écriture `.conf` de fichiers dans le `/data/configs/` répertoire du volume monté sur `/data`.

    **Utilisation des paramètres (variables d'environnement)**

    Les paramètres à utiliser doivent suivre le schéma `<SITE>_CUSTOM_CONF_<TYPE>_<NAME>`:

    - `<SITE>` : Nom du serveur primaire facultatif si le mode multisite est activé et que la configuration doit être appliquée à un service spécifique.
    - `<TYPE>` : Le type de configuration, les valeurs acceptées sont `HTTP`, `DEFAULT_SERVER_HTTP`, `SERVER_HTTP` `MODSEC` `MODSEC_CRS` `CRS_PLUGINS_BEFORE`, `CRS_PLUGINS_AFTER` `STREAM` , et `SERVER_STREAM`.
    - `<NAME>` : Le nom de la configuration sans le `.conf` suffixe.

    Voici un exemple fictif lors de l'exécution du conteneur All-in-one :

    ```bash
    docker run -d \
        --name bunkerweb-aio \
        -v bw-storage:/data \
        -e "CUSTOM_CONF_SERVER_HTTP_hello-world=location /hello { \
            default_type 'text/plain'; \
            content_by_lua_block { \
              ngx.say('world'); \
            } \
          }" \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

    Veuillez noter que si votre conteneur est déjà créé, vous devrez le supprimer et le recréer pour que les nouvelles variables d'environnement soient appliquées.

    **Utilisation de fichiers**

    La première chose à faire est de créer les dossiers :

    ```shell
    mkdir -p ./bw-data/configs/server-http
    ```

    Vous pouvez maintenant écrire vos configurations :

    ```shell
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" > ./bw-data/configs/server-http/hello-world.conf
    ```

    Étant donné que le Scheduler s'exécute en tant qu'utilisateur non privilégié avec UID et GID 101, vous devrez modifier les autorisations :

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    Au démarrage du conteneur de l'ordonnanceur, vous devrez monter le dossier sur /data :

    ```bash
    docker run -d \
        --name bunkerweb-aio \
        -v ./bw-data:/data \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        -p 443:8443/udp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

=== "Docker"

    Lorsque vous utilisez l'intégration [Docker](integrations.md#docker), vous avez deux options pour ajouter des configurations personnalisées :

    - Utilisation de paramètres spécifiques `*_CUSTOM_CONF_*` comme variables d'environnement (recommandé)
    - Écriture des fichiers .conf sur le volume monté sur /data de l'ordonnanceur

    **Utilisation des paramètres**

    Les paramètres à utiliser doivent suivre le schéma `<SITE>_CUSTOM_CONF_<TYPE>_<NAME>` :

    - `<SITE>` : nom de serveur primaire facultatif si le mode multisite est activé et que la configuration doit être appliquée à un service spécifique
    - `<TYPE>` : le type de configuration, les valeurs acceptées sont `HTTP`, `DEFAULT_SERVER_HTTP` `SERVER_HTTP` `MODSEC` `MODSEC_CRS` `CRS_PLUGINS_BEFORE`, `CRS_PLUGINS_AFTER`, `STREAM` , et `SERVER_STREAM`
    - `<NAME>` : le nom de config sans le suffixe .conf

    Voici un exemple factice utilisant un fichier docker-compose :

    ```yaml
    ...
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      environment:
        - |
          CUSTOM_CONF_SERVER_HTTP_hello-world=
          location /hello {
            default_type 'text/plain';
            content_by_lua_block {
              ngx.say('world')
            }
          }
      ...
    ```

    **Utilisation de fichiers**

    La première chose à faire est de créer les dossiers :

    ```shell
    mkdir -p ./bw-data/configs/server-http
    ```

    Vous pouvez maintenant écrire vos configurations :

    ```nginx
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" > ./bw-data/configs/server-http/hello-world.conf
    ```

    Étant donné que le Scheduler s'exécute en tant qu'utilisateur non privilégié avec UID et GID 101, vous devrez modifier les autorisations :

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    Au démarrage du conteneur de l'ordonnanceur, vous devrez monter le dossier sur /data :

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      volumes:
        - ./bw-data:/data
      ...
    ```

=== "Docker autoconf"

    Lorsque vous utilisez l'intégration [Docker autoconf](integrations.md#docker-autoconf), vous avez deux options pour ajouter des configurations personnalisées :

    - Utilisation de paramètres spécifiques `*_CUSTOM_CONF_*` comme étiquettes (le plus simple)
    - Écriture des fichiers .conf sur le volume monté sur /data de l'ordonnanceur

    **Utilisation des étiquettes**

    !!! warning "Limitations de l'utilisation des étiquettes"
        Lorsque vous utilisez des étiquettes avec l'intégration Docker autoconf, vous ne pouvez appliquer des configurations personnalisées que pour le service web correspondant. L'application de **http**, **default-server-http**, **stream** ou de tout paramètre global (comme **server-http** ou **server-stream** pour tous les services) n'est pas possible : vous devrez monter des fichiers à cet effet.

    Les étiquettes à utiliser doivent suivre le modèle `bunkerweb.CUSTOM_CONF_<TYPE>_<NAME>` :

    - `<TYPE>` : le type de configuration, les valeurs acceptées sont `SERVER_HTTP`, `MODSEC`, `MODSEC_CRS`, `CRS_PLUGINS_BEFORE` `CRS_PLUGINS_AFTER` et `SERVER_STREAM`
    - `<NAME>` : le nom de config sans le suffixe .conf

    Voici un exemple factice utilisant un fichier docker-compose :

    ```yaml
    myapp:
      image: bunkerity/bunkerweb-hello:v1.0
      labels:
        - |
          bunkerweb.CUSTOM_CONF_SERVER_HTTP_hello-world=
          location /hello {
            default_type 'text/plain';
            content_by_lua_block {
                ngx.say('world')
            }
          }
      ...
    ```

    **Utilisation de fichiers**

    La première chose à faire est de créer les dossiers :

    ```shell
    mkdir -p ./bw-data/configs/server-http
    ```

    Vous pouvez maintenant écrire vos configurations :

    ```nginx
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" > ./bw-data/configs/server-http/hello-world.conf
    ```

    Étant donné que le Scheduler s'exécute en tant qu'utilisateur non privilégié avec UID et GID 101, vous devrez modifier les autorisations :

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    Au démarrage du conteneur de l'ordonnanceur, vous devrez monter le dossier sur /data :

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      volumes:
        - ./bw-data:/data
      ...
    ```

=== "Kubernetes"

    Lors de l'utilisation de l'[intégration Kubernetes](integrations.md#kubernetes),
    les configurations personnalisées sont gérées à l'aide de [ConfigMap](https://kubernetes.io/docs/concepts/configuration/configmap/).

    Vous n'avez pas besoin de monter la ConfigMap dans un Pod (par exemple en variable d'environnement ou en volume).
    Le pod autoconf surveille les événements ConfigMap et applique automatiquement la configuration dès qu'une modification est détectée.

    Annotez chaque ConfigMap que le contrôleur Ingress doit gérer :

    - `bunkerweb.io/CONFIG_TYPE` : obligatoire. Choisissez un type pris en charge (`http`, `server-http`, `default-server-http`, `modsec`,
      `modsec-crs`, `crs-plugins-before`, `crs-plugins-after`, `stream`, `server-stream` ou `settings`).
    - `bunkerweb.io/CONFIG_SITE` : optionnel. Indiquez le nom de serveur principal (tel qu'exposé via votre `Ingress`)
      pour limiter la configuration à ce service ; laissez vide pour l'appliquer globalement.

    Voici l'exemple :

    ```yaml
    apiVersion: v1
    kind: ConfigMap
    metadata:
      name: cfg-bunkerweb-all-server-http
      annotations:
        bunkerweb.io/CONFIG_TYPE: "server-http"
    data:
      myconf: |
      location /hello {
        default_type 'text/plain';
        content_by_lua_block {
          ngx.say('world')
        }
      }
    ```

    !!! info "Fonctionnement de la synchronisation"
        - Le contrôleur Ingress surveille en continu les ConfigMap annotées.
        - Si la variable d'environnement `NAMESPACES` est définie, seules les ConfigMap de ces espaces de noms sont prises en compte.
        - La création ou la mise à jour d'une ConfigMap gérée déclenche immédiatement un rechargement de la configuration.
        - La suppression de la ConfigMap – ou de l'annotation `bunkerweb.io/CONFIG_TYPE` – supprime la configuration personnalisée associée.
        - Si vous définissez `bunkerweb.io/CONFIG_SITE`, le service référencé doit déjà exister ; sinon, la ConfigMap est ignorée jusqu'à son apparition.

    !!! tip "Custom Extra Config"
        Depuis la version `1.6.0`, vous pouvez ajouter ou remplacer des paramètres en annotant une ConfigMap avec `bunkerweb.io/CONFIG_TYPE=settings`.
        Le contrôleur Ingress d'autoconf lit chaque entrée de `data` et l'applique comme une variable d'environnement :

        - Sans `bunkerweb.io/CONFIG_SITE`, toutes les clés sont appliquées globalement.
        - Lorsque `bunkerweb.io/CONFIG_SITE` est défini, le contrôleur ajoute automatiquement le préfixe `<nom-de-serveur>_` (chaque `/` est remplacé par `_`) aux clés qui ne sont pas déjà spécifiques. Ajoutez ce préfixe vous-même si vous devez mélanger des clés globales et spécifiques dans la même ConfigMap.
        - Les noms ou valeurs invalides sont ignorés et un avertissement est enregistré dans les journaux du contrôleur autoconf.

        Exemple :

        ```yaml
        apiVersion: v1
        kind: ConfigMap
        metadata:
          name: cfg-bunkerweb-extra-settings
          annotations:
            bunkerweb.io/CONFIG_TYPE: "settings"
        data:
          USE_ANTIBOT: "captcha" # multisite setting that will be applied to all services that do not override it
          USE_REDIS: "yes" # global setting that will be applied globally
          ...
        ```

=== "Swarm"

    !!! warning "Obsolète"
        L'intégration Swarm est obsolète et sera supprimée dans une future version. Veuillez envisager d'utiliser l'[intégration Kubernetes](integrations.md#kubernetes) à la place.

        **Plus d'informations sont disponibles dans la [documentation de l'intégration Swarm](integrations.md#swarm).**

    Lorsque vous utilisez l'[Swarm integration](integrations.md#swarm), les configurations personnalisées sont gérées à l'aide des [Docker Configs](https://docs.docker.com/engine/swarm/configs/).

    Pour simplifier, vous n'avez même pas besoin d'attacher le Config à un service : le service d'autoconf écoute les événements Config et mettra à jour les configurations personnalisées lorsque nécessaire.

    Lors de la création d'un Config, vous devrez ajouter des labels spéciaux :

    * **bunkerweb.CONFIG_TYPE** : doit être défini sur un type de configuration personnalisé valide (http, server-http, default-server-http, modsec, modsec-crs, crs-plugins-before, crs-plugins-after, stream, server-stream ou settings)
    * **bunkerweb.CONFIG_SITE** : défini sur un nom de serveur pour appliquer la configuration à ce serveur spécifique (facultatif, sera appliqué globalement s'il n'est pas défini)

    Voici l'exemple :

    ```nginx
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" | docker config create -l bunkerweb.CONFIG_TYPE=server-http my-config -
    ```

    Il n'y a pas de mécanisme de mise à jour : l'alternative est de supprimer une configuration existante à l'aide puis de `docker config rm` la recréer.

### Identifiants des règles ModSecurity {#modsecurity-rule-ids}

Chaque règle ModSecurity porte un identifiant numérique, et ModSecurity refuse de charger deux directives `SecRule` de même identifiant : le rechargement s'arrête avec `Rule id: N is duplicated`. Il ne vérifie pas l'identifiant d'une `SecAction`. BunkerWeb, l'OWASP Core Rule Set (CRS), les plugins CRS et vos propres règles partagent un même espace d'identifiants, donc chaque propriétaire a une plage réservée.

**Plages réservées par d'autres**

| Plage               | Propriétaire                                                                                         |
| ------------------- | ---------------------------------------------------------------------------------------------------- |
| 1-99 999            | Usage local uniquement. N'utilisez jamais cette plage pour des règles que vous distribuez à d'autres |
| 900 000-999 999     | OWASP CRS                                                                                            |
| 1 000 000-1 009 999 | Red Hat                                                                                              |
| 1 010 000-1 999 999 | Kemp                                                                                                 |
| 2 000 000-2 999 999 | Trustwave SpiderLabs                                                                                 |
| 9 500 000-9 999 999 | Plugins CRS, par blocs de 1 000 identifiants. L'incubator a 9 900 000-9 999 999                      |

Sources : l'[action `id` du manuel de référence ModSecurity](https://modsecurity.org/docs/3-reference-manual/3-5-actions/), le [registre des plugins CRS](https://github.com/coreruleset/plugin-registry) et le [plugin modèle CRS](https://github.com/coreruleset/template-plugin).

**Plage BunkerWeb : 9 800 000-9 899 999**

BunkerWeb livre ses propres règles dans la partie 9 800 000-9 899 999 de la plage des plugins CRS, qu'aucun plugin enregistré n'utilise. Le cœur de BunkerWeb vient en premier, puis les plugins PRO, les plugins externes et les modèles de la communauté :

| Plage               | Utilisée par                                                                                       |
| ------------------- | -------------------------------------------------------------------------------------------------- |
| 9 800 000-9 809 999 | Cœur OSS de BunkerWeb                                                                              |
| 9 810 000-9 839 999 | Plugins PRO de BunkerWeb                                                                           |
| 9 840 000-9 849 999 | Plugins externes ([bunkerweb-plugins](https://github.com/bunkerity/bunkerweb-plugins))             |
| 9 850 000-9 899 999 | Modèles de la communauté ([bunkerweb-templates](https://github.com/bunkerity/bunkerweb-templates)) |

Chaque composant a un bloc de 1 000 identifiants. Dans un bloc, `000`-`099` sert aux règles d'initialisation, `100`-`499` aux règles de requête et `500`-`999` aux règles de réponse. Les nouveaux blocs sont pris dans l'ordre. Blocs attribués :

| Bloc                  | Composant                                  | Type                    |
| --------------------- | ------------------------------------------ | ----------------------- |
| 9 800 000             | `modsecurity`                              | Cœur OSS                |
| 9 801 000             | `antibot`                                  | Cœur OSS                |
| 9 802 000             | `ui`                                       | Cœur OSS                |
| 9 803 000             | `templates` (modèles intégrés)             | Cœur OSS                |
| 9 810 000             | `custom_pages`                             | Plugin PRO              |
| 9 811 000             | `saml`                                     | Plugin PRO              |
| 9 840 000             | `coraza`                                   | Plugin externe          |
| À partir de 9 850 000 | Un bloc par modèle, par ordre alphabétique | Modèle de la communauté |

Le projet [bunkerweb-templates](https://github.com/bunkerity/bunkerweb-templates) attribue les blocs des modèles.

**Que faire dans vos configurations**

- Donnez à vos propres règles un identifiant de 1 à 99 999 qu'aucune autre de vos configurations personnalisées n'utilise. BunkerWeb ne livre aucune règle dans cette plage.
- Écrivez les exclusions à l'exécution (`ctl:ruleRemoveById`, `ctl:ruleRemoveByTag`, `ctl:ruleRemoveTargetById` et similaires) dans une configuration personnalisée de type `modsec-crs`, chargée avant le CRS, avec `phase:1,pass,t:none,nolog`. Une exclusion à l'exécution doit s'exécuter au plus tard avant la règle qu'elle vise.
- Écrivez les exclusions au démarrage (`SecRuleRemoveById`, `SecRuleRemoveByTag`, `SecRuleUpdateTargetById` et `SecRuleUpdateTargetByTag`) dans une configuration personnalisée de type `modsec`, chargée après le CRS.
- Ne redéfinissez pas ce que BunkerWeb définit déjà : les méthodes autorisées (règle `9800400`, utilisez `ALLOWED_METHODS`) et, avec HTTP/3 sur la version 3 du CRS, les versions HTTP autorisées (règle `900230`). Ce sont deux `SecAction` : une seconde règle de même identifiant ne provoque aucune erreur, et la valeur de BunkerWeb l'emporte sur la vôtre dans `modsec-crs`.

**Identifiants modifiés dans la 1.6.18**

Les versions précédentes utilisaient des identifiants de plages appartenant à d'autres. Si l'une de vos configurations référence un ancien identifiant, par exemple `SecRuleRemoveById 200002`, remplacez-le par le nouveau :

| Ancien identifiant                          | Nouvel identifiant                          |
| ------------------------------------------- | ------------------------------------------- |
| 1000                                        | 9800000                                     |
| 200000, 200001                              | 9800010, 9800011                            |
| 1007783                                     | 9800100                                     |
| 200002 - 200006                             | 9800200 - 9800204                           |
| 1010                                        | 9801500                                     |
| 1007770 - 1007782                           | 9802100 - 9802112                           |
| 2007771, 2007772, 2007773, 2007775, 2007778 | 9803100, 9803101, 9803102, 9803103, 9803104 |

## Exécution de nombreux services en production {#running-many-services-in-production}

### CRS mondial

!!! warning "Plugins CRS"
    Lorsque le SCR est chargé globalement, les **plug-ins SCR ne sont pas pris en charge**. Si vous avez besoin de les utiliser, vous devrez charger le SCR par service.

Si vous utilisez BunkerWeb en production avec un grand nombre de services, et que vous activez la **fonctionnalité ModSecurity globalement** avec des règles CRS, le temps nécessaire pour charger les configurations BunkerWeb peut devenir trop long, ce qui peut entraîner un délai d'expiration.

La solution de contournement consiste à charger les règles CRS globalement plutôt que par service. Ce comportement n'est pas activé par défaut pour des raisons de compatibilité descendante et parce qu'il présente un inconvénient : si vous activez le chargement des règles CRS globales, **il ne sera plus possible de définir des règles modsec-crs** (exécutées avant les règles CRS) par service. Cependant, cette limitation peut être contournée en écrivant des règles d'exclusion globales `modsec-crs` comme suit :

```
SecRule REQUEST_FILENAME "@rx ^/somewhere$" "nolog,phase:4,allow,id:100,chain"
SecRule REQUEST_HEADERS:Host "@rx ^app1\.example\.com$" "nolog"
```

Vous pouvez activer le chargement global du SCR en définissant `USE_MODSECURITY_GLOBAL_CRS` la valeur . `yes`

### Ajuster max_allowed_packet pour MariaDB/MySQL

Il semble que la valeur par défaut du `max_allowed_packet` paramètre dans les serveurs de bases de données MariaDB et MySQL ne soit pas suffisante lors de l'utilisation de BunkerWeb avec un grand nombre de services.

Si vous rencontrez des erreurs comme celle-ci, en particulier sur le Scheduler :

```
[Warning] Aborted connection 5 to db: 'db' user: 'bunkerweb' host: '172.20.0.4' (Got a packet bigger than 'max_allowed_packet' bytes)
```

Vous devrez augmenter le `max_allowed_packet` sur votre serveur de base de données.

La valeur recommandée est `67108864` octets (64 Mio). Lorsque la base de données s'exécute dans un conteneur, définissez-la via la directive `command:` :

```yaml
bw-db:
    image: mariadb:11
    command: --max-allowed-packet=67108864
    ...
```

Pour une base de données installée localement ou externe, ajoutez plutôt le paramètre à la configuration du serveur (par exemple, un fichier dédié dans `/etc/mysql/mariadb.conf.d/` ou `/etc/my.cnf.d/`) :

```ini
[mysqld]
max_allowed_packet = 64M
```

## Persistance des interdictions et des signalements {#persistence-of-bans-and-reports}

Par défaut, BunkerWeb stocke les bannissements et les rapports dans un magasin de données Lua local. Bien que simple et efficace, cette configuration signifie que des données sont perdues lors du redémarrage de l'instance. Pour vous assurer que les bannissements et les rapports persistent lors des redémarrages, vous pouvez configurer BunkerWeb pour utiliser un [ serveur Redis](https://redis.io/) ou [Valkey](https://valkey.io/) distant  .

**Pourquoi utiliser Redis/Valkey ?**

Redis et Valkey sont de puissants magasins de données en mémoire couramment utilisés comme bases de données, caches et courtiers de messages. Ils sont hautement évolutifs et prennent en charge une variété de structures de données, notamment :

- **Chaînes**: paires clé-valeur de base.
- **Hachages**: paires champ-valeur au sein d'une seule clé.
- **Listes**: collections ordonnées de chaînes.
- **Ensembles**: collections non ordonnées de chaînes uniques.
- **Ensembles triés**: Collections ordonnées avec partitions.

En tirant parti de Redis ou de Valkey, BunkerWeb peut stocker de manière persistante les bannissements, les rapports et les données de cache, garantissant ainsi la durabilité et l'évolutivité.

**Activation de la prise en charge Redis/Valkey**

Pour activer la prise en charge de Redis ou Valkey, configurez les paramètres suivants dans votre fichier de configuration BunkerWeb :

```conf
# Enable Redis/Valkey support
USE_REDIS=yes

# Redis/Valkey server hostname or IP address
REDIS_HOST=<hostname>

# Redis/Valkey server port number (default: 6379)
REDIS_PORT=6379

# Redis/Valkey database number (default: 0)
REDIS_DATABASE=0
```

- **`USE_REDIS`**: Réglez sur `yes` pour activer l'intégration Redis/Valkey.
- **`REDIS_HOST`**: Spécifiez le nom d'hôte ou l'adresse IP du serveur Redis/Valkey.
- **`REDIS_PORT`**: Spécifiez le numéro de port pour le serveur Redis/Valkey. La valeur par défaut est `6379`.
- **`REDIS_DATABASE`**: Indiquez le numéro de base de données Redis/Valkey à utiliser. La valeur par défaut est `0`.

Si vous avez besoin de paramètres plus avancés, tels que l'authentification, la prise en charge SSL/TLS ou le mode Sentinel, reportez-vous à la documentation sur les paramètres du [plug-in Redis](features.md#redis) pour obtenir des conseils détaillés.

### Exporter les bannissements en JSON

Exécutez `bwcli bans --json` pour écrire un objet JSON unique sur la sortie standard, regroupé par instance, avec une entrée `redis` lorsque les bannissements Redis sont collectés. Chaque source contient un tableau de bannissements triés par `date`. Les enregistrements conservent les champs renvoyés par la source, notamment `ip`, `country`, `date`, `exp`, `permanent`, `reason`, `service`, `ban_scope` et `kind`. La commande renvoie le code 0 en cas de succès. En cas d'échec, elle renvoie un code non nul et écrit une erreur sur la sortie d'erreur standard. Sans `--json`, `bwcli bans` conserve son affichage formaté.

## Protéger les applications UDP/TCP

!!! example "Fonctionnalité expérimentale"

	  This feature is not production-ready. Feel free to test it and report us any bug using [issues](https://github.com/bunkerity/bunkerweb/issues) in the GitHub repository.

BunkerWeb offre la possibilité de fonctionner comme un **proxy inverse UDP/TCP générique**, ce qui vous permet de protéger toutes les applications basées sur le réseau fonctionnant au moins sur la couche 4 du modèle OSI. Au lieu d'utiliser le module HTTP "classique", BunkerWeb exploite le [module de flux](https://nginx.org/en/docs/stream/ngx_stream_core_module.html) de NGINX.

Il est important de noter que **tous les paramètres et fonctionnalités de sécurité ne sont pas disponibles lors de l'utilisation du module de flux**. Vous trouverez de plus amples informations à ce sujet dans les sections des [fonctionnalités](features.md) de la documentation.

La configuration d'un proxy inverse de base est assez similaire à la configuration HTTP, car elle implique l'utilisation des mêmes paramètres : `USE_REVERSE_PROXY=yes` et `REVERSE_PROXY_HOST=myapp:9000`. Même lorsque BunkerWeb est positionné derrière un équilibreur de charge, les paramètres restent les mêmes (le **protocole PROXY** étant l'option prise en charge pour des raisons évidentes).

En plus de cela, les paramètres spécifiques suivants sont utilisés :

- `SERVER_TYPE=stream` : activer  le `stream` mode (UDP/TCP générique) au lieu d' `http` un (qui est la valeur par défaut)
- `LISTEN_STREAM_PORT=4242` : le port d'écoute "simple" (sans SSL/TLS) sur lequel BunkerWeb écoutera
- `LISTEN_STREAM_PORT_SSL=4343` : le port d'écoute "ssl/tls" sur lequel BunkerWeb écoutera
- `USE_UDP=no` : écouter et transférer les paquets UDP au lieu de TCP

Pour la liste complète des paramètres concernant `stream` le  mode, veuillez vous référer à la sections des [fonctionnalités](features.md) de la documentation.

!!! tip "Plusieurs ports d'écoute"

    Depuis la version `1.6.0`, BunkerWeb prend en charge plusieurs ports d'écoute pour le mode `stream`. Vous pouvez les spécifier à l'aide des paramètres `LISTEN_STREAM_PORT` et `LISTEN_STREAM_PORT_SSL`.

    Voici un exemple :

    ```conf
    ...
    LISTEN_STREAM_PORT=4242
    LISTEN_STREAM_PORT_SSL=4343
    LISTEN_STREAM_PORT_1=4244
    LISTEN_STREAM_PORT_SSL_1=4344
    ...
    ```

=== "Tout-en-un"

    Vous devrez ajouter ces paramètres aux variables d'environnement lors de l'exécution du conteneur All-in-one. Vous devrez également exposer les ports de stream.

    Cet exemple configure BunkerWeb pour agir comme proxy inverse pour deux applications basées sur le mode stream : `app1.example.com` et `app2.example.com`.

    ```bash
    docker run -d \
        --name bunkerweb-aio \
        -v bw-storage:/data \
        -e SERVICE_UI="no" \
        -e SERVER_NAME="app1.example.com app2.example.com" \
        -e MULTISITE="yes" \
        -e USE_REVERSE_PROXY="yes" \
        -e SERVER_TYPE="stream" \
        -e app1.example.com_REVERSE_PROXY_HOST="myapp1:9000" \
        -e app1.example.com_LISTEN_STREAM_PORT="10000" \
        -e app2.example.com_REVERSE_PROXY_HOST="myapp2:9000" \
        -e app2.example.com_LISTEN_STREAM_PORT="20000" \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        -p 443:8443/udp \
        -p 10000:10000/tcp \
        -p 20000:20000/tcp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

    Veuillez noter que si votre conteneur existe déjà, vous devrez le supprimer et le recréer afin que les nouvelles variables d'environnement soient prises en compte.

    Vos applications (`myapp1`, `myapp2`) doivent s'exécuter dans des conteneurs séparés (ou être autrement accessibles) et leurs noms d'hôte/adresses IP (par ex. `myapp1`, `myapp2` utilisés dans `_REVERSE_PROXY_HOST`) doivent être résolubles et atteignables depuis le conteneur `bunkerweb-aio`. Cela implique généralement de les connecter à un réseau Docker partagé.

    !!! note "Désactiver le service UI"
        Il est recommandé de désactiver le service d'interface Web (par exemple en définissant la variable d'environnement `SERVICE_UI=no`) car l'interface Web n'est pas compatible avec `SERVER_TYPE=stream`.

=== "Docker"

    Lors de l'utilisation de l'intégration Docker, la manière la plus simple de protéger des applications réseau existantes est d'ajouter les services au réseau `bw-services` :

    ```yaml
    x-bw-api-env: &bw-api-env
      # We use an anchor to avoid repeating the same settings for all services
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
      # Jeton API optionnel pour les appels API authentifiés
      API_TOKEN: ""

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080" # Keep it if you want to use Let's Encrypt automation when using http challenge type
          - "10000:10000" # app1
          - "20000:20000" # app2
        labels:
          - "bunkerweb.INSTANCE=yes"
        environment:
          <<: *bw-api-env
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-api-env
          BUNKERWEB_INSTANCES: "bunkerweb" # This setting is mandatory to specify the BunkerWeb instance
          SERVER_NAME: "app1.example.com app2.example.com"
          MULTISITE: "yes"
          USE_REVERSE_PROXY: "yes" # Will be applied to all services
          SERVER_TYPE: "stream" # Will be applied to all services
          app1.example.com_REVERSE_PROXY_HOST: "myapp1:9000"
          app1.example.com_LISTEN_STREAM_PORT: "10000"
          app2.example.com_REVERSE_PROXY_HOST: "myapp2:9000"
          app2.example.com_LISTEN_STREAM_PORT: "20000"
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe

      myapp1:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app1" ]
        networks:
          - bw-services

      myapp2:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app2" ]
        networks:
          - bw-services

    volumes:
      bw-storage:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24
      bw-services:
        name: bw-services
    ```

=== "Docker autoconf"

    Avant d'exécuter la pile de l'intégration [Docker autoconf](integrations.md#docker-autoconf) sur votre machine, vous devrez modifier les ports :

    ```yaml
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080" # Keep it if you want to use Let's Encrypt automation when using http challenge type
          - "10000:10000" # app1
          - "20000:20000" # app2
    ...
    ```

    Une fois la pile en cours d'exécution, vous pouvez connecter vos applications existantes au réseau `bw-services` et configurer BunkerWeb avec des `labels` :

    ```yaml
    services:
      myapp1:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app1" ]
        networks:
          - bw-services
        labels:
          - "bunkerweb.SERVER_NAME=app1.example.com"
          - "bunkerweb.SERVER_TYPE=stream"
          - "bunkerweb.USE_REVERSE_PROXY=yes"
          - "bunkerweb.REVERSE_PROXY_HOST=myapp1:9000"
          - "bunkerweb.LISTEN_STREAM_PORT=10000"

      myapp2:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app2" ]
        networks:
          - bw-services
        labels:
          - "bunkerweb.SERVER_NAME=app2.example.com"
          - "bunkerweb.SERVER_TYPE=stream"
          - "bunkerweb.USE_REVERSE_PROXY=yes"
          - "bunkerweb.REVERSE_PROXY_HOST=myapp2:9000"
          - "bunkerweb.LISTEN_STREAM_PORT=20000"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

=== "Kubernetes"

    !!! example "Fonctionnalité expérimentale"

        Actuellement, les [Ingresses](https://kubernetes.io/docs/concepts/services-networking/ingress/) ne prennent pas en charge le mode `stream`. **Ce que nous proposons ici est une solution de contournement pour le faire fonctionner.**

        N'hésitez pas à le tester et à nous signaler tout bug en ouvrant une issue via [issues](https://github.com/bunkerity/bunkerweb/issues) du dépôt GitHub.

    Avant d'exécuter la pile de l'[intégration Kubernetes](integrations.md#kubernetes) sur votre machine, vous devrez ouvrir les ports sur votre équilibreur de charge :

    ```yaml
    apiVersion: v1
    kind: Service
    metadata:
      name: lb
    spec:
      type: LoadBalancer
      ports:
        - name: http # Keep it if you want to use Let's Encrypt automation when using http challenge type
          port: 80
          targetPort: 8080
        - name: app1
          port: 10000
          targetPort: 10000
        - name: app2
          port: 20000
          targetPort: 20000
      selector:
        app: bunkerweb
    ```

    Une fois la pile en cours d'exécution, vous pouvez créer vos ressources Ingress :

    ```yaml
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: ingress
      namespace: services
      annotations:
        bunkerweb.io/SERVER_TYPE: "stream" # Will be applied to all services
        bunkerweb.io/app1.example.com_LISTEN_STREAM_PORT: "10000"
        bunkerweb.io/app2.example.com_LISTEN_STREAM_PORT: "20000"
    spec:
      rules:
        - host: app1.example.com
          http:
            paths:
              - path: / # This isn't used in stream mode but is required
                pathType: Prefix
                backend:
                  service:
                    name: svc-app1
                    port:
                      number: 9000
        - host: app2.example.com
          http:
            paths:
              - path: / # This isn't used in stream mode but is required
                pathType: Prefix
                backend:
                  service:
                    name: svc-app2
                    port:
                      number: 9000
    ---
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: app1
      namespace: services
      labels:
        app: app1
    spec:
      replicas: 1
      selector:
        matchLabels:
          app: app1
      template:
        metadata:
          labels:
            app: app1
        spec:
          containers:
            - name: app1
              image: istio/tcp-echo-server:1.3
              args: ["9000", "app1"]
              ports:
                - containerPort: 9000
    ---
    apiVersion: v1
    kind: Service
    metadata:
      name: svc-app1
      namespace: services
    spec:
      selector:
        app: app1
      ports:
        - protocol: TCP
          port: 9000
          targetPort: 9000
    ---
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: app2
      namespace: services
      labels:
        app: app2
    spec:
      replicas: 1
      selector:
        matchLabels:
          app: app2
      template:
        metadata:
          labels:
            app: app2
        spec:
          containers:
            - name: app2
              image: istio/tcp-echo-server:1.3
              args: ["9000", "app2"]
              ports:
                - containerPort: 9000
    ---
    apiVersion: v1
    kind: Service
    metadata:
      name: svc-app2
      namespace: services
    spec:
      selector:
        app: app2
      ports:
        - protocol: TCP
          port: 9000
          targetPort: 9000
    ```

=== "Linux"

    Vous devrez ajouter ces paramètres au fichier /etc/bunkerweb/variables.env :

    ```conf
    ...
    SERVER_NAME=app1.example.com app2.example.com
    MULTISITE=yes
    USE_REVERSE_PROXY=yes
    SERVER_TYPE=stream
    app1.example.com_REVERSE_PROXY_HOST=myapp1.domain.or.ip:9000
    app1.example.com_LISTEN_STREAM_PORT=10000
    app2.example.com_REVERSE_PROXY_HOST=myapp2.domain.or.ip:9000
    app2.example.com_LISTEN_STREAM_PORT=20000
    ...
    ```

    Vérifions maintenant l'état du Scheduler :

    ```shell
    systemctl status bunkerweb-scheduler
    ```

    S'ils sont déjà en cours d'exécution, nous pouvons le recharger :

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

    Sinon, nous devrons le démarrer :

    ```shell
    systemctl start bunkerweb-scheduler
    ```

=== "Swarm"

    !!! warning "Obsolète"
        L'intégration Swarm est obsolète et sera supprimée dans une future version. Veuillez envisager d'utiliser l'[intégration Kubernetes](integrations.md#kubernetes) à la place.

        **Plus d'informations sont disponibles dans la [documentation de l'intégration Swarm](integrations.md#swarm).**

    Avant d'exécuter la pile de l'intégration [Swarm](integrations.md#swarm) sur votre machine, vous devrez modifier les ports :

    ```yaml
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          # Keep it if you want to use Let's Encrypt automation when using http challenge type
          - published: 80
            target: 8080
            mode: host
            protocol: tcp
          # app1
          - published: 10000
            target: 10000
            mode: host
            protocol: tcp
          # app2
          - published: 20000
            target: 20000
            mode: host
            protocol: tcp
    ...
    ```

    Une fois la pile en cours d'exécution, vous pouvez connecter vos applications existantes au réseau `bw-services` et configurer BunkerWeb à l'aide d'étiquettes :

    ```yaml
    services:

      myapp1:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app1" ]
        networks:
          - bw-services
        deploy:
          placement:
            constraints:
              - "node.role==worker"
          labels:
            - "bunkerweb.SERVER_NAME=app1.example.com"
            - "bunkerweb.SERVER_TYPE=stream"
            - "bunkerweb.USE_REVERSE_PROXY=yes"
            - "bunkerweb.REVERSE_PROXY_HOST=myapp1:9000"
            - "bunkerweb.LISTEN_STREAM_PORT=10000"

      myapp2:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app2" ]
        networks:
          - bw-services
        deploy:
          placement:
            constraints:
              - "node.role==worker"
          labels:
            - "bunkerweb.SERVER_NAME=app2.example.com"
            - "bunkerweb.SERVER_TYPE=stream"
            - "bunkerweb.USE_REVERSE_PROXY=yes"
            - "bunkerweb.REVERSE_PROXY_HOST=myapp2:9000"
            - "bunkerweb.LISTEN_STREAM_PORT=20000"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

## Le PHP

!!! example "Fonctionnalité expérimentale"
	  Pour le moment, le support PHP avec BunkerWeb est encore en version bêta et nous vous recommandons d'utiliser une architecture de proxy inverse si vous le pouvez. D'ailleurs, PHP n'est pas du tout pris en charge pour certaines intégrations comme Kubernetes.

BunkerWeb prend en charge PHP en utilisant des  instances [PHP-FPM externes ou ](https://www.php.net/manual/en/install.fpm.php) distantes. Nous supposerons que vous êtes déjà familiarisé avec la gestion de ce type de services.

 Les paramètres suivants peuvent être utilisés :

- `REMOTE_PHP` : Nom d'hôte de l'instance PHP-FPM distante.
- `REMOTE_PHP_PATH` : Dossier racine contenant les fichiers dans l'instance PHP-FPM distante.
- `REMOTE_PHP_PORT` : Port de l'instance PHP-FPM distante (*9000 par défaut*).
- `LOCAL_PHP` : Chemin d'accès au fichier socket local de l'instance PHP-FPM.
- `LOCAL_PHP_PATH` : Dossier racine contenant les fichiers dans l'instance locale PHP-FPM.

=== "Tout-en-un"

    Lorsque vous utilisez l'image [Tout-en-un](integrations.md#all-in-one-aio-image), pour prendre en charge les applications PHP, vous devrez :

    - Montez vos fichiers PHP dans le `/var/www/html` dossier de BunkerWeb.
    - Configurez un conteneur PHP-FPM pour votre application et montez le dossier contenant les fichiers PHP.
    - Utilisez les paramètres spécifiques `REMOTE_PHP` et `REMOTE_PHP_PATH` comme variables d'environnement lors de l'exécution de BunkerWeb.

    Si vous activez le [mode multisite](features.md#multisite-mode), vous devrez créer des répertoires distincts pour chacune de vos applications. Chaque sous-répertoire doit être nommé à l'aide de la première valeur de `SERVER_NAME`. Voici un exemple fictif :

    ```
    www
    ├── app1.example.com
    │   └── index.php
    └── app2.example.com
        └── index.php

    2 directories, 2 files
    ```

    Nous supposerons que vos applications PHP se trouvent dans un dossier nommé `www`. Veuillez noter que vous devrez corriger les permissions pour que BunkerWeb (UID/GID 101) puisse au moins lire les fichiers et lister les dossiers et PHP-FPM (UID/GID 33 si vous utilisez l' `php:fpm` image) soit le propriétaire des fichiers et dossiers :

    ```shell
    chown -R 33:101 ./www && \
    find ./www -type f -exec chmod 0640 {} \; && \
    find ./www -type d -exec chmod 0750 {} \;
    ```

    Vous pouvez maintenant exécuter BunkerWeb, le configurer pour votre application PHP et également exécuter les applications PHP. Vous devrez créer un réseau Docker personnalisé pour permettre à BunkerWeb de communiquer avec vos conteneurs PHP-FPM.

    ```bash
    # Create a custom network
    docker network create php-network

    # Run PHP-FPM containers
    docker run -d --name myapp1-php --network php-network -v ./www/app1.example.com:/app php:fpm
    docker run -d --name myapp2-php --network php-network -v ./www/app2.example.com:/app php:fpm

    # Run BunkerWeb All-in-one
    docker run -d \
        --name bunkerweb-aio \
        --network php-network \
        -v ./www:/var/www/html \
        -v bw-storage:/data \
        -e SERVER_NAME="app1.example.com app2.example.com" \
        -e MULTISITE="yes" \
        -e REMOTE_PHP_PATH="/app" \
        -e app1.example.com_REMOTE_PHP="myapp1-php" \
        -e app2.example.com_REMOTE_PHP="myapp2-php" \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        -p 443:8443/udp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

    Veuillez noter que si votre conteneur est déjà créé, vous devrez le supprimer et le recréer pour que les nouvelles variables d'environnement soient appliquées.

=== "Docker"

    Lors de l'utilisation de l'intégration [Docker](integrations.md#docker), pour prendre en charge les applications PHP, vous devrez :

    - Montez vos fichiers PHP dans le `/var/www/html` dossier de BunkerWeb
    - Configurez un conteneur PHP-FPM pour votre application et montez le dossier contenant les fichiers PHP
    - Utilisez les paramètres spécifiques `REMOTE_PHP` et `REMOTE_PHP_PATH` comme variables d'environnement lors du démarrage de BunkerWeb

    Si vous activez le [mode multisite](features.md#multisite-mode), vous devrez créer des répertoires distincts pour chacune de vos applications. Chaque sous-répertoire doit être nommé à l'aide de la première valeur de `SERVER_NAME`. Voici un exemple fictif :

    ```
    www
    ├── app1.example.com
    │   └── index.php
    ├── app2.example.com
    │   └── index.php
    └── app3.example.com
        └── index.php

    3 directories, 3 files
    ```

    Nous supposerons que vos applications PHP se trouvent dans un dossier nommé `www`. Veuillez noter que vous devrez corriger les permissions pour que BunkerWeb (UID/GID 101) puisse au moins lire les fichiers et lister les dossiers et PHP-FPM (UID/GID 33 si vous utilisez l' `php:fpm` image) soit le propriétaire des fichiers et dossiers :

    ```shell
    chown -R 33:101 ./www && \
    find ./www -type f -exec chmod 0640 {} \; && \
    find ./www -type d -exec chmod 0750 {} \;
    ```

    Vous pouvez maintenant exécuter BunkerWeb, le configurer pour votre application PHP et également exécuter les applications PHP :

    ```yaml
    x-bw-api-env: &bw-api-env
      # We use an anchor to avoid repeating the same settings for all services
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # QUIC
        environment:
          <<: *bw-api-env
        volumes:
          - ./www:/var/www/html
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-api-env
          BUNKERWEB_INSTANCES: "bunkerweb" # This setting is mandatory to specify the BunkerWeb instance
          SERVER_NAME: "app1.example.com app2.example.com"
          MULTISITE: "yes"
          REMOTE_PHP_PATH: "/app" # Will be applied to all services thanks to the MULTISITE setting
          app1.example.com_REMOTE_PHP: "myapp1"
          app2.example.com_REMOTE_PHP: "myapp2"
          app3.example.com_REMOTE_PHP: "myapp3"
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe

      myapp1:
        image: php:fpm
        volumes:
          - ./www/app1.example.com:/app
        networks:
          - bw-services

      myapp2:
        image: php:fpm
        volumes:
          - ./www/app2.example.com:/app
        networks:
          - bw-services

      myapp3:
        image: php:fpm
        volumes:
          - ./www/app3.example.com:/app
        networks:
          - bw-services

    volumes:
      bw-storage:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24
      bw-services:
        name: bw-services
    ```

=== "Docker autoconf"

    !!! info "Mode multisite activé"
        L'intégration [Docker autoconf](integrations.md#docker-autoconf) implique l'utilisation du mode multisite : protéger une application PHP équivaut à protéger plusieurs.

    Lors de l'utilisation de l'intégration [Docker autoconf](integrations.md#docker-autoconf), pour prendre en charge les applications PHP, vous devrez :

    - Montez vos fichiers PHP dans le `/var/www/html` dossier de BunkerWeb
    - Configurez un conteneur PHP-FPM pour vos applications et montez le dossier contenant les applications PHP
    - Utilisez les paramètres spécifiques `REMOTE_PHP` et `REMOTE_PHP_PATH` comme étiquettes pour votre conteneur PHP-FPM

    Comme l'autoconf de Docker implique d'utiliser le [mode multisite](features.md#multisite-mode), vous devrez créer des répertoires distincts pour chacune de vos applications. Chaque sous-répertoire doit être nommé à l'aide de la première valeur de `SERVER_NAME`. Voici un exemple fictif :

    ```
    www
    ├── app1.example.com
    │   └── index.php
    ├── app2.example.com
    │   └── index.php
    └── app3.example.com
        └── index.php

    3 directories, 3 files
    ```

    Une fois les dossiers créés, copiez vos fichiers et corrigez les permissions afin que BunkerWeb (UID/GID 101) puisse au moins lire les fichiers et lister les dossiers et PHP-FPM (UID/GID 33 si vous utilisez l' `php:fpm` image) soit le propriétaire des fichiers et dossiers :

    ```shell
    chown -R 33:101 ./www && \
    find ./www -type f -exec chmod 0640 {} \; && \
    find ./www -type d -exec chmod 0750 {} \;
    ```

    Lorsque vous démarrez la pile autoconf de BunkerWeb, montez le `www` dossier dans `/var/www/html` le  conteneur **Scheduler** :

    ```yaml
    x-bw-api-env: &bw-api-env
      # We use an anchor to avoid repeating the same settings for all services
      AUTOCONF_MODE: "yes"
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        labels:
          - "bunkerweb.INSTANCE=yes"
        environment:
          <<: *bw-api-env
        volumes:
          - ./www:/var/www/html
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-api-env
          BUNKERWEB_INSTANCES: "" # We don't need to specify the BunkerWeb instance here as they are automatically detected by the autoconf service
          SERVER_NAME: "" # The server name will be filled with services labels
          MULTISITE: "yes" # Mandatory setting for autoconf
          DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
        depends_on:
          - bunkerweb
          - bw-docker
        environment:
          AUTOCONF_MODE: "yes"
          DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
          DOCKER_HOST: "tcp://bw-docker:2375" # The Docker socket
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-docker
          - bw-db

      bw-docker:
        image: tecnativa/docker-socket-proxy:nightly
        volumes:
          - /var/run/docker.sock:/var/run/docker.sock:ro
        environment:
          CONTAINERS: "1"
          LOG_LEVEL: "warning"
        networks:
          - bw-docker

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
        networks:
          - bw-docker

    volumes:
      bw-data:
      bw-storage:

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
    ```

    Vous pouvez maintenant créer vos conteneurs PHP-FPM, monter les bons sous-dossiers et utiliser des libellés pour configurer BunkerWeb :

    ```yaml
    services:
      myapp1:
          image: php:fpm
          volumes:
            - ./www/app1.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp1
          labels:
            - "bunkerweb.SERVER_NAME=app1.example.com"
            - "bunkerweb.REMOTE_PHP=myapp1"
            - "bunkerweb.REMOTE_PHP_PATH=/app"

      myapp2:
          image: php:fpm
          volumes:
            - ./www/app2.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp2
          labels:
            - "bunkerweb.SERVER_NAME=app2.example.com"
            - "bunkerweb.REMOTE_PHP=myapp2"
            - "bunkerweb.REMOTE_PHP_PATH=/app"

      myapp3:
          image: php:fpm
          volumes:
            - ./www/app3.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp3
          labels:
            - "bunkerweb.SERVER_NAME=app3.example.com"
            - "bunkerweb.REMOTE_PHP=myapp3"
            - "bunkerweb.REMOTE_PHP_PATH=/app"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

=== "Kubernetes"

    !!! warning "PHP n'est pas pris en charge pour Kubernetes"
      L'intégration Kubernetes permet la configuration via [Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/) et le contrôleur BunkerWeb ne prend actuellement en charge que les applications HTTP.

=== "Linux"

    Nous supposerons que vous avez déjà la pile d'intégration [Linux integration](integrations.md#linux) en cours d'exécution sur votre machine.

    Par défaut, BunkerWeb recherchera les fichiers web dans le dossier /var/www/html. Vous pouvez l'utiliser pour stocker vos applications PHP. Veuillez noter que vous devrez configurer votre service PHP-FPM pour définir l'utilisateur/groupe des processus en cours et le fichier de socket UNIX utilisé pour communiquer avec BunkerWeb.

    Tout d'abord, assurez-vous que votre instance PHP-FPM peut accéder aux fichiers situés dans /var/www/html et que BunkerWeb peut accéder au fichier de socket UNIX afin de communiquer avec PHP-FPM. Il est recommandé d'utiliser un utilisateur distinct tel que www-data pour le service PHP-FPM et d'autoriser le groupe nginx à accéder au fichier de socket UNIX. Voici la configuration PHP-FPM correspondante :

    ```ini
    ...
    [www]
    user = www-data
    group = www-data
    listen = /run/php/php-fpm.sock
    listen.owner = www-data
    listen.group = nginx
    listen.mode = 0660
    ...
    ```

    N'oubliez pas de redémarrer votre service PHP-FPM :

    ```shell
    systemctl restart php-fpm
    ```

    Si vous activez le [mode multisite](features.md#multisite-mode), vous devrez créer des répertoires distincts pour chacune de vos applications. Chaque sous-répertoire doit être nommé en utilisant la première valeur de `SERVER_NAME`. Voici un exemple fictif :

    ```
    /var/www/html
    ├── app1.example.com
    │   └── index.php
    ├── app2.example.com
    │   └── index.php
    └── app3.example.com
        └── index.php

    3 directories, 3 files
    ```

    Veuillez noter que vous devrez corriger les permissions afin que BunkerWeb (groupe `nginx`) puisse au moins lire les fichiers et lister les dossiers, et que PHP-FPM (utilisateur `www-data`, qui peut varier selon votre système) soit le propriétaire des fichiers et dossiers :

    ```shell
    chown -R www-data:nginx /var/www/html && \
    find /var/www/html -type f -exec chmod 0640 {} \; && \
    find /var/www/html -type d -exec chmod 0750 {} \;
    ```

    Vous pouvez maintenant éditer le fichier `/etc/bunkerweb/variable.env` :

    ```conf
    HTTP_PORT=80
    HTTPS_PORT=443
    DNS_RESOLVERS=86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1
    API_LISTEN_IP=127.0.0.1
    MULTISITE=yes
    SERVER_NAME=app1.example.com app2.example.com app3.example.com
    app1.example.com_LOCAL_PHP=/run/php/php-fpm.sock
    app1.example.com_LOCAL_PHP_PATH=/var/www/html/app1.example.com
    app2.example.com_LOCAL_PHP=/run/php/php-fpm.sock
    app2.example.com_LOCAL_PHP_PATH=/var/www/html/app2.example.com
    app3.example.com_LOCAL_PHP=/run/php/php-fpm.sock
    app3.example.com_LOCAL_PHP_PATH=/var/www/html/app3.example.com
    ```

    Vérifions maintenant l'état du Scheduler :

    ```shell
    systemctl status bunkerweb-scheduler
    ```

    S'il est déjà en cours d'exécution, nous pouvons le recharger :

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

    Sinon, nous devrons le démarrer :

    ```shell
    systemctl start bunkerweb-scheduler
    ```

=== "Swarm"

    !!! warning "Obsolète"
        L'intégration Swarm est obsolète et sera supprimée dans une future version. Veuillez envisager d'utiliser l'[intégration Kubernetes](integrations.md#kubernetes) à la place.

        **Plus d'informations sont disponibles dans la [documentation de l'intégration Swarm](integrations.md#swarm).**

    !!! info "Mode multisite activé"
        L'intégration [Swarm](integrations.md#docker-autoconf) implique l'utilisation du mode multisite : protéger une application PHP équivaut à protéger plusieurs applications.

    !!! info "Volume partagé"
        L'utilisation de PHP avec l'intégration Docker Swarm nécessite un volume partagé entre toutes les instances BunkerWeb et PHP-FPM, ce qui n'est pas couvert dans cette documentation.

    Lors de l'utilisation de l'intégration [Swarm](integrations.md#swarm), pour prendre en charge les applications PHP, vous devrez :

    - Montez vos fichiers PHP dans le `/var/www/html` dossier de BunkerWeb
    - Configurez un conteneur PHP-FPM pour vos applications et montez le dossier contenant les applications PHP
    - Utilisez les paramètres spécifiques `REMOTE_PHP` et `REMOTE_PHP_PATH` comme étiquettes pour votre conteneur PHP-FPM

    Étant donné que l'intégration de Swarm implique l'utilisation du [mode multisite](features.md#multisite-mode), vous devrez créer des répertoires distincts pour chacune de vos applications. Chaque sous-répertoire doit être nommé à l'aide de la première valeur de `SERVER_NAME`. Voici un exemple fictif :

    ```
    www
    ├── app1.example.com
    │   └── index.php
    ├── app2.example.com
    │   └── index.php
    └── app3.example.com
        └── index.php

    3 directories, 3 files
    ```

    À titre d'exemple, nous considérerons que vous avez un dossier partagé monté sur vos nœuds de travail sur le point de `/shared` terminaison.

    Une fois les dossiers créés, copiez vos fichiers et corrigez les permissions afin que BunkerWeb (UID/GID 101) puisse au moins lire les fichiers et lister les dossiers et PHP-FPM (UID/GID 33 si vous utilisez l' `php:fpm` image) soit le propriétaire des fichiers et dossiers :

    ```shell
    chown -R 33:101 /shared/www && \
    find /shared/www -type f -exec chmod 0640 {} \; && \
    find /shared/www -type d -exec chmod 0750 {} \;
    ```

    Lorsque vous démarrez la pile BunkerWeb, montez le dossier /shared/www sur /var/www/html dans le conteneur **Scheduler** :

    ```yaml
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        volumes:
          - /shared/www:/var/www/html
    ...
    ```

    Vous pouvez maintenant créer vos services PHP-FPM, monter les sous-dossiers appropriés et utiliser des labels pour configurer BunkerWeb :

    ```yaml
    services:
      myapp1:
          image: php:fpm
          volumes:
            - ./www/app1.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp1
          deploy:
            placement:
              constraints:
                - "node.role==worker"
            labels:
              - "bunkerweb.SERVER_NAME=app1.example.com"
              - "bunkerweb.REMOTE_PHP=myapp1"
              - "bunkerweb.REMOTE_PHP_PATH=/app"

      myapp2:
          image: php:fpm
          volumes:
            - ./www/app2.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp2
          deploy:
            placement:
              constraints:
                - "node.role==worker"
            labels:
              - "bunkerweb.SERVER_NAME=app2.example.com"
              - "bunkerweb.REMOTE_PHP=myapp2"
              - "bunkerweb.REMOTE_PHP_PATH=/app"

      myapp3:
          image: php:fpm
          volumes:
            - ./www/app3.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp3
          deploy:
            placement:
              constraints:
                - "node.role==worker"
            labels:
              - "bunkerweb.SERVER_NAME=app3.example.com"
              - "bunkerweb.REMOTE_PHP=myapp3"
              - "bunkerweb.REMOTE_PHP_PATH=/app"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

## IPv6

Par défaut, BunkerWeb n'écoute que sur IPv4. Définissez `USE_IPV6=yes` (le nom est sensible à la casse) pour ajouter des écouteurs IPv6 à côté des écouteurs IPv4 pour les services HTTP, HTTPS, HTTP/3 et stream, et pour que NGINX et le résolveur Lua interrogent aussi les enregistrements AAAA. Ce paramètre ne configure pas votre réseau : adresses, routage, ports publiés et règles de pare-feu restent à votre charge. L'API interne, l'interface Web et l'API publique ont leurs propres paramètres d'écoute (voir [Réseaux IPv6 uniquement](#ipv6-only)). Un service peut aussi être nommé par une adresse IP (voir [Adresses IP comme noms de service](#ip-service-names)).

!!! info "Couverture des tests"

    Les tests automatisés couvrent IPv6 sur Docker, sur un réseau double pile et sur un réseau IPv6 uniquement : écouteurs HTTP et HTTPS, IP réelle du client issue de `X-Forwarded-For`, listes d'autorisation et de blocage d'IP (formes compressée, étendue et IPv4-mappée), bannissements via l'API interne et `bwcli`, limitation de débit, ModSecurity, upstreams IPv6 et AAAA uniquement, et un Redis autonome pour les bannissements et les limites.

    Non testé sur une installation IPv6 réelle : paquets Linux, All-in-one, Autoconf, Swarm, Kubernetes et Gateway API (ils nécessitent un cluster double pile, et `USE_KUBERNETES_FQDN=no` si le DNS de votre cluster ne publie pas de noms de pod IPv6), services HTTP/3 et stream, Redis Sentinel et Cluster, l'interface Web et l'API publique, les contrôles de pays, d'ASN et de DNSBL pour les clients IPv6 publics, et l'émission de certificats. Les mêmes paramètres s'appliquent dans ces cas. Testez votre installation avant de vous y fier, et signalez les problèmes via les [issues](https://github.com/bunkerity/bunkerweb/issues) du dépôt GitHub.

=== "Docker / Autoconf / Swarm"

    Docker active IPv6 par réseau. Sur les versions actuelles (testé avec Docker 29.9.2, sans aucun fichier `/etc/docker/daemon.json`), il suffit de déclarer `enable_ipv6: true` et un sous-réseau IPv6 sur le réseau qui transporte le trafic des clients : pas de drapeau `experimental` et pas de redémarrage de Docker. Les options du démon `ipv6`, `fixed-cidr-v6` et `ip6tables` concernent surtout le réseau bridge par défaut, et les anciennes versions de Docker (non testées) peuvent encore en avoir besoin pour les réseaux définis par l'utilisateur. Consultez la documentation de Docker pour votre version.

    Un sous-réseau IPv6 privé ne donne l'IPv6 qu'entre les conteneurs. L'accès à Internet, ou l'accueil de clients sur des ports publiés en IPv6, dépend du routage IPv6, du pare-feu et du NAT de votre hôte, ce qui sort du cadre de cette documentation.

    Ajoutez le paramètre `USE_IPV6` au scheduler et activez IPv6 sur le réseau `bw-services`. Si vous déclarez un `subnet` IPv4 pour le réseau, conservez-le dans la même liste `ipam.config` :

    ```yaml
    services:
      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          USE_IPV6: "yes"

    ...

    networks:
      bw-services:
        name: bw-services
        enable_ipv6: true
        ipam:
          config:
            - subnet: fd00:13:37::/64
              gateway: fd00:13:37::1

    ...
    ```

=== "Linux"

    Vous devrez ajouter ces paramètres au fichier /etc/bunkerweb/variables.env :

    ```conf
    ...
    USE_IPV6=yes
    ...
    ```

    Vérifions maintenant l'état de BunkerWeb :

    ```shell
    systemctl status bunkerweb
    ```

    S'il est déjà en cours d'exécution, nous pouvons redémarrer le scheduler pour qu'il régénère la configuration NGINX avec IPv6 activé :

    ```shell
    systemctl restart bunkerweb-scheduler
    ```

    Sinon, nous devrons le démarrer :

    ```shell
    systemctl start bunkerweb
    ```

### Vérifier le fonctionnement d'IPv6

Listez les écouteurs, sur l'hôte Linux ou dans le conteneur BunkerWeb (`docker compose exec bunkerweb ss -6 -ltn`). Les ports définis par `HTTP_PORT` et `HTTPS_PORT` doivent apparaître sur `[::]` :

```shell
ss -6 -ltn
```

Envoyez ensuite une requête en IPv6 à l'adresse de BunkerWeb, avec l'en-tête `Host` de l'un de vos services (`-g` évite que curl interprète les crochets comme un motif) :

```shell
curl -g -6 -H "Host: www.example.com" "http://[<BUNKERWEB_IPV6_ADDRESS>]:<HTTP_PORT>/"
```

Le journal d'accès affiche alors l'adresse IPv6 du client.

### Adresses IP comme noms de service {#ip-service-names}

Un service peut être nommé par une adresse IPv4 ou IPv6 au lieu d'un nom DNS. Écrivez une adresse IPv6 sans crochets, en minuscules et compressée, comme un client l'envoie dans l'en-tête `Host` : `2001:db8::1`, et non `[2001:db8::1]`, `2001:DB8::1` ou `2001:0db8::1`. BunkerWeb ajoute lui-même la forme avec crochets au `server_name` de NGINX. Un nom écrit autrement ne correspond jamais à l'en-tête `Host`, et BunkerWeb journalise un avertissement avec l'écriture canonique. ModSecurity ne note pas la règle CRS 920350 (« Host header is a numeric IP address ») pour une requête dont le `Host` est l'une des adresses du service ; tout autre `Host` numérique reste noté.

!!! warning "Paramètres par service avec Docker Compose"

    Un `env_file` de Compose ne peut pas transporter les paramètres par service d'un service nommé en IPv6 : il coupe `2001:db8::1_USE_ANTIBOT=yes` au premier deux-points et perd le paramètre sans erreur. Utilisez `environment:` (forme map ou liste), l'interface web ou l'API. Le fichier `variables.env` de Linux n'est pas concerné.

Let's Encrypt n'émet pas encore de certificats pour les adresses IPv6 : le job ignore un service nommé en IPv6 et le journalise.

### Réseaux IPv6 uniquement {#ipv6-only}

BunkerWeb fonctionne aussi lorsque ses conteneurs n'ont aucune adresse IPv4. Cela a été testé sur Docker, avec le cœur et le scheduler sur des réseaux créés avec `enable_ipv4: false` (Docker 29.9.2, Compose 5.6.1). Les deux conteneurs ont besoin des mêmes paramètres, ainsi que d'adresses fixes pour que la liste d'autorisation et `BUNKERWEB_INSTANCES` restent valides :

```yaml
x-bw-ipv6-env: &bw-ipv6-env
  USE_IPV6: "yes"
  API_LISTEN_IP: "::"
  API_WHITELIST_IP: "::1/128 2001:db8:1::24/128"
  BUNKERWEB_INSTANCES: "[2001:db8:1::10]:5000"
  DNS_RESOLVERS: "[2001:db8:1::20]"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.6.21-rc1
    dns:
      - 2001:db8:1::20
    environment:
      <<: *bw-ipv6-env
    networks:
      bw-universe:
        ipv6_address: 2001:db8:1::10

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    dns:
      - 2001:db8:1::20
    environment:
      <<: *bw-ipv6-env
    networks:
      bw-universe:
        ipv6_address: 2001:db8:1::24

networks:
  bw-universe:
    name: bw-universe
    enable_ipv4: false
    enable_ipv6: true
    ipam:
      config:
        - subnet: 2001:db8:1::/64
```

| Paramètre             | Pourquoi il est nécessaire                                                                                                                                  |
| :-------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_IPV6`            | Écouteurs IPv6 et résolution des enregistrements AAAA.                                                                                                      |
| `API_LISTEN_IP`       | L'API interne écoute par défaut sur `0.0.0.0`, c'est-à-dire en IPv4 uniquement.                                                                             |
| `API_WHITELIST_IP`    | L'API interne n'accepte par défaut que la boucle locale : listez l'adresse IPv6 de chaque appelant (scheduler, et l'interface Web ou autoconf si utilisés). |
| `BUNKERWEB_INSTANCES` | L'endroit où le scheduler trouve le cœur. Une adresse IPv6 nécessite des crochets et un port.                                                               |
| `DNS_RESOLVERS`       | La valeur par défaut est le résolveur IPv4 de Docker. NGINX et Lua ont besoin d'un résolveur IPv6, entre crochets.                                          |

Les entrées `dns:` comptent aussi : le scheduler et les jobs utilisent le résolveur du conteneur, pas `DNS_RESOLVERS`. Les backends sont alors joints par adresse IPv6 ou par un nom qui possède un enregistrement AAAA : un nom d'upstream qui n'a qu'un enregistrement A échoue avec une erreur `502`.

Certaines fonctionnalités sortantes contactent des serveurs qui n'avaient pas d'enregistrement AAAA lors de nos vérifications (octobre 2026). Sans sortie IPv4 ni NAT64/DNS64, leurs jobs échouent ou continuent d'utiliser des données en cache, tandis que le reste de BunkerWeb continue de servir :

- BunkerNet et les rapports d'utilisation anonymes (désactivez-les avec `USE_BUNKERNET=no` et `SEND_ANONYMOUS_REPORT=no`).
- Le téléchargement des plugins PRO.
- La vérification de la disponibilité d'une nouvelle version de BunkerWeb.
- Les mises à jour des bases de pays et d'ASN (les bases fournies ou en cache restent utilisées).
- Fonctionnalités optionnelles : certificats ZeroSSL, téléchargement des plugins CRS de ModSecurity depuis GitHub, hCaptcha et le serveur de démonstration mCaptcha.

Limitation connue : sur un réseau IPv6 uniquement, le cœur ouvre toujours des écouteurs génériques IPv4 sur les ports TCP HTTP et HTTPS et sur le port UDP HTTPS (HTTP/3). Ils ne transportent aucun trafic lorsque le réseau n'a pas d'IPv4, mais un scanner qui rejette tout écouteur IPv4 les signalera. La boucle locale IPv4 est également toujours utilisée à l'intérieur des conteneurs (vérification de santé, écouteur local de l'API). Les tests n'ont pas couvert l'interface Web, une base de données en réseau ni les autres intégrations sur un réseau IPv6 uniquement.

## Options de configuration de journalisation

BunkerWeb offre une configuration de journalisation flexible, vous permettant d'envoyer les journaux vers plusieurs destinations (comme des fichiers, stdout/stderr ou syslog) simultanément. Cela est particulièrement utile pour l'intégration avec des collecteurs de journaux externes tout en conservant des journaux locaux pour l'interface Web.

Il y a deux catégories principales de journaux à configurer :

1. **Journaux de service** : Journaux générés par les composants BunkerWeb (Scheduler, UI, Autoconf, etc.). Contrôlés par service via `LOG_TYPES` (et optionnellement `LOG_FILE_PATH`, `LOG_SYSLOG_ADDRESS`, `LOG_SYSLOG_TAG`).
2. **Journaux d'accès et d'erreur** : Journaux d'accès et d'erreur HTTP générés par NGINX. Seuls le service `bunkerweb` les utilise (`ACCESS_LOG` / `ERROR_LOG` / `LOG_LEVEL`).

### Journaux de service

Les journaux de service sont contrôlés par le paramètre `LOG_TYPES`, qui peut accepter plusieurs valeurs séparées par des espaces (par exemple, `LOG_TYPES="stderr syslog"`).

| Valeur   | Description                                                                                                                                                                                                                                                                                                                                                                                                              |
| :------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `file`   | Écrit les journaux dans un fichier plat. Sur les installations Linux, la rotation externe est assurée par `logrotate`. Dans un conteneur, rien ne fait tourner un fichier qu'un service écrit lui-même : la rétention revient à l'opérateur, montez donc le fichier dans un volume et gérez sa rotation vous-même, ou préférez `stderr`/`syslog` dans ce cas. Requis pour le visualiseur de journaux de l'interface Web. |
| `stderr` | Écrit les journaux vers l'erreur standard. Standard pour les environnements conteneurisés (`docker logs`).                                                                                                                                                                                                                                                                                                               |
| `syslog` | Envoie les journaux vers un serveur syslog. Nécessite que `LOG_SYSLOG_ADDRESS` soit défini.                                                                                                                                                                                                                                                                                                                              |

Lors de l'utilisation de `file`, vous devriez également configurer :

- `LOG_FILE_PATH` : Chemin où les fichiers de logs sont écrits lorsque `LOG_TYPES` inclut `file`.

Lors de l'utilisation de `syslog`, vous devriez également configurer :

- `LOG_SYSLOG_ADDRESS` : L'adresse du serveur syslog (par exemple, `udp://bw-syslog:514` ou `/dev/log`).
- `LOG_SYSLOG_TAG` : Une étiquette unique pour le service (par exemple, `bw-scheduler`) pour distinguer ses entrées.

### Journaux d'accès et d'erreur {#access-and-error-logs}

Ce sont des journaux NGINX standard, configurés via **le service `bunkerweb` uniquement**. Ils prennent en charge plusieurs destinations en suffixant le nom du paramètre (par exemple, `ACCESS_LOG`, `ACCESS_LOG_1` et le `LOG_FORMAT` correspondant, `LOG_FORMAT_1` ou `ERROR_LOG`, `ERROR_LOG_1` et leur `LOG_LEVEL` respectif, `LOG_LEVEL_1`).

- `ACCESS_LOG` : Destination pour les journaux d'accès (par défaut : `/var/log/bunkerweb/access.log`). Accepte un chemin de fichier, `syslog:server=host[:port][,param=value]`, tampon partagé `memory:name:size`, ou `off` pour désactiver. Voir la [documentation NGINX access_log](https://nginx.org/en/docs/http/ngx_http_log_module.html#access_log) pour plus de détails.
- `ERROR_LOG` : Destination pour les journaux d'erreur (par défaut : `/var/log/bunkerweb/error.log`). Accepte un chemin de fichier, `stderr`, `syslog:server=host[:port][,param=value]`, ou tampon partagé `memory:size`. Voir la [documentation NGINX error_log](https://nginx.org/en/docs/ngx_core_module.html#error_log) pour plus de détails.
- `LOG_LEVEL` : Niveau de verbosité des journaux d'erreur (par défaut : `notice`).

Ces paramètres acceptent des valeurs NGINX standard, y compris des chemins de fichiers, `stderr`, `syslog:server=...` (voir la [documentation NGINX syslog](https://nginx.org/en/docs/syslog.html)), ou des tampons de mémoire partagée. Ils prennent en charge plusieurs destinations via des suffixes numérotés (voir la [convention des paramètres multiples](features.md#multiple-settings)). Les autres services (Scheduler, UI, Autoconf, etc.) reposent uniquement sur `LOG_TYPES`/`LOG_FILE_PATH`/`LOG_SYSLOG_*`.

**Champ utilisateur du journal d'accès par défaut :** le cinquième champ du `LOG_FORMAT` par défaut (`$bw_log_user`, à la place qu'occupait `$remote_user`) indique qui a fait la requête. Dans cet ordre, c'est :

1. le nom qu'un plugin de connexion a défini après une connexion réussie : le plugin d'authentification basique et les plugins de connexion PRO comme LDAP, OpenID Connect ou SAML ;
2. si aucun plugin n'en a défini, le nom envoyé dans l'en-tête `Authorization: Basic`, **même si le mot de passe était faux ou si le service n'a aucune authentification** ;
3. `-` quand il n'y a pas de nom, quand le nom contient autre chose que des lettres, des chiffres et `. @ + _ % -`, ou quand il dépasse 256 caractères.

La ligne garde le même nombre de champs, donc les analyseurs de journaux comme la collection CrowdSec `bunkerity/bunkerweb` continuent de fonctionner. Le champ ne prouve pas qu'une requête était authentifiée : une connexion Basic échouée affiche le nom qui a été essayé. Le nom est une donnée personnelle. Il arrive désormais dans les journaux d'accès, les destinations syslog et les pipelines SIEM pour chaque connexion PRO : appliquez-y vos règles habituelles de conservation et de confidentialité. Un `LOG_FORMAT` personnalisé est rendu tel que vous l'avez écrit : utilisez `$bw_log_user` pour y afficher la même valeur (dans un fichier Docker Compose, écrivez `$$bw_log_user`). Le `$remote_user` de NGINX reste le texte brut envoyé par le client.

**Exemple avec plusieurs journaux d'accès/erreur (bunkerweb uniquement, suffixes numérotés) :**

```conf
ACCESS_LOG=/var/log/bunkerweb/access.log
ACCESS_LOG_1=syslog:server=unix:/dev/log,tag=bunkerweb
LOG_FORMAT=$host $remote_addr - $request_id $bw_log_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"
LOG_FORMAT_1=$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent
ERROR_LOG=/var/log/bunkerweb/error.log
ERROR_LOG_1=syslog:server=unix:/dev/log,tag=bunkerweb
LOG_LEVEL=notice
LOG_LEVEL_1=error
```

### Rétention des fichiers journaux {#log-file-retention}

Seules les intégrations qui conservent de vrais fichiers journaux ont besoin d'une rétention, et toutes deux utilisent le même mécanisme : `logrotate`, avec la politique que BunkerWeb installe dans `/etc/logrotate.d/bunkerweb`. Elle fait tourner tout fichier correspondant à `/var/log/bunkerweb/*.log` chaque jour, ou plus tôt si le fichier dépasse 100 Mo, conserve quatorze générations numérotées (`modsec_audit.log.1`, `.2.gz`, etc.) et utilise `copytruncate`.

- **Linux** : les paquets dépendent de `logrotate`, et le système l'exécute via son propre minuteur. Il n'y a rien d'autre à faire.
- **All-in-one** : l'image embarque `logrotate` et l'exécute toutes les heures sous supervisor, avec ce même fichier de politique.
- **Docker, Autoconf, Swarm et Kubernetes** : rien à faire tourner. `src/bw/Dockerfile` remplace `access.log`, `error.log` et `modsec_audit.log` par des liens symboliques vers la sortie standard et l'erreur standard du conteneur lui-même à la construction de l'image, si bien que la rétention relève du pilote de journalisation de votre environnement d'exécution de conteneurs (voir [les bonnes pratiques de journalisation Docker](#docker-logging-best-practices) plus bas).

`copytruncate` est ce qui permet à une seule politique de convenir à toutes. Il copie le fichier de côté et vide l'original sur place au lieu de le renommer, de sorte qu'un processus qui ne rouvre jamais son journal continue d'écrire dans le bon fichier. ModSecurity est exactement ce genre de processus : il ouvre le journal d'audit une seule fois, au chargement de la configuration, et garde le descripteur. Une rotation par renommage le laisserait écrire dans l'archive pour toujours, avec le fichier actif vide.

Modifiez `/etc/logrotate.d/bunkerweb` pour changer le seuil, le nombre de générations, ou pour ajouter un `maxage`. Sur l'All-in-one, montez votre propre fichier par-dessus ce chemin.

Deux directives y sont déterminantes. `maxsize` est ce qui garde `daily` actif : la directive `size`, très proche, est exclusive des directives d'intervalle et ne ferait donc tourner qu'à la taille. Et ajouter `dateext` nommerait chaque archive d'après la date, si bien qu'une deuxième rotation le même jour échouerait avec `destination ... already exists, skipping rotation`, laissant le fichier actif non tourné jusqu'au changement de date.

L'emplacement du journal d'audit est défini par `MODSECURITY_SEC_AUDIT_LOG` (multisite, par défaut `/var/log/bunkerweb/modsec_audit.log`) ; voir les [paramètres ModSecurity](features.md#modsecurity). Le pointer en dehors de `/var/log/bunkerweb` le sort de la politique ci-dessus, et dans une intégration en conteneurs, il remplace le lien symbolique par un fichier réel que rien ne fait tourner. Si vous le déplacez, montez-le sur un volume et faites-le tourner vous-même. Le paramètre n'accepte qu'un chemin sous `/var/log/bunkerweb`, il ne peut donc pas pointer vers `/data` : pour conserver l'historique d'audit après une recréation du conteneur, montez un volume sur `/var/log/bunkerweb` lui-même, ce qui préserve l'ensemble des journaux et pas seulement le journal d'audit.

Avec la valeur par défaut `BCFH` de `MODSECURITY_SEC_AUDIT_LOG_PARTS`, la partie `C` place le corps de la requête dans le journal d'audit. Traitez ce fichier comme sensible avant de le copier ailleurs.

### Valeurs par défaut et exemples d'intégration

=== "Linux"

    **Comportement par défaut** : `LOG_TYPES="file"`. Les journaux sont écrits dans `/var/log/bunkerweb/*.log`. La rotation est gérée par la configuration système `logrotate` installée dans `/etc/logrotate.d/bunkerweb` (quotidienne ou au-delà de 100 Mo, quatorze générations, compression via `copytruncate`).

    **Exemple** : Conserver les fichiers locaux (pour l'interface Web) et les reproduire également vers le syslog système.

    ```conf
    # Logs de service (à définir dans /etc/bunkerweb/variables.env ou les fichiers d'environnement spécifiques aux services)
    LOG_TYPES="file syslog"
    LOG_SYSLOG_ADDRESS=/dev/log
    SCHEDULER_LOG_FILE_PATH=/var/log/bunkerweb/scheduler.log
    UI_LOG_FILE_PATH=/var/log/bunkerweb/ui.log
    # ...
    # LOG_SYSLOG_TAG est défini automatiquement par service (remplacez-le par service si nécessaire)

    # Logs NGINX (service bunkerweb uniquement ; à définir dans /etc/bunkerweb/variables.env)
    ACCESS_LOG_1=syslog:server=unix:/dev/log,tag=bunkerweb_access
    ERROR_LOG_1=syslog:server=unix:/dev/log,tag=bunkerweb
    ```

=== "Docker / Autoconf / Swarm"

    **Comportement par défaut** : `LOG_TYPES="stderr"`. Les journaux sont visibles via `docker logs`.

    Ces images n'ont, dès le départ, aucun fichier journal géré par BunkerWeb à borner : `src/bw/Dockerfile` supprime `access.log`, `error.log` et `modsec_audit.log` à la construction de l'image et remplace les trois par des liens symboliques vers la sortie standard et l'erreur standard du conteneur lui-même, si bien que `ACCESS_LOG`, `ERROR_LOG` et `MODSECURITY_SEC_AUDIT_LOG` partent directement dans le flux de journalisation du conteneur par défaut. La rétention y relève de votre environnement d'exécution, via le pilote de journalisation (voir [les bonnes pratiques de journalisation Docker](#docker-logging-best-practices) plus bas) ou un collecteur externe ; BunkerWeb n'embarque aucun `logrotate` dans ses images.

    **Exemple (Adapté du guide de démarrage rapide)** : Conserver `docker logs` (stderr) ET envoyer vers un conteneur syslog central (nécessaire pour l'interface Web et CrowdSec).

    ```yaml
    x-bw-env: &bw-env
      # On utilise une ancre pour éviter de répéter les mêmes paramètres pour les deux services
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Assurez-vous de définir la plage IP correcte pour que le Scheduler puisse envoyer la configuration à l'instance
      # Optionnel : définissez un token API et répliquez-le dans les deux conteneurs
      API_TOKEN: ""
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # N'oubliez pas de définir un mot de passe plus fort pour la base de données
      # Logs des services
      LOG_TYPES: "stderr syslog"
      LOG_SYSLOG_ADDRESS: "udp://bw-syslog:514"
      # LOG_SYSLOG_TAG sera défini automatiquement par service (remplacez-le par service si nécessaire)
      # Logs NGINX : envoyer au syslog (bunkerweb uniquement)
      ACCESS_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb_access"
      ERROR_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb"

    services:
      bunkerweb:
        # Ceci est le nom qui sera utilisé pour identifier l'instance dans le Scheduler
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Pour la prise en charge de QUIC / HTTP3
        environment:
          <<: *bw-env # Nous utilisons l'ancre pour éviter de répéter les mêmes paramètres pour tous les services
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Assurez-vous de définir le nom d'instance correct
          SERVER_NAME: ""
          MULTISITE: "yes"
          UI_HOST: "http://bw-ui:7000" # Modifiez si nécessaire
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
        volumes:
          - bw-storage:/data # Utilisé pour persister le cache et d'autres données (sauvegardes, etc.)
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.6.21-rc1
        environment:
          <<: *bw-env
        volumes:
          - bw-logs:/var/log/bunkerweb # Permet à l'UI de lire les logs syslog
          - bw-ui-data:/data # Sert à conserver les secrets de l'interface web (secret Flask, clés de chiffrement TOTP, clés Biscuit)
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-db:
        image: mariadb:11
        # Nous définissons max_allowed_packet pour éviter les problèmes avec de grandes requêtes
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

      redis: # Service Redis pour la persistance des rapports/bans/statistiques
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

      bw-syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE # Lier aux ports bas
          - NET_BROADCAST # Envoyer des broadcasts
          - NET_RAW # Utiliser des sockets bruts
          - DAC_READ_SEARCH # Lire des fichiers en contournant les permissions
          - DAC_OVERRIDE # Outrepasser les permissions de fichiers
          - CHOWN # Changer les propriétaires
          - SYSLOG # Écrire dans les journaux système
        volumes:
          - bw-logs:/var/log/bunkerweb # Volume utilisé pour stocker les logs
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # Fichier de configuration syslog-ng
        restart: "unless-stopped"
        networks:
          - bw-universe

    volumes:
      bw-data:
      bw-storage:
      redis-data:
      bw-logs:
      bw-ui-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # Assurez-vous de définir la plage IP correcte pour que le Scheduler puisse envoyer la configuration à l'instance
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Tout-en-un"

    **Comportement par défaut** : comme Docker (`LOG_TYPES="stderr"`), mais l'image All-in-one conserve `ACCESS_LOG`, `ERROR_LOG` et `MODSECURITY_SEC_AUDIT_LOG` comme des fichiers réels sous `/var/log/bunkerweb/` (les mêmes valeurs par défaut que sous Linux), car le CrowdSec embarqué et le visualiseur de journaux de l'interface Web les lisent tous deux depuis le disque.

    BunkerWeb les borne pour vous à cet endroit : l'image embarque `logrotate` et l'exécute toutes les heures sous supervisor, avec la même politique que celle installée par les paquets Linux (voir [Rétention des fichiers journaux](#log-file-retention) plus haut). Comme la rotation se fait avec `copytruncate`, les fichiers conservent leur inode, si bien que l'analyseur CrowdSec et le visualiseur de journaux les suivent à travers une rotation sans avoir besoin de redémarrer.

=== "Kubernetes"

    **Comportement par défaut** : Les journaux sont écrits sur `stderr` et visibles via `kubectl logs`.

    **Exemple** : Activer le sidecar syslog intégré dans le chart Helm pour collecter les journaux pour l'interface Web (nécessite BunkerWeb 1.6.7+).

    ```yaml
    ui:
      logs:
        # Activer le sidecar de collecte de journaux
        enabled: true

        # Adresse syslog pour le transfert des journaux
        # Automatiquement défini sur le service Sidecar si vide
        syslogAddress: ""

        # Conteneur syslog-ng pour la collecte de journaux
        repository: docker.io/balabit/syslog-ng
        pullPolicy: Always
        tag: 4.8.0

        # Stockage persistant pour les journaux
        persistence:
          size: 5Gi
          storageClass: ""
    ```

    Consultez l'[exemple complet logging.yaml](https://github.com/bunkerity/bunkerweb-helm/blob/dev/examples/logging.yaml) dans le [dépôt bunkerity/bunkerweb-helm](https://github.com/bunkerity/bunkerweb-helm).

### Configuration de syslog-ng

Voici un exemple de fichier `syslog-ng.conf` que vous pouvez utiliser pour rediriger les journaux vers un fichier :

```conf
@version: 4.10

# Configuration de la source pour recevoir les journaux envoyés par les services BunkerWeb (ACCESS_LOG / ERROR_LOG et LOG_TYPES=syslog)
source s_net {
  udp(
    ip("0.0.0.0")
  );
};

# Modèle pour formater les messages de journalisation
template t_imp {
  template("$MSG\n");
  template_escape(no);
};

# Destination : écrire les journaux dans des fichiers nommés dynamiquement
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

# Chemin de journalisation pour diriger les logs vers des fichiers nommés dynamiquement
log {
  source(s_net);
  destination(d_dyna_file);
};
```

### Envoyer les journaux vers Splunk {#send-logs-to-splunk}

BunkerWeb n'a besoin d'aucun plugin Splunk : rien n'est installé sur BunkerWeb. Côté Splunk, utilisez le [BunkerWeb Add-on for Splunk](https://splunkbase.splunk.com/app/10342) officiel (`TA-bunkerweb`, [source sur GitHub](https://github.com/bunkerity/bunkerweb-splunk-addon)). Il définit les sourcetypes `bunkerweb:access`, `bunkerweb:error` et `bunkerweb:modsec_audit`, avec horodatage, découpage des lignes, extraction de champs à la recherche et mappages CIM pour les modèles de données Web et Intrusion Detection.

Un Splunk Universal Forwarder lit les fichiers journaux, et trois réglages font écrire à BunkerWeb des formats que l'add-on sait interpréter : un second journal d'accès au format `key=value`, le journal d'erreurs existant et un journal d'audit ModSecurity en JSON.

**1. Ajouter un journal d'accès pour Splunk.** Chaque `ACCESS_LOG_N` est associé au `LOG_FORMAT_N` de même suffixe : `access.log` garde donc son format par défaut (l'interface web le lit) et le nouveau fichier reçoit le sien. Ajoutez ceci à `/etc/bunkerweb/variables.env`, avec un autre suffixe si `_1` est déjà pris :

```conf
ACCESS_LOG_1=/var/log/bunkerweb/access-splunk.log
LOG_FORMAT_1=time=$time_iso8601 host=$host client=$remote_addr request_id=$request_id method=$request_method uri="$request_uri" status=$status bytes=$body_bytes_sent ua="$http_user_agent" reason=$reason modsec_rules="$modsecurity_rules" modsec_score=$modsecurity_anomaly_score modsec_id=$modsecurity_unique_id
```

!!! warning "Écrire les valeurs exactement comme indiqué"
    BunkerWeb lit `variables.env` littéralement : pas de guillemets autour d'une valeur, et pas de commentaire après une valeur sur la même ligne. Un commentaire en fin de ligne devient une partie de la valeur. Le réglage est alors ignoré avec `Ignoring variable ... doesn't match regex` dans le journal du scheduler, et la valeur par défaut s'applique. Placez les commentaires sur leur propre ligne.

**2. Facultatif : garder les corps de requête hors du journal d'audit.** La valeur par défaut de `MODSECURITY_SEC_AUDIT_LOG_PARTS` est `BCFH`, et la partie `C` écrit le corps de la requête dans chaque entrée d'audit. Traitez le fichier comme sensible, ou retirez cette partie :

```conf
MODSECURITY_SEC_AUDIT_LOG_PARTS=BFH
```

**3. Écrire le journal d'audit en JSON.** Ajoutez ceci à `/etc/bunkerweb/variables.env` :

```conf
MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON
```

Les versions antérieures n'ont pas ce réglage : placez à la place `SecAuditLogFormat JSON` dans une configuration personnalisée de type `modsec` (par exemple `/etc/bunkerweb/configs/modsec/audit-json.conf`, voir [Configurations personnalisées](#custom-configurations)).

**4. Redémarrer les services.**

```shell
sudo systemctl restart bunkerweb && \
sudo systemctl restart bunkerweb-scheduler
```

**5. Vérifier les fichiers.** Envoyez une requête que ModSecurity bloque, par exemple une URL avec `?q=<script>alert(1)</script>` et un `User-Agent` de type navigateur (un `User-Agent` vide est déjà bloqué par le Core Rule Set seul). Lisez ensuite la dernière ligne de chaque fichier. Le journal d'audit contient un objet JSON par ligne :

```shell
sudo tail -n 1 /var/log/bunkerweb/access-splunk.log
sudo tail -n 1 /var/log/bunkerweb/modsec_audit.log | jq .transaction.unique_id
```

**6. Installer l'add-on dans Splunk.** Installez le [BunkerWeb Add-on for Splunk](https://splunkbase.splunk.com/app/10342) sur le search head, ainsi que sur les indexeurs (ou le heavy forwarder qui interprète les données). L'Universal Forwarder n'a besoin d'aucun `props.conf`, et l'add-on n'a besoin d'aucune configuration. Il définit `KV_MODE = json` pour `bunkerweb:modsec_audit` et porte `TRUNCATE` à `100000` pour ce sourcetype et pour `bunkerweb:error` : vous n'avez donc aucun `props.conf` à écrire. Les entrées d'audit sont longues : une seule sonde XSS a écrit 7,3 Ko, et une requête avec plusieurs charges d'attaque en a écrit 20, alors que le `TRUNCATE` par défaut coupe les événements à 10 000 octets.

L'add-on extrait le journal d'accès avec un seul motif qui attend l'ordre des champs de `LOG_FORMAT_1` ci-dessus. Gardez ce format tel quel.

**7. Configurer le forwarder.** Les fichiers journaux de BunkerWeb appartiennent à `nginx:nginx` et les paquets en restreignent l'accès à cet utilisateur et à ce groupe : ajoutez donc l'utilisateur qui exécute le forwarder au groupe `nginx`. Surveillez ensuite les trois fichiers dans `inputs.conf`, avec un sourcetype pour chacun :

```conf
[monitor:///var/log/bunkerweb/access-splunk.log]
sourcetype = bunkerweb:access

[monitor:///var/log/bunkerweb/error.log]
sourcetype = bunkerweb:error

[monitor:///var/log/bunkerweb/modsec_audit.log]
sourcetype = bunkerweb:modsec_audit
```

`access-splunk.log` correspond au motif `/var/log/bunkerweb/*.log` de la politique décrite dans [Rétention des fichiers journaux](#log-file-retention) : `logrotate` le prend donc en charge comme les autres fichiers.

**Champs du journal d'accès**

L'add-on conserve l'hôte virtuel dans `site` et `dest` côté Splunk, car `host` est le nom de la machine qui a envoyé l'événement. Il associe aussi `client` à `src`.

| Champ          | Contenu                                                                                                                                                                                       |
| :------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `time`         | `$time_iso8601`                                                                                                                                                                               |
| `host`         | `$host`                                                                                                                                                                                       |
| `client`       | `$remote_addr`                                                                                                                                                                                |
| `request_id`   | `$request_id`, la même valeur que le quatrième champ de la ligne par défaut de `access.log`                                                                                                   |
| `method`       | `$request_method`                                                                                                                                                                             |
| `uri`          | `$request_uri`, avec la chaîne de requête                                                                                                                                                     |
| `status`       | `$status`                                                                                                                                                                                     |
| `bytes`        | `$body_bytes_sent`                                                                                                                                                                            |
| `ua`           | `$http_user_agent`                                                                                                                                                                            |
| `reason`       | L'identifiant du plugin lorsqu'un plugin a refusé la requête (`blacklist`, `limit`, ...). Vide sinon, **y compris lorsque ModSecurity l'a refusée**                                           |
| `modsec_rules` | Identifiants de règles exposés par l’intégration CRS de BunkerWeb, séparés et précédés d’un espace (ils peuvent se répéter). `-` si non renseignés ; liste non exhaustive des correspondances |
| `modsec_score` | Le score d’anomalie exposé par l’intégration CRS de BunkerWeb, `-` si non renseigné                                                                                                           |
| `modsec_id`    | L’identifiant exposé par l’intégration CRS de BunkerWeb, `-` si non renseigné. Lorsqu’il est présent, il correspond à `transaction.unique_id` de l’entrée d’audit associée                    |

Trois requêtes telles qu'elles apparaissent dans `access-splunk.log` : une autorisée, une refusée par le plugin `blacklist` et une refusée par ModSecurity (`ua` abrégé).

```text
time=2026-11-10T08:11:02+00:00 host=www.example.com client=10.77.52.1 request_id=a1b31236225cf6d34fec07e089838f48 method=GET uri="/spl-allowed" status=404 bytes=69298 ua="Mozilla/5.0 ..." reason= modsec_rules="-" modsec_score=- modsec_id=-
time=2026-11-10T08:11:02+00:00 host=www.example.com client=10.77.52.1 request_id=260b845a6bb21e46656c42e7a682f2a1 method=GET uri="/spl-blacklisted" status=403 bytes=69297 ua="Mozilla/5.0 ..." reason=blacklist modsec_rules="-" modsec_score=- modsec_id=-
time=2026-11-10T08:11:02+00:00 host=www.example.com client=10.77.52.1 request_id=f3ddfff5a4652efdeb3daa645dee0827 method=GET uri="/spl-xss?q=<script>alert(1)</script>" status=403 bytes=69297 ua="Mozilla/5.0 ..." reason= modsec_rules=" 941100 941110 941160 941390" modsec_score=20 modsec_id=179429826266.143898
```

La première requête renvoie `404` parce que la pile de test n'a pas de backend. L'entrée d'audit correspondante, abrégée, commence par le même identifiant :

```json
{"transaction":{"client_ip":"10.77.52.1","time_stamp":"Tue Nov 10 08:11:02 2026","unique_id":"179429826266.143898","request":{"method":"GET","uri":"/spl-xss?q=<script>alert(1)</script>","body":""},"response":{"http_code":403},"messages":[{"message":"XSS Attack Detected via libinjection","details":{"ruleId":"941100","severity":"2"}}]}}
```

!!! warning "Limites"
    - **Pas de journal d'accès en JSON.** `LOG_FORMAT_N` est écrit entre apostrophes dans la configuration NGINX, et il n'y a pas d'emplacement pour `escape=json`. Utilisez `key=value` pour le journal d'accès, et JSON uniquement pour le journal d'audit.
    - **Pas d'apostrophe dans une valeur de `LOG_FORMAT_N`.** NGINX rejette la configuration. NGINX échappe un guillemet double dans une valeur journalisée sous la forme `\x22` (`ua="Mozilla/5.0 \x22quoted\x22"`).
    - **Les métadonnées ModSecurity dépendent des règles.** Les refus pour anomalie du CRS par défaut renseignent `modsec_id`, `modsec_rules` et `modsec_score`, avec un `reason` vide. Une règle `deny` personnalisée sans les actions `setvar` correspondantes pour `tx.bunkerweb_*` peut laisser ces champs à `-`. Le journal d’accès seul ne permet alors pas d’identifier ce refus ; consultez le journal d’erreurs ou d’audit.
    - **Le journal d’audit n’est ni un journal de requêtes ni une preuve de blocage.** La valeur par défaut de `MODSECURITY_SEC_AUDIT_ENGINE` (`RelevantOnly`) peut aussi enregistrer des transactions autorisées lorsqu’une règle journalise une correspondance (y compris en mode `DetectionOnly` ou avec un score inférieur au seuil de blocage), ou lorsque le statut correspond à `SecAuditLogRelevantStatus`. Dans le test ci-dessus, seuls les refus ModSecurity ont produit des entrées.
    - **La partie `C` contient les corps de requête**, y compris les champs de formulaire et les identifiants de connexion. Utilisez `BFH` sauf si vous avez besoin des corps, et limitez les droits de lecture de l'index.

**Conteneurs : Docker, Autoconf, Swarm, Kubernetes et All-in-one**

Les étapes ci-dessus écrivent de vrais fichiers. L'image de conteneur `bunkerweb` n'en écrit pas : `access.log`, `error.log` et `modsec_audit.log` sont des liens symboliques vers la sortie standard et la sortie d'erreur du conteneur (voir [Rétention des fichiers journaux](#log-file-retention)), qu'un forwarder ne peut pas surveiller. Écrivez donc les trois flux Splunk dans **des fichiers distincts**, sur un volume que le conteneur `bunkerweb` partage avec un Splunk Universal Forwarder. Les flux par défaut restent en place, et `docker logs` ou `kubectl logs` continuent de fonctionner. Seuls `bunkerweb:access`, `bunkerweb:error` et `bunkerweb:modsec_audit` sont interprétés par le [BunkerWeb Add-on for Splunk](https://splunkbase.splunk.com/app/10342).

BunkerWeb peut écrire sur ce volume : `/var/log/bunkerweb` appartient à `root:nginx` avec le mode `770`, et le conteneur s'exécute sous `nginx` (UID et GID `101`). Avec un système de fichiers racine en lecture seule, montez le volume sur `/var/log/bunkerweb` : ce montage y est alors le seul chemin accessible en écriture.

Définissez ces réglages sur le **scheduler**, comme n'importe quel autre réglage. Il génère la configuration NGINX et la pousse vers les instances :

```conf
ACCESS_LOG_1=/var/log/bunkerweb/access-splunk.log
LOG_FORMAT_1=time=$time_iso8601 host=$host client=$remote_addr request_id=$request_id method=$request_method uri="$request_uri" status=$status bytes=$body_bytes_sent ua="$http_user_agent" reason=$reason modsec_rules="$modsecurity_rules" modsec_score=$modsecurity_anomaly_score modsec_id=$modsecurity_unique_id
ERROR_LOG_1=/var/log/bunkerweb/error-splunk.log
MODSECURITY_SEC_AUDIT_LOG=/var/log/bunkerweb/modsec_audit-splunk.log
MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON
```

`ERROR_LOG_1` ajoute un second journal d'erreurs à côté de celui par défaut. `MODSECURITY_SEC_AUDIT_LOG` doit être un fichier se terminant par `.log`, directement sous `/var/log/bunkerweb/`, avec un nom différent du `modsec_audit.log` par défaut, qui est un lien symbolique. Dans un fichier Compose, écrivez chaque `$` de `LOG_FORMAT_1` sous la forme `$$`. Avant la 1.6.18, remplacez `MODSECURITY_SEC_AUDIT_LOG_FORMAT` par la configuration personnalisée `modsec` de l'étape 3.

Le forwarder surveille ces fichiers, un sourcetype chacun. Les fichiers appartiennent à `nginx` (UID et GID `101`) : exécutez le conteneur du forwarder avec un utilisateur ou un groupe qui peut les lire, et vérifiez-le avec `ls -ln` sur le volume :

```conf
[monitor:///var/log/bunkerweb/access-splunk.log]
sourcetype = bunkerweb:access

[monitor:///var/log/bunkerweb/error-splunk.log]
sourcetype = bunkerweb:error

[monitor:///var/log/bunkerweb/modsec_audit-splunk.log]
sourcetype = bunkerweb:modsec_audit
```

Le dépôt de l'add-on propose un exemple de configuration par intégration : [BunkerWeb Add-on for Splunk, Setup](https://github.com/bunkerity/bunkerweb-splunk-addon#setup).

=== "Docker / Autoconf / Swarm"

    Montez un même volume sur le conteneur `bunkerweb` et sur le forwarder, et définissez les variables sur le scheduler :

    ```yaml
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        volumes:
          - bw-splunk-logs:/var/log/bunkerweb

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          ACCESS_LOG_1: "/var/log/bunkerweb/access-splunk.log"
          LOG_FORMAT_1: 'time=$$time_iso8601 host=$$host client=$$remote_addr request_id=$$request_id method=$$request_method uri="$$request_uri" status=$$status bytes=$$body_bytes_sent ua="$$http_user_agent" reason=$$reason modsec_rules="$$modsecurity_rules" modsec_score=$$modsecurity_anomaly_score modsec_id=$$modsecurity_unique_id'
          ERROR_LOG_1: "/var/log/bunkerweb/error-splunk.log"
          MODSECURITY_SEC_AUDIT_LOG: "/var/log/bunkerweb/modsec_audit-splunk.log"
          MODSECURITY_SEC_AUDIT_LOG_FORMAT: "JSON"

      splunk-uf:
        image: "<your Splunk Universal Forwarder image>"
        volumes:
          - bw-splunk-logs:/var/log/bunkerweb:ro
          # plus your inputs.conf and outputs.conf

    volumes:
      bw-splunk-logs:
    ```

    Sur Swarm, un volume nommé est local à son nœud : exécutez BunkerWeb et le forwarder comme services `global`, afin que les deux tâches d'un nœud partagent le volume de ce nœud.

    **Vous faites tourner ces fichiers.** Les images n'embarquent pas `logrotate`, et le moteur de conteneurs ne borne que les flux de sortie standard et d'erreur. Voir « Faire tourner les fichiers » ci-dessous.

=== "Kubernetes"

    Les pods BunkerWeb partagent un volume `emptyDir` entre le conteneur `bunkerweb` et un conteneur forwarder du même Pod. Le chart Helm propose `bunkerweb.volumes` et `bunkerweb.volumeMounts` pour le volume, mais aucune clé pour un conteneur supplémentaire. Sur Kubernetes 1.29 ou plus récent, déclarez le forwarder dans `bunkerweb.initContainers` avec `restartPolicy: Always` : Kubernetes l'exécute alors comme un sidecar. Sur un cluster plus ancien, ajoutez le conteneur avec un patch Kustomize.

    ```yaml
    bunkerweb:
      volumes:
        - name: bw-splunk-logs
          emptyDir: {}
      volumeMounts:
        - name: bw-splunk-logs
          mountPath: /var/log/bunkerweb
      initContainers:
        - name: splunk-uf
          image: "<your Splunk Universal Forwarder image>"
          restartPolicy: Always
          volumeMounts:
            - name: bw-splunk-logs
              mountPath: /var/log/bunkerweb
              readOnly: true
    ```

    Le scheduler lit les réglages, pas les pods BunkerWeb. Avec le chart Helm, définissez-les sur `scheduler.extraEnvs` :

    ```yaml
    scheduler:
      extraEnvs:
        - name: ACCESS_LOG_1
          value: "/var/log/bunkerweb/access-splunk.log"
        - name: LOG_FORMAT_1
          value: 'time=$time_iso8601 host=$host client=$remote_addr request_id=$request_id method=$request_method uri="$request_uri" status=$status bytes=$body_bytes_sent ua="$http_user_agent" reason=$reason modsec_rules="$modsecurity_rules" modsec_score=$modsecurity_anomaly_score modsec_id=$modsecurity_unique_id'
        - name: ERROR_LOG_1
          value: "/var/log/bunkerweb/error-splunk.log"
        - name: MODSECURITY_SEC_AUDIT_LOG
          value: "/var/log/bunkerweb/modsec_audit-splunk.log"
        - name: MODSECURITY_SEC_AUDIT_LOG_FORMAT
          value: "JSON"
    ```

    **Vous faites tourner ces fichiers.** Rien dans l'image BunkerWeb ne s'en charge. Ajoutez un second sidecar de la même façon : il monte le volume sans `readOnly` et exécute `logrotate` en boucle, comme le fait l'image All-in-one (`while :; do logrotate ...; sleep 3600; done`). Voir « Faire tourner les fichiers » ci-dessous.

=== "All-in-one"

    L'image All-in-one garde `access.log`, `error.log` et `modsec_audit.log` comme de vrais fichiers sous `/var/log/bunkerweb/`. Partagez ce répertoire avec le forwarder au moyen d'un volume, et ne définissez que les deux réglages qui changent le format : `ACCESS_LOG_1` avec `LOG_FORMAT_1` de l'étape 1, et `MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON`. Utilisez le `inputs.conf` de l'étape 7. CrowdSec, inclus dans l'image, lit aussi `modsec_audit.log`, et le changement de format s'applique à ce fichier.

    **BunkerWeb fait tourner ces fichiers.** L'image exécute `logrotate` toutes les heures sous supervisor, avec la politique des paquets Linux (`/etc/logrotate.d/bunkerweb`). Elle couvre `/var/log/bunkerweb/*.log`, donc `access-splunk.log` aussi, et utilise `copytruncate` : le forwarder continue donc de lire à travers une rotation. Voir [Rétention des fichiers journaux](#log-file-retention).

**Faire tourner les fichiers (Docker, Autoconf, Swarm, Kubernetes).** La rotation doit utiliser `copytruncate`. ModSecurity ouvre son journal d'audit une seule fois et ne le rouvre jamais : une rotation qui renomme le fichier laisse ModSecurity écrire dans l'archive, et le fichier actif reste vide. Ne ciblez que les fichiers Splunk, car `access.log`, `error.log` et `modsec_audit.log` peuvent être des liens symboliques sur le même volume. Ce bloc conserve sept générations compressées d'au plus 100 Mo chacune :

```conf
/path/to/the/volume/*-splunk.log {
    size 100M
    rotate 7
    compress
    copytruncate
    missingok
    notifempty
}
```

Sur un hôte Docker, utilisez le `Mountpoint` du volume (donné par `docker volume inspect`) comme chemin, et lancez le `logrotate` de l'hôte. Dans un conteneur de rotation, utilisez `/var/log/bunkerweb/*-splunk.log`. `logrotate` ne vérifie `size` que lorsqu'il s'exécute, et la plupart des hôtes le lancent une fois par jour : lancez-le plus souvent si les fichiers grossissent plus vite.

!!! info "Pilote de journalisation (solution de repli)"
    Si vous ne pouvez pas partager un volume, le [pilote de journalisation `splunk` de Docker](https://docs.docker.com/engine/logging/drivers/splunk/) avec un jeton HTTP Event Collector envoie les flux du conteneur. Il envoie ensemble les lignes d'accès, d'erreur et d'audit sous un seul sourcetype : seul leur contenu permet de les distinguer. L'add-on n'interprète que `bunkerweb:access`, `bunkerweb:error` et `bunkerweb:modsec_audit` : les événements envoyés sous `bunkerweb:docker` n'ont donc ni extraction de champs ni mappage CIM. Définissez le format `key=value` sur `LOG_FORMAT` (sans suffixe) pour que les lignes d'accès envoyées le portent. Cela remplace le format par défaut dans `access.log`. Définissez `MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON` sur le scheduler : les entrées d'audit apparaissent alors dans `docker logs` parmi les lignes du journal d'erreurs, et les lignes qui commencent par `{` sont les entrées d'audit.

    ```yaml
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        logging:
          driver: splunk
          options:
            splunk-url: "https://splunk.example.com:8088"
            splunk-token: "<HEC token>"
            splunk-format: raw
            splunk-sourcetype: "bunkerweb:docker"
    ```

## Meilleures pratiques de journalisation Docker {#docker-logging-best-practices}

Lors de l'utilisation de Docker, il est important de gérer les journaux des conteneurs pour éviter qu'ils ne consomment un espace disque excessif. Par défaut, Docker utilise le pilote de journalisation `json-file`, ce qui peut entraîner des fichiers journaux très volumineux s'il n'est pas configuré.

Pour éviter cela, vous pouvez configurer la rotation des journaux. Cela peut être fait pour des services spécifiques dans votre fichier `docker-compose.yml`, ou globalement pour le démon Docker.

**Configuration par service**

Vous pouvez configurer le pilote de journalisation pour vos services dans votre fichier `docker-compose.yml` afin de faire pivoter automatiquement les journaux. Voici un exemple qui conserve jusqu'à 10 fichiers journaux de 20 Mo chacun :

```yaml
services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.6.21-rc1
    logging:
      driver: "json-file"
      options:
        max-size: "20m"
        max-file: "10"
    ...
```

Cette configuration garantit la rotation des journaux, les empêchant de remplir votre disque. Vous pouvez l'appliquer à n'importe quel service de votre configuration Docker Compose.

**Paramètres globaux (daemon.json)**

Si vous souhaitez appliquer ces paramètres de journalisation à tous les conteneurs de l'hôte par défaut, vous pouvez configurer le démon Docker en modifiant (ou en créant) le fichier `/etc/docker/daemon.json` :

```json
{
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "20m",
    "max-file": "10"
  }
}
```

Après avoir modifié `daemon.json`, vous devez redémarrer le démon Docker pour que les modifications prennent effet :

```shell
sudo systemctl restart docker
```

Ces paramètres globaux seront hérités par tous les conteneurs. Cependant, toute configuration de journalisation définie par service dans un fichier `docker-compose.yml` remplacera les paramètres globaux dans `daemon.json`.

## Réglage de la sécurité {#security-tuning}

BunkerWeb offre de nombreuses fonctionnalités de sécurité que vous pouvez configurer avec les [fonctionnalités](features.md). Même si les valeurs par défaut des paramètres assurent une "sécurité par défaut" minimale, nous vous recommandons vivement de les régler. Ce faisant, vous serez en mesure de vous assurer du niveau de sécurité de votre choix, mais aussi de gérer les faux positifs.

!!! tip "Autres fonctionnalités"
    Cette section se concentre uniquement sur le réglage de la sécurité, voir la section [fonctionnalités](features.md) de la documentation pour d'autres paramètres.

<figure markdown>
  ![Vue d'ensemble](assets/img/core-order.svg){ align=center }
  <figcaption>Vue d'ensemble et ordre des plugins de sécurité de base</figcaption>
</figure>

## Intégration de la console CrowdSec

Si vous n'êtes pas déjà familier avec l'intégration de la console CrowdSec, [CrowdSec](https://www.crowdsec.net/?utm_campaign=bunkerweb&utm_source=doc) exploite l'intelligence participative pour lutter contre les cybermenaces. Considérez-le comme le "Waze de la cybersécurité" : lorsqu'un serveur est attaqué, les autres systèmes du monde entier sont alertés et protégés contre les mêmes attaquants. Vous pouvez en savoir plus à ce sujet [ici](https://www.crowdsec.net/about?utm_campaign=bunkerweb&utm_source=blog).

**Félicitations, votre instance BunkerWeb est maintenant inscrite dans votre console CrowdSec !**

Conseil professionnel : Lorsque vous consultez vos alertes, cliquez sur l'option "colonnes" et cochez la case "contexte" pour accéder aux données spécifiques à BunkerWeb.

<figure markdown>
  ![Vue d'ensemble](assets/img/crowdity4.png){ align=center }
  <figcaption>Données BunkerWeb affichées dans la colonne de contexte</figcaption>
</figure>

## Proxy direct pour le trafic sortant {#forward-proxy-outgoing-traffic}

Si votre environnement doit faire passer le trafic HTTP(S) sortant par un proxy direct (par exemple un proxy d'entreprise ou Squid), vous pouvez utiliser les variables d'environnement de proxy standard. Il n'existe pas de réglage BunkerWeb dédié.

**NGINX lui-même n'utilise pas ces variables pour le trafic upstream**, donc la configuration du proxy direct ne concerne que les composants qui initient des requêtes sortantes. En pratique, configurez-les sur le **Scheduler**, car il gère des tâches périodiques comme les renouvellements de certificats Let's Encrypt, les appels d'API externes et les webhooks.

Les variables couramment utilisées sont :

- `HTTP_PROXY` / `HTTPS_PROXY` : URL du proxy, éventuellement avec identifiants.
- `NO_PROXY` : liste séparée par des virgules des hôtes, domaines ou CIDR à exclure du proxy (adaptez selon l'intégration : noms de services en Docker/Swarm, domaines de cluster en Kubernetes, ou simplement localhost sous Linux).
- `REQUESTS_CA_BUNDLE` / `SSL_CERT_FILE` : optionnel, requis si le proxy utilise une AC personnalisée. Montez le bundle CA dans le conteneur et pointez ces variables vers celui-ci afin que les requêtes Python puissent valider TLS (adaptez le chemin à votre image de base).

!!! warning "NO_PROXY est requis pour le trafic interne"
    Si vous omettez les plages internes ou les noms de services, le trafic interne peut être envoyé au proxy et échouer. Adaptez la liste à votre intégration (par exemple noms de services Docker, domaines de cluster Kubernetes ou simplement localhost sous Linux).

=== "Linux"

    Ajoutez les variables dans `/etc/bunkerweb/variables.env`. Ce fichier est chargé par les deux services, mais seul le Scheduler les utilisera :

    ```conf
    HTTP_PROXY=http://proxy.example.local:3128
    HTTPS_PROXY=http://proxy.example.local:3128
    NO_PROXY=localhost,127.0.0.1
    REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
    ```

    Redémarrez les services pour recharger l'environnement :

    ```shell
    sudo systemctl restart bunkerweb && \
    sudo systemctl restart bunkerweb-scheduler
    ```

=== "Tout-en-un"

    Fournissez les variables lors de la création du conteneur (et montez le bundle CA si nécessaire). L'image All-in-one inclut le Scheduler, ce qui couvre les tâches sortantes :

    ```bash
    docker run -d \
        --name bunkerweb-aio \
        -v bw-storage:/data \
        -v /etc/ssl/certs/ca-certificates.crt:/etc/ssl/certs/ca-certificates.crt:ro \
        -e HTTP_PROXY="http://proxy.example.local:3128" \
        -e HTTPS_PROXY="http://proxy.example.local:3128" \
        -e NO_PROXY="localhost,127.0.0.1" \
        -e REQUESTS_CA_BUNDLE="/etc/ssl/certs/ca-certificates.crt" \
        -e SSL_CERT_FILE="/etc/ssl/certs/ca-certificates.crt" \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        -p 443:8443/udp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

    Si le conteneur existe déjà, recréez-le pour appliquer le nouvel environnement.

=== "Docker"

    Ajoutez les variables au conteneur scheduler :

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      ...
      environment:
        HTTP_PROXY: "http://proxy.example.local:3128"
        HTTPS_PROXY: "http://proxy.example.local:3128"
        NO_PROXY: "localhost,127.0.0.1,bunkerweb,bw-scheduler,redis,db"
        REQUESTS_CA_BUNDLE: "/etc/ssl/certs/ca-certificates.crt"
        SSL_CERT_FILE: "/etc/ssl/certs/ca-certificates.crt"
      volumes:
        - /etc/ssl/certs/ca-certificates.crt:/etc/ssl/certs/ca-certificates.crt:ro
      ...
    ```

=== "Docker autoconf"

    Appliquez les variables au conteneur scheduler :

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      ...
      environment:
        HTTP_PROXY: "http://proxy.example.local:3128"
        HTTPS_PROXY: "http://proxy.example.local:3128"
        NO_PROXY: "localhost,127.0.0.1,bunkerweb,bw-scheduler,redis,db"
        REQUESTS_CA_BUNDLE: "/etc/ssl/certs/ca-certificates.crt"
        SSL_CERT_FILE: "/etc/ssl/certs/ca-certificates.crt"
      volumes:
        - /etc/ssl/certs/ca-certificates.crt:/etc/ssl/certs/ca-certificates.crt:ro
      ...
    ```

=== "Kubernetes"

    Ajoutez les variables au pod Scheduler via `extraEnvs`. Si vous avez besoin d'une AC personnalisée, montez-la via `extraVolumes`/`extraVolumeMounts` et pointez les variables vers le chemin monté :

    ```yaml
    scheduler:
      extraEnvs:
        - name: HTTP_PROXY
          value: "http://proxy.example.local:3128"
        - name: HTTPS_PROXY
          value: "http://proxy.example.local:3128"
        - name: NO_PROXY
          value: "localhost,127.0.0.1,.svc,.cluster.local"
        - name: REQUESTS_CA_BUNDLE
          value: "/etc/ssl/certs/ca-certificates.crt"
        - name: SSL_CERT_FILE
          value: "/etc/ssl/certs/ca-certificates.crt"
    ```

=== "Swarm"

    !!! warning "Obsolète"
        L'intégration Swarm est obsolète et sera supprimée dans une future version. Veuillez envisager d'utiliser l'[intégration Kubernetes](integrations.md#kubernetes) à la place.

        **Plus d'informations sont disponibles dans la [documentation de l'intégration Swarm](integrations.md#swarm).**

    Ajoutez les variables au service scheduler :

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      ...
      environment:
        HTTP_PROXY: "http://proxy.example.local:3128"
        HTTPS_PROXY: "http://proxy.example.local:3128"
        NO_PROXY: "localhost,127.0.0.1,bunkerweb,bw-scheduler,redis,db"
        REQUESTS_CA_BUNDLE: "/etc/ssl/certs/ca-certificates.crt"
        SSL_CERT_FILE: "/etc/ssl/certs/ca-certificates.crt"
      volumes:
        - /etc/ssl/certs/ca-certificates.crt:/etc/ssl/certs/ca-certificates.crt:ro
      ...
    ```

## Surveillance et rapports

### Monitoring <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

Prise en charge de STREAM :x:

Le plugin de surveillance vous permet de collecter et de récupérer des métriques sur BunkerWeb. En l'activant, votre ou vos instances commenceront à collecter diverses données liées aux attaques, aux requêtes et aux performances. Vous pouvez ensuite les récupérer en appelant régulièrement le point de terminaison de l' `/monitoring` API ou en utilisant d'autres plugins comme celui de l'exportateur Prometheus.

**Liste des fonctionnalités**

- Permettre la collecte de diverses métriques BunkerWeb
- Récupérer des métriques à partir de l'API
- Utilisation en combinaison avec d'autres plugins (par exemple Prometheus exporter)
- Dédiée à la page d'interface utilisateur pour surveiller vos instances

**Liste des paramètres**

| Réglage                        | Défaut | Contexte | Multiple | Description                                                                                         |
| ------------------------------ | ------ | -------- | -------- | --------------------------------------------------------------------------------------------------- |
| `USE_MONITORING`               | `yes`  | global   | Non      | Activez la surveillance de BunkerWeb.                                                               |
| `MONITORING_METRICS_DICT_SIZE` | `10M`  | global   | Non      | Taille du dictionnaire pour stocker les métriques de surveillance.                                  |
| `MONITORING_IGNORE_URLS`       |        | global   | Non      | Liste de chemins d'URL séparés par des espaces à exclure de la surveillance (ex. `/health /ready`). |

### Prometheus exporter <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

Prise en charge de STREAM :x:

Le plugin d'exportation Prometheus ajoute un [exportateur Prometheus](https://prometheus.io/docs/instrumenting/exporters/) sur votre ou vos instances BunkerWeb. Lorsqu'elle est activée, vous pouvez configurer votre ou vos instances Prometheus pour récupérer un point de terminaison spécifique sur Bunkerweb et collecter des métriques internes.

Nous fournissons également un [tableau de bord Grafana](https://grafana.com/grafana/dashboards/20755-bunkerweb/) que vous pouvez importer dans votre propre instance et connecter à votre propre source de données Prometheus.

**Veuillez noter que l'utilisation du plugin d'exportation Prometheus nécessite d'activer le plugin de surveillance (`USE_MONITORING=yes`)**

**Liste des fonctionnalités**

- L'exportateur Prometheus fournit des métriques internes à BunkerWeb
- Port dédié et configurable, IP et URL d'écoute
- Liste blanche IP/réseau pour une sécurité maximale

**Liste des paramètres**

| Réglage                        | Ddéfaut                                               | Contexte | Multiple | Description                                                                                              |
| ------------------------------ | ----------------------------------------------------- | -------- | -------- | -------------------------------------------------------------------------------------------------------- |
| `USE_PROMETHEUS_EXPORTER`      | `no`                                                  | global   | Non      | Activez l'exportation Prometheus.                                                                        |
| `PROMETHEUS_EXPORTER_IP`       | `0.0.0.0`                                             | global   | Non      | IP d'écoute de l'exportateur Prometheus.                                                                 |
| `PROMETHEUS_EXPORTER_PORT`     | `9113`                                                | global   | Non      | Port d'écoute de l'exportateur Prometheus.                                                               |
| `PROMETHEUS_EXPORTER_URL`      | `/metrics`                                            | global   | Non      | URL HTTP de l'exportateur Prometheus.                                                                    |
| `PROMETHEUS_EXPORTER_ALLOW_IP` | `127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16` | global   | Non      | Liste des adresses IP/réseaux autorisés à contacter le point de terminaison de l'exportateur Prometheus. |

Activez `USE_MONITORING=yes` et `USE_PROMETHEUS_EXPORTER=yes`. Configurez la collecte sur le port `9113` et le chemin `/metrics`, ou utilisez vos propres valeurs. Limitez `PROMETHEUS_EXPORTER_ALLOW_IP` aux adresses de collecte. Pour une collecte HTTPS authentifiée, définissez `PROMETHEUS_EXPORTER_TOKEN` et `PROMETHEUS_EXPORTER_SSL=yes`, fournissez un certificat et sa clé, puis configurez le serveur de collecte pour qu'il fasse confiance à l'autorité de certification.

### Reporting <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

Prise en charge de STREAM :x:

!!! warning "Plugin de surveillance nécessaire"
    Ce plug-in nécessite l'installation et l'activation du plug-in Monitoring Pro avec le `USE_MONITORING` paramètre défini sur `yes`.

Le plugin Reporting fournit une solution complète pour la communication régulière de données importantes de BunkerWeb, y compris les statistiques mondiales, les attaques, les bannissements, les demandes, les raisons et les informations AS. Il offre un large éventail de fonctionnalités, notamment la création automatique de rapports, des options de personnalisation et une intégration transparente avec le plugin monitoring pro. Avec le plugin Reporting, vous pouvez facilement générer et gérer des rapports pour surveiller les performances et la sécurité de votre application.

**Liste des fonctionnalités**

- Rapports réguliers sur les données importantes de BunkerWeb, y compris les statistiques mondiales, les attaques, les bannissements, les demandes, les raisons et les informations sur les SA.
- Intégration avec le plug-in Monitoring Pro pour une intégration transparente et des capacités de reporting améliorées.
- Prise en charge des webhooks (classique, Discord et Slack) pour les notifications en temps réel.
- Prise en charge de SMTP pour les notifications par e-mail.
- Options de configuration pour plus de personnalisation et de flexibilité.

**Liste des paramètres**

| Réglage                        | Par défaut         | Contexte | Description                                                                                |
| ------------------------------ | ------------------ | -------- | ------------------------------------------------------------------------------------------ |
| `USE_REPORTING_SMTP`           | `no`               | global   | Activer l'envoi du rapport par e-mail (HTML).                                              |
| `USE_REPORTING_WEBHOOK`        | `no`               | global   | Activer l'envoi du rapport via webhook (Markdown).                                         |
| `REPORTING_SCHEDULE`           | `weekly`           | global   | Cadence du rapport : `daily`, `weekly` ou `monthly`.                                       |
| `REPORTING_WEBHOOK_URLS`       |                    | global   | URLs de webhook séparées par des espaces ; Discord et Slack sont détectés automatiquement. |
| `REPORTING_SMTP_EMAILS`        |                    | global   | Destinataires e-mail séparés par des espaces.                                              |
| `REPORTING_SMTP_HOST`          |                    | global   | Nom d'hôte ou IP du serveur SMTP.                                                          |
| `REPORTING_SMTP_PORT`          | `465`              | global   | Port SMTP. Utilisez `465` pour SSL, `587` pour TLS.                                        |
| `REPORTING_SMTP_FROM_EMAIL`    |                    | global   | Adresse de l'expéditeur (désactivez la 2FA si nécessaire).                                 |
| `REPORTING_SMTP_FROM_USER`     |                    | global   | Nom d'utilisateur SMTP (utilise l'adresse d'envoi si seul le mot de passe est fourni).     |
| `REPORTING_SMTP_FROM_PASSWORD` |                    | global   | Mot de passe SMTP.                                                                         |
| `REPORTING_SMTP_SSL`           | `SSL`              | global   | Sécurité de connexion : `no`, `SSL` ou `TLS`.                                              |
| `REPORTING_SMTP_SUBJECT`       | `BunkerWeb Report` | global   | Objet des envois e-mail.                                                                   |

!!! info "Information et comportement"
    - `REPORTING_SMTP_EMAILS` est requis quand l'envoi SMTP est activé ; `REPORTING_WEBHOOK_URLS` est requis quand les webhooks sont activés.
    - Si les webhooks et SMTP échouent tous, une nouvelle tentative est effectuée lors de la prochaine exécution planifiée.
    - Les modèles HTML et Markdown se trouvent dans `reporting/files/` ; personnalisez-les prudemment pour conserver les variables.

## Sauvegarde et restauration

### Backup S3 <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

Prise en charge STREAM :white_check_mark:

L'outil Backup S3 automatise de manière transparente la protection des données, à l'instar du plug-in de sauvegarde communautaire. Cependant, il se distingue par le stockage sécurisé des sauvegardes directement dans un compartiment S3.

En activant cette fonctionnalité, vous protégez de manière proactive **l'intégrité de vos données**. Le stockage à **distance** des sauvegardes protège les informations cruciales contre les menaces telles que ** les pannes matérielles**, **les cyberattaques** ou **les catastrophes naturelles**. Cela garantit à la fois **la sécurité** et **la disponibilité**, ce qui permet une récupération rapide en cas ** d'événements inattendus**, préservant la **continuité opérationnelle** et garantissant **la tranquillité d'esprit**.

??? warning "Informations pour les utilisateurs de Red Hat Enterprise Linux (RHEL) 8.9"
    Si vous utilisez **RHEL 8.9** et que vous prévoyez d'utiliser une **base de données externe**, vous devez installer le `mysql-community-client` package pour vous assurer que la `mysqldump` commande est disponible. Vous pouvez installer le package en exécutant les commandes suivantes :

    === "MySQL/MariaDB"

        1. **Installez le paquet de configuration du dépôt MySQL**

          ```bash
          sudo dnf install https://dev.mysql.com/get/mysql80-community-release-el8-9.noarch.rpm
          ```

        2. **Activez le dépôt MySQL**

          ```bash
          sudo dnf config-manager --enable mysql80-community
          ```

        3. **Installez le client MySQL**

          ```bash
          sudo dnf install mysql-community-client
          ```

    === "PostgreSQL"

        1. **Installez le paquet de configuration du dépôt PostgreSQL**

          ```bash
          dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
          ```

        2. **Installez le client PostgreSQL**

          ```bash
          dnf install postgresql<version>
          ```

**Liste des fonctionnalités**

- Sauvegarde automatique des données dans un compartiment S3
- Options de planification flexibles : quotidienne, hebdomadaire ou mensuelle
- Gestion de la rotation pour contrôler le nombre de sauvegardes à conserver
- Niveau de compression personnalisable pour les fichiers de sauvegarde

**Liste des paramètres**

| Réglage                       | Faire défaut | Contexte | Description                                           |
| ----------------------------- | ------------ | -------- | ----------------------------------------------------- |
| `USE_BACKUP_S3`               | `no`         | global   | Activer ou désactiver la fonction de sauvegarde S3    |
| `BACKUP_S3_SCHEDULE`          | `daily`      | global   | La fréquence de la sauvegarde                         |
| `BACKUP_S3_ROTATION`          | `7`          | global   | Le nombre de sauvegardes à conserver                  |
| `BACKUP_S3_ENDPOINT`          |              | global   | Le point de terminaison S3                            |
| `BACKUP_S3_BUCKET`            |              | global   | Le godet S3                                           |
| `BACKUP_S3_DIR`               |              | global   | L'annuaire S3                                         |
| `BACKUP_S3_REGION`            |              | global   | La région S3                                          |
| `BACKUP_S3_ACCESS_KEY_ID`     |              | global   | L'ID de la clé d'accès S3                             |
| `BACKUP_S3_ACCESS_KEY_SECRET` |              | global   | Le secret de la clé d'accès S3                        |
| `BACKUP_S3_COMP_LEVEL`        | `6`          | global   | Le niveau de compression du fichier zip de sauvegarde |

#### Sauvegarde manuelle

Pour lancer manuellement une sauvegarde, exécutez la commande suivante :

=== "Linux"

    ```bash
    bwcli plugin backup_s3 save
    ```

=== "Docker"

    ```bash
    docker exec -it <scheduler_container> bwcli plugin backup_s3 save
    ```

Cette commande crée une sauvegarde de votre base de données et la stocke dans le compartiment S3 spécifié dans le `BACKUP_S3_BUCKET` paramètre.

Vous pouvez également spécifier un compartiment S3 personnalisé pour la sauvegarde en fournissant la variable d' `BACKUP_S3_BUCKET` environnement lors de l'exécution de la commande :

=== "Linux"

    ```bash
    BACKUP_S3_BUCKET=your-bucket-name bwcli plugin backup_s3 save
    ```

=== "Docker"

    ```bash
    docker exec -it -e BACKUP_S3_BUCKET=your-bucket-name <scheduler_container> bwcli plugin backup_s3 save
    ```

!!! note "Compatibilité du client MariaDB/MySQL"

    Les images Docker de BunkerWeb incluent les plugins d'authentification de MariaDB Connector/C requis par `caching_sha2_password` de MySQL. Sous Linux, si le client indique que `caching_sha2_password` n'a pas pu être chargé, installez les plugins d'authentification MariaDB Connector/C de votre distribution ou un client MySQL compatible. Ne basculez pas le compte de base de données vers `mysql_native_password`, qui n'est pas disponible dans MySQL `v9`.

#### Restauration manuelle

Pour lancer manuellement une restauration, exécutez la commande suivante :

=== "Linux"

    ```bash
    bwcli plugin backup_s3 restore
    ```

=== "Docker"

    ```bash
    docker exec -it <scheduler_container> bwcli plugin backup_s3 restore
    ```

Cette commande crée une sauvegarde temporaire de votre base de données dans le compartiment S3 spécifié dans le `BACKUP_S3_BUCKET` paramètre et restaure votre base de données à la dernière sauvegarde disponible dans le compartiment.

Vous pouvez également spécifier un fichier de sauvegarde personnalisé pour la restauration en fournissant le chemin d'accès à celui-ci en tant qu'argument lors de l'exécution de la commande :

=== "Linux"

    ```bash
    bwcli plugin backup_s3 restore s3_backup_file.zip
    ```

=== "Docker"

    ```bash
    docker exec -it <scheduler_container> bwcli plugin backup_s3 restore s3_backup_file.zip
    ```

!!! example "En cas de panne"

    Don't worry if the restore fails, you can always restore your database to the previous state by executing the command again as a backup is created before the restore:

    === "Linux"

        ```bash
        bwcli plugin backup_s3 restore
        ```

    === "Docker"

        ```bash
        docker exec -it <scheduler_container> bwcli plugin backup_s3 restore
        ```

## Serveur MCP

Le **serveur MCP BunkerWeb** permet aux assistants IA comme **Claude Code** et **Claude Desktop** de gérer votre installation BunkerWeb via le [Model Context Protocol (MCP)](https://modelcontextprotocol.io/).

!!! warning "Prérequis"
    Le serveur MCP nécessite le déploiement de l'**API externe BunkerWeb** (`bunkerity/bunkerweb-api`). Il communique avec BunkerWeb exclusivement via cette API.

### Fonctionnalités

- **43 outils** pour gérer les instances, services, configurations, bans, plugins, jobs et cache
- **Ressources MCP** pour un accès en lecture seule (`@config://global`, `@bans://active`, etc.)
- **Plusieurs transports** : Stdio, HTTP, WebSocket

### Exemple Docker Compose

Un exemple complet est disponible dans [`examples/mcp-stack/`](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/examples/mcp-stack) :

```yaml
services:
  bw-api:
    image: bunkerity/bunkerweb-api:1.6.21-rc1
    environment:
      API_TOKEN: "my-bearer-token-for-mcp"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db"
      FORWARDED_ALLOW_IPS: "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
    networks:
      - bw-universe
      - bw-db
      - bw-mcp

  bw-mcp:
    image: bunkerity/bunkerweb-mcp:0.2.0
    ports:
      - "127.0.0.1:8080:8080"
    environment:
      BUNKERWEB_BASE_URL: "http://bw-api:8888"
      BUNKERWEB_API_TOKEN: "my-bearer-token-for-mcp"
      BUNKERWEB_LOG_LEVEL: INFO
    networks:
      - bw-mcp
```

### Utilisation avec Claude Code

=== "Configuration projet"

    Ajoutez un fichier `.mcp.json` à la racine de votre projet (ou dans `~/.claude/.mcp.json` pour une configuration globale) :

    ```json
    {
      "mcpServers": {
        "bunkerweb": {
          "type": "http",
          "url": "http://127.0.0.1:8080/mcp/"
        }
      }
    }
    ```

Exemples de requêtes :

```
> Liste toutes les instances BunkerWeb
> Montre-moi les bans actuels
> Analyse @config://global et suggère des améliorations de sécurité
```

### Intégration Kubernetes

Le serveur MCP peut être déployé aux côtés de BunkerWeb en utilisant le chart Helm officiel. Un exemple complet est disponible dans [`examples/mcp-integration.yaml`](https://github.com/bunkerity/bunkerweb-helm/blob/main/examples/mcp-integration.yaml).

#### Valeurs Helm

```yaml
mcp:
  # Activer le serveur MCP
  enabled: true

  # Configuration de l'image
  repository: docker.io/bunkerity/bunkerweb-mcp
  tag: 0.2.0

  # Paramètres du serveur MCP
  config:
    logLevel: "INFO"
    enableDnsRebindingProtection: true
    allowedHosts: "localhost,127.0.0.1,mcp.example.com"
    cacheEnabled: true

  # Identifiants pour l'authentification MCP vers l'API BunkerWeb
  secrets:
    bunkerwebApiToken: "votre-token-api-securise"

  # Configuration Ingress (optionnel)
  ingress:
    enabled: false
    ingressClassName: "bunkerweb"
    serverName: "mcp.example.com"
    annotations:
      bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
      bunkerweb.io/USE_REVERSE_PROXY: "yes"
      bunkerweb.io/REVERSE_PROXY_URL: "/"
      bunkerweb.io/REVERSE_PROXY_HOST: "http://mcp-bunkerweb.bunkerweb.svc.cluster.local:8080"
      # SÉCURITÉ : Restreindre l'accès aux IPs de confiance uniquement
      bunkerweb.io/USE_WHITELIST: "yes"
      bunkerweb.io/WHITELIST_IP: "10.0.0.0/8 192.168.0.0/16"
```

#### Déploiement

```bash
# Déployer BunkerWeb avec MCP activé
helm install bunkerweb bunkerweb/bunkerweb -f mcp-integration.yaml

# Accéder au MCP localement via port-forward (recommandé pour la sécurité)
kubectl port-forward svc/mcp-bunkerweb 8080:8080

# Configurer Claude Code avec http://localhost:8080/mcp
```

!!! warning "Sécurité"
    Le serveur MCP n'a pas d'authentification intégrée pour le endpoint `/mcp`. Sécurisez l'accès en utilisant :

    - **Liste blanche d'IPs** via les annotations BunkerWeb (`USE_WHITELIST`, `WHITELIST_IP`)
    - **Politiques réseau** pour restreindre la communication entre pods
    - **Port-forward** au lieu d'exposer externellement (recommandé pour le développement)

Pour la documentation complète, visitez le [dépôt BunkerWeb MCP](https://github.com/bunkerity/bunkerweb-mcp).

## Migration <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#migration-pro}

STREAM support :white_check_mark:

Utilisez Migration pour transférer la configuration et les données BunkerWeb d'une installation à une autre, avec SQLite, MySQL, MariaDB ou PostgreSQL. Dans l'interface web, connectez-vous en tant que **super administrateur** pour télécharger ou restaurer une sauvegarde depuis la page **Migration**. L'archive contient des données sensibles. Réservez son accès aux personnes qui effectuent la migration.

### Créer un fichier de migration

Passez un répertoire à `create`. La commande y écrit le fichier `backup.zip`.

=== "Linux"

    ```bash
    bwcli plugin migration create /path/to/backup-dir
    ```

=== "Docker"

    ```bash
    docker exec <scheduler_container> bwcli plugin migration create /tmp/bunkerweb-migration
    docker cp <scheduler_container>:/tmp/bunkerweb-migration/backup.zip ./backup.zip
    ```

!!! note "Compatibilité du client MariaDB/MySQL"

    Les images Docker de BunkerWeb incluent les plugins d'authentification de MariaDB Connector/C requis par `caching_sha2_password` de MySQL. Sous Linux, si le client indique que `caching_sha2_password` n'a pas pu être chargé, installez les plugins d'authentification MariaDB Connector/C de votre distribution ou un client MySQL compatible. Ne basculez pas le compte de base de données vers `mysql_native_password`, qui n'est pas disponible dans MySQL `v9`.

### Initialiser une migration

Sauvegardez l'installation de destination avant la restauration. Sur cette installation, passez le fichier ZIP à `migrate`. Une fois la configuration appliquée, vérifiez le routage des services et l'accès administrateur. Les utilisateurs doivent reconfigurer l'authentification à deux facteurs.

=== "Linux"

    ```bash
    bwcli plugin migration migrate /path/to/backup-dir/backup.zip
    ```

=== "Docker"

    ```bash
    docker cp ./backup.zip <scheduler_container>:/tmp/backup.zip
    docker exec <scheduler_container> bwcli plugin migration migrate /tmp/backup.zip
    ```

=== "All-in-one"

    ```bash
    docker cp ./backup.zip bunkerweb-aio:/tmp/backup.zip
    docker exec bunkerweb-aio bwcli plugin migration migrate /tmp/backup.zip
    ```

## Anti DDoS <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#anti-ddos-pro}

Prise en charge de STREAM :x:

Le  plug-in **anti-DDoS** offre une protection avancée contre les attaques par déni de service distribué (DDoS) en surveillant, analysant et filtrant le trafic suspect en temps réel.

En utilisant un mécanisme de **fenêtre glissante**, le plugin maintient un dictionnaire en mémoire des horodatages des requêtes pour détecter les pics de trafic anormaux à partir d'adresses IP individuelles. En fonction du mode de sécurité configuré, il peut soit bloquer les connexions incriminées, soit consigner l'activité suspecte pour un examen plus approfondi.

### Fonctionnalités

- **Analyse du trafic en temps réel :** surveille en permanence les demandes entrantes pour détecter les attaques DDoS potentielles.
- **Mécanisme de fenêtre glissante :** suit l'activité récente des demandes dans une fenêtre de temps configurable.
- **Seuils configurables :** vous permet de définir le nombre maximum de requêtes suspectes par IP.
- **Logique de blocage avancée :** évalue à la fois le nombre de requêtes par IP et le nombre d'adresses IP distinctes dépassant le seuil.
- **Modes de sécurité flexibles :** choisissez entre le blocage immédiat de la connexion ou le mode de détection uniquement (journalisation).
- **Magasin de données en mémoire optimisé :** Garantit des recherches à grande vitesse et un suivi efficace des métriques.
- **Entretien ménager automatique :** efface périodiquement les données obsolètes pour maintenir des performances optimales.

### Configuration

Personnalisez le comportement du plug-in à l'aide des paramètres suivants :

| Réglage                      | Faire défaut  | Contexte | Multiple | Description                                                                                                 |
| ---------------------------- | ------------- | -------- | -------- | ----------------------------------------------------------------------------------------------------------- |
| `USE_ANTIDDOS`               | `no`          | global   | Non      | Activez ou désactivez la protection anti-DDoS. Réglez sur `"yes"` pour activer le plugin.                   |
| `ANTIDDOS_METRICS_DICT_SIZE` | `10M`         | global   | Non      | Taille de la banque de données en mémoire pour le suivi des métriques DDoS (par exemple, `10M`, `500k`).    |
| `ANTIDDOS_THRESHOLD`         | `100`         | global   | Non      | Nombre maximum de requêtes suspectes autorisées par IP dans la fenêtre de temps définie.                    |
| `ANTIDDOS_WINDOW_TIME`       | `10`          | global   | Non      | Fenêtre de temps en secondes pendant laquelle les demandes suspectes sont comptabilisées.                   |
| `ANTIDDOS_STATUS_CODES`      | `429 403 444` | global   | Non      | Codes d'état HTTP considérés comme suspects et utilisés pour déclencher des actions anti-DDoS.              |
| `ANTIDDOS_DISTINCT_IP`       | `5`           | global   | Non      | Nombre minimum d'adresses IP distinctes qui doivent dépasser le seuil avant d'appliquer le mode de blocage. |

### Bonnes pratiques

- **Réglage du seuil :** ajustez `ANTIDDOS_THRESHOLD` et `ANTIDDOS_WINDOW_TIME` en fonction de vos modèles de trafic typiques.
- **Révision du code d'état :** mettez régulièrement à jour `ANTIDDOS_STATUS_CODES` pour capturer les comportements suspects nouveaux ou en évolution.
- **Surveillance :** analysez régulièrement les journaux et les métriques pour affiner les paramètres et améliorer la protection globale.

## User Manager <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#user-manager-pro}

STREAM support :x:

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/EIohiUf9Fg4" title="User Manager" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Le plugin **User Manager** offre une interface robuste pour l'administration des comptes utilisateurs au sein de votre système.

Avec ce plugin, les administrateurs peuvent aisément créer, mettre à jour et désactiver des comptes utilisateurs, gérer les rôles, basculer l'authentification à deux facteurs (2FA) et consulter des informations détaillées sur les utilisateurs telles que les horodatages de la dernière connexion et les statuts des comptes (actif ou inactif). Conçu dans un souci de sécurité et de facilité d'utilisation, ce plugin simplifie les tâches courantes de gestion des utilisateurs tout en garantissant la conformité et l'auditabilité.

### Fonctionnalités

- **Opérations de compte utilisateur :** importez au format CSV/XLSX, créez, modifiez et supprimez des comptes utilisateur en toute simplicité.
- **Contrôle d'accès basé sur les rôles :** attribuez et modifiez les rôles d'utilisateur pour gérer les autorisations et les niveaux d'accès.
- **Gestion 2FA :** désactivez l'authentification à deux facteurs en fonction des décisions administratives.
- **Informations complètes sur les utilisateurs :** surveillez les données clés des utilisateurs, notamment les heures de dernière connexion, les dates de création de compte et le statut actif/inactif.
- **Journalisation des audits :** conservez une piste d'audit pour toutes les actions de gestion des utilisateurs afin d'améliorer la sécurité et la conformité.

### Configuration

| Paramètre           | Défaut | Contexte | Multiple | Description                                                           |
| ------------------- | ------ | -------- | -------- | --------------------------------------------------------------------- |
| `USERS_REQUIRE_2FA` | `no`   | global   | non      | Exiger l'authentification à deux facteurs pour tous les utilisateurs. |

<figure markdown>
  ![Vue d'ensemble](assets/img/user-manager.png){ align=center }
  <figcaption>Page User Manager</figcaption>
</figure>

<figure markdown>
  ![Créer un formulaire utilisateur](assets/img/user-manager-create.png){ align=center }
  <figcaption>User Manager - Formulaire de création d'utilisateur</figcaption>
</figure>

<figure markdown>
  ![Page d'activités](assets/img/user-manager-activities.png){ align=center }
  <figcaption>User Manager - Page Activités</figcaption>
</figure>

## UI Single Sign-On <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#ui-single-sign-on-pro}

STREAM support :x:

Le plugin **UI Single Sign-On** permet l'authentification SSO pour l'interface web de BunkerWeb en lisant les en-têtes définis par un proxy d'authentification externe (tel qu'Authentik, Authelia, Keycloak ou Traefik Forward Auth) placé devant l'interface web.

Au lieu de gérer des identifiants distincts pour BunkerWeb, les administrateurs peuvent déléguer l'authentification à un fournisseur d'identité existant. Le proxy d'authentification gère la connexion des utilisateurs et injecte des en-têtes d'identité avant de transmettre les requêtes à l'interface web de BunkerWeb.

!!! danger "Risque d'usurpation d'en-têtes"
    Limitez `UI_SSO_TRUSTED_IPS` aux adresses du proxy d'authentification. Configurez le proxy pour supprimer les en-têtes d'identité reçus et définir les siens après authentification. Réservez l'accès direct au serveur de l'interface web au réseau privé. Par défaut, `127.0.0.1,::1` limite la confiance à la boucle locale. Sous Docker, Swarm ou Kubernetes, utilisez l'adresse IP du proxy ou un bloc CIDR qui lui est réservé. N'autorisez jamais `0.0.0.0/0` ni `::/0`.

### Fonctionnalités

- **Authentification par en-têtes :** lit le nom d'utilisateur, l'e-mail, le nom d'affichage et les groupes depuis les en-têtes du proxy d'authentification.
- **Correspondance groupe-rôle :** associez les groupes de l'IdP aux rôles BunkerWeb (admin, writer, reader).
- **Provisionnement automatique des utilisateurs :** crée des comptes locaux lors de la première connexion SSO avec un rôle par défaut configurable.
- **Liaison de comptes :** associe les utilisateurs SSO entrants aux comptes locaux existants par nom d'utilisateur ou e-mail.
- **Restriction par IP de confiance :** n'accepte les en-têtes SSO que depuis les adresses IP ou plages CIDR configurées.
- **Repli vers la connexion classique :** permet optionnellement la connexion par mot de passe lorsque les en-têtes SSO sont absents.
- **Redirection de déconnexion :** redirige les utilisateurs vers l'endpoint de déconnexion du fournisseur SSO après la déconnexion locale.

### Configuration

| Paramètre                     | Défaut              | Contexte | Multiple | Description                                                                                                            |
| ----------------------------- | ------------------- | -------- | -------- | ---------------------------------------------------------------------------------------------------------------------- |
| `USE_UI_SSO`                  | `no`                | global   | non      | Activer ou désactiver l'authentification UI Single Sign-On pour l'interface web.                                       |
| `UI_SSO_HEADER_USERNAME`      | `X-User`            | global   | non      | En-tête HTTP contenant le nom d'utilisateur authentifié.                                                               |
| `UI_SSO_HEADER_EMAIL`         | `X-Email`           | global   | non      | En-tête HTTP contenant l'adresse e-mail de l'utilisateur.                                                              |
| `UI_SSO_HEADER_GROUPS`        | `X-Groups`          | global   | non      | En-tête HTTP contenant les groupes de l'utilisateur (séparés par des virgules ou des espaces).                         |
| `UI_SSO_HEADER_NAME`          | `X-Name`            | global   | non      | En-tête HTTP contenant le nom d'affichage de l'utilisateur.                                                            |
| `UI_SSO_TRUSTED_IPS`          | `127.0.0.1,::1`     | global   | non      | Liste d'adresses IP ou de plages CIDR de confiance autorisées à envoyer les en-têtes SSO, séparées par des virgules.   |
| `UI_SSO_AUTO_CREATE_USERS`    | `yes`               | global   | non      | Créer automatiquement de nouveaux utilisateurs lors de leur première authentification SSO.                             |
| `UI_SSO_DEFAULT_ROLE`         | `reader`            | global   | non      | Rôle par défaut attribué aux nouveaux utilisateurs SSO lorsqu'aucune correspondance de groupe n'est trouvée.           |
| `UI_SSO_GROUP_ADMIN`          |                     | global   | non      | Nom du groupe accordant le rôle admin (priorité la plus haute).                                                        |
| `UI_SSO_GROUP_WRITER`         |                     | global   | non      | Nom du groupe accordant le rôle writer.                                                                                |
| `UI_SSO_GROUP_READER`         |                     | global   | non      | Nom du groupe accordant le rôle reader.                                                                                |
| `UI_SSO_FALLBACK_TO_LOGIN`    | `yes`               | global   | non      | Permettre aux utilisateurs de se rabattre sur la connexion classique lorsque les en-têtes SSO sont absents.            |
| `UI_SSO_UPDATE_USER_ON_LOGIN` | `yes`               | global   | non      | Mettre à jour l'adresse e-mail du compte à la connexion à partir des en-têtes SSO. |
| `UI_SSO_ACCOUNT_LINKING`      | `username_or_email` | global   | non      | Mode de correspondance des utilisateurs SSO entrants avec les comptes locaux (`username_only` ou `username_or_email`). |
| `UI_SSO_LOGOUT_REDIRECT_URL`  |                     | global   | non      | URL de redirection après déconnexion (par ex. endpoint de déconnexion du fournisseur SSO).                             |

Consultez [tous les réglages UI SSO](features.md#ui-single-sign-on-pro) pour les profils de fournisseurs et la synchronisation des rôles.

### Démarrage rapide

1. Placez un proxy d'authentification (Authentik, Authelia, Keycloak, etc.) devant l'interface web de BunkerWeb.
2. Activez le plugin : `USE_UI_SSO=yes`.
3. Vérifiez que le proxy définit les en-têtes attendus (`X-User`, `X-Email`, `X-Groups`, `X-Name`) -- ou ajustez les noms d'en-têtes via les paramètres `UI_SSO_HEADER_*`.
4. Restreignez les sources de confiance : définissez `UI_SSO_TRUSTED_IPS` sur les adresses IP du proxy d'authentification.
5. Associez les groupes aux rôles : définissez `UI_SSO_GROUP_ADMIN`, `UI_SSO_GROUP_WRITER` et `UI_SSO_GROUP_READER` pour correspondre aux noms de groupes de votre IdP.

### Conseils d'utilisation

- Définissez `UI_SSO_FALLBACK_TO_LOGIN=no` en production pour imposer un accès exclusivement SSO. Lorsque la valeur est laissée à `yes` (par défaut), les utilisateurs peuvent contourner le SSO et se connecter avec des identifiants locaux, ignorant ainsi les politiques MFA ou de session imposées par votre fournisseur d'identité.
- `UI_SSO_UPDATE_USER_ON_LOGIN` met à jour les adresses e-mail. Pour synchroniser les rôles, activez `UI_SSO_SYNC_ROLES=yes`, transmettez l'en-tête des groupes et configurez au moins une correspondance de groupe. Pour un compte préexistant, la synchronisation peut uniquement réduire les privilèges. `UI_SSO_SYNC_ROLES_PROTECT_ADMIN=yes` empêche aussi de rétrograder les administrateurs.
- Avec `UI_SSO_ACCOUNT_LINKING=username_or_email`, la première connexion SSO recherche d'abord le nom d'utilisateur, puis l'adresse e-mail. Les comptes administrateur existants sans enregistrement SSO doivent utiliser la connexion locale. Utilisez `username_only` si votre fournisseur d'identité permet de changer d'adresse e-mail sans la vérifier.

## Easy Resolve <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#easy-resolve-pro}

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/45vX0WJqjxo" title="Easy Resolve" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Le plugin Easy Resolve vous permet de remédier rapidement aux faux positifs et aux problèmes récurrents directement depuis la page Rapports. Il transforme les actions guidées "Résoudre" en mises à jour de configuration sûres et étendues—sans édition manuelle.

### Fonctionnalités

- Actions en un clic depuis les Rapports et les détails des rapports.
- Suggestions contextuelles pour ModSecurity, blacklist, DNSBL, limitation de débit, méthodes HTTP autorisées et pays en liste blanche/noire.
- Génère des exclusions ModSecurity sûres ou met à jour les listes d'ignorance.
- Applique les changements au niveau du service ou global avec vérifications des permissions.
- Ouverture automatique optionnelle de la page de configuration liée après application.

<figure markdown>
  ![Vue d'ensemble](assets/img/easy-resolve.png){ align=center }
  <figcaption>Page Rapports - avec Easy Resolve</figcaption>
</figure>

## Load Balancer <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#load-balancer-pro}

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/cOVp0rAt5nw?si=iVhDio8o8S4F_uag" title="Load Balancer" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Le plugin Load Balancer transforme BunkerWeb en un directeur de trafic avec garde-fous. Déclarez des pools upstream une fois, pointez votre proxy inverse vers eux, et laissez le équilibrage conscient de la santé garder les utilisateurs sur des backends réactifs. Le mode sticky cookie émet automatiquement un cookie `BWLBID` pour que les sessions restent ancrées où vous le souhaitez.

### Fonctionnalités

- Blocs par upstream : nommez les pools et réutilisez-les sur les hôtes proxy inverse.
- Équilibrage flexible : round-robin par défaut, ou sticky via IP ou cookie signé.
- Cibles intelligentes : résolution DNS optionnelle pour les backends hostname plus réglage keepalive.
- Santé intégrée : sondes HTTP/HTTPS avec chemins personnalisés, intervalles, codes de statut et vérifications SSL.
- Continuité de session : cookie `BWLBID` automatique lorsque le mode sticky-cookie est activé.

### Configuration

**Définition upstream**

| Paramètre                                 | Défaut        | Contexte | Multiple | Description                                                                       |
| ----------------------------------------- | ------------- | -------- | -------- | --------------------------------------------------------------------------------- |
| `LOADBALANCER_UPSTREAM_NAME`              |               | global   | oui      | Identifiant upstream (référencé par `REVERSE_PROXY_HOST`).                        |
| `LOADBALANCER_UPSTREAM_SERVERS`           |               | global   | oui      | Liste séparée par espaces d'adresses backend (ex. `10.0.0.1:8080 10.0.0.2:8080`). |
| `LOADBALANCER_UPSTREAM_MODE`              | `round-robin` | global   | oui      | Stratégie d'équilibrage (`round-robin` ou `sticky`).                              |
| `LOADBALANCER_UPSTREAM_STICKY_METHOD`     | `ip`          | global   | oui      | Méthode sticky (`ip` ou `cookie`). Mode cookie émet `BWLBID`.                     |
| `LOADBALANCER_UPSTREAM_RESOLVE`           | `no`          | global   | oui      | Résoudre les hostnames upstream via DNS.                                          |
| `LOADBALANCER_UPSTREAM_KEEPALIVE`         |               | global   | oui      | Connexions keepalive par worker.                                                  |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIMEOUT` | `60s`         | global   | oui      | Timeout inactif pour les connexions keepalive.                                    |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIME`    | `1h`          | global   | oui      | Durée de vie maximale pour les connexions keepalive.                              |

**Vérifications de santé**

| Paramètre                                 | Défaut    | Contexte | Multiple | Description                                                            |
| ----------------------------------------- | --------- | -------- | -------- | ---------------------------------------------------------------------- |
| `LOADBALANCER_HEALTHCHECK_DICT_SIZE`      | `10m`     | global   | non      | Taille du dictionnaire partagé pour l'état des vérifications de santé. |
| `LOADBALANCER_HEALTHCHECK_URL`            | `/status` | global   | oui      | Chemin à sonder sur chaque backend.                                    |
| `LOADBALANCER_HEALTHCHECK_INTERVAL`       | `2000`    | global   | oui      | Intervalle entre vérifications (ms).                                   |
| `LOADBALANCER_HEALTHCHECK_TIMEOUT`        | `1000`    | global   | oui      | Timeout par vérification (ms).                                         |
| `LOADBALANCER_HEALTHCHECK_FALL`           | `3`       | global   | oui      | Échecs consécutifs avant de marquer comme down.                        |
| `LOADBALANCER_HEALTHCHECK_RISE`           | `1`       | global   | oui      | Succès consécutifs avant de marquer comme up.                          |
| `LOADBALANCER_HEALTHCHECK_VALID_STATUSES` | `200`     | global   | oui      | Liste séparée par espaces de codes de statut HTTP valides.             |
| `LOADBALANCER_HEALTHCHECK_CONCURRENCY`    | `10`      | global   | oui      | Maximum de sondes concurrentes.                                        |
| `LOADBALANCER_HEALTHCHECK_TYPE`           | `http`    | global   | oui      | Protocole pour les vérifications de santé (`http` ou `https`).         |
| `LOADBALANCER_HEALTHCHECK_SSL_VERIFY`     | `yes`     | global   | oui      | Vérifier les certificats TLS lors des vérifications HTTPS.             |
| `LOADBALANCER_HEALTHCHECK_HOST`           |           | global   | oui      | Remplacer l'en-tête Host pendant les vérifications (utile pour SNI).   |

### Démarrage rapide

1. Définissez votre pool : définissez `LOADBALANCER_UPSTREAM_NAME=my-app` et listez les cibles dans `LOADBALANCER_UPSTREAM_SERVERS` (ex. `10.0.0.1:8080 10.0.0.2:8080`).
2. Dirigez le trafic : définissez `REVERSE_PROXY_HOST=http://my-app` pour que le proxy inverse utilise l'upstream nommé.
3. Choisissez un mode : gardez round-robin par défaut ou définissez `LOADBALANCER_UPSTREAM_MODE=sticky` avec `LOADBALANCER_UPSTREAM_STICKY_METHOD=cookie` ou `ip`.
4. Ajoutez de la santé : gardez `/status` ou ajustez les URLs, intervalles et statuts valides pour refléter le comportement de votre app.
5. Réglez les connexions : configurez les valeurs keepalive pour réutiliser les connexions backend et réduire la surcharge de handshake.

### Conseils d'utilisation

- Faites correspondre `REVERSE_PROXY_HOST` à `LOADBALANCER_UPSTREAM_NAME` lors de l'utilisation de cookies sticky pour que les clients s'épinglent au bon pool.
- Gardez les intervalles et timeouts des vérifications de santé équilibrés pour éviter les oscillations sur les liens lents.
- Activez `LOADBALANCER_UPSTREAM_RESOLVE` lorsque vous pointez vers des hostnames qui peuvent changer via DNS.
- Réglez les valeurs keepalive pour refléter la capacité backend et les objectifs de réutilisation des connexions.

## Custom Pages <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#custom-pages-pro}

Le plugin Custom Pages vous permet de remplacer les pages intégrées de BunkerWeb (pages d'erreur, page du serveur par défaut et pages de défi antibot) par vos propres modèles HTML ou Lua personnalisés. Cela vous permet de maintenir une image de marque cohérente sur toutes les pages destinées aux utilisateurs servies par BunkerWeb.

Pour le comportement et la personnalisation de la Maintenance, consultez le [guide avancé sur la Maintenance](advanced.md#maintenance-pro).

### Fonctionnalités

- **Pages d'erreur personnalisées par service** et **pages de défi antibot** (captcha, vérification JavaScript, reCAPTCHA, hCaptcha, Turnstile, mCaptcha, Cap.js).
- **Page du serveur par défaut personnalisée globale** pour le vhost de repli/par défaut.
- **Analyse HTML et vérifications d'équilibre des balises de modèle Lua** avant qu'un modèle soit accepté.
- **Mise en cache automatique** vers `/var/cache/bunkerweb/custom_pages` avec détection des modifications pour déclencher les rechargements.
- **Configuration par site ou globale** via les paramètres/UI ou les variables d'environnement.

### Comment ça fonctionne

1. Au démarrage (ou lorsque les paramètres changent), le job `custom-pages.py` lit les chemins de modèles configurés.
2. Chaque fichier doit exister et être lisible par le scheduler ; le job valide la structure HTML et l'équilibre des balises de modèle Lua (`{% %}`, `{{ }}`, `{* *}`).
3. Les fichiers acceptés sont mis en cache sous `/var/cache/bunkerweb/custom_pages/<type>.html` ; les paramètres manquants/vides suppriment le fichier mis en cache.
4. NGINX est dirigé vers le répertoire de cache via `$template_root` lorsqu'au moins une page mise en cache existe, de sorte que vos modèles sont servis à la place des pages par défaut.

### Paramètres de configuration

| Paramètre                        | Défaut | Contexte  | Description                                                                  |
| -------------------------------- | ------ | --------- | ---------------------------------------------------------------------------- |
| `CUSTOM_MAINTENANCE_PAGE`        |        | multisite | Chemin absolu vers le modèle de page Maintenance personnalisé.               |
| `CUSTOM_ERROR_PAGE`              |        | multisite | Chemin absolu vers le modèle de page d'erreur personnalisé.                  |
| `CUSTOM_DEFAULT_SERVER_PAGE`     |        | global    | Chemin absolu vers le modèle de page du serveur par défaut personnalisé.     |
| `CUSTOM_ANTIBOT_CAPTCHA_PAGE`    |        | multisite | Chemin absolu vers la page de défi CAPTCHA antibot personnalisée.            |
| `CUSTOM_ANTIBOT_JAVASCRIPT_PAGE` |        | multisite | Chemin absolu vers la page de vérification JavaScript antibot personnalisée. |
| `CUSTOM_ANTIBOT_RECAPTCHA_PAGE`  |        | multisite | Chemin absolu vers la page reCAPTCHA antibot personnalisée.                  |
| `CUSTOM_ANTIBOT_HCAPTCHA_PAGE`   |        | multisite | Chemin absolu vers la page hCaptcha antibot personnalisée.                   |
| `CUSTOM_ANTIBOT_TURNSTILE_PAGE`  |        | multisite | Chemin absolu vers la page Turnstile antibot personnalisée.                  |
| `CUSTOM_ANTIBOT_MCAPTCHA_PAGE`   |        | multisite | Chemin absolu vers la page mCaptcha antibot personnalisée.                   |
| `CUSTOM_ANTIBOT_CAPJS_PAGE`      |        | multisite | Chemin absolu vers la page Cap.js antibot personnalisée.                     |

### Référence des variables de modèle

Les modèles BunkerWeb utilisent le moteur [lua-resty-template](https://github.com/bungle/lua-resty-template). Les variables suivantes sont disponibles selon le type de page :

#### Variables de page d'erreur

Ces variables sont disponibles dans les modèles de page d'erreur personnalisés (`CUSTOM_ERROR_PAGE`) :

| Variable         | Type   | Description                                                      |
| ---------------- | ------ | ---------------------------------------------------------------- |
| `title`          | string | Titre complet de la page (ex. `403 - Forbidden`)                 |
| `error_title`    | string | Texte du titre d'erreur (ex. `Forbidden`)                        |
| `error_code`     | string | Code de statut HTTP (ex. `403`, `404`, `500`)                    |
| `error_text`     | string | Message d'erreur descriptif                                      |
| `error_type`     | string | Catégorie d'erreur : `client` (4xx) ou `server` (5xx)            |
| `error_solution` | string | Texte de solution suggérée                                       |
| `nonce_script`   | string | Valeur nonce pour les balises `<script>` inline (conformité CSP) |
| `nonce_style`    | string | Valeur nonce pour les balises `<style>` inline (conformité CSP)  |
| `request_id`     | string | Identifiant de requête unique pour le débogage                   |
| `client_ip`      | string | Adresse IP du client                                             |
| `request_time`   | string | Horodatage de la requête (format : `YYYY-MM-DD HH:MM:SS UTC`)    |

#### Variables de page du serveur par défaut

Ces variables sont disponibles dans les modèles de page du serveur par défaut personnalisés (`CUSTOM_DEFAULT_SERVER_PAGE`) :

| Variable      | Type   | Description                                                     |
| ------------- | ------ | --------------------------------------------------------------- |
| `nonce_style` | string | Valeur nonce pour les balises `<style>` inline (conformité CSP) |

#### Variables de page de défi antibot

Ces variables sont disponibles dans les modèles de page de défi antibot :

**Variables communes (toutes les pages antibot) :**

| Variable       | Type   | Description                                                      |
| -------------- | ------ | ---------------------------------------------------------------- |
| `antibot_uri`  | string | URI d'action de formulaire pour soumettre le défi                |
| `nonce_script` | string | Valeur nonce pour les balises `<script>` inline (conformité CSP) |
| `nonce_style`  | string | Valeur nonce pour les balises `<style>` inline (conformité CSP)  |

**Défi JavaScript (`CUSTOM_ANTIBOT_JAVASCRIPT_PAGE`) :**

| Variable | Type   | Description                                         |
| -------- | ------ | --------------------------------------------------- |
| `random` | string | Chaîne aléatoire utilisée pour la preuve de travail |

**Captcha (`CUSTOM_ANTIBOT_CAPTCHA_PAGE`) :**

| Variable  | Type   | Description                                   |
| --------- | ------ | --------------------------------------------- |
| `captcha` | string | Image captcha encodée en Base64 (format JPEG) |

**reCAPTCHA (`CUSTOM_ANTIBOT_RECAPTCHA_PAGE`) :**

| Variable            | Type    | Description                                              |
| ------------------- | ------- | -------------------------------------------------------- |
| `recaptcha_sitekey` | string  | Votre clé de site reCAPTCHA                              |
| `recaptcha_classic` | boolean | `true` si utilisant reCAPTCHA classique, `false` pour v3 |

**hCaptcha (`CUSTOM_ANTIBOT_HCAPTCHA_PAGE`) :**

| Variable           | Type   | Description                |
| ------------------ | ------ | -------------------------- |
| `hcaptcha_sitekey` | string | Votre clé de site hCaptcha |

**Turnstile (`CUSTOM_ANTIBOT_TURNSTILE_PAGE`) :**

| Variable            | Type   | Description                            |
| ------------------- | ------ | -------------------------------------- |
| `turnstile_sitekey` | string | Votre clé de site Cloudflare Turnstile |

**mCaptcha (`CUSTOM_ANTIBOT_MCAPTCHA_PAGE`) :**

| Variable           | Type   | Description                |
| ------------------ | ------ | -------------------------- |
| `mcaptcha_sitekey` | string | Votre clé de site mCaptcha |
| `mcaptcha_url`     | string | Votre URL mCaptcha         |

**Cap.js (`CUSTOM_ANTIBOT_CAPJS_PAGE`) :**

| Variable        | Type   | Description                    |
| --------------- | ------ | ------------------------------ |
| `capjs_sitekey` | string | Votre clé de site Cap.js       |
| `capjs_url`     | string | URL de base du frontend Cap.js |

### Syntaxe de modèle

Les modèles utilisent la syntaxe de modèle Lua avec les délimiteurs suivants :

- `{{ variable }}` – Afficher une variable (échappée HTML)
- `{* variable *}` – Afficher une variable (brut, non échappé)
- `{% lua_code %}` – Exécuter du code Lua (conditions, boucles, etc.)
- `{-raw-}` ... `{-raw-}` – Bloc brut (pas de traitement)

**Important** : Utilisez toujours les attributs nonce pour les scripts et styles inline pour respecter la Content Security Policy (CSP) :

```html
<style nonce="{*nonce_style*}">
  /* Votre CSS ici */
</style>
<script nonce="{*nonce_script*}">
  // Votre JavaScript ici
</script>
```

### Exemples

=== "Page d'erreur personnalisée"

    Créez un modèle de page d'erreur personnalisé dans `/etc/bunkerweb/templates/error.html` :

    ```html
    {-raw-}<!doctype html>
    <html lang="fr">
      <head>
        <meta charset="utf-8" />
        <title>{{ title }}</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        {-raw-}
        <style nonce="{*nonce_style*}">
          body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            display: flex;
            justify-content: center;
            align-items: center;
            min-height: 100vh;
            margin: 0;
            background: #f5f5f5;
            color: #333;
          }
          .container {
            text-align: center;
            padding: 2rem;
          }
          .error-code {
            font-size: 6rem;
            font-weight: bold;
            color: {% if error_type == "server" %}#dc3545{% else %}#ffc107{% end %};
            margin: 0;
          }
          .error-title {
            font-size: 1.5rem;
            margin: 1rem 0;
          }
          .error-text {
            color: #666;
            margin-bottom: 1rem;
          }
          .request-info {
            font-size: 0.8rem;
            color: #999;
            margin-top: 2rem;
          }
        </style>
        {-raw-}
      </head>
      <body>
        <div class="container">
          <p class="error-code">{{ error_code }}</p>
          <h1 class="error-title">{{ error_title }}</h1>
          <p class="error-text">{{ error_text }}</p>
          <p class="error-text">{{ error_solution }}</p>
          <div class="request-info">
            {% if request_id %}
            <p>ID de requête : <code>{{ request_id }}</code></p>
            {% end %}
            {% if request_time %}
            <p>Heure : {{ request_time }}</p>
            {% end %}
          </div>
        </div>
      </body>
    </html>
    {-raw-}
    ```

=== "Page captcha personnalisée"

    Créez une page de défi captcha personnalisée dans `/etc/bunkerweb/templates/captcha.html` :

    ```html
    {-raw-}<!doctype html>
    <html lang="fr">
      <head>
        <meta charset="utf-8" />
        <title>Vérification de sécurité</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        {-raw-}
        <style nonce="{*nonce_style*}">
          body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            display: flex;
            justify-content: center;
            align-items: center;
            min-height: 100vh;
            margin: 0;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
          }
          .card {
            background: white;
            padding: 2rem;
            border-radius: 1rem;
            box-shadow: 0 10px 40px rgba(0,0,0,0.2);
            text-align: center;
            max-width: 400px;
          }
          h1 {
            color: #333;
            margin-bottom: 1rem;
          }
          .captcha-img {
            margin: 1rem 0;
            border-radius: 0.5rem;
          }
          input[type="text"] {
            width: 100%;
            padding: 0.75rem;
            font-size: 1.2rem;
            border: 2px solid #ddd;
            border-radius: 0.5rem;
            text-align: center;
            box-sizing: border-box;
          }
          button {
            margin-top: 1rem;
            padding: 0.75rem 2rem;
            font-size: 1rem;
            background: #667eea;
            color: white;
            border: none;
            border-radius: 0.5rem;
            cursor: pointer;
          }
          button:hover {
            background: #5a6fd6;
          }
        </style>
        {-raw-}
      </head>
      <body>
        <div class="card">
          <h1>🔒 Vérification de sécurité</h1>
          <p>Veuillez entrer le texte que vous voyez ci-dessous pour continuer.</p>
          {-raw-}
          <form method="POST" action="{*antibot_uri*}">
            <img class="captcha-img" src="data:image/jpeg;base64,{*captcha*}" alt="Captcha" />
            {-raw-}
            <input type="text" name="captcha" placeholder="Entrez le code" required autocomplete="off" />
            <button type="submit">Vérifier</button>
          </form>
        </div>
      </body>
    </html>
    {-raw-}
    ```

=== "Page du serveur par défaut personnalisée"

    Créez une page du serveur par défaut personnalisée dans `/etc/bunkerweb/templates/default.html` :

    ```html
    {-raw-}<!doctype html>
    <html lang="fr">
      <head>
        <meta charset="utf-8" />
        <title>Bienvenue</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        {-raw-}
        <style nonce="{*nonce_style*}">
          body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            display: flex;
            justify-content: center;
            align-items: center;
            min-height: 100vh;
            margin: 0;
            background: #1a1a2e;
            color: #eee;
          }
          .container {
            text-align: center;
          }
          h1 {
            font-size: 3rem;
            margin-bottom: 0.5rem;
          }
          p {
            color: #888;
          }
        </style>
        {-raw-}
      </head>
      <body>
        <div class="container">
          <h1>🛡️ Protégé par BunkerWeb</h1>
          <p>Ce serveur est sécurisé et prêt.</p>
        </div>
      </body>
    </html>
    {-raw-}
    ```

### Exemples de déploiement

=== "Linux"

    1. Créez vos fichiers de modèle dans un répertoire de votre choix (ex. `/opt/bunkerweb/templates/`) :

        ```bash
        sudo mkdir -p /opt/bunkerweb/templates
        sudo nano /opt/bunkerweb/templates/error.html
        # Collez votre modèle de page d'erreur personnalisé
        ```

    2. Configurez BunkerWeb en éditant `/etc/bunkerweb/variables.env` :

        ```conf
        # Page d'erreur personnalisée pour tous les services (ou utilisez par service avec préfixe)
        CUSTOM_ERROR_PAGE=/opt/bunkerweb/templates/error.html

        # Page du serveur par défaut personnalisée (global uniquement)
        CUSTOM_DEFAULT_SERVER_PAGE=/opt/bunkerweb/templates/default.html

        # Page captcha personnalisée (par service ou globale)
        CUSTOM_ANTIBOT_CAPTCHA_PAGE=/opt/bunkerweb/templates/captcha.html
        ```

    3. Rechargez le scheduler BunkerWeb pour qu'il prenne en compte les nouveaux modèles :

        ```bash
        sudo systemctl reload bunkerweb-scheduler
        ```

=== "Docker"

    Le **scheduler** est responsable de la lecture, de la validation et de la mise en cache de vos modèles personnalisés. Seul le scheduler a besoin d'accéder aux fichiers de modèle—BunkerWeb reçoit automatiquement la configuration validée.

    1. Créez vos fichiers de modèle dans un répertoire local (ex. `./templates/`) et définissez les bonnes permissions :

        ```bash
        mkdir templates && \
        chown root:101 templates && \
        chmod 770 templates
        ```

        !!! info "Pourquoi UID/GID 101 ?"
            Le conteneur scheduler s'exécute en tant qu'**utilisateur non privilégié avec UID 101 et GID 101**. Le répertoire doit être lisible par cet utilisateur pour que le scheduler puisse accéder à vos modèles.

        Si le dossier existe déjà :

        ```bash
        chown -R root:101 templates && \
        chmod -R 770 templates
        ```

        Lors de l'utilisation de [Docker en mode rootless](https://docs.docker.com/engine/security/rootless) ou [Podman](https://podman.io/), les UID/GID des conteneurs sont remappés. Vérifiez vos plages subuid/subgid :

        ```bash
        grep ^$(whoami): /etc/subuid && \
        grep ^$(whoami): /etc/subgid
        ```

        Par exemple, si la plage commence à **100000**, le GID effectif devient **100100** (100000 + 100) :

        ```bash
        mkdir templates && \
        sudo chgrp 100100 templates && \
        chmod 770 templates
        ```

    2. Montez le répertoire de modèles vers le **scheduler** et configurez les paramètres sur le scheduler (le scheduler agit comme manager et distribue la configuration aux workers BunkerWeb). Vous pouvez monter les modèles vers n'importe quel chemin dans le conteneur :

        ```yaml
        services:
          bunkerweb:
            image: bunkerity/bunkerweb:1.6.21-rc1
            # ... autres paramètres (pas de variables d'environnement nécessaires ici pour les pages personnalisées)

          bw-scheduler:
            image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
            volumes:
              - ./templates:/custom_templates:ro
            environment:
              - CUSTOM_ERROR_PAGE=/custom_templates/error.html
              - CUSTOM_DEFAULT_SERVER_PAGE=/custom_templates/default.html
              - CUSTOM_ANTIBOT_CAPTCHA_PAGE=/custom_templates/captcha.html
              # ... autres paramètres
        ```

    !!! warning "Accès au scheduler requis"
        Si le scheduler ne peut pas lire les fichiers de modèle (à cause d'un montage manquant ou de permissions incorrectes), les modèles seront silencieusement ignorés et les pages par défaut seront utilisées à la place. Vérifiez les logs du scheduler pour les erreurs de validation.

=== "Kubernetes"

    Le **scheduler** est responsable de la lecture, de la validation et de la mise en cache de vos modèles personnalisés. Vous devez monter les modèles vers le pod du scheduler.

    1. Créez une ConfigMap avec vos modèles :

        ```yaml
        apiVersion: v1
        kind: ConfigMap
        metadata:
          name: bunkerweb-custom-templates
        data:
          error.html: |
            {-raw-}<!doctype html>
            <html lang="fr">
              <head>
                <meta charset="utf-8" />
                <title>{{ title }}</title>
                {-raw-}
                <style nonce="{*nonce_style*}">
                  body { font-family: sans-serif; text-align: center; padding: 2rem; }
                  .error-code { font-size: 4rem; color: #dc3545; }
                </style>
                {-raw-}
              </head>
              <body>
                <p class="error-code">{{ error_code }}</p>
                <h1>{{ error_title }}</h1>
                <p>{{ error_text }}</p>
              </body>
            </html>
            {-raw-}
          captcha.html: |
            {-raw-}<!doctype html>
            <html lang="fr">
              <head>
                <meta charset="utf-8" />
                <title>Vérification de sécurité</title>
                {-raw-}
                <style nonce="{*nonce_style*}">
                  body { font-family: sans-serif; text-align: center; padding: 2rem; }
                </style>
                {-raw-}
              </head>
              <body>
                <h1>Veuillez vérifier que vous êtes humain</h1>
                {-raw-}
                <form method="POST" action="{*antibot_uri*}">
                  <img src="data:image/jpeg;base64,{*captcha*}" alt="Captcha" />
                  {-raw-}
                  <input type="text" name="captcha" placeholder="Entrez le code" required />
                  <button type="submit">Vérifier</button>
                </form>
              </body>
            </html>
            {-raw-}
        ```

    2. Montez la ConfigMap de modèles vers le pod du **scheduler** et configurez les paramètres comme variables d'environnement :

        ```yaml
        apiVersion: apps/v1
        kind: Deployment
        metadata:
          name: bunkerweb-scheduler
        spec:
          template:
            spec:
              containers:
                - name: bunkerweb-scheduler
                  image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
                  env:
                    - name: CUSTOM_ERROR_PAGE
                      value: "/custom_templates/error.html"
                    - name: CUSTOM_ANTIBOT_CAPTCHA_PAGE
                      value: "/custom_templates/captcha.html"
                    # ... autres paramètres
                  volumeMounts:
                    - name: custom-templates
                      mountPath: /custom_templates
                      readOnly: true
                  # ... autres paramètres du conteneur
              volumes:
                - name: custom-templates
                  configMap:
                    name: bunkerweb-custom-templates
              # ... autres paramètres du pod
        ```

    !!! tip "Utilisation du contrôleur Ingress BunkerWeb"
        Si vous utilisez le contrôleur Ingress BunkerWeb, le scheduler est intégré au contrôleur. Montez la ConfigMap vers le pod du contrôleur à la place.

### Notes et dépannage

- **Les chemins doivent être absolus** et se terminer par un nom de fichier ; les valeurs vides désactivent la page personnalisée correspondante et suppriment son cache.
- **Si la validation échoue** (HTML incorrect ou balises Lua déséquilibrées), le modèle est ignoré et la page par défaut reste active. Vérifiez les logs du scheduler pour les détails.
- **Les fichiers mis en cache** se trouvent dans `/var/cache/bunkerweb/custom_pages` ; la mise à jour du fichier source suffit—le job détecte le nouveau hash et recharge NGINX automatiquement.
- **Conformité CSP** : Utilisez toujours les variables `nonce_script` et `nonce_style` pour les scripts et styles inline afin d'assurer une bonne gestion de la Content Security Policy.
- **Test des modèles** : Vous pouvez tester vos modèles localement en les rendant avec un moteur de modèle Lua avant de les déployer sur BunkerWeb.

## Maintenance <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#maintenance-pro}

<p align="center">
  <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/CdBKM77po_c" title="Maintenance" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

La Maintenance remplace les réponses des emplacements de proxy inverse standard par une page de maintenance lorsque l'application est indisponible. Elle est activée au niveau de chaque service, renvoie `503 Service Unavailable` et n'atteint jamais l'upstream. Le paramètre multisite est défini par défaut sur `no`.

### Activer et appliquer le mode maintenance

Définissez `USE_MAINTENANCE` sur `yes` pour un service multisite existant qui utilise le proxy inverse standard. Cet extrait présente les clés d'environnement concernées ; fusionnez-le dans votre configuration du scheduler au lieu de le considérer comme un fichier Compose complet :

```yaml
# Fragment : environnement du scheduler pour un service avec proxy inverse
environment:
  app.example.com_USE_REVERSE_PROXY: "yes"
  app.example.com_REVERSE_PROXY_HOST: "http://app:8080"
  app.example.com_USE_MAINTENANCE: "yes"
```

Appliquez ce réglage via votre intégration BunkerWeb habituelle. Le scheduler génère la configuration du service et recharge les workers. Définissez `app.example.com_USE_MAINTENANCE` sur `no`, puis appliquez de nouveau pour rétablir le proxy. Si les paramètres du proxy inverse existent déjà, seul ce paramètre est nécessaire.

L'interface Web propose deux boutons d'activation rapide : le bouton avec une icône de clé à molette dans la colonne **Maintenance** sur la page des services et le bouton flottant en forme de clé à molette sur la page de modification d'un service. Les deux mettent à jour le paramètre du service et l'appliquent sans rechargement de la page. Le formulaire de modification reste synchronisé, y compris les modes Facile/Avancé et l'éditeur brut, tandis que les modifications non enregistrées sans lien restent en place.

Les boutons nécessitent une base de données accessible en écriture et un accès en écriture au service. Ils sont désactivés pour les utilisateurs en lecture seule, les bases de données en lecture seule et les services `USE_UI=yes`, afin que l'interface intégrée reste disponible. Ils refusent de remplacer une valeur `USE_MAINTENANCE` gérée de l'extérieur ; modifiez-la auprès de son propriétaire. Un bouton est rejeté lorsqu'une application est en cours.

### Comportement et portée des requêtes

La Maintenance s'applique uniquement aux emplacements générés à partir de la configuration de proxy inverse standard de BunkerWeb, y compris `REVERSE_PROXY_HOST` et ses variantes numérotées. Elle n'ajoute pas d'emplacements de proxy, ne modifie pas les emplacements personnalisés et ne prend pas en charge les gestionnaires de réécriture manuels. Si une configuration personnalisée remplace ces gestionnaires ou les variables du backend, intégrez vous-même la réponse de maintenance.

La Maintenance conserve la politique HTTPS existante : une redirection HTTP vers HTTPS activée s'effectue d'abord. Sur l'origine HTTPS effective, elle renvoie `503` avec `Cache-Control: no-store`, une Content Security Policy restrictive et `X-Content-Type-Options: nosniff`.

Les requêtes GET, POST, OPTIONS et les handshakes WebSocket reçoivent la page de maintenance. BunkerWeb ignore le corps de la requête : le corps d'une requête POST n'est jamais transmis ni rejoué. Une requête HEAD reçoit le même statut et les mêmes en-têtes, sans corps. Les WebSockets existantes ne sont pas fermées explicitement ; l'arrêt normal des workers lors du rechargement s'applique.

La Maintenance s'exécute avant l'authentification, l'antibot et les autres contrôles d'accès ; les clients autorisés et les services en mode détection la reçoivent donc également. Les emplacements NGINX locaux, l'API interne et les endpoints de santé conservent leur comportement normal. Il en va de même pour `/.well-known/acme-challenge/` et le passthrough Let's Encrypt configuré. La Maintenance conserve cette exception ; elle n'émet pas de certificats et ne crée pas de gestionnaire ACME.

### Personnaliser la page de maintenance

La page fournie fonctionne sans Custom Pages. Pour la personnaliser avec Custom Pages, ouvrez l'éditeur Custom Pages et choisissez **Maintenance**. Le **Mode facile** modifie le titre et le message de maintenance, le favicon, le logo/texte du pied de page et l'illustration SVG. Le titre met à jour le titre du navigateur et l'en-tête ; un titre ou une illustration vide conserve la valeur par défaut. Conservez les classes SVG `maintenance-top` et `maintenance-tool` pour l'animation de l'illustration.

En **Mode avancé**, modifiez le modèle HTML/Lua complet. Les variables disponibles sont :

| Variable       | Rôle                                                          |
| -------------- | ------------------------------------------------------------- |
| `title`        | `Site under maintenance`, titre de page fourni par le plugin. |
| `nonce_style`  | Nonce CSP par réponse pour les éléments `<style>` inline.     |
| `nonce_script` | Nonce CSP par réponse pour les éléments `<script>` inline.    |

Utilisez les valeurs nonce dans chaque style et script inline, par exemple `nonce="{* nonce_style *}"`. La réponse autorise les images intégrées, les SVG et les polices via des URL `data:` et bloque les autres origines. Intégrez les ressources en ligne ou sous forme d'URL de données ; les URL de ressources de l'application reçoivent également la maintenance et ne peuvent pas charger de dépendances.

Pour une page gérée par fichier, définissez `CUSTOM_MAINTENANCE_PAGE` sur un chemin absolu lisible par le scheduler. Cette valeur est prioritaire sur un modèle UI et verrouille cette portée dans l'éditeur. Sans cette valeur, un service utilise son propre modèle UI ou hérite du modèle global. **Supprimer** retire la surcharge du service et rétablit l'héritage. **Réinitialiser** supprime le modèle UI et force la page fournie, même lorsqu'une personnalisation globale existe. L'enregistrement d'une nouvelle surcharge de service efface son marqueur de réinitialisation. Activez ou désactivez la maintenance séparément avec `USE_MAINTENANCE`.

Le job Custom Pages valide le HTML et se protège contre les problèmes connus de compilation des modèles Lua avant la mise en cache. Une source invalide conserve le dernier cache accepté. Une page active indisponible ou défaillante revient à la page fournie, puis à une page d'urgence minimale. Un échec de rendu ne rétablit jamais le trafic vers le proxy.

### Dépannage de la Maintenance

- **Le bouton est désactivé ou rejeté :** vérifiez les droits d'écriture, `USE_UI` et la gestion externe de `USE_MAINTENANCE` ; modifiez les valeurs gérées de l'extérieur auprès de leur propriétaire.
- **L'application répond toujours :** vérifiez qu'un emplacement de proxy inverse standard possède `USE_REVERSE_PROXY=yes` et `USE_MAINTENANCE=yes`. Les chemins locaux et ACME sont des exceptions.
- **Vous recevez une redirection au lieu de `503` :** la politique HTTPS existante redirige d'abord ; suivez l'URL HTTPS.
- **La page fournie est utilisée :** vérifiez le fichier lisible par le scheduler, la validation du modèle et le journal du scheduler ; un paramètre de fichier verrouille le modèle UI.
- **Des ressources ou scripts inline sont absents :** intégrez-les et utilisez `nonce_style` ou `nonce_script` ; les URL de l'application ne sont pas disponibles.

## OpenID Connect <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#openid-connect-pro}

<p align="center">
  <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/0e4lcXTIIfs" title="OpenID Connect" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Le plugin **OpenID Connect** (PRO) ajoute le Single Sign-On (SSO) devant votre application en utilisant le flux OAuth 2.0 / OIDC **Authorization Code**.

Il s'exécute dans BunkerWeb (NGINX/Lua) et impose l'authentification pendant la **phase access**, ce qui bloque les requêtes non authentifiées *avant* qu'elles n'atteignent votre upstream.

### Comment fonctionne le flux de requête

Lorsqu'un navigateur demande une URL protégée :

1. S'il n'y a pas de session valide, BunkerWeb redirige l'utilisateur vers le fournisseur d'identité (IdP).
2. L'IdP authentifie l'utilisateur et redirige vers BunkerWeb sur `OPENIDC_REDIRECT_URI` (par défaut : `/callback`) avec un code d'autorisation.
3. BunkerWeb échange le code contre des jetons sur l'endpoint token de l'IdP.
4. Les jetons sont validés (issuer, audience, expiration, `iat` avec tolérance, signature via JWKS).
5. Une session est créée et le navigateur est redirigé vers l'URL initiale.

```mermaid
sequenceDiagram
  participant B as Navigateur
  participant BW as BunkerWeb (OpenIDC)
  participant IdP as Fournisseur d'identité
  participant Up as Upstream

  B->>BW: GET /protected
  alt Non authentifié
  BW-->>B: 302 Redirection vers l'endpoint authorize de l'IdP
  B->>IdP: Requête d'autorisation (nonce/PKCE optionnel)
  IdP-->>B: 302 Redirection vers /callback?code=...
  B->>BW: GET /callback?code=...
  BW->>IdP: Requête token (échange du code)
  IdP-->>BW: ID token + access token (+ refresh token)
  BW-->>B: 302 Redirection vers l'URL d'origine
  end
  B->>BW: GET /protected (authentifié)
  BW->>Up: Transmettre la requête (+ header d'identité optionnel)
  Up-->>BW: Réponse
  BW-->>B: Réponse
```

!!! warning "L'URL de callback doit correspondre à la configuration du client IdP"
    Enregistrez l'URL de callback complète côté IdP (schéma + hôte + chemin). Par exemple avec les valeurs par défaut : `https://app.example.com/callback`.

### Paramètres (expliqués)

!!! info "Paramètres requis"
    Au minimum, `OPENIDC_DISCOVERY` et `OPENIDC_CLIENT_ID` doivent être définis pour que le plugin fonctionne.

#### Activation

- `USE_OPENIDC` (défaut : `no`) : activer ou désactiver l'authentification OpenID Connect pour le site.

#### Fournisseur d'identité (IdP) + enregistrement du client

- `OPENIDC_DISCOVERY` : URL de discovery (ex. `https://idp.example.com/.well-known/openid-configuration`).
- `OPENIDC_CLIENT_ID` : identifiant du client OAuth 2.0 enregistré auprès de l'IdP.
- `OPENIDC_CLIENT_SECRET` : secret du client OAuth 2.0 (utilisé par `basic`, `post` et `secret_jwt`).

#### Callback / redirection

- `OPENIDC_REDIRECT_URI` (défaut : `/callback`) : chemin de callback utilisé par l'IdP après authentification (doit être enregistré côté IdP).

#### Scopes et paramètres d'autorisation

- `OPENIDC_SCOPE` (défaut : `openid email profile`) : liste d'espaces des scopes à demander.
- `OPENIDC_AUTHORIZATION_PARAMS` : paramètres d'autorisation supplémentaires sous forme `key=value` séparés par des virgules.

#### Renforcement de sécurité

- `OPENIDC_USE_NONCE` (défaut : `yes`) : ajouter un nonce aux requêtes d'autorisation.
- `OPENIDC_USE_PKCE` (défaut : `no`) : activer PKCE pour le flux Authorization Code.
- `OPENIDC_IAT_SLACK` (défaut : `120`) : tolérance de dérive d'horloge (secondes) pour la validation des jetons.
- `OPENIDC_ACCEPT_UNSUPPORTED_ALG` (défaut : `no`) : accepter des jetons signés avec des algorithmes non supportés (non recommandé).
- `OPENIDC_FORCE_REAUTHORIZE` (défaut : `no`) : forcer la ré-autorisation à chaque requête (debug uniquement).

#### Contrôle d'accès par claims (ACL)

Les claims sont des paires clé-valeur du jeton OIDC qui décrivent l'utilisateur (par ex. `email`, `groups`, `sub`). La fonctionnalité ACL vous permet de restreindre l'accès en fonction de valeurs spécifiques de claims.

| Paramètre                 | Défaut | Contexte  | Multiple | Description                                                                                                                                                                   |
| ------------------------- | ------ | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `OPENIDC_USE_ACL`         | `no`   | multisite | non      | Activer le contrôle d'accès par claims après l'authentification OIDC. Seuls les utilisateurs dont les claims correspondent aux règles configurées se voient accorder l'accès. |
| `OPENIDC_ACL_MATCH_MODE`  | `all`  | multisite | non      | Mode d'évaluation des règles ACL multiples. `all` = toutes les règles doivent passer (ET). `any` = au moins une règle doit passer (OU).                                       |
| `OPENIDC_ACL_DENIED_URL`  |        | multisite | non      | URL de redirection en cas de refus par l'ACL. Si vide, renvoie une réponse 403 Forbidden.                                                                                     |
| `OPENIDC_ACL_CLAIM`       |        | multisite | oui      | Nom du claim OIDC à vérifier (par ex. `groups`, `email`, `sub`). Associé à `OPENIDC_ACL_CLAIM_VALUE`.                                                                         |
| `OPENIDC_ACL_CLAIM_VALUE` |        | multisite | oui      | Valeur attendue pour le claim. Pour les claims de type tableau (par ex. `groups`), vérifie l'appartenance. Pour les claims de type chaîne, vérifie l'égalité stricte.         |

!!! tip "Règles ACL multiples"
    Utilisez des suffixes numériques pour définir plusieurs règles. Chaque paire `OPENIDC_ACL_CLAIM` / `OPENIDC_ACL_CLAIM_VALUE` constitue une règle :

    ```yaml
    OPENIDC_USE_ACL: "yes"
    OPENIDC_ACL_MATCH_MODE: "any"
    OPENIDC_ACL_CLAIM: "groups"
    OPENIDC_ACL_CLAIM_VALUE: "engineering"
    OPENIDC_ACL_CLAIM_1: "email"
    OPENIDC_ACL_CLAIM_VALUE_1: "admin@example.com"
    ```

    Avec `OPENIDC_ACL_MATCH_MODE=any`, l'accès est accordé si l'utilisateur fait partie du groupe `engineering` **ou** possède l'e-mail `admin@example.com`. Avec `all`, les deux conditions doivent être remplies.

#### Cycle de vie session/jetons

- `OPENIDC_REFRESH_SESSION_INTERVAL` : intervalle (secondes) pour ré-authentifier/rafraîchir silencieusement la session (vide = désactivé).
- `OPENIDC_ACCESS_TOKEN_EXPIRES_IN` (défaut : `3600`) : durée par défaut du jeton d'accès si l'IdP ne la fournit pas.
- `OPENIDC_RENEW_ACCESS_TOKEN_ON_EXPIRY` (défaut : `yes`) : renouveler automatiquement le jeton d'accès via le refresh token.

#### Paramètres d'authentification sur l'endpoint token

- `OPENIDC_TOKEN_ENDPOINT_AUTH_METHOD` (défaut : `basic`) : `basic`, `post`, `secret_jwt`, `private_key_jwt`.
- `OPENIDC_CLIENT_RSA_PRIVATE_KEY` : requis avec `private_key_jwt`.
- `OPENIDC_CLIENT_RSA_PRIVATE_KEY_ID` : `kid` optionnel pour `private_key_jwt`.
- `OPENIDC_CLIENT_JWT_ASSERTION_EXPIRES_IN` : durée de vie (secondes) de l'assertion JWT.

#### Comportement de logout

- `OPENIDC_LOGOUT_PATH` (défaut : `/logout`) : chemin de logout local géré par BunkerWeb.
- `OPENIDC_REVOKE_TOKENS_ON_LOGOUT` (défaut : `no`) : révoquer les jetons côté IdP lors du logout.
- `OPENIDC_REDIRECT_AFTER_LOGOUT_URI` : redirection après logout local (vide = comportement par défaut de l'IdP).
- `OPENIDC_POST_LOGOUT_REDIRECT_URI` : redirection après fin du logout IdP (si supporté).

#### Connectivité et TLS vers l'IdP

- `OPENIDC_TIMEOUT_CONNECT|SEND|READ` (défaut : `10000` ms chacun) : timeouts pour les appels HTTP vers l'IdP.
- `OPENIDC_SSL_VERIFY` (défaut : `yes`) : vérifier les certificats TLS de l'IdP.
- `OPENIDC_KEEPALIVE` (défaut : `yes`) : keepalive pour les connexions IdP.
- `OPENIDC_HTTP_PROXY` / `OPENIDC_HTTPS_PROXY` : proxys pour les appels IdP.

#### Transmission de l'identité à l'upstream

- `OPENIDC_USER_HEADER` (défaut : `X-User`) : header transmis à l'upstream (vide = désactivé).
- `OPENIDC_USER_HEADER_CLAIM` (défaut : `sub`) : claim à extraire pour la valeur du header.
- `OPENIDC_DISPLAY_CLAIM` (défaut : `preferred_username`) : claim utilisé pour l'affichage dans les logs/métriques.

#### Cache

- `OPENIDC_DISCOVERY_DICT_SIZE` (défaut : `1m`) : taille du shared dict pour le cache discovery.
- `OPENIDC_JWKS_DICT_SIZE` (défaut : `1m`) : taille du shared dict pour le cache JWKS.

!!! tip "Stockage de session Redis"
    Lorsque `USE_REDIS=yes` est configuré globalement dans BunkerWeb, le plugin OpenIDC stocke les sessions dans Redis au lieu des cookies (avec fallback automatique vers les cookies si Redis devient indisponible). C'est le mode recommandé pour les déploiements multi-instance / HA.

### Cache discovery + JWKS

Le plugin utilise `OPENIDC_DISCOVERY` (l'URL `.well-known/openid-configuration` de l'IdP) pour découvrir les endpoints, puis récupère et met en cache les clés JWKS pour valider les signatures.

Les données discovery/JWKS sont mises en cache dans des shared dictionaries NGINX. Si vous avez beaucoup de tenants/IdP ou de gros ensembles de clés, augmentez :

- `OPENIDC_DISCOVERY_DICT_SIZE` (global)
- `OPENIDC_JWKS_DICT_SIZE` (global)

### Sessions (cookies vs Redis)

Par défaut, les sessions sont stockées dans des cookies sécurisés gérés par la bibliothèque OpenID Connect.

Si `USE_REDIS=yes` est activé globalement et que Redis est configuré, le plugin bascule automatiquement vers des **sessions Redis** (avec fallback automatique vers les cookies si Redis est temporairement indisponible). Recommandé en load-balancing / HA et évite les limites de taille des cookies lorsque les jetons sont volumineux.

### Transmission de l'identité utilisateur à l'upstream

Si `OPENIDC_USER_HEADER` est défini (défaut : `X-User`), le plugin injecte un header extrait d'un claim (défaut : `OPENIDC_USER_HEADER_CLAIM=sub`).

Comportement de sécurité important :

- Le plugin **supprime tout header entrant** portant le même nom que `OPENIDC_USER_HEADER` pour éviter le spoofing côté client.
- Si le claim configuré est absent, le header n'est pas défini.
- Définissez `OPENIDC_USER_HEADER` à une valeur vide pour désactiver la transmission de l'identité.

!!! tip "Choisir un claim"
    Privilégiez des identifiants stables présents dans les jetons (ex. `sub`, `email`, `preferred_username`). Les claims sont lus d'abord depuis l'ID token, puis depuis userinfo si présent.

### Logout

Les requêtes de logout sont gérées sur `OPENIDC_LOGOUT_PATH` (défaut : `/logout`).

- Pour révoquer les jetons côté IdP lors du logout, définissez `OPENIDC_REVOKE_TOKENS_ON_LOGOUT=yes`.
- Utilisez `OPENIDC_REDIRECT_AFTER_LOGOUT_URI` et `OPENIDC_POST_LOGOUT_REDIRECT_URI` pour contrôler les redirections après logout.

### Authentification à l'endpoint token

La plupart des IdP fonctionnent avec la valeur par défaut `OPENIDC_TOKEN_ENDPOINT_AUTH_METHOD=basic` (client secret via HTTP Basic). Sont aussi supportés :

- `post`
- `secret_jwt`
- `private_key_jwt` (requiert `OPENIDC_CLIENT_RSA_PRIVATE_KEY`, optionnel `OPENIDC_CLIENT_RSA_PRIVATE_KEY_ID`)

### Exemples de configuration minimale

Paramètres minimum requis par service protégé :

- `USE_OPENIDC=yes`
- `OPENIDC_DISCOVERY=...`
- `OPENIDC_CLIENT_ID=...`
- `OPENIDC_CLIENT_SECRET=...` (ou configuration de clé JWT pour `private_key_jwt`)

Options fréquentes de durcissement / tuning :

- `OPENIDC_USE_NONCE=yes` (défaut)
- `OPENIDC_USE_PKCE=yes`
- `OPENIDC_IAT_SLACK=...` en cas de dérive d'horloge
- `OPENIDC_TIMEOUT_CONNECT|SEND|READ` adapté à la latence de l'IdP
- `OPENIDC_SSL_VERIFY=yes` (défaut)

### Dépannage

- **403 avec "Authentication failed"** : le plus souvent une URL discovery incorrecte, un mismatch d'URL de callback côté IdP, ou un IdP injoignable.
- **Dérive d'horloge / "token not yet valid"** : activez NTP ; ajustez `OPENIDC_IAT_SLACK` si nécessaire.
- **Header utilisateur absent** : vérifiez que le claim de `OPENIDC_USER_HEADER_CLAIM` existe dans l'ID token/userinfo.
- **Déploiements multi-instance** : activez `USE_REDIS=yes` et configurez `REDIS_HOST` (ou Sentinel) pour partager les sessions.

## SAML <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#saml-pro}

Le plugin **SAML** (PRO) transforme BunkerWeb en fournisseur de services (SP) SAML 2.0 pour le SSO dans le navigateur. Il accepte une réponse IdP dont l'assertion est couverte par une signature de confiance, crée une session et peut exposer certains attributs à l'upstream protégé sous forme d'en-têtes. Il prend en charge BunkerWeb 1.6.14 et les versions 1.6.x ultérieures.

### Prérequis et éléments de confiance

Utilisez une origine HTTPS publique pour chaque service protégé, telle que `https://app.example.com`, sans barre oblique finale, chemin ni chaîne de requête. Un port HTTPS non standard est autorisé. SAML nécessite trois éléments au format PEM :

- une **clé privée RSA non chiffrée** pour le SP ;
- le certificat SP correspondant au format PEM ;
- le certificat de signature PEM de l'IdP, que BunkerWeb utilise pour vérifier les assertions.

La clé et le certificat SP doivent correspondre et être des clés RSA d'au moins 2048 bits. L'URL SSO de l'IdP et, si elle est fournie, son URL SLO doivent utiliser HTTPS. Gardez la clé privée secrète ; BunkerWeb l'utilise pour signer les requêtes d'authentification et de déconnexion.

### Configurer SAML dans l'interface

Ouvrez **SAML** pour le service cible et choisissez sa portée. Le formulaire regroupe les paramètres dans les sections IdP, SP, session, en-têtes d'identité et ACL. Suivez cet ordre :

1. Activez `USE_SAML` pour le service.
2. Saisissez l'origine SP publique, l'identifiant d'entité SP, le certificat SP et la clé privée RSA non chiffrée.
3. Saisissez l'identifiant d'entité IdP, l'URL SSO HTTPS, le certificat de signature PEM approuvé et, éventuellement, l'URL SLO HTTPS. Une URL SLO vide utilise l'URL SSO.
4. Conservez les chemins locaux par défaut sauf s'ils sont en conflit avec une route existante. Enregistrez et appliquez la configuration.
5. Utilisez **Exporter les métadonnées** pour télécharger ou afficher les métadonnées SP de BunkerWeb, puis enregistrez ces métadonnées ainsi que les URL ACS/SLO exactes auprès de l'IdP.
6. Configurez les attributs d'identité et les règles ACL, puis enregistrez et appliquez de nouveau.

BunkerWeb exporte les métadonnées SP ; il n'importe pas les métadonnées IdP et ne les actualise pas automatiquement. Configurez d'abord les champs et certificats IdP, puis exportez les métadonnées afin d'éviter une boucle de configuration.

### Flux de requête du navigateur

Une connexion initiée par le SP signe l'AuthnRequest avec la clé privée SP et l'envoie à l'IdP via HTTP-Redirect. L'IdP renvoie à l'ACS une réponse dont l'assertion est couverte par sa signature via HTTP-POST. BunkerWeb valide la corrélation, la destination, l'émetteur, les horodatages de l'assertion, la signature et l'état de rejeu avant de créer une session. Le corps de la requête initiale n'est pas rejoué.

```mermaid
sequenceDiagram
  participant B as Navigateur
  participant BW as BunkerWeb (SP SAML)
  participant IdP as Fournisseur d'identité
  participant Up as Upstream

  B->>BW: GET /protected
  BW-->>B: 302 AuthnRequest HTTP-Redirect signé
  B->>IdP: GET URL SSO avec SAMLRequest
  IdP-->>B: 200/POST SAMLResponse avec assertion protégée par signature
  B->>BW: POST ACS avec SAMLResponse
  BW->>BW: Valider signature, émetteur, destination, expiration, rejeu
  BW-->>B: 302 /protected avec cookie de session
  B->>BW: GET /protected
  BW->>Up: Requête et en-têtes d'identité configurés
  Up-->>BW: Réponse
  BW-->>B: Réponse
```

### Endpoints

Tous les chemins d'endpoint sont des chemins locaux sur l'origine SP publique. Les valeurs par défaut sont des paramètres multisite et peuvent être modifiées lorsqu'elles sont disponibles pour le service.

| Endpoint                         | Paramètre            | Défaut           | Méthode et objectif                                                                                     |
| -------------------------------- | -------------------- | ---------------- | ------------------------------------------------------------------------------------------------------- |
| Métadonnées SP                   | `SAML_METADATA_PATH` | `/saml/metadata` | `GET` ou `HEAD` ; publie les métadonnées d'entité SP, ACS, SLO et du certificat de signature.           |
| Assertion Consumer Service (ACS) | `SAML_ACS_PATH`      | `/saml/acs`      | `POST` ; reçoit la réponse IdP dont l'assertion est couverte par sa signature.                          |
| Déconnexion locale               | `SAML_LOGOUT_PATH`   | `/saml/logout`   | Lance la déconnexion locale ; une session authentifiée déclenche une requête de déconnexion IdP signée. |
| Single Logout Service (SLS)      | `SAML_SLS_PATH`      | `/saml/sls`      | `GET` ou `POST` ; reçoit une requête ou une réponse de déconnexion IdP.                                 |

`SAML_LOGOUT_REDIRECT` (par défaut `/`) est le chemin local utilisé après la déconnexion. Conservez les quatre chemins d'endpoint distincts et exempts de chaînes de requête, fragments, barres obliques inverses, espaces ou segments de traversée.

### Enregistrement de Keycloak 26.5.2

Le [guide du client SAML Keycloak 26.5.2](https://github.com/keycloak/keycloak/blob/26.5.2/docs/documentation/server_admin/topics/clients/saml/proc-creating-saml-client.adoc) utilise les onglets client **Settings**, **Keys** et **Advanced**. Utilisez les valeurs suivantes pour la disposition d'endpoint par défaut de BunkerWeb. Remplacez `https://app.example.com` par la valeur exacte de `SAML_SP_BASE_URL`.

Créez un client SAML activé avec ces valeurs d'enregistrement. Dans l'interface Keycloak, **Enabled** et **Front channel logout** sont activés (`true`) ; le protocole client est `SAML`.

| Paramètre client     | Valeur                                                                   |
| -------------------- | ------------------------------------------------------------------------ |
| Client ID            | `https://app.example.com/saml/metadata`                                  |
| Protocol             | `SAML`                                                                   |
| Enabled              | `true`                                                                   |
| Front channel logout | `true`                                                                   |
| Valid redirect URIs  | `https://app.example.com/saml/acs` et `https://app.example.com/saml/sls` |

Dans les paramètres du client, exigez les assertions et documents signés, exigez les signatures client, sélectionnez **RSA_SHA256** et activez **Force POST Binding**. Laissez **Encrypt Assertions** désactivé : BunkerWeb exige que l'assertion soit couverte par une signature IdP de confiance, sur l'assertion ou sur la réponse complète, et n'accepte pas les assertions chiffrées. Dans **Keys**, activez **Client Signature Required**. Définissez **Use metadata descriptor URL** sur **OFF** et fournissez manuellement le certificat SP afin que Keycloak puisse vérifier les requêtes signées de BunkerWeb sans cycle d'importation de métadonnées IdP. Dans **Advanced**, définissez l'**Assertion Consumer Service POST Binding URL** sur `/saml/acs` et les **Logout Service POST Binding URL** et **Logout Service Redirect Binding URL** sur `/saml/sls` sur l'origine publique. Définissez le format Name ID sur `username` et forcez ce format.

Les attributs client correspondants sont :

```yaml
saml.assertion.signature: "true"
saml.server.signature: "true"
saml.client.signature: "true"
saml.encrypt: "false"
saml.force.post.binding: "true"
saml.authnstatement: "true"
saml.signature.algorithm: "RSA_SHA256"
saml_name_id_format: "username"
saml_force_name_id_format: "true"
saml.signing.certificate: "SP_CERTIFICATE_BODY_WITHOUT_PEM_WRAPPERS"
saml_assertion_consumer_url_post: "https://app.example.com/saml/acs"
saml_single_logout_service_url_post: "https://app.example.com/saml/sls"
saml_single_logout_service_url_redirect: "https://app.example.com/saml/sls"
```

Ajoutez des mappers de protocole pour `email`, `groups` et `name`. Pour chaque mapper, utilisez `protocol: "saml"`, `protocolMapper: "saml-user-attribute-mapper"` et `consentRequired: false` ; définissez `config.user.attribute` et `config.attribute.name` sur le même attribut, et `config.attribute.nameformat` sur `Basic`. Vérifiez que l'utilisateur IdP possède réellement ces attributs ; l'absence d'un claim ne produit pas l'en-tête upstream correspondant.

### Paramètres (expliqués)

Les valeurs par défaut ci-dessous proviennent des paramètres du plugin SAML. Les valeurs par défaut vides sont indiquées par `empty`.

#### Activation, confiance et routes

| Paramètre              | Défaut           | Objectif                                                     |
| ---------------------- | ---------------- | ------------------------------------------------------------ |
| `USE_SAML`             | `no`             | Active SAML pour le service.                                 |
| `SAML_SP_ENTITY_ID`    | `empty`          | Émetteur SP et identifiant client.                           |
| `SAML_SP_BASE_URL`     | `empty`          | Origine HTTPS publique sans chemin ni requête.               |
| `SAML_IDP_ENTITY_ID`   | `empty`          | Émetteur IdP approuvé.                                       |
| `SAML_IDP_SSO_URL`     | `empty`          | Endpoint de connexion IdP en HTTPS.                          |
| `SAML_IDP_SLO_URL`     | `empty`          | Endpoint de déconnexion IdP en HTTPS ; vide, il utilise SSO. |
| `SAML_SP_CERT`         | `empty`          | Certificat SP correspondant au format PEM.                   |
| `SAML_SP_PRIVATE_KEY`  | `empty`          | Clé privée RSA correspondante, non chiffrée, au format PEM.  |
| `SAML_IDP_CERT`        | `empty`          | Certificat de signature IdP approuvé au format PEM.          |
| `SAML_ACS_PATH`        | `/saml/acs`      | Chemin ACS local.                                            |
| `SAML_LOGOUT_PATH`     | `/saml/logout`   | Chemin de déconnexion local.                                 |
| `SAML_SLS_PATH`        | `/saml/sls`      | Chemin de callback SLS local.                                |
| `SAML_METADATA_PATH`   | `/saml/metadata` | Chemin des métadonnées SP locales.                           |
| `SAML_LOGOUT_REDIRECT` | `/`              | Chemin local après la déconnexion.                           |

#### Sessions et en-têtes d'identité

| Paramètre                       | Défaut   | Objectif                                                                      |
| ------------------------------- | -------- | ----------------------------------------------------------------------------- |
| `SAML_CLOCK_SKEW`               | `60`     | Décalage d'horloge d'assertion autorisé en secondes ; plage valide : 0–300.   |
| `SAML_SESSION_IDLE_TIMEOUT`     | `900`    | Durée de vie d'inactivité de la session en secondes ; plage valide : 1–86400. |
| `SAML_SESSION_ABSOLUTE_TIMEOUT` | `3600`   | Durée de vie maximale de la session en secondes ; plage valide : 1–86400.     |
| `SAML_USER_HEADER`              | `X-User` | En-tête upstream pour la valeur utilisateur ; vide, il est désactivé.         |
| `SAML_USER_ATTRIBUTE`           | `NameID` | Attribut de la valeur utilisateur ; `NameID` désigne l'identifiant du sujet.  |
| `SAML_EMAIL_HEADER`             | `empty`  | En-tête upstream pour l'adresse e-mail ; vide, il est désactivé.              |
| `SAML_EMAIL_ATTRIBUTE`          | `email`  | Attribut de l'adresse e-mail ; `NameID` désigne l'identifiant du sujet.       |
| `SAML_GROUPS_HEADER`            | `empty`  | En-tête upstream pour les groupes ; vide, il est désactivé.                   |
| `SAML_GROUPS_ATTRIBUTE`         | `groups` | Attribut des groupes ; `NameID` désigne l'identifiant du sujet.               |
| `SAML_NAME_HEADER`              | `empty`  | En-tête upstream pour le nom affiché ; vide, il est désactivé.                |
| `SAML_NAME_ATTRIBUTE`           | `name`   | Attribut du nom affiché ; `NameID` désigne l'identifiant du sujet.            |
| `SAML_GROUPS_SEPARATOR`         | `,`      | Séparateur de plusieurs valeurs dans un en-tête.                              |

Avant l'authentification, BunkerWeb efface chaque en-tête d'identité SAML configuré de la requête entrante. Il n'ajoute un en-tête qu'après une réponse valide et uniquement lorsque l'attribut mappé existe. Les noms d'en-tête doivent être uniques, syntaxiquement valides et ne peuvent pas utiliser de préfixes liés au routage ou sensibles à la sécurité, tels que `X-Forwarded-*`, `Proxy-*` ou `Sec-*`. Ces en-têtes transmettent l'identité à l'upstream protégé ; ils n'ouvrent pas de session pour l'utilisateur dans l'interface Web BunkerWeb.

#### ACL d'attributs

| Paramètre             | Défaut  | Objectif                                                                    |
| --------------------- | ------- | --------------------------------------------------------------------------- |
| `SAML_ACL_RULE_COUNT` | `empty` | Nombre explicite de règles numérotées ; `0` efface la liste.                |
| `SAML_USE_ACL`        | `no`    | Active le contrôle d'accès basé sur les attributs après la validation SAML. |
| `SAML_ACL_MATCH_MODE` | `all`   | Combine les règles avec `all` ou `any`.                                     |
| `SAML_ACL_DENIED_URL` | `empty` | Redirection en cas de refus ; vide, renvoie le statut de refus.             |
| `SAML_ACL_ATTRIBUTE`  | `empty` | Nom de l'attribut d'une règle ACL.                                          |
| `SAML_ACL_VALUE`      | `empty` | Valeur requise pour une règle ACL.                                          |

Par exemple, ce service exige à la fois l'appartenance à `engineering` et l'adresse e-mail de l'administrateur :

```yaml
app.example.com_USE_SAML: "yes"
app.example.com_SAML_USE_ACL: "yes"
app.example.com_SAML_ACL_RULE_COUNT: "2"
app.example.com_SAML_ACL_MATCH_MODE: "all"
app.example.com_SAML_ACL_ATTRIBUTE_1: "groups"
app.example.com_SAML_ACL_VALUE_1: "engineering"
app.example.com_SAML_ACL_ATTRIBUTE_2: "email"
app.example.com_SAML_ACL_VALUE_2: "admin@example.com"
```

La première paire est `_1` et la seconde `_2` ; l'interface numérote les règles à partir de 1. Avec un nombre explicite de `2`, les deux paires sont requises ; l'absence d'un attribut refuse l'accès, tandis qu'une valeur configurée vide constitue un refus. Avec `all`, toutes les règles doivent correspondre ; avec `any`, une seule règle correspondante suffit. Sans règle, tous les utilisateurs authentifiés sont autorisés. À la portée d'un service, l'interface hérite de la liste de règles globale jusqu'à ce que vous choisissiez une liste de service ; l'enregistrement d'une liste de service remplace cette liste héritée, y compris lorsque le remplacement est explicitement vide. Laissez `SAML_ACL_RULE_COUNT` vide pour découvrir les règles numérotées jusqu'au premier des 100 emplacements. Définissez-le sur `0` pour effacer toutes les règles. Un mode invalide ou une liste explicite mal formée échoue de manière restrictive. `SAML_ACL_DENIED_URL` redirige lorsqu'il est défini ; sinon BunkerWeb renvoie son statut de refus.

#### Protection contre le rejeu

| Paramètre               | Défaut | Contexte | Objectif                                                                             |
| ----------------------- | ------ | -------- | ------------------------------------------------------------------------------------ |
| `SAML_REPLAY_DICT_SIZE` | `10m`  | global   | Capacité de la mémoire partagée pour la protection contre le rejeu sur une instance. |

Chaque identifiant d'assertion accepté est ajouté de manière atomique au magasin de rejeu pendant la durée où il pourrait encore être accepté. L'identifiant AuthnRequest en attente est une valeur de corrélation de session distincte. Sur une instance, augmentez `SAML_REPLAY_DICT_SIZE` lorsque le dictionnaire partagé est trop petit. Pour les répliques, activez le mode de session core `USE_REDIS=yes` et pointez chaque instance vers le même service Redis afin que les clés de rejeu utilisent le magasin partagé. Conservez également le même `SESSIONS_SECRET` core sur chaque réplique ; sinon une session créée par un worker ne peut pas être lue par un autre. Les sessions utilisent par défaut des cookies sécurisés limités à l'hôte, avec `HttpOnly`, `Secure` et `SameSite=None`. Lorsque Redis est activé, les données de session passent dans un magasin Redis avec espace de noms au lieu du cookie. Le `SessionNotOnOrAfter` de l'IdP peut terminer une session avant les délais configurés. Une assertion consommée reste consommée si une étape ultérieure du callback échoue.

### Déconnexion

Une requête vers `SAML_LOGOUT_PATH` efface l'état authentifié, enregistre une corrélation de déconnexion en attente et démarre le SLO en frontal. BunkerWeb envoie une requête de déconnexion signée avec le binding Redirect. Après une `LogoutResponse` signée valide, il détruit la session locale et redirige le navigateur vers `SAML_LOGOUT_REDIRECT`. Une `LogoutRequest` initiée par l'IdP peut arriver sur `SAML_SLS_PATH` ; le SLS valide l'émetteur, la destination, le NameID, l'index de session et l'état de rejeu, détruit la session locale et renvoie une réponse signée à l'IdP. Si aucune session locale n'existe, la route de déconnexion détruit la session vide et redirige localement.

### Limites et dépannage

SAML prend actuellement en charge la connexion navigateur initiée par le SP avec un AuthnRequest Redirect signé et une réponse ACS POST. Il ne prend pas en charge la connexion initiée par l'IdP, les assertions chiffrées ni l'importation et l'actualisation automatiques des métadonnées IdP. Configurez l'IdP pour signer les documents/assertions et envoyer la réponse avec le binding POST. Les corps POST d'authentification et de déconnexion sont limités à 256 KiB ; les requêtes trop volumineuses sont rejetées avant traitement.

- **L'interface ne peut pas activer SAML :** vérifiez l'origine HTTPS, les trois certificats/clés, la correspondance de la clé et du certificat RSA, les valeurs d'entité/SSO IdP et les quatre chemins locaux distincts. Une configuration invalide est rejetée et la requête échoue de manière restrictive avec `503` ; aucune requête n'atteint l'upstream.
- **L'IdP rejette l'AuthnRequest :** comparez l'identifiant d'entité SP, les URL ACS/SLS exactes, le certificat SP, le réglage RSA-SHA256 et l'exigence de signature client. Dans Keycloak, vérifiez que **Use metadata descriptor URL** est désactivé et que le certificat SP fourni manuellement est à jour.
- **L'ACS renvoie une erreur ou `503` :** vérifiez le certificat de signature IdP, la couverture de signature de l'assertion, l'émetteur, la destination, la synchronisation de l'horloge, le binding de réponse, la corrélation de requête en attente et le fait que l'identifiant d'assertion n'a pas déjà été consommé. Vérifiez que l'IdP envoie les attributs mappés.
- **Un utilisateur s'authentifie mais reçoit un refus :** activez les attributs ACL attendus, confirmez les paires numérotées et `SAML_ACL_RULE_COUNT`, puis vérifiez `all` par rapport à `any`. Une valeur d'attribut vide ou un claim absent peut refuser l'accès par conception.
- **Une session disparaît derrière un équilibreur de charge :** utilisez le même magasin Redis et le même secret de session core sur chaque réplique. Redis doit être disponible lorsque `USE_REDIS=yes` ; la protection contre le rejeu et les sessions ne reviennent pas silencieusement à un état par worker.

## LDAP SSO <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#ldap-sso-pro}

STREAM support :x:

Le plugin **LDAP SSO** ajoute le Single Sign-On basé sur LDAP à vos services BunkerWeb. Il fournit un formulaire de connexion, authentifie les utilisateurs auprès d'un annuaire LDAP, crée une session et transmet optionnellement le nom d'utilisateur authentifié à votre upstream via un en-tête configurable.

Le plugin prend en charge deux modes d'authentification :

- **Mode recherche puis liaison (search-then-bind)** (recommandé, aussi appelé "mode recherche enterprise") : un compte de service recherche l'utilisateur dans l'annuaire, puis se lie au DN trouvé pour vérifier le mot de passe. Activé lorsque `LDAP_USER_SEARCH_BASE_DN` est défini.
- **Mode liaison directe (direct bind)** : construit le DN de l'utilisateur à partir d'un modèle (`LDAP_USER_DN_TEMPLATE`) et effectue une liaison directe. Utilisé en repli lorsque le mode recherche n'est pas configuré.

### Fonctionnalités

- **LDAP/LDAPS/STARTTLS :** connexion en LDAP non chiffré, LDAPS (TLS dès le départ) ou montée en STARTTLS.
- **Mode recherche puis liaison :** un compte de service effectue la découverte d'utilisateurs avec base de recherche, filtre, portée et limites de taille/temps configurables.
- **Repli en liaison directe :** authentification basée sur un modèle de DN lorsque le mode recherche n'est pas nécessaire.
- **Filtre d'autorisation :** filtre LDAP supplémentaire optionnel pour restreindre l'accès au-delà de l'authentification de base.
- **Pool de connexions :** keepalive avec taille de pool et timeout configurables pour réduire les allers-retours LDAP.
- **Gestion des sessions :** TTL configurable avec nettoyage automatique des sessions.
- **Transmission du header utilisateur :** transmet le nom d'utilisateur authentifié aux upstreams via un en-tête configurable (défaut : `X-User`).
- **Chemins de connexion/déconnexion :** endpoints dédiés pour l'authentification et la terminaison de session.

!!! danger "Les identifiants sont transmis en clair par défaut"
    Avec les paramètres par défaut (`LDAP_LDAPS=no`, `LDAP_STARTTLS=no`), les mots de passe des utilisateurs sont transmis en clair au serveur LDAP. **Activez toujours `LDAP_LDAPS=yes` (avec `LDAP_PORT=636`) ou `LDAP_STARTTLS=yes` en production.** Conservez `LDAP_SSL_VERIFY=yes` pour prévenir les attaques par dégradation TLS.

### Configuration

**Paramètres principaux**

| Paramètre         | Défaut  | Contexte  | Multiple | Description                                                    |
| ----------------- | ------- | --------- | -------- | -------------------------------------------------------------- |
| `USE_LDAP`        | `no`    | multisite | non      | Activer ou désactiver l'authentification LDAP SSO.             |
| `LDAP_HOST`       |         | multisite | non      | Nom d'hôte ou adresse IP du serveur LDAP.                      |
| `LDAP_PORT`       | `389`   | multisite | non      | Port du serveur LDAP (389 pour LDAP/STARTTLS, 636 pour LDAPS). |
| `LDAP_LDAPS`      | `no`    | multisite | non      | Utiliser LDAPS (TLS dès le début de la connexion).             |
| `LDAP_STARTTLS`   | `no`    | multisite | non      | Utiliser la montée en STARTTLS sur la connexion LDAP.          |
| `LDAP_SSL_VERIFY` | `yes`   | multisite | non      | Vérifier le certificat TLS du serveur.                         |
| `LDAP_TIMEOUT`    | `10000` | multisite | non      | Timeout du socket LDAP en millisecondes.                       |

**Pool de connexions**

| Paramètre                  | Défaut  | Contexte  | Multiple | Description                                        |
| -------------------------- | ------- | --------- | -------- | -------------------------------------------------- |
| `LDAP_KEEPALIVE_TIMEOUT`   | `60000` | multisite | non      | Timeout du keepalive LDAP en millisecondes.        |
| `LDAP_KEEPALIVE_POOL_SIZE` | `10`    | multisite | non      | Taille du pool de connexions keepalive LDAP.       |
| `LDAP_KEEPALIVE_POOL_NAME` |         | multisite | non      | Nom personnalisé optionnel du pool keepalive LDAP. |

**Mode recherche enterprise**

| Paramètre                         | Défaut                                                                                                                  | Contexte  | Multiple | Description                                                                                                                                                                                                                             |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `LDAP_BIND_DN`                    |                                                                                                                         | multisite | non      | DN du compte de service utilisé pour effectuer les recherches d'utilisateurs LDAP.                                                                                                                                                      |
| `LDAP_BIND_PASSWORD`              |                                                                                                                         | multisite | non      | Mot de passe du compte de service LDAP (bind DN).                                                                                                                                                                                       |
| `LDAP_USER_SEARCH_BASE_DN`        |                                                                                                                         | multisite | non      | DN de base pour la recherche d'utilisateurs (active le mode recherche enterprise lorsque défini).                                                                                                                                       |
| `LDAP_USER_SEARCH_FILTER`         | `(&(objectClass=person)(\|(uid={username})(mail={username})(sAMAccountName={username})(userPrincipalName={username})))` | multisite | non      | Modèle de filtre de recherche LDAP. Utilisez le placeholder `{username}`.                                                                                                                                                               |
| `LDAP_AUTHZ_FILTER`               |                                                                                                                         | multisite | non      | Filtre d'autorisation LDAP supplémentaire optionnel (combiné en ET avec le filtre de recherche).                                                                                                                                        |
| `LDAP_USER_SEARCH_SCOPE`          | `subtree`                                                                                                               | multisite | non      | Portée de la recherche LDAP : `base`, `onelevel` ou `subtree`.                                                                                                                                                                          |
| `LDAP_USER_SEARCH_DEREF_ALIASES`  | `always`                                                                                                                | multisite | non      | Mode de déréférencement des alias LDAP : `always`, `never`, `in_searching` ou `finding_base`.                                                                                                                                           |
| `LDAP_USER_SEARCH_SIZE_LIMIT`     | `10`                                                                                                                    | multisite | non      | Nombre maximum d'entrées LDAP retournées par la recherche d'utilisateurs.                                                                                                                                                               |
| `LDAP_USER_SEARCH_TIME_LIMIT`     | `10`                                                                                                                    | multisite | non      | Durée maximale de la recherche d'utilisateurs LDAP en secondes.                                                                                                                                                                         |
| `LDAP_USER_SEARCH_ATTRIBUTES`     | `dn`                                                                                                                    | multisite | non      | Attributs demandés lors de la recherche d'utilisateurs (séparés par des espaces).                                                                                                                                                       |
| `LDAP_USER_SEARCH_DN_FIELD`       | `object_name`                                                                                                           | multisite | non      | Nom du champ dans la réponse de recherche pour extraire le DN de l'utilisateur. La valeur par défaut `object_name` est le champ DN retourné par la bibliothèque LDAP sous-jacente ; en général, il n'est pas nécessaire de le modifier. |
| `LDAP_USER_SEARCH_REQUIRE_UNIQUE` | `yes`                                                                                                                   | multisite | non      | Exiger exactement un seul résultat de recherche avant d'authentifier l'utilisateur.                                                                                                                                                     |

**Mode liaison directe**

| Paramètre               | Défaut                                       | Contexte  | Multiple | Description                                                                                 |
| ----------------------- | -------------------------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------- |
| `LDAP_USER_DN_TEMPLATE` | `uid={username},ou=people,dc=example,dc=com` | multisite | non      | Modèle de DN utilisateur pour la liaison directe. Doit inclure `{username}` lorsque défini. |

**Session et chemins**

| Paramètre                    | Défaut               | Contexte  | Multiple | Description                                                                                           |
| ---------------------------- | -------------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------- |
| `LDAP_USERNAME_REGEX`        | `^[A-Za-z0-9@._-]+$` | multisite | non      | Regex PCRE utilisée pour valider les noms d'utilisateur soumis.                                       |
| `LDAP_LOGIN_PATH`            | `/ldap/login`        | multisite | non      | Chemin de la page de connexion exposé par le plugin LDAP.                                             |
| `LDAP_LOGOUT_PATH`           | `/ldap/logout`       | multisite | non      | Chemin de déconnexion exposé par le plugin LDAP.                                                      |
| `LDAP_SESSION_TTL`           | `3600`               | multisite | non      | Durée de validité de la session LDAP en secondes.                                                     |
| `LDAP_REALM`                 | `LDAP SSO`           | multisite | non      | Realm d'authentification affiché sur le formulaire de connexion LDAP.                                 |
| `LDAP_USER_HEADER`           | `X-User`             | multisite | non      | En-tête pour transmettre le nom d'utilisateur authentifié à l'upstream (vide pour désactiver).        |
| `LDAP_REDIRECT_AFTER_LOGIN`  | `/`                  | multisite | non      | Chemin relatif de repli après une connexion réussie lorsqu'aucune cible de redirection n'est fournie. |
| `LDAP_REDIRECT_AFTER_LOGOUT` | `/`                  | multisite | non      | Chemin relatif vers lequel rediriger les utilisateurs après la déconnexion.                           |

### Démarrage rapide

1. Définissez les valeurs minimales par service protégé :
    - `USE_LDAP=yes`
    - `LDAP_HOST=ldap.example.com`
2. Pour le mode recherche enterprise (recommandé), définissez également :
    - `LDAP_BIND_DN=cn=readonly,dc=example,dc=com`
    - `LDAP_BIND_PASSWORD=secret` (utilisez les [secrets Docker](integrations.md#docker) en production)
    - `LDAP_USER_SEARCH_BASE_DN=ou=people,dc=example,dc=com`
3. Pour le mode liaison directe, ajustez `LDAP_USER_DN_TEMPLATE` pour correspondre à la structure de votre annuaire.
4. Optionnellement, restreignez l'accès avec `LDAP_AUTHZ_FILTER` (par ex. `(memberOf=cn=allowed,ou=groups,dc=example,dc=com)`).

### Conseils d'utilisation

- Privilégiez le mode recherche puis liaison par rapport à la liaison directe : il prend en charge des recherches flexibles sur plusieurs attributs (uid, mail, sAMAccountName, UPN).
- Utilisez LDAPS (`LDAP_LDAPS=yes`) ou STARTTLS (`LDAP_STARTTLS=yes`) en production pour chiffrer les identifiants en transit.
- Lorsque vous activez LDAPS (`LDAP_LDAPS=yes`), pensez également à définir `LDAP_PORT=636`. Le port ne change pas automatiquement.
- Conservez `LDAP_SSL_VERIFY=yes` sauf pour des tests avec des certificats auto-signés.
- Ajustez `LDAP_KEEPALIVE_POOL_SIZE` en fonction du volume d'utilisateurs simultanés attendu afin de réduire la surcharge de connexions LDAP.
- Définissez `LDAP_USER_HEADER` sur une valeur vide pour désactiver la transmission de l'identité aux upstreams.

## OpenAPI Validator <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#openapi-validator-pro}

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/3oZOO1XdSlc" title="OpenAPI Validator" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Le plugin **OpenAPI Validator** applique votre contrat d'API en validant les requêtes entrantes par rapport à une spécification OpenAPI / Swagger. Il s'assure que le chemin demandé existe, que la méthode HTTP est autorisée et valide éventuellement les paramètres de requête, d'en-tête, de cookie et de chemin par rapport à leurs définitions de schéma.

### Fonctionnement

1. La tâche `openapi-download.py` s'exécute toutes les heures. Elle récupère et met en cache le document si le cache est absent ou si la source ou le chemin de base a changé.
2. Au moment de l'initialisation de NGINX, le plugin compile les routes à partir de la spécification mise en cache et les stocke dans un espace de stockage interne partagé.
3. Pendant le traitement de la requête, le plugin fait correspondre la requête aux routes compilées et applique la validation.

### Fonctionnalités

- Validation du chemin et de la méthode avec une réponse `405` lorsque la méthode n'est pas autorisée.
- Validation optionnelle des paramètres pour les requêtes, les en-têtes, les cookies et les paramètres de chemin.
- Surcharge du chemin de base via `OPENAPI_BASE_PATH` ou déduction automatique à partir de la spécification.
- Autoriser ou refuser les requêtes vers des chemins non listés dans la spécification.
- Liste d'ignorés configurable pour les points de terminaison tels que la documentation ou les fichiers de spécification.
- Les requêtes utilisent les routes en cache sans récupérer la spécification.

### Configuration

| Paramètre                    | Défaut                               | Contexte  | Multiple | Description                                                                                          |
| ---------------------------- | ------------------------------------ | --------- | -------- | ---------------------------------------------------------------------------------------------------- |
| `USE_OPENAPI_VALIDATOR`      | `no`                                 | multisite | non      | Activer la validation des routes OpenAPI pour ce site.                                               |
| `OPENAPI_SPEC`               |                                      | multisite | non      | Chemin absolu ou URL HTTP(S) vers le document OpenAPI au format JSON/YAML.                           |
| `OPENAPI_BASE_PATH`          |                                      | multisite | non      | Préfixe de chemin de base optionnel à ajouter à chaque chemin de la spécification.                   |
| `OPENAPI_ALLOW_UNSPECIFIED`  | `no`                                 | multisite | non      | Autoriser les requêtes vers des chemins non listés dans la spécification.                            |
| `OPENAPI_ALLOW_INSECURE_URL` | `no`                                 | multisite | non      | Autoriser la récupération de la spécification OpenAPI via HTTP simple (non recommandé).              |
| `OPENAPI_IGNORE_URLS`        | `^/docs$ ^/redoc$ ^/openapi\\.json$` | multisite | non      | Liste d'expressions régulières d'URL séparées par des espaces pour contourner la validation OpenAPI. |
| `OPENAPI_MAX_SPEC_SIZE`      | `2M`                                 | global    | non      | Taille maximale autorisée du document OpenAPI (accepte les suffixes k/M/G).                          |
| `OPENAPI_VALIDATE_PARAMS`    | `yes`                                | multisite | non      | Valider les paramètres de requête, d'en-tête, de cookie et de chemin par rapport à la spécification. |

### Notes de comportement

- `OPENAPI_SPEC` peut être un fichier local ou une URL HTTPS. Les URL HTTP sont bloquées sauf si `OPENAPI_ALLOW_INSECURE_URL=yes`.
- Si `OPENAPI_BASE_PATH` est vide, le plugin déduit le chemin de base à partir de `servers[*].url` (OpenAPI 3) ou `basePath` (Swagger 2) lorsqu'il est présent.
- Les requêtes `HEAD` sont acceptées lorsque `GET` est défini pour le même chemin, et la correspondance de chemin tolère un slash final.
- Lorsqu'un chemin est absent de la spécification et que `OPENAPI_ALLOW_UNSPECIFIED=no`, la requête est refusée avec le statut de refus configuré.
- Les échecs de validation de paramètres sont refusés et seule la première erreur est enregistrée pour garder les logs concis.

### Démarrage rapide

Définissez les valeurs minimales par service protégé :

- `USE_OPENAPI_VALIDATOR=yes`
- `OPENAPI_SPEC=/path/to/openapi.yaml` (ou `https://...`)

Autorisez éventuellement les chemins inconnus pendant le déploiement :

- `OPENAPI_ALLOW_UNSPECIFIED=yes`

En `SECURITY_MODE=block`, le validateur refuse les requêtes soumises à validation tant qu'aucune route n'est chargée et que `OPENAPI_ALLOW_UNSPECIFIED=no`. Une erreur de décodage ou de compilation de la spécification en cache entraîne un refus même avec `OPENAPI_ALLOW_UNSPECIFIED=yes`. Si un téléchargement échoue, le plugin conserve la spécification précédente en cache. Consultez la tâche `openapi-download` sur la page **Tâches**.

La tâche horaire `openapi-download` réutilise la spécification en cache tant que `OPENAPI_SPEC` et `OPENAPI_BASE_PATH` sont inchangés. Pour charger une nouvelle version, indiquez une nouvelle URL ou un nouveau chemin dans `OPENAPI_SPEC`.

## Cache <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#cache-pro}

Prise en charge de STREAM :x:

Le plugin Cache PRO active la mise en cache des réponses au niveau du reverse proxy à l'aide des directives NGINX `proxy_cache*`. Il est utile pour absorber les lectures répétées sur du contenu cacheable, soulager les upstreams lors des pics de charge et servir du contenu périmé pendant de courtes indisponibilités du backend.

**Fonctionnement**

1. Chaque valeur globale `CACHE_PATH*` crée une directive `proxy_cache_path` dans le contexte HTTP.
2. Un service n'utilise le cache que lorsque `CACHE_ZONE` correspond à l'une des zones déclarées dans `CACHE_PATH*`.
3. Les paramètres au niveau du service contrôlent ensuite la clé de cache, les conditions de bypass/no-cache, le verrouillage, l'utilisation de contenu périmé et les règles de validité.
4. Si `CACHE_HEADER` est défini, BunkerWeb ajoute un en-tête de réponse exposant `$upstream_cache_status` comme `HIT`, `MISS`, `BYPASS`, `EXPIRED` ou `STALE`.

**Liste des fonctionnalités**

- Mise en cache des réponses du reverse proxy avec chemins et zones configurables.
- Activation du cache par service via `CACHE_ZONE`.
- En-tête facultatif exposant l'état du cache avec `$upstream_cache_status`.
- Contrôles fins pour le bypass, le no-cache, la clé, les méthodes, le verrouillage, le stale et la revalidation.
- Plusieurs règles de validité via des paramètres `CACHE_VALID*`.

**Liste des paramètres**

| Réglage                     | Défaut                            | Contexte  | Multiple | Description                                                                |
| --------------------------- | --------------------------------- | --------- | -------- | -------------------------------------------------------------------------- |
| `CACHE_PATH`                |                                   | global    | oui      | Chemin et paramètres d'un cache.                                           |
| `CACHE_ZONE`                |                                   | multisite | non      | Nom de la zone de cache à utiliser (définie dans un réglage `CACHE_PATH`). |
| `CACHE_HEADER`              | `X-Cache`                         | multisite | non      | Ajoute un en-tête exposant l'état du cache.                                |
| `CACHE_BACKGROUND_UPDATE`   | `no`                              | multisite | non      | Active ou désactive la mise à jour du cache en arrière-plan.               |
| `CACHE_BYPASS`              |                                   | multisite | non      | Liste de variables déterminant si le cache doit être contourné.            |
| `CACHE_NO_CACHE`            | `$http_pragma$http_authorization` | multisite | non      | Désactive le stockage en cache si des variables sont définies.             |
| `CACHE_KEY`                 | `$scheme$host$request_uri`  | multisite | non      | Clé utilisée pour identifier les éléments mis en cache.                    |
| `CACHE_CONVERT_HEAD_TO_GET` | `yes`                             | multisite | non      | Convertit les requêtes HEAD en GET lors de la mise en cache.               |
| `CACHE_LOCK`                | `no`                              | multisite | non      | Verrouille les requêtes concurrentes lors du remplissage du cache.         |
| `CACHE_LOCK_AGE`            | `5s`                              | multisite | non      | Envoie la requête à l'upstream si le cache est verrouillé depuis ce délai. |
| `CACHE_LOCK_TIMEOUT`        | `5s`                              | multisite | non      | Envoie la requête à l'upstream si le verrou persiste pendant ce délai.     |
| `CACHE_METHODS`             | `GET HEAD`                        | multisite | non      | Met en cache uniquement les réponses pour ces méthodes HTTP.               |
| `CACHE_MIN_USES`            | `1`                               | multisite | non      | Nombre de requêtes avant de stocker la réponse en cache.                   |
| `CACHE_REVALIDATE`          | `no`                              | multisite | non      | Revalide les éléments expirés via des requêtes conditionnelles.            |
| `CACHE_USE_STALE`           | `off`                             | multisite | non      | Définit dans quels cas servir un contenu périmé.                           |
| `CACHE_VALID`               | `10m`                             | multisite | oui      | Définit la durée de cache avec code(s) HTTP optionnel(s).                  |

**Exemple d'utilisation**

1. Définissez un chemin global et une zone de cache :

   ```yaml
   CACHE_PATH: "/var/cache/bunkerweb/proxy levels=1:2 keys_zone=htmlcache:10m max_size=1g inactive=60m use_temp_path=off"
   ```

2. Activez le reverse proxy et attachez la zone à un service :

   ```yaml
   www.example.com_USE_REVERSE_PROXY: "yes"
   www.example.com_REVERSE_PROXY_HOST: "http://app:8080"
   www.example.com_CACHE_ZONE: "htmlcache"
   www.example.com_CACHE_HEADER: "X-Cache"
   www.example.com_CACHE_VALID: "200 301 302 10m"
   www.example.com_CACHE_VALID_1: "404 1m"
   ```

3. Ajoutez des contrôles optionnels si nécessaire :

   ```yaml
   www.example.com_CACHE_BYPASS: "$cookie_nocache $arg_nocache"
   www.example.com_CACHE_NO_CACHE: "$http_pragma $http_authorization"
   www.example.com_CACHE_LOCK: "yes"
   www.example.com_CACHE_BACKGROUND_UPDATE: "yes"
   www.example.com_CACHE_USE_STALE: "error timeout updating http_500 http_502 http_503 http_504"
   ```

!!! info "Comportement important"
    - Ce plugin s'applique uniquement au trafic reverse proxy. Il ne met pas en cache le contenu servi directement depuis des fichiers statiques locaux ni les services stream/TCP.
    - `CACHE_ZONE` doit correspondre à une zone définie dans une valeur `CACHE_PATH*` via `keys_zone=<nom>:<taille>`.
    - Si `CACHE_ZONE` est vide pour un service, les directives de cache ne sont pas appliquées à ce service.
    - Utilisez des suffixes numériques pour les valeurs répétées, par exemple `CACHE_PATH_1`, `CACHE_PATH_2`, `CACHE_VALID_1` et `CACHE_VALID_2`.
    - Gardez le trafic authentifié ou spécifique à un utilisateur hors cache, sauf si votre `CACHE_KEY` varie explicitement selon cet état.
    - `CACHE_LOCK=yes` et `CACHE_BACKGROUND_UPDATE=yes` permettent de réduire les rafales de requêtes vers l'origine.

## ACME <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#acme}

STREAM support :white_check_mark:

Le plugin **ACME** fournit une gestion avancée des certificats via le protocole ACME avec prise en charge d'autorités de certification personnalisées (Step CA, Vault PKI, Sectigo, Google Trust Services, etc.). Il complète le plugin Let's Encrypt intégré en ajoutant la prise en charge de CA personnalisées, les challenges DNS-01 et TLS-ALPN-01, les certificats wildcard, la surveillance des certificats avec alertes d'expiration, la surveillance des logs Certificate Transparency et un OCSP stapling amélioré.

!!! tip "Quand utiliser ACME ou le plugin Let's Encrypt intégré"
    Utilisez le plugin Let's Encrypt intégré pour les certificats Let's Encrypt, y compris avec DNS-01 et les certificats wildcard. Choisissez ACME PRO pour une autorité personnalisée, TLS-ALPN-01, ou le tableau de bord et les alertes de certificats.

### Fonctionnalités

- **Prise en charge de CA personnalisées :** utilisez n'importe quelle autorité de certification compatible ACME, pas uniquement Let's Encrypt.
- **Plusieurs types de challenges :** HTTP-01, DNS-01 (requis pour les wildcards) et TLS-ALPN-01.
- **Intégration de fournisseurs DNS :** prise en charge intégrée de Cloudflare, Route53, DigitalOcean, OVH et d'autres.
- **External Account Binding (EAB) :** pour les CA nécessitant des clés pré-enregistrées (Sectigo, Google Trust Services).
- **Certificats wildcard :** via le challenge DNS-01.
- **Surveillance des certificats :** suit l'expiration de tous les certificats gérés (y compris le Let's Encrypt OSS) avec des seuils d'alerte configurables.
- **Alertes d'expiration :** envoi d'alertes par webhook ou e-mail lorsque les certificats approchent de leur expiration.
- **Surveillance Certificate Transparency :** interroge crt.sh pour détecter l'émission non autorisée de certificats pour vos domaines.
- **OCSP stapling amélioré :** récupération et mise en cache proactives des réponses OCSP.
- **Types de clés configurables :** ECDSA (256/384) ou RSA (2048/4096).

### Prérequis

#### Le challenge HTTP-01 nécessite `LETS_ENCRYPT_PASSTHROUGH=yes`

Lorsque vous utilisez `ACME_CHALLENGE=http` (la valeur par défaut), vous **devez** définir `LETS_ENCRYPT_PASSTHROUGH=yes` sur le même service.

Le plugin Let's Encrypt intégré de BunkerWeb inclut à la fois un bloc location NGINX et un gestionnaire d'accès Lua pour `/.well-known/acme-challenge/`. Comme le bloc location NGINX correspond avant que le code des plugins Lua ne s'exécute, il intercepte les requêtes de challenge avant que le plugin ACME PRO ne puisse les servir. Définir `LETS_ENCRYPT_PASSTHROUGH=yes` désactive les deux mécanismes afin que le plugin ACME PRO puisse gérer correctement les tokens du challenge HTTP-01.

Cela n'est **nécessaire que pour HTTP-01**. Les challenges DNS-01 et TLS-ALPN-01 ne sont pas concernés.

#### Passthrough ACME vers l'amont (`ACME_PASSTHROUGH`)

Si le serveur amont derrière BunkerWeb exécute déjà son propre client ACME et doit gérer lui-même la validation HTTP-01, définissez `ACME_PASSTHROUGH=yes` sur le service. Le plugin ACME PRO cessera alors de rendre son bloc location `/.well-known/acme-challenge/` et n'ajoutera plus les chemins de challenge à la liste blanche en phase `access`, afin que les fichiers de validation servis par l'amont parviennent à la CA sans être interceptés.

Laissez `ACME_PASSTHROUGH=no` (la valeur par défaut) lorsque vous voulez que le plugin ACME PRO obtienne et renouvelle lui-même les certificats. La combinaison standard HTTP-01 pour les services gérés par ACME PRO est `LETS_ENCRYPT_PASSTHROUGH=yes` (pour que le plugin OSS Let's Encrypt cède son bloc location de challenge) associé à `ACME_PASSTHROUGH=no`. Ne passez `ACME_PASSTHROUGH` à `yes` que lorsque l'amont possède le cycle de vie complet du certificat — dans ce mode, BunkerWeb n'essaiera pas d'émettre de certificat pour ce service.

Ce paramètre reproduit le comportement du `LETS_ENCRYPT_PASSTHROUGH` du cœur OSS et n'affecte que HTTP-01 ; les challenges DNS-01 et TLS-ALPN-01 ne sont pas concernés.

#### Ordre d'exécution des plugins

Le plugin ACME se réordonne automatiquement pour s'exécuter en premier dans la phase NGINX `ssl_certificate`, garantissant que les certificats de challenge TLS-ALPN-01 sont servis avant que d'autres plugins fournisseurs de certificats (selfsigned, letsencrypt, customcert) ne court-circuitent la boucle.

Lorsque vous utilisez ACME aux côtés d'autres plugins PRO nécessitant un TLS valide (par ex. OpenID Connect, UI SSO), il est recommandé d'ajouter explicitement `acme` juste après `customcert` dans les paramètres d'ordre des phases concernées :

```env
PLUGINS_ORDER_SSL_CERTIFICATE=customcert acme letsencrypt selfsigned
PLUGINS_ORDER_INIT=sessions whitelist blacklist greylist bunkernet limit authbasic securitytxt robotstxt crowdsec dnsbl headers customcert acme letsencrypt selfsigned
```

Les plugins externes/PRO non listés dans les paramètres `PLUGINS_ORDER_*` sont ajoutés par ordre alphabétique après les plugins principaux explicitement ordonnés.

!!! warning "N'activez pas `USE_ACME` et `AUTO_LETS_ENCRYPT` sur le même service"
    Le plugin ACME et le plugin Let's Encrypt intégré utilisent des stockages et des chemins de challenge séparés, mais les activer tous les deux sur le même service provoquera des conflits. Utilisez l'un ou l'autre par service. En mode multisite, différents services peuvent utiliser différents plugins -- par exemple, `app1.example.com_USE_ACME=yes` et `app2.example.com_AUTO_LETS_ENCRYPT=yes`.

### Configuration

**Paramètres principaux ACME**

| Paramètre              | Défaut  | Contexte  | Multiple | Description                                                                                                   |
| ---------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------- |
| `USE_ACME`             | `no`    | multisite | non      | Activer la gestion des certificats ACME pour ce service.                                                      |
| `ACME_PASSTHROUGH`     | `no`    | multisite | non      | Laisser passer les requêtes du challenge HTTP-01 vers le serveur amont (l'amont gère son propre client ACME). |
| `ACME_DIRECTORY_URL`   |         | multisite | non      | URL du répertoire ACME de l'autorité de certification.                                                        |
| `ACME_EMAIL`           |         | multisite | non      | Adresse e-mail pour l'enregistrement du compte ACME et les notifications.                                     |
| `ACME_CHALLENGE`       | `http`  | multisite | non      | Type de challenge ACME : `http`, `dns` ou `alpn`.                                                             |
| `ACME_KEY_TYPE`        | `ecdsa` | multisite | non      | Type de clé pour le certificat : `ecdsa` ou `rsa`.                                                            |
| `ACME_KEY_SIZE`        | `256`   | multisite | non      | Taille de la clé en bits. ECDSA : `256` ou `384`. RSA : `2048` ou `4096`.                                     |
| `ACME_RENEWAL_DAYS`    | `30`    | multisite | non      | Seuil de renouvellement en jours pour TLS-ALPN-01. Certbot suit son propre calendrier. |
| `ACME_SSL_VERIFY`      | `yes`   | multisite | non      | Vérifier les certificats SSL lors de la communication avec le serveur ACME.                                   |
| `ACME_WILDCARD`        | `no`    | multisite | non      | Demander un certificat wildcard (nécessite le challenge DNS-01).                                              |
| `ACME_MUST_STAPLE`     | `no`    | multisite | non      | Demander l'extension OCSP Must-Staple dans le certificat.                                                     |
| `ACME_MAX_RETRIES`     | `3`     | multisite | non      | Nombre de tentatives de génération du certificat en cas d'échec (0 désactive les tentatives).                 |
| `ACME_PREFERRED_CHAIN` |         | multisite | non      | CN de l'émetteur de la chaîne de certificats préférée lorsque la CA fournit plusieurs chaînes.                |
| `ACME_CA_CERT_PATH`    |         | multisite | non      | Chemin du fichier du certificat racine CA pour les serveurs ACME privés.                                      |

**External Account Binding (EAB)**

| Paramètre           | Défaut | Contexte  | Multiple | Description                                                     |
| ------------------- | ------ | --------- | -------- | --------------------------------------------------------------- |
| `ACME_EAB_KID`      |        | multisite | non      | Key ID de l'External Account Binding (requis par certaines CA). |
| `ACME_EAB_HMAC_KEY` |        | multisite | non      | Clé HMAC de l'External Account Binding (encodée en base64).     |

**Challenge DNS-01**

| Paramètre                           | Défaut    | Contexte  | Multiple | Description                                                                                                                                                                                                                                     |
| ----------------------------------- | --------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ACME_DNS_PROVIDER`                 |           | multisite | non      | Fournisseur DNS pour DNS-01. Hosttech nécessite BunkerWeb 1.6.18 ou une version ultérieure. |
| `ACME_DNS_CREDENTIAL_ITEM`          |           | multisite | oui      | Identifiant du fournisseur DNS au format `key value` (par ex. `cloudflare_api_token YOUR_TOKEN`). Utilisez des suffixes numériques pour plusieurs éléments (par ex. `ACME_DNS_CREDENTIAL_ITEM_1`). Les valeurs peuvent être encodées en base64. |
| `ACME_DNS_CREDENTIAL_DECODE_BASE64` | `yes`     | multisite | oui      | Décoder automatiquement les identifiants DNS encodés en base64. Désactivez si vos identifiants sont du texte brut qui se trouve être du base64 valide.                                                                                          |
| `ACME_DNS_PROPAGATION`              | `default` | multisite | non      | Temps d'attente pour la propagation DNS en secondes (`default` ou un nombre).                                                                                                                                                                   |

**Surveillance des certificats**

| Paramètre             | Défaut      | Contexte | Multiple | Description                                                                                                               |
| --------------------- | ----------- | -------- | -------- | ------------------------------------------------------------------------------------------------------------------------- |
| `USE_ACME_MONITORING` | `yes`       | global   | non      | Activer la surveillance de l'expiration des certificats pour tous les certificats gérés (y compris le Let's Encrypt OSS). |
| `ACME_ALERT_DAYS`     | `30 14 7 1` | global   | non      | Liste de seuils en jours séparés par des espaces déclenchant des alertes d'expiration.                                    |

**Alertes (webhook)**

| Paramètre                 | Défaut | Contexte | Multiple | Description                                                       |
| ------------------------- | ------ | -------- | -------- | ----------------------------------------------------------------- |
| `USE_ACME_ALERT_WEBHOOK`  | `no`   | global   | non      | Envoyer les alertes de certificat par webhook.                    |
| `ACME_ALERT_WEBHOOK_URLS` |        | global   | non      | Liste d'URL de webhook séparées par des espaces pour les alertes. |

**Alertes (e-mail)**

| Paramètre                       | Défaut | Contexte | Multiple | Description                                                    |
| ------------------------------- | ------ | -------- | -------- | -------------------------------------------------------------- |
| `USE_ACME_ALERT_EMAIL`          | `no`   | global   | non      | Envoyer les alertes de certificat par e-mail.                  |
| `ACME_ALERT_SMTP_EMAILS`        |        | global   | non      | Liste de destinataires e-mail séparés par des espaces.         |
| `ACME_ALERT_SMTP_HOST`          |        | global   | non      | Hôte SMTP pour les e-mails d'alerte de certificat.             |
| `ACME_ALERT_SMTP_PORT`          | `465`  | global   | non      | Port SMTP (SSL=465, TLS=587).                                  |
| `ACME_ALERT_SMTP_FROM_EMAIL`    |        | global   | non      | Adresse e-mail de l'expéditeur pour les alertes de certificat. |
| `ACME_ALERT_SMTP_FROM_USER`     |        | global   | non      | Utilisateur d'authentification SMTP.                           |
| `ACME_ALERT_SMTP_FROM_PASSWORD` |        | global   | non      | Mot de passe d'authentification SMTP.                          |
| `ACME_ALERT_SMTP_SSL`           | `SSL`  | global   | non      | Type de connexion : `no`, `SSL` ou `TLS`.                      |

**Surveillance Certificate Transparency**

| Paramètre                   | Défaut | Contexte | Multiple | Description                                                                                           |
| --------------------------- | ------ | -------- | -------- | ----------------------------------------------------------------------------------------------------- |
| `USE_ACME_CT_MONITORING`    | `no`   | global   | non      | Activer la surveillance des logs CT via crt.sh pour détecter l'émission non autorisée de certificats. |
| `ACME_CT_MONITORED_DOMAINS` |        | global   | non      | Liste de domaines à surveiller séparés par des espaces. Laisser vide pour la détection automatique.   |

**OCSP stapling**

| Paramètre                | Défaut | Contexte  | Multiple | Description                                                                                  |
| ------------------------ | ------ | --------- | -------- | -------------------------------------------------------------------------------------------- |
| `USE_ACME_OCSP_STAPLING` | `no`   | multisite | non      | Activer l'OCSP stapling amélioré avec récupération et mise en cache proactives des réponses. |
| `ACME_OCSP_CACHE_SIZE`   | `1m`   | global    | non      | Taille du dictionnaire partagé pour la mise en cache des réponses OCSP.                      |

### Démarrage rapide

1. Définissez les valeurs minimales par service protégé :
    - `USE_ACME=yes`
    - `ACME_DIRECTORY_URL=https://ca.example.com/acme/directory`
    - `ACME_EMAIL=admin@example.com`
2. Pour les certificats wildcard, passez au challenge DNS-01 :
    - `ACME_CHALLENGE=dns`
    - `ACME_DNS_PROVIDER=cloudflare`
    - `ACME_DNS_CREDENTIAL_ITEM=cloudflare_api_token YOUR_TOKEN` (utilisez les [secrets Docker](integrations.md#docker) en production)
    - `ACME_WILDCARD=yes`
3. Pour les CA nécessitant l'External Account Binding :
    - `ACME_EAB_KID=your-key-id`
    - `ACME_EAB_HMAC_KEY=your-base64-hmac-key` (utilisez les [secrets Docker](integrations.md#docker) en production)
4. Pour les CA privées avec des certificats racines auto-signés :
    - `ACME_CA_CERT_PATH=/path/to/ca-root.pem`
    - `ACME_SSL_VERIFY=yes` (fournir `ACME_CA_CERT_PATH` permet à la vérification de fonctionner avec des CA privées sans désactiver la vérification SSL)

### Conseils d'utilisation

- La surveillance des certificats (`USE_ACME_MONITORING`) est activée par défaut et suit également les certificats Let's Encrypt OSS. Configurez les seuils `ACME_ALERT_DAYS` et au moins un canal d'alerte (webhook ou e-mail) pour recevoir les avertissements d'expiration.
- Activez la surveillance CT (`USE_ACME_CT_MONITORING=yes`) pour détecter les certificats non autorisés émis pour vos domaines via les logs Certificate Transparency.
- Utilisez les clés ECDSA (par défaut) pour des certificats plus compacts et plus rapides. Passez à RSA uniquement lorsque la compatibilité avec des clients anciens est requise.
- Lors de l'utilisation des challenges DNS-01, ajustez `ACME_DNS_PROPAGATION` si votre fournisseur DNS est lent à propager les enregistrements.
- Définissez `ACME_MAX_RETRIES=0` pour désactiver les tentatives automatiques si vous préférez investiguer les échecs manuellement.

### Coexistence avec le Let's Encrypt intégré

Le plugin ACME PRO et le plugin Let's Encrypt OSS utilisent des stockages, des endpoints API et des clés de cache entièrement séparés. Les deux peuvent être actifs simultanément sur différents services en mode multisite :

```yaml
MULTISITE: "yes"
SERVER_NAME: "app1.example.com app2.example.com"

# ACME PRO pour app1 (CA privée)
app1.example.com_USE_ACME: "yes"
app1.example.com_ACME_DIRECTORY_URL: "https://ca.internal:9000/acme/acme/directory"
app1.example.com_ACME_CA_CERT_PATH: "/certs/step-ca-root.pem"
app1.example.com_LETS_ENCRYPT_PASSTHROUGH: "yes"  # nécessaire pour HTTP-01

# Let's Encrypt intégré pour app2
app2.example.com_AUTO_LETS_ENCRYPT: "yes"
```

### Dépannage

- **Échec du challenge HTTP-01** : vérifiez que `LETS_ENCRYPT_PASSTHROUGH=yes` est défini -- sans cela, le bloc location intégré de BunkerWeb intercepte les requêtes de challenge avant que le plugin ACME PRO ne puisse les servir. Vérifiez également que le port 80 est accessible depuis le serveur ACME et que `AUTO_LETS_ENCRYPT` n'est pas également activé pour le même service.
- **Échec du challenge TLS-ALPN-01** : vérifiez que le port 443 est accessible depuis le serveur ACME et qu'aucun autre plugin ne sert de certificat avant ACME dans la phase `ssl_certificate`. Vérifiez `PLUGINS_ORDER_SSL_CERTIFICATE` en cas de doute.
- **Échec du challenge DNS-01** : vérifiez les identifiants du fournisseur DNS dans `ACME_DNS_CREDENTIAL_ITEM` et ajustez `ACME_DNS_PROPAGATION` si votre fournisseur est lent à propager les enregistrements.
- **Certificat non renouvelé** : Consultez les journaux de `acme-renew`. Pour TLS-ALPN-01, vérifiez aussi `ACME_RENEWAL_DAYS`. Certbot suit son propre calendrier.

## Wildcard <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#wildcard-pro}

Prise en charge STREAM :x:

Le plugin **Wildcard** permet à un service BunkerWeb unique de répondre à :

* son nom d'hôte exact
* tout **sous-domaine direct** de ce nom d'hôte

Lorsqu'il est activé, le plugin prend la **première entrée** de `SERVER_NAME` et ajoute un `server_name` wildcard à la configuration NGINX générée.

Par exemple, si la première entrée est `example.com`, le plugin ajoute :

```nginx
server_name *.example.com;
```

Le service répond alors à :

* `example.com`
* `www.example.com`
* `api.example.com`

Il s'agit d'un plugin minimal, uniquement basé sur la configuration :

* aucun job
* aucun Lua
* aucune UI

---

### Fonctionnement

Le plugin dérive le nom d'hôte wildcard à partir de la **première valeur** de `SERVER_NAME` et injecte un nom de serveur wildcard NGINX standard lors de la génération de la configuration.

Il ne modifie pas la logique de traitement des requêtes au-delà de la correspondance des noms d'hôte.

!!! info "Les hôtes wildcard ne sont pas des certificats wildcard"
    Ce plugin agit uniquement sur le **routage HTTP**. Il indique à NGINX quels noms d'hôte le service doit accepter.

    Il ne provisionne **pas** de certificat TLS wildcard.

    Pour servir `*.example.com` en HTTPS, vous avez toujours besoin d'un certificat wildcard correspondant, généralement avec l'une de ces options :

    - `USE_LETS_ENCRYPT_WILDCARD=yes` avec le plugin Let's Encrypt intégré
    - `ACME_WILDCARD=yes` avec le plugin [ACME PRO](#acme) en utilisant un challenge DNS-01

---

### Fonctionnalités

* **Activation simple** : activez le routage wildcard avec `USE_WILDCARD=yes`
* **Dérivation automatique** : l'hôte wildcard est construit à partir de la première entrée de `SERVER_NAME`
* **Sémantique native NGINX** : la correspondance suit le comportement standard de `server_name`
* **Compatible multisite** : chaque service peut activer ou désactiver le routage wildcard indépendamment

---

### Configuration

| Paramètre      | Valeur par défaut | Contexte  | Multiple | Description                                                                                                       |
| -------------- | ----------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------- |
| `USE_WILDCARD` | `no`              | multisite | non      | Active un `server_name` wildcard pour le service en ajoutant `*.domain` pour la première entrée de `SERVER_NAME`. |

---

### Démarrage rapide

1. Placez en premier dans `SERVER_NAME` le domaine que vous souhaitez utiliser en wildcard
2. Définissez `USE_WILDCARD=yes`
3. Faites pointer l'enregistrement DNS wildcard vers BunkerWeb, généralement avec un enregistrement wildcard `A` ou `AAAA`
4. Si vous avez besoin de HTTPS, provisionnez séparément un certificat wildcard
5. Rechargez ou redémarrez BunkerWeb

---

### Exemples

#### Single-site

```yaml
SERVER_NAME: "example.com"
USE_WILDCARD: "yes"
```

Ce service répondra à :

* `example.com`
* `www.example.com`
* `api.example.com`
* tout autre nom d'hôte `*.example.com` qui résout vers BunkerWeb

#### Multisite

```yaml
MULTISITE: "yes"
SERVER_NAME: "app.example.com docs.example.org"

# Seul app.example.com obtient le routage wildcard
app.example.com_USE_WILDCARD: "yes"
```

Dans cette configuration :

* `app.example.com` et `*.app.example.com` vont vers le premier service
* `docs.example.org` conserve uniquement la correspondance exacte

---

### Comportement important

!!! warning "Seul le premier domaine devient wildcard"
    Si `SERVER_NAME` vaut :

    ```yaml
    SERVER_NAME: "example.com example.org"
    ```

    seul `*.example.com` est ajouté.

    Placez en premier le domaine que vous souhaitez utiliser en wildcard.

!!! note "Les entrées wildcard existantes sont conservées"
    Si le premier domaine commence déjà par `*.`, par exemple :

    ```yaml
    SERVER_NAME: "*.example.com"
    ```

    le plugin n'émet rien.

!!! note "La correspondance wildcard ne couvre qu'un seul label"
    `*.example.com` correspond à `foo.example.com`, mais pas à `a.b.example.com`.

    Pour des sous-domaines plus profonds, utilisez une entrée `SERVER_NAME` explicite ou un service séparé.

!!! note "Les correspondances exactes sont prioritaires"
    Si un autre service définit explicitement `foo.example.com`, NGINX route d'abord ce nom d'hôte vers la correspondance exacte.

---

### Recommandé avec les certificats wildcard Let's Encrypt

Si vous utilisez ce plugin avec `USE_LETS_ENCRYPT_WILDCARD=yes`, utilisez ce modèle :

```yaml
SERVER_NAME: "<root_domain> <any_app>.<root_domain>"
```

Le **domaine racine doit venir en premier**.

Exemple :

```yaml
SERVER_NAME: "example.com app.example.com"
USE_WILDCARD: "yes"
AUTO_LETS_ENCRYPT: "yes"
EMAIL_LETS_ENCRYPT: "admin@example.com"
LETS_ENCRYPT_CHALLENGE: "dns"
LETS_ENCRYPT_DNS_PROVIDER: "cloudflare"
LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "api_token YOUR_API_TOKEN"
USE_LETS_ENCRYPT_WILDCARD: "yes"
```

!!! tip "Pourquoi ce modèle est important"
    - **Seule la première entrée de `SERVER_NAME` devient wildcard**

    Si `example.com` vient en premier, le plugin émet `*.example.com`.

    Si `app.example.com` vient en premier, il émet `*.app.example.com`, ce qui correspond généralement au mauvais niveau de wildcard.

    - **La deuxième entrée aide Let's Encrypt à détecter le bon domaine de base**
      Avec seulement un domaine apex nu, la détection de certificat wildcard peut échouer sur certains domaines à suffixe public comme `example.co.uk`.

    - **Le deuxième nom d'hôte n'a pas besoin de backend réel**
      Utilisez n'importe quelle valeur stable comme `app.example.com` ou `www.example.com`.

#### Multisite avec Let's Encrypt wildcard

```yaml
MULTISITE: "yes"
SERVER_NAME: "example.com app.example.com"
example.com_USE_WILDCARD: "yes"
example.com_USE_LETS_ENCRYPT_WILDCARD: "yes"
example.com_LETS_ENCRYPT_CHALLENGE: "dns"
example.com_LETS_ENCRYPT_DNS_PROVIDER: "cloudflare"
example.com_LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "api_token YOUR_API_TOKEN"
```

---

### Conseils d'utilisation

* **Planifiez le TLS séparément**
  Le routage wildcard ne suffit pas pour HTTPS. Vous avez toujours besoin d'une couverture de certificat pour les sous-domaines.

* **Gardez l'ordre de `SERVER_NAME` stable**
  Réordonner les entrées change quel domaine devient la cible du wildcard.

* **Fonctionne bien avec `REVERSE_PROXY_HOST`**
  C'est utile lorsque de nombreux sous-domaines sont routés via un upstream partagé, comme un routeur de tenants.

* **Soyez prudent avec les services qui se chevauchent**
  NGINX privilégie toujours la correspondance `server_name` la plus spécifique.
