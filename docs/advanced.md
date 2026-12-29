# Advanced usages

Many real-world use case examples are available in the [examples](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/examples) folder of the GitHub repository.

We also provide numerous boilerplates, such as YAML files for various integrations and database types. These are available in the [misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) folder.

This section only focuses on advanced usages and security tuning, see the [features section](features.md) of the documentation to see all the available settings.

!!! tip "Testing"
    To perform quick tests when multisite mode is enabled (and if you don't have the proper DNS entries set up for the domains) you can use curl with the HTTP Host header of your choice :
    ```shell
    curl -H "Host: app1.example.com" http://ip-or-fqdn-of-server
    ```

    If you are using HTTPS, you will need to play with SNI :
    ```shell
    curl -H "Host: app1.example.com" --resolve example.com:443:ip-of-server https://example.com
    ```

## Behind load balancer or reverse proxy {#behind-load-balancer-or-reverse-proxy}

!!! info "Real IP"

    When BunkerWeb is itself behind a load balancer or a reverse proxy, you need to configure it so it can get the real IP address of the clients. **If you don't, the security features will block the IP address of the load balancer or reverse proxy instead of the client's one**.

BunkerWeb actually supports two methods to retrieve the real IP address of the client :

- Using the `PROXY protocol`
- Using a HTTP header like `X-Forwarded-For`

The following settings can be used :

- `USE_REAL_IP` : enable/disable real IP retrieval
- `USE_PROXY_PROTOCOL` : enable/disable PROXY protocol support.
- `REAL_IP_FROM` : list of trusted IP/network address allowed to send us the "real IP"
- `REAL_IP_HEADER` : the HTTP header containing the real IP or special value `proxy_protocol` when using PROXY protocol

You will find more settings about real IP in the [features section](features.md#real-ip) of the documentation.

=== "HTTP header"

    We will assume the following regarding the load balancers or reverse proxies (you will need to update the settings depending on your configuration) :

    - They use the `X-Forwarded-For` header to set the real IP
    - They have IPs in the `1.2.3.0/24` and `100.64.0.0/10` networks

    === "Web UI"

        Navigate to the **Global Settings** page, select the **Real IP** plugin and fill out the following settings :

        <figure markdown>![Real IP settings (header) using web UI](assets/img/advanced-proxy1.png){ align=center }<figcaption>Real IP settings (header) using web UI</figcaption></figure>

        Please note that it's recommended to restart BunkerWeb when you change settings related to real IP.

    === "Linux"

        You will need to add the settings to the `/etc/bunkerweb/variables.env` file :

        ```conf
        ...
        USE_REAL_IP=yes
        REAL_IP_FROM=1.2.3.0/24 100.64.0.0/16
        REAL_IP_HEADER=X-Forwarded-For
        ...
        ```

        Please note that it's recommended to issue a restart instead of reload when configuring settings related to real IP :

        ```shell
        sudo systemctl restart bunkerweb && \
        sudo systemctl restart bunkerweb-scheduler
        ```

    === "All-in-one"

        You will need to add the settings to the environment variables when running the All-in-one container :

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

        Please note that if your container is already created, you will need to delete it and recreate it so the new environment variables will be updated.

    === "Docker"

        You will need to add the settings to the environment variables of both the BunkerWeb and scheduler containers:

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

        Please note that if your container is already created, you will need to delete it and recreate it so the new environment variables will be updated.

    === "Docker autoconf"

        You will need to add the settings to the environment variables of both the BunkerWeb and scheduler containers:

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

        Please note that if your container is already created, you will need to delete it and recreate it so the new environment variables will be updated.

    === "Kubernetes"

        You will need to add the settings to the environment variables of both the BunkerWeb and scheduler pods.

        Here is the corresponding part of your `values.yaml` file that you can use :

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

        !!! warning "Deprecated"
            The Swarm integration is deprecated and will be removed in a future release. Please consider using the [Kubernetes integration](integrations.md#kubernetes) instead.

            **More information can be found in the [Swarm integration documentation](integrations.md#swarm).**

        You will need to add the settings to the environment variables of both the BunkerWeb and scheduler services:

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

        Please note that if your service is already created, you will need to delete it and recreate it so the new environment variables will be updated.

=== "Proxy protocol"

    !!! warning "Read carefully"

        Only use the PROXY protocol if you are sure that your load balancer or reverse proxy is sending it. **If you enable it and it's not used, you will get errors**.

    We will assume the following regarding the load balancers or reverse proxies (you will need to update the settings depending on your configuration) :

    - They use the `PROXY protocol` v1 or v2 to set the real IP
    - They have IPs in the `1.2.3.0/24` and `100.64.0.0/10` networks

    === "Web UI"

        Navigate to the **Global Settings** page, select the **Real IP** plugin and fill out the following settings :

        <figure markdown>![Real IP settings (PROXY protocol) using web UI](assets/img/advanced-proxy2.png){ align=center }<figcaption>Real IP settings (PROXY protocol) using web UI</figcaption></figure>

        Please note that it's recommended to restart BunkerWeb when you change settings related to real IP.

    === "Linux"

        You will need to add the settings to the `/etc/bunkerweb/variables.env` file :

        ```conf
        ...
        USE_REAL_IP=yes
        USE_PROXY_PROTOCOL=yes
        REAL_IP_FROM=1.2.3.0/24 100.64.0.0/16
        REAL_IP_HEADER=proxy_protocol
        ...
        ```

        Please note that it's recommended to issue a restart instead of reload when configuring settings related to proxy protocols :

        ```shell
        sudo systemctl restart bunkerweb && \
        sudo systemctl restart bunkerweb-scheduler
        ```

    === "All-in-one"

        You will need to add the settings to the environment variables when running the All-in-one container :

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

        Please note that if your container is already created, you will need to delete it and recreate it so the new environment variables will be updated.

    === "Docker"

        You will need to add the settings to the environment variables of both the BunkerWeb and scheduler containers:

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

        Please note that if your container is already created, you will need to delete it and recreate it so the new environment variables will be updated.

    === "Docker autoconf"

        You will need to add the settings to the environment variables of both the BunkerWeb and scheduler containers:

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

        Please note that if your container is already created, you will need to delete it and recreate it so the new environment variables will be updated.

    === "Kubernetes"

        You will need to add the settings to the environment variables of both the BunkerWeb and scheduler pods.

        Here is the corresponding part of your `values.yaml` file that you can use:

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

        !!! warning "Deprecated"
            The Swarm integration is deprecated and will be removed in a future release. Please consider using the [Kubernetes integration](integrations.md#kubernetes) instead.

            **More information can be found in the [Swarm integration documentation](integrations.md#swarm).**

        You will need to add the settings to the environment variables of both the BunkerWeb and scheduler services.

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

        Please note that if your service is already created, you will need to delete it and recreate it so the new environment variables will be updated.

## High Availability and Load Balancing

To ensure your applications remain available even if a server fails, you can deploy BunkerWeb in a **High Availability (HA)** cluster. This setup involves a **Manager** (Scheduler) that orchestrates configurations and multiple **Workers** (BunkerWeb instances) that handle the traffic.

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
      UI["Web Interface"]:::manager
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
  Worker1 -->|Shared cache| Redis
  WorkerN -->|Shared cache| Redis

  %% Workers -> App
  Worker1 -->|Legitimate traffic| App
  WorkerN -->|Legitimate traffic| App

  %% Client (right side) -> Load balancer -> Workers -> App
  Client -->|Request| LB
  LB -->|HTTP/TCP| Worker1
  LB -->|HTTP/TCP| WorkerN

  %% Admin -> UI
  UI --- Admin
  Admin -->|HTTP| UI
  linkStyle 15 stroke-width:0px;
```

!!! info "Understanding BunkerWeb APIs"
    BunkerWeb has two different API concepts:

    - An **internal API** that automatically connects managers and workers for orchestration. This is always enabled and does not require manual configuration.
    - An optional **API service** (`bunkerweb-api`) that exposes a public REST interface for automation tools (bwcli, CI/CD, etc.). This is disabled by default on Linux installations and is independent of the internal manager↔worker communications.

### Prerequisites

Before setting up a cluster, ensure you have:

- **2+ Linux hosts** with root/sudo access.
- **Network connectivity** between hosts (specifically on TCP port 5000 for the internal API).
- **Target Application** IP or hostname to protect.
- *(Optional)* **Load Balancer** (e.g., HAProxy) to distribute traffic among workers. Without one, you can use a floating IP managed by keepalived (see [Floating IP with keepalived](#6-floating-ip-with-keepalived-no-load-balancer)).

### 1. Install the Manager

The Manager is the brain of the cluster. It runs the Scheduler, Database, and optionally the Web UI.

!!! warning "Web UI Security"
    The Web UI listens on a specific port (default 7000) and should only be accessed by administrators. If you plan to expose the Web UI to the internet, we **strongly recommend** protecting it with a BunkerWeb instance in front of it.

=== "Linux"

    1. **Download and run the installer** on the manager host:

        ```bash
        # Download script and checksum
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

        # Verify checksum
        sha256sum -c install-bunkerweb.sh.sha256

        # Run installer
        chmod +x install-bunkerweb.sh
        sudo ./install-bunkerweb.sh
        ```

        !!! danger "Security Notice"
            Always verify the script integrity with the provided checksum before executing it.

    2. **Select Manager** at the installation-type prompt (use ↑/↓ then Enter), then follow the prompts:

        | Prompt                     | Action                                                                                                                                                           |
        | :------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------- |
        | **BunkerWeb instances**    | Optionally enter space-separated IPs of your worker nodes (e.g., `192.168.10.11 192.168.10.12`), or leave empty and add workers later.                           |
        | **Whitelist IP**           | Accept the detected IP, or enter a single local IPv4 address (e.g., `192.168.10.5`), to allow internal API access.                                               |
        | **DNS resolvers**          | Pick providers in the checklist: **DNS4EU** and **Cloudflare** are preselected, **Quad9**, **Google** and **Custom** are optional. Saved to `DNS_RESOLVERS`.    |
        | **HTTPS for internal API** | **Recommended:** choose **Yes** to auto-generate certificates for secure manager-worker communication.                                                           |
        | **Web UI service**         | Choose **Yes** to enable the web interface (highly recommended).                                                                                                 |
        | **Web UI admin user**      | Create an initial admin user when the wizard is disabled. Manager mode disables the wizard, so this is recommended unless you configure credentials another way. |
        | **Web UI HTTPS**           | Optionally generate a self-signed certificate for the Manager UI listener.                                                                                       |
        | **API service**            | Choose **No** unless you need the public REST API for external tools.                                                                                            |

        !!! note "Prompt UI"
            The installer uses the [gum](https://github.com/charmbracelet/gum) TUI. On first interactive run it downloads the official `gum` binary from the GitHub release (SHA256-pinned), runs it from a tempdir, and removes the tempdir on exit — no system package is installed. If gum cannot be fetched, it uses an existing `whiptail`; if neither is available, it falls back to plain text prompts. Use arrow keys + Enter to answer prompts. Pass `--no-tui` if you prefer plain text prompts.

    #### Secure and Expose the UI

    If you enabled the Web UI, keep it reachable only by administrators. The installer can create the initial admin user and prints any generated password at the end of the run. The Manager UI listens on `127.0.0.1:7000` by default; expose it through a reverse proxy or SSH tunnel, or change `LISTEN_ADDR` intentionally.

    === "Hosted on Manager"

        1. If you skipped admin creation during install, edit `/etc/bunkerweb/ui.env` to set strong credentials. Set `LISTEN_ADDR=0.0.0.0` only when you intentionally expose the UI directly:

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

        !!! warning "Use real credentials"
            Replace the placeholder username and password before starting the UI service in production.

        2. Restart the UI:

        ```bash
        sudo systemctl restart bunkerweb-ui
        ```

    === "External Host"

        For better isolation, install the UI on a separate node.

        1. Run the installer and select the **Web UI Only** installation type.
        2. Edit `/etc/bunkerweb/ui.env` to connect to the Manager's database:

            ```ini
            # Database configuration (must match your manager's database)
            DATABASE_URI=mariadb+pymysql://bunkerweb:changeme@db-host:3306/bunkerweb
            # For PostgreSQL: postgresql://bunkerweb:changeme@db-host:5432/bunkerweb
            # For MySQL: mysql+pymysql://bunkerweb:changeme@db-host:3306/bunkerweb

            # Redis configuration (if using Redis/Valkey for persistence)
            # If not provided, it is automatically taken from the database
            # REDIS_HOST=redis-host

            # Security credentials
            ADMIN_USERNAME=admin
            ADMIN_PASSWORD=changeme

            # Network settings
            LISTEN_ADDR=0.0.0.0
            # LISTEN_PORT=7000
            ```

        3. Restart the service:

            ```bash
            sudo systemctl restart bunkerweb-ui
            ```

        !!! tip "Firewall configuration"
            Ensure the UI host can reach the database and Redis ports. You may need to configure firewall rules on both the UI host and the database/Redis hosts.

=== "Docker"

    Create a `docker-compose.yml` file on the manager host:

    ```yaml title="docker-compose.yml"
    x-ui-env: &bw-ui-env
      # We anchor the environment variables to avoid duplication
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database

    services:
      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-ui-env
          BUNKERWEB_INSTANCES: "192.168.1.11 192.168.1.12" # Replace with your worker IPs
          API_WHITELIST_IP: "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16" # Allow local networks
          # API_LISTEN_HTTPS: "yes" # Recommended to enable HTTPS for internal API
          # API_TOKEN: "my_secure_token" # Optional: set a token for added security
          SERVER_NAME: ""
          MULTISITE: "yes"
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-db
          - bw-redis

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.6.21-rc1
        ports:
          - "7000:7000" # Expose the Web UI port
        environment:
          <<: *bw-ui-env
          ADMIN_USERNAME: "changeme"
          ADMIN_PASSWORD: "changeme" # Remember to set a stronger password for the admin user
          # TOTP_ENCRYPTION_KEYS: "changeme" # Optional: generated in the bw-ui-data volume when unset; a key must be 43 characters
        volumes:
          - bw-ui-data:/data # This is used to persist the UI secrets (Flask secret, TOTP encryption keys, Biscuit keys)
        restart: "unless-stopped"
        networks:
          - bw-db
          - bw-redis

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

    Start the manager stack:

    ```bash
    docker compose up -d
    ```

### 2. Install the Workers

Workers are the nodes that process incoming traffic.

=== "Linux"

    1. **Run the installer** on each worker node (same commands as Manager).
    2. **Select Option 3) Worker** and configure:

        | Prompt                     | Action                                                     |
        | :------------------------- | :--------------------------------------------------------- |
        | **Manager IP**             | Enter the IP of your Manager node (e.g., `192.168.10.10`). |
        | **HTTPS for internal API** | Must match the Manager's setting (`Y` or `N`).             |

    The worker will automatically register with the Manager.

=== "Docker"

    Create a `docker-compose.yml` file on each worker node:

    ```yaml title="docker-compose.yml"
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # For QUIC / HTTP3 support
          - "5000:5000/tcp" # Internal API port
        environment:
          API_WHITELIST_IP: "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
          # API_LISTEN_HTTPS: "yes" # Recommended to enable HTTPS for internal API (must match the Manager setting)
          # API_TOKEN: "my_secure_token" # Optional: set a token for added security (must match the Manager setting)
        restart: "unless-stopped"
    ```

    Start the worker:

    ```bash
    docker compose up -d
    ```

### 3. Manage Workers

You can add more workers later using the Web UI or CLI.

=== "Via the Web UI"

    1. **Go to the Instances tab**.
    2. **Click Add instance**.
    3. **Enter the worker's IP/Hostname** and save.

    <div class="grid grid-2" markdown style="display:grid; align-items:center;">
    <figure markdown style="display:flex; flex-direction:column; justify-content:center; align-items:center; height:100%;">
      ![BunkerWeb UI - Create Instance](assets/img/ui-ha-create-instance.webp){ width="100%" }
      <figcaption>BunkerWeb UI - Create Instance</figcaption>
    </figure>
    <figure markdown style="display:flex; flex-direction:column; justify-content:center; align-items:center; height:100%;">
      ![BunkerWeb UI - Create Instance Form](assets/img/ui-ha-create-instance-form.webp){ width="100%" }
      <figcaption>BunkerWeb UI - Create Instance Form</figcaption>
    </figure>
    </div>

=== "Via Configuration"

    === "Linux"

        1. **Edit** `/etc/bunkerweb/variables.env` on the Manager:

            ```bash
            BUNKERWEB_INSTANCES=192.168.10.11 192.168.10.12 192.168.10.13
            ```

        2. **Restart the Scheduler**:

            ```bash
            sudo systemctl restart bunkerweb-scheduler
            ```

    === "Docker"

        1. **Edit** the `docker-compose.yml` file on the Manager to update `BUNKERWEB_INSTANCES`.

        2. **Recreate the Scheduler container**:

            ```bash
            docker compose up -d bw-scheduler
            ```

### 4. Verify Setup

=== "Linux"

    1. **Check Status**: Log in to the Web UI (`http://<manager-ip>:7000`) and check the **Instances** tab. All workers should be **Up**.
    2. **Test Failover**: Stop BunkerWeb on one worker (`sudo systemctl stop bunkerweb`) and ensure traffic still flows.

=== "Docker"

    1. **Check Status**: Log in to the Web UI (`http://<manager-ip>:7000`) and check the **Instances** tab. All workers should be **Up**.
    2. **Test Failover**: Stop BunkerWeb on one worker (`docker compose stop bunkerweb`) and ensure traffic still flows.

### 5. Load Balancing

To distribute traffic across your workers, use a Load Balancer. We recommend using a Layer 4 (TCP) load balancer that supports the **PROXY protocol** to preserve client IP addresses.

=== "HAProxy - Layer 4 (TCP)"

    Here is a sample **HAProxy** configuration that passes traffic (TCP mode) while preserving client IPs via **PROXY protocol**.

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

=== "HAProxy - Layer 7 (HTTP)"

    Here is a sample **HAProxy** configuration for Layer 7 (HTTP) load balancing. It adds the `X-Forwarded-For` header so BunkerWeb can retrieve the client IP.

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

Reload HAProxy once the configuration is saved:

```bash
sudo systemctl restart haproxy
```

For more information, please refer to the [official HAProxy documentation](http://docs.haproxy.org/).

!!! tip "Configure Real IP"
    Don't forget to configure BunkerWeb to receive the real client IP (using PROXY protocol or X-Forwarded-For header).

    Please refer to the [Behind load balancer or reverse proxy](#behind-load-balancer-or-reverse-proxy) section to ensure you have the right client's IP address.

    Review `/var/log/bunkerweb/access.log` on each worker to confirm that requests arrive from the PROXY protocol network and that both workers share the load. Your BunkerWeb cluster is now ready to protect production workloads with high availability.

### 6. Floating IP with keepalived (no load balancer)

If you have no load balancer, you can run the workers in active/passive mode with [keepalived](https://www.keepalived.org/). A virtual IP (VIP) floats between the workers through VRRP, DNS points at the VIP, and only the worker holding the VIP serves traffic. This is an alternative to [section 5](#5-load-balancing): traffic is not shared between workers, but a failed worker is replaced within seconds.

The examples below use the VIP `192.168.10.100`, `worker01` (`192.168.10.11`, master) and `worker02` (`192.168.10.12`, backup).

**Install keepalived** on each worker:

```bash
# Debian / Ubuntu
sudo apt install keepalived
# RHEL / Fedora
sudo dnf install keepalived
```

**Health check.** The BunkerWeb healthcheck script, called with the `ok` argument, exits with `0` when the instance answers `ok` on `http://127.0.0.1:6000/healthz`. `ok` means NGINX is running and the instance has received its configuration, including while it applies a new configuration and still serves the previous one (1.6.16 and later). The script exits with `1` while the instance is still `loading` or when NGINX is stopped. Called without an argument, the script also accepts `loading`, so do not use that form here: a worker that has just booted would take the VIP and answer with the "Generating..." page.

=== "Linux"

    ```bash
    /usr/share/bunkerweb/helpers/healthcheck.sh ok
    ```

=== "Docker"

    ```bash
    /usr/bin/docker compose -f /path/to/docker-compose.yml exec -T bunkerweb /usr/share/bunkerweb/helpers/healthcheck.sh ok
    ```

**Configure keepalived.** Create `/etc/keepalived/keepalived.conf` on each worker. Adjust `interface` to your network interface (see `ip addr`), and use the same `virtual_router_id` and `auth_pass` on both workers. For the Docker tab, replace the `script` line with the `docker compose` command above (keepalived warns when the binary is not given with its full path).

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

The check has no `weight`, so two consecutive failures (about 4 seconds) put the node in the `FAULT` state and it releases the VIP. `script_user root` is required to run `docker compose exec`, and `enable_script_security` accepts the script because the BunkerWeb files are not writable by other users. The VRRP `auth_pass` is sent in clear text and only protects against misconfiguration, so keep the workers on a trusted network.

!!! note "BunkerWeb 1.6.15"
    On 1.6.15, `/healthz` answers `loading` on every reload for about 5 seconds on all workers at once. Use `fall 4` and `interval 2` instead of `fall 2`, so a reload does not put both workers in the `FAULT` state.

Start keepalived on both workers:

```bash
sudo systemctl enable --now keepalived
```

!!! info "Firewall"
    VRRP uses IP protocol `112` (not a TCP or UDP port). Allow it between the workers, along with ports `80` and `443` towards the clients.

!!! tip "Real IP"
    Clients connect straight to the VIP, so no PROXY protocol or `X-Forwarded-For` setup is needed. BunkerWeb sees the real client IP by default.

**Verify the failover:**

1. On `worker01`, run `ip addr show eth0`. The VIP `192.168.10.100` must be listed.
2. Stop BunkerWeb on `worker01`: `sudo systemctl stop bunkerweb` (Linux) or `docker compose stop bunkerweb` (Docker).
3. After a few seconds, the VIP disappears from `worker01` and appears on `worker02`. In our tests clients recovered in about 4 seconds when the container stopped, and in about 7 seconds when only the health check failed.
4. Start BunkerWeb again. `worker01` takes the VIP back only once its check passes, so it never serves while it is loading.
5. Follow the state changes with `sudo journalctl -u keepalived -f`.

### Caveats

- **Docker sidecar.** If keepalived runs in a container with `network_mode: "service:bunkerweb"`, it loses its network interface when the BunkerWeb container restarts and never gets the VIP back. Adding `depends_on: { bunkerweb: { condition: service_started, restart: true } }` to the keepalived service only covers restarts made through Compose (`docker compose restart` or `up`). It does not cover an automatic restart by the Docker restart policy (crash, out of memory) or a plain `docker restart`, so restart the keepalived container together with BunkerWeb in those cases, or run keepalived on the host as in the Docker tab above.
- **Manager down.** Workers that already have their configuration keep answering `ok` and keep the VIP. A worker that restarts while the manager is down stays `loading`, so it holds no VIP. If both restart, no worker is eligible and the service is down until the manager is back.
- **Configuration.** The manager pushes configuration to both workers whatever the VIP state, so the backup already serves the latest settings when it takes over.
- **Shared state.** Bans, counters and sessions live in each worker. A client banned on `worker01` is not banned on `worker02` after a failover. Enable Redis (`USE_REDIS=yes`, see the Redis/Valkey settings) with the same Redis for both workers to share bans and counters. Redis alone does not keep sessions valid across workers: `SESSIONS_SECRET` and `SESSIONS_NAME` default to `random`, generated per instance. Set identical, fixed values for both on the manager (they are global settings, pushed to both workers).
- **Let's Encrypt.** The HTTP challenge token is sent to every instance registered in the manager, so both workers can answer it.

## Using custom DNS resolution mechanisms

BunkerWeb's NGINX configuration can be customized to use different DNS resolvers depending on your needs. This can be particularly useful in various scenarios:

1. To respect entries in your local `/etc/hosts` file
2. When you need to use custom DNS servers for certain domains
3. To integrate with local DNS caching solutions

### Using systemd-resolved

Many modern Linux systems use `systemd-resolved` for DNS resolution. If you want BunkerWeb to respect the content of your `/etc/hosts` file and use the system's DNS resolution mechanism, you can configure it to use the local systemd-resolved DNS service.

To verify that systemd-resolved is running on your system, you can use:

```bash
systemctl status systemd-resolved
```

To enable systemd-resolved as your DNS resolver in BunkerWeb, set the `DNS_RESOLVERS` setting to `127.0.0.53`, which is the default listening address for systemd-resolved:

=== "Web UI"

    Navigate to the **Global Settings** page and set the DNS resolvers to `127.0.0.53`

    <figure markdown>![DNS resolvers setting using web UI](assets/img/advanced-dns-resolvers.png){ align=center }<figcaption>DNS resolvers setting using web UI</figcaption></figure>

=== "Linux"

    You will need to modify the `/etc/bunkerweb/variables.env` file:

    ```conf
    ...
    DNS_RESOLVERS=127.0.0.53
    ...
    ```

    After making this change, reload the Scheduler to apply the configuration:

    ```shell
    sudo systemctl reload bunkerweb-scheduler
    ```

### Using dnsmasq

[dnsmasq](http://www.thekelleys.org.uk/dnsmasq/doc.html) is a lightweight DNS, DHCP, and TFTP server that's commonly used for local DNS caching and customization. It's particularly useful when you need more control over your DNS resolution than systemd-resolved provides.

=== "Linux"

    First, install and configure dnsmasq on your Linux system:

    === "Debian/Ubuntu"

        ```bash
        # Install dnsmasq
        sudo apt-get update && sudo apt-get install dnsmasq

        # Configure dnsmasq to listen only on localhost
        echo "listen-address=127.0.0.1" | sudo tee -a /etc/dnsmasq.conf
        echo "bind-interfaces" | sudo tee -a /etc/dnsmasq.conf

        # Add custom DNS entries if needed
        echo "address=/custom.example.com/192.168.1.10" | sudo tee -a /etc/dnsmasq.conf

        # Restart dnsmasq
        sudo systemctl restart dnsmasq
        sudo systemctl enable dnsmasq
        ```

    === "RHEL/Fedora"

        ```bash
        # Install dnsmasq
        sudo dnf install dnsmasq

        # Configure dnsmasq to listen only on localhost
        echo "listen-address=127.0.0.1" | sudo tee -a /etc/dnsmasq.conf
        echo "bind-interfaces" | sudo tee -a /etc/dnsmasq.conf

        # Add custom DNS entries if needed
        echo "address=/custom.example.com/192.168.1.10" | sudo tee -a /etc/dnsmasq.conf

        # Restart dnsmasq
        sudo systemctl restart dnsmasq
        sudo systemctl enable dnsmasq
        ```

    Then configure BunkerWeb to use dnsmasq by setting `DNS_RESOLVERS` to `127.0.0.1`:

    === "Web UI"

        Navigate to the **Global Settings** page, select the **NGINX** plugin and set the DNS resolvers to `127.0.0.1`.

        <figure markdown>![DNS resolvers setting using web UI](assets/img/advanced-dns-resolvers2.png){ align=center }<figcaption>DNS resolvers setting using web UI</figcaption></figure>

    === "Linux"

        You will need to modify the `/etc/bunkerweb/variables.env` file:

        ```conf
        ...
        DNS_RESOLVERS=127.0.0.1
        ...
        ```

        After making this change, reload the Scheduler:

        ```shell
        sudo systemctl reload bunkerweb-scheduler
        ```

=== "All-in-one"

    When using the All-in-one container, run dnsmasq in a separate container and configure BunkerWeb to use it:

    ```bash
    # Create a custom network for DNS communication
    docker network create bw-dns

    # Run dnsmasq with Docker's embedded resolver (127.0.0.11) as upstream, so container names still resolve
    # DNS2 is emptied because the image sets a public resolver by default
    docker run -d \
        --name dnsmasq \
        --network bw-dns \
        -e DNS1="127.0.0.11" \
        -e DNS2="" \
        -e CACHE_SIZE="10000" \
        --cap-add=NET_ADMIN \
        --restart=always \
        dockurr/dnsmasq

    # Run BunkerWeb All-in-one with dnsmasq DNS resolver
    # Your application containers must join bw-dns too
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

    Add a dnsmasq service to your docker-compose file and configure BunkerWeb to use it:

    ```yaml
    services:
      dnsmasq:
        image: dockurr/dnsmasq
        container_name: dnsmasq
        environment:
          # Docker's embedded resolver as upstream, so container names still resolve
          DNS1: "127.0.0.11"
          # Emptied because the image sets a public resolver by default
          DNS2: ""
          CACHE_SIZE: "10000"
        cap_add:
          - NET_ADMIN
        restart: always
        networks:
          - bw-dns
          - bw-services # Needed to resolve the names of your applications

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
      # ...existing networks...
      bw-dns:
        name: bw-dns
    ```

!!! warning "Do not publish port 53"
    BunkerWeb reaches dnsmasq over the Docker network. Publishing port 53 on a public host creates an open resolver.

## Reverse DNS and DNS performance {#reverse-dns-performance}

Some access rules identify a client by the host name behind its address. Finding that name is a DNS query (a reverse, or PTR, lookup) that runs while the client's request waits. A slow or unreachable resolver therefore shows up as slow first requests.

### When BunkerWeb does a reverse lookup

| Feature   | Setting               | Default                               | Public addresses only           |
| --------- | --------------------- | ------------------------------------- | ------------------------------- |
| Whitelist | `WHITELIST_RDNS`      | A list of search engines and services | `WHITELIST_RDNS_GLOBAL` (`yes`) |
| Blacklist | `BLACKLIST_RDNS`      | `.shodan.io .censys.io`               | `BLACKLIST_RDNS_GLOBAL` (`yes`) |
| Greylist  | `GREYLIST_RDNS`       | Empty                                 | `GREYLIST_RDNS_GLOBAL` (`yes`)  |
| Antibot   | `ANTIBOT_IGNORE_RDNS` | Empty                                 | `ANTIBOT_RDNS_GLOBAL` (`yes`)   |

With the default settings, BunkerWeb looks up the name of each new public client address, because the whitelist and blacklist lists are not empty.

- A plugin sends no query for an address that matches its own IP list (`WHITELIST_IP`, `BLACKLIST_IP`, `GREYLIST_IP`, `ANTIBOT_IGNORE_IP`, or the matching `*_IP_URLS` for the first three). `BLACKLIST_IGNORE_IP` does not prevent the lookup.
- One answer serves all plugins and services of the instance for one hour, whatever the TTL of the record. Each service also remembers its verdict for an address for up to 24 hours.
- A reload empties these caches. With `USE_REDIS=yes`, the DNS answers stay in Redis and survive the reload.
- When the name ends with one of your suffixes, BunkerWeb also resolves that name to confirm that it points back to the client, which protects against forged PTR records. The blacklist deny list matches on the name alone.

### What it costs

BunkerWeb sends each query once and waits one second. A lookup that fails (timeout, `SERVFAIL`, `REFUSED`) is remembered for `DNS_FAILURE_CACHE_TIME` seconds (default `60`, from `1` to `3600`), so a longer time protects requests during an outage and delays recovery. Several simultaneous first requests from one address can each send the query. An address with no PTR record is a normal answer, cached for one hour like a name.

The DNSBL plugin, enabled by default, sends one query per list in `DNSBL_LIST` for each new public address, in addition to the reverse lookup.

### Find lookups in the logs

Failures appear at the default `LOG_LEVEL=notice` and name the resolver:

```text
error while doing reverse DNS query for 203.0.113.10 : failed to receive reply from UDP server 192.0.2.53:53: timeout
```

So do the decisions taken from a name:

```text
denied access from blacklist : IP is blacklisted (info : rDNS .shodan.io)
whitelist returned status 0 : IP is whitelisted (info : rDNS .googlebot.com)
```

With `LOG_LEVEL=info`, you also see the cache reads for `rdns_<address>`. To see every query with its answer time, turn on query logging in your resolver.

### Choose your resolvers

`DNS_RESOLVERS` (default `127.0.0.11`) is used by NGINX and by the security plugins.

- **A second address is not a fallback.** Each lookup of a security plugin picks one resolver from the list and does not try another one when it gets no answer. With one dead resolver out of two, expect about half of the lookups to time out.
- **All entries must give the same answers.** Do not mix a resolver that knows your internal names with a public one.
- **Allow TCP on port 53 too.** Large answers are retried over TCP.
- **Mind privacy.** Reverse and DNSBL lookups send your visitors' addresses to the resolver. The resolvers that the Linux installation configures are public ones.
- **Mind DNSBL providers.** Spamhaus refuses queries from several public resolvers, and the default `DNSBL_LIST` contains two Spamhaus zones. BunkerWeb does not treat a refusal as a listing and logs nothing, so these lists then block nothing. Test with `dig +short 2.0.0.127.zen.spamhaus.org @<resolver>`: a working resolver returns addresses starting with `127.0.0.`. See [Spamhaus return codes](https://www.spamhaus.org/resource-hub/dnsbl/using-our-public-mirrors-check-your-return-codes-now/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs).

### Run a caching resolver next to BunkerWeb

A caching resolver does not speed up the first lookup of an address. It helps when the same question comes back: after a reload, after the one hour of BunkerWeb's own cache, or from a second instance.

- **Docker and All-in-one:** follow [Using dnsmasq](#using-dnsmasq). Its examples keep Docker's embedded resolver as upstream.
- **Linux:** follow [Using dnsmasq](#using-dnsmasq), then add `cache-size=10000` to `/etc/dnsmasq.conf` (the default is 150 entries) and restart dnsmasq.
- **Kubernetes:** keep `DNS_RESOLVERS` on the cluster DNS Service. [NodeLocal DNSCache](https://kubernetes.io/docs/tasks/administer-cluster/nodelocaldns/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) adds a cache on each node, and its page says when clients must use the node-local address instead. Its stock manifest keeps reverse answers for 30 seconds at most.

### Use IP lists instead of names

Several crawler operators publish their address ranges as JSON. The scheduler downloads these files through the `*_IP_URLS` settings, and matching an address needs no DNS query.

| Operator        | Published ranges                                                                                                                                                                                                                                                                                                                                                                                                                | Replaces suffix                         |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------- |
| Google crawlers | [common-crawlers.json](https://developers.google.com/static/crawling/ipranges/common-crawlers.json), [special-crawlers.json](https://developers.google.com/static/crawling/ipranges/special-crawlers.json) ([how to verify](https://developers.google.com/crawling/docs/crawlers-fetchers/verify-google-requests?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs))                                          | `.googlebot.com`, part of `.google.com` |
| Bing            | [bingbot.json](https://www.bing.com/toolbox/bingbot.json) (IPv4)                                                                                                                                                                                                                                                                                                                                                                | `.search.msn.com`                       |
| Yahoo           | [common-crawlers.json](https://s.yimg.com/bo/crawling/ipranges/common-crawlers.json) (IPv4)                                                                                                                                                                                                                                                                                                                                     | `.crawl.yahoo.net`                      |
| OpenAI          | [gptbot.json](https://openai.com/gptbot.json), [searchbot.json](https://openai.com/searchbot.json), [chatgpt-user.json](https://openai.com/chatgpt-user.json) (IPv4)                                                                                                                                                                                                                                                            | None                                    |
| Anthropic       | [bots.json](https://claude.com/crawling/bots.json) (IPv4)                                                                                                                                                                                                                                                                                                                                                                       | None                                    |
| Perplexity      | [perplexitybot.json](https://www.perplexity.ai/perplexitybot.json), [perplexity-user.json](https://www.perplexity.ai/perplexity-user.json) (IPv4)                                                                                                                                                                                                                                                                               | None                                    |

The `#ipv4Prefix&ipv6Prefix` fragment keeps only the values under these two keys:

```conf
WHITELIST_IP_URLS=https://developers.google.com/static/crawling/ipranges/common-crawlers.json#ipv4Prefix&ipv6Prefix https://developers.google.com/static/crawling/ipranges/special-crawlers.json#ipv4Prefix&ipv6Prefix https://www.bing.com/toolbox/bingbot.json#ipv4Prefix&ipv6Prefix https://s.yimg.com/bo/crawling/ipranges/common-crawlers.json#ipv4Prefix&ipv6Prefix
WHITELIST_URLS_REFRESH_INTERVAL=24h
```

!!! warning "A whitelisted address skips the security checks"
    Add only the ranges of clients you want to let through without any check. Do not add Google's `goog.json` or user-triggered fetcher files: they cover far more than the crawlers.

For Censys, its [published autonomous systems](https://docs.censys.com/docs/opt-out-of-data-collection?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) replace the name with no DNS query: `BLACKLIST_ASN=398324 398705 398722`. For Shodan there are no ranges to give here, so blocking it relies on `.shodan.io`.

IP lists alone do not stop the lookups: an address that is in no list is still looked up while the reverse DNS list of the plugin is not empty.

### Turn reverse DNS off

If lookups cost more than the rules bring you, empty the lists on every service: one non-empty list is enough to send the query.

```conf
WHITELIST_RDNS=
BLACKLIST_RDNS=
```

Also leave `GREYLIST_RDNS`, `ANTIBOT_IGNORE_RDNS` and the `*_RDNS_URLS` settings empty. You lose:

- the automatic whitelisting of the default search engines and services. They are not blocked, but they now go through your security checks like any client. Google, Bing and Yahoo can be restored with the IP lists above, and `WHITELIST_ASN` keeps its default entry;
- the blocking of Shodan by name, and of Censys unless you set `BLACKLIST_ASN`.

## Custom configurations {#custom-configurations}

To customize and add custom configurations to BunkerWeb, you can take advantage of its NGINX foundation. Custom NGINX configurations can be added in different NGINX contexts, including configurations for the ModSecurity Web Application Firewall (WAF), which is a core component of BunkerWeb. More details about ModSecurity configurations can be found [here](features.md#custom-configurations).

Here are the available types of custom configurations:

- **http**: Configurations at the HTTP level of NGINX.
- **server-http**: Configurations at the HTTP/Server level of NGINX.
- **default-server-http**: Configurations at the Server level of NGINX, specifically for the "default server" when the supplied client name doesn't match any server name in `SERVER_NAME`.
- **modsec-crs**: Configurations applied before the OWASP Core Rule Set is loaded.
- **modsec**: Configurations applied after the OWASP Core Rule Set is loaded, or used when the Core Rule Set is not loaded.
- **crs-plugins-before**: Configurations for the CRS plugins, applied before the CRS plugins are loaded.
- **crs-plugins-after**: Configurations for the CRS plugins, applied after the CRS plugins are loaded.
- **stream**: Configurations at the Stream level of NGINX.
- **server-stream**: Configurations at the Stream/Server level of NGINX.

Custom configurations can be applied globally or specifically for a particular server, depending on the applicable context and whether the [multisite mode](features.md#multisite-mode) is enabled.

The method for applying custom configurations depends on the integration being used. However, the underlying process involves adding files with the `.conf` suffix to specific folders. To apply a custom configuration for a specific server, the file should be placed in a subfolder named after the primary server name.

Some integrations provide more convenient ways to apply configurations, such as using [Configs](https://docs.docker.com/engine/swarm/configs/) in Docker Swarm or [ConfigMap](https://kubernetes.io/docs/concepts/configuration/configmap/) in Kubernetes. These options offer simpler approaches for managing and applying configurations.

!!! info "Manual files and the `.bw-managed` marker"
    The scheduler stores the `.conf` files it finds in the manual source folder (`/etc/bunkerweb/configs`) in the database and creates a hidden `.bw-managed` marker file in that folder. Keep the marker with the folder or volume:

    - With the marker, a complete scan that finds no `.conf` file deletes the last manual custom configuration from the database, so removing the last file by hand works.
    - Without the marker, an empty or missing folder is not read as a deletion: the scheduler restores the files from the database.
    - A scan that fails or cannot read part of the folder changes nothing: the files and the database rows stay as they are.

    When `USE_MODSECURITY_GLOBAL_CRS=yes`, `modsec-crs`, `crs-plugins-before` and `crs-plugins-after` files in a service subfolder are not loaded. The scheduler keeps them on disk and in the database, inactive, and loads them again when you turn global CRS off.

!!! info "Your anomaly thresholds win over the security level templates"
    The `low`, `medium` and `high` templates replace the Core Rule Set default only. An anomaly score threshold, or with `high` a detection paranoia level, that you set in a `modsec-crs`, `modsec` or `crs-plugins-*` custom configuration or through a CRS plugin wins. The inbound and outbound thresholds are independent: the one you leave unset keeps the template's value.

    One case cannot be told apart from "not set": a `modsec` configuration loaded before the template's own (a global one, or a service one whose name sorts before `anomaly_score`), or without global CRS a `crs-plugins-after` one, that sets exactly the CRS default, so an inbound threshold of 5, an outbound threshold of 4 or a detection paranoia level of 1. The template still replaces it. Set such a value in a `modsec-crs` configuration, or in a service `modsec` configuration named `anomaly_score`, which replaces the template's own file.

    The rule IDs of the `low`, `medium` and `high` templates changed: 900110 and 900001 became 9803000 to 9803003 (`low`: 9803000 and 9803001, `high`: 9803002 and 9803003, `medium` has no rule left). An existing `SecRuleRemoveById` must name the new IDs.

=== "Web UI"

    Navigate to the **Configs** page, click on **Create new custom config**, you can then choose if it's a global one or specific to a service, the configuration type and the configuration name :

    <figure markdown>![Custom configurations using web UI](assets/img/advanced-config.png){ align=center }<figcaption>Custom configurations using web UI</figcaption></figure>

    Don't forget to click on the `💾 Save` button.

=== "Linux"

    When using the [Linux integration](integrations.md#linux), custom configurations must be written to the `/etc/bunkerweb/configs` folder.

    Here is an example for server-http/hello-world.conf :

    ```nginx
    location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }
    ```

    Because BunkerWeb runs as an unprivileged user (nginx:nginx), you will need to edit the permissions :

    ```shell
    chown -R root:nginx /etc/bunkerweb/configs && \
    chmod -R 770 /etc/bunkerweb/configs
    ```

    Now let's check the status of the Scheduler :

    ```shell
    systemctl status bunkerweb-scheduler
    ```

    If they are already running, we can reload it :

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

    Otherwise, we will need to start it :

    ```shell
    systemctl start bunkerweb-scheduler
    ```

    !!! info "Reload re-reads the folder"
        A reload re-reads `/etc/bunkerweb/configs`: files created, modified or deleted there are applied and saved to the database. A configuration owned by the web UI or the API keeps its owner, only its content is refreshed from the file.

    **Where NGINX includes each type from**

    NGINX includes the files directly from the subfolders of `/etc/bunkerweb/configs`; BunkerWeb does not copy them under `/etc/nginx`. The scheduler writes configurations created in the web UI or the API to the same folders. In multisite mode, a file that applies to one service goes in a further subfolder named after the first name in that service's `SERVER_NAME`, for example `server-http/www.example.com/hello-world.conf`.

    | Type                  | Folder in `/etc/bunkerweb/configs` | Included in                                                                           | Service subfolder |
    | --------------------- | ---------------------------------- | ------------------------------------------------------------------------------------- | ----------------- |
    | `http`                | `http/`                            | `http` block of `nginx.conf`, after the core and plugin configurations                | No                |
    | `stream`              | `stream/`                          | `stream` block of `nginx.conf`, after the core and plugin configurations              | No                |
    | `default-server-http` | `default-server-http/`             | default server (`default-server-http.conf`), after the core and plugin configurations | No                |
    | `server-http`         | `server-http/`                     | each HTTP `server` block (`server.conf`)                                              | Yes               |
    | `server-stream`       | `server-stream/`                   | each stream `server` block (`server-stream.conf`)                                     | Yes               |
    | `modsec`              | `modsec/`                          | ModSecurity rules, after the Core Rule Set                                            | Yes               |
    | `modsec-crs`          | `modsec-crs/`                      | ModSecurity rules, before the Core Rule Set rules                                     | Yes, see the note |
    | `crs-plugins-before`  | `crs-plugins-before/`              | ModSecurity rules, before the CRS plugins                                             | Yes, see the note |
    | `crs-plugins-after`   | `crs-plugins-after/`               | ModSecurity rules, after the CRS plugins                                              | Yes, see the note |

    `modsec-crs` is only read when `USE_MODSECURITY_CRS=yes`. `crs-plugins-before` and `crs-plugins-after` also need `USE_MODSECURITY_CRS_PLUGINS=yes` and a Core Rule Set version other than 3. When `USE_MODSECURITY_GLOBAL_CRS=yes`, these three types are loaded once for all services: only the top-level folder is read and a service subfolder is ignored. `modsec` keeps its service subfolder.

    **Check that a file is live**

    Use `nginx -T` to check whether NGINX includes your file from disk and the include paths are correct. It tests and prints the current configuration files on disk, not the configuration loaded by the running workers. NGINX marks each included file with a `# configuration file <path>:` line:

    ```shell
    sudo nginx -T 2>&1 | grep -A 3 "configuration file /etc/bunkerweb/configs/server-http/hello-world.conf"
    ```

    If nothing is printed, check the folder, the `.conf` suffix and the permissions, then reload the scheduler again.

    To confirm the file is applied, check that the scheduler log (`journalctl -u bunkerweb-scheduler`) reports a successful reload and the web UI does not report a partial application. Then send a request that exercises the configuration and check the expected result. For the `/hello` example above, replace `www.example.com` with your service name and verify that the response body is `world`:

    ```shell
    curl -i http://www.example.com/hello
    ```

    !!! warning "A rejected configuration keeps the previous one"
        Each `upstream` name must be unique across all custom configurations. Two `upstream` blocks with the same name make NGINX refuse the new configuration, and the reload fails. The instances that reject it keep running the last working configuration, and the web UI shows that the changes were applied to some instances only (or to none). The scheduler logs (`journalctl -u bunkerweb-scheduler`) tell you why.

=== "All-in-one"

    When using the [All-in-one image](integrations.md#all-in-one-aio-image), you have two choices for adding custom configurations:

    - Using specific settings `*_CUSTOM_CONF_*` as environment variables when running the container (recommended).
    - Writing `.conf` files to the `/data/configs/` directory within the volume mounted to `/data`.

    **Using settings (Environment Variables)**

    The settings to use must follow the pattern `<SITE>_CUSTOM_CONF_<TYPE>_<NAME>`:

    - `<SITE>` : Optional primary server name if multisite mode is enabled and the config must be applied to a specific service.
    - `<TYPE>` : The type of config, accepted values are `HTTP`, `DEFAULT_SERVER_HTTP`, `SERVER_HTTP`, `MODSEC`, `MODSEC_CRS`, `CRS_PLUGINS_BEFORE`, `CRS_PLUGINS_AFTER`, `STREAM` and `SERVER_STREAM`.
    - `<NAME>` : The name of config without the `.conf` suffix.

    Here is a dummy example when running the All-in-one container:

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

    Please note that if your container is already created, you will need to delete it and recreate it for the new environment variables to be applied.

    **Using files**

    The first thing to do is to create the folders :

    ```shell
    mkdir -p ./bw-data/configs/server-http
    ```

    You can now write your configurations :

    ```nginx
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" > ./bw-data/configs/server-http/hello-world.conf
    ```

    Because the scheduler runs as an unprivileged user with UID and GID 101, you will need to edit the permissions :

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    When starting the scheduler container, you will need to mount the folder on /data :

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

    When using the [Docker integration](integrations.md#docker), you have two choices for the addition of custom configurations :

    - Using specific settings `*_CUSTOM_CONF_*` as environment variables (recommended)
    - Writing .conf files to the volume mounted on /data of the scheduler

    **Using settings**

    The settings to use must follow the pattern `<SITE>_CUSTOM_CONF_<TYPE>_<NAME>` :

    - `<SITE>` : optional primary server name if multisite mode is enabled and the config must be applied to a specific service
    - `<TYPE>` : the type of config, accepted values are `HTTP`, `DEFAULT_SERVER_HTTP`, `SERVER_HTTP`, `MODSEC`, `MODSEC_CRS`, `CRS_PLUGINS_BEFORE`, `CRS_PLUGINS_AFTER`, `STREAM` and `SERVER_STREAM`
    - `<NAME>` : the name of config without the .conf suffix

    Here is a dummy example using a docker-compose file :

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

    **Using files**

    The first thing to do is to create the folders :

    ```shell
    mkdir -p ./bw-data/configs/server-http
    ```

    You can now write your configurations :

    ```nginx
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" > ./bw-data/configs/server-http/hello-world.conf
    ```

    Because the scheduler runs as an unprivileged user with UID and GID 101, you will need to edit the permissions :

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    When starting the scheduler container, you will need to mount the folder on /data :

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      volumes:
        - ./bw-data:/data
      ...
    ```

=== "Docker autoconf"

    When using the [Docker autoconf integration](integrations.md#docker-autoconf), you have two choices for adding custom configurations :

    - Using specific settings `*_CUSTOM_CONF_*` as labels (easiest)
    - Writing .conf files to the volume mounted on /data of the scheduler

    **Using labels**

    !!! warning "Limitations using labels"
        When using labels with the Docker autoconf integration, you can only apply custom configurations for the corresponding web service. Applying **http**, **default-server-http**, **stream** or any global settings (like **server-http** or **server-stream** for all services) is not possible : you will need to mount files for that purpose.

    The labels to use must follow the pattern `bunkerweb.CUSTOM_CONF_<TYPE>_<NAME>` :

    - `<TYPE>` : the type of config, accepted values are `SERVER_HTTP`, `MODSEC`, `MODSEC_CRS`, `CRS_PLUGINS_BEFORE`, `CRS_PLUGINS_AFTER` and `SERVER_STREAM`
    - `<NAME>` : the name of config without the .conf suffix

    Here is a dummy example using a docker-compose file :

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

    **Using files**

    The first thing to do is to create the folders :

    ```shell
    mkdir -p ./bw-data/configs/server-http
    ```

    You can now write your configurations :

    ```nginx
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" > ./bw-data/configs/server-http/hello-world.conf
    ```

    Because the scheduler runs as an unprivileged user with UID and GID 101, you will need to edit the permissions :

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    When starting the scheduler container, you will need to mount the folder on /data :

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      volumes:
        - ./bw-data:/data
      ...
    ```

=== "Kubernetes"

    When using the [Kubernetes integration](integrations.md#kubernetes),
    custom configurations are managed using [ConfigMap](https://kubernetes.io/docs/concepts/configuration/configmap/).

    You do not need to mount the ConfigMap inside a Pod (for example as an environment variable or volume).
    The autoconf Pod watches ConfigMap events and updates the custom configuration whenever a change is detected.

    Annotate each ConfigMap you want the ingress controller to manage:

    - `bunkerweb.io/CONFIG_TYPE`: Required. Choose one of the supported custom configuration types (`http`, `server-http`,
      `default-server-http`, `modsec`, `modsec-crs`, `crs-plugins-before`, `crs-plugins-after`, `stream`, `server-stream`, or `settings`).
    - `bunkerweb.io/CONFIG_SITE`: Optional. Set to the primary server name (as exposed through your `Ingress`) to scope the configuration to that service;
      omit it to apply the config globally.

    Here is the example :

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

    !!! info "How reconciliation works"
        - The ingress controller continuously watches annotated ConfigMaps.
        - If the `NAMESPACES` environment variable is set, only ConfigMaps from those namespaces are considered.
        - Creating or updating a managed ConfigMap triggers an immediate configuration reload.
        - Deleting the ConfigMap—or removing the `bunkerweb.io/CONFIG_TYPE` annotation—removes the associated custom configuration.
        - If you set `bunkerweb.io/CONFIG_SITE`, the referenced service must already exist; otherwise, the ConfigMap is ignored until the service appears.

    !!! tip "Custom Extra Config"
        Since version `1.6.0`, you can add or override settings by annotating a ConfigMap with `bunkerweb.io/CONFIG_TYPE=settings`.
        The autoconf ingress controller reads each entry under `data` and applies it like an environment variable:

        - Without `bunkerweb.io/CONFIG_SITE`, all keys are applied globally.
        - When `bunkerweb.io/CONFIG_SITE` is set, the controller automatically prefixes each key with `<server-name>_` (every `/` replaced by `_`) if the key is not already scoped. Add the prefix yourself if you need to mix global and site-specific keys in the same ConfigMap.
        - Invalid setting names or values are skipped and a warning is logged by the autoconf controller.

        Here is an example :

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

    !!! warning "Deprecated"
        The Swarm integration is deprecated and will be removed in a future release. Please consider using the [Kubernetes integration](integrations.md#kubernetes) instead.

        **More information can be found in the [Swarm integration documentation](integrations.md#swarm).**

    When using the [Swarm integration](integrations.md#swarm), custom configurations are managed using [Docker Configs](https://docs.docker.com/engine/swarm/configs/).

    To keep it simple, you don't even need to attach the Config to a service : the autoconf service is listening for Config events and will update the custom configurations when needed.

    When creating a Config, you will need to add special labels :

    * **bunkerweb.CONFIG_TYPE** : must be set to a valid custom configuration type (http, server-http, default-server-http, modsec, modsec-crs, crs-plugins-before, crs-plugins-after, stream, server-stream or settings)
    * **bunkerweb.CONFIG_SITE** : set to a server name to apply configuration to that specific server (optional, will be applied globally if unset)

    Here is the example :

    ```nginx
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" | docker config create -l bunkerweb.CONFIG_TYPE=server-http my-config -
    ```

    There is no update mechanism : the alternative is to remove an existing config using `docker config rm` and then recreate it.

### ModSecurity rule IDs {#modsecurity-rule-ids}

Every ModSecurity rule has a numeric ID, and ModSecurity refuses to load two `SecRule` directives with the same ID: the reload stops with `Rule id: N is duplicated`. It does not check the ID of a `SecAction`. BunkerWeb, the OWASP Core Rule Set (CRS), the CRS plugins and your own rules share one ID space, so each owner has a reserved range.

**Ranges reserved by others**

| Range               | Owner                                                                      |
| ------------------- | -------------------------------------------------------------------------- |
| 1-99,999            | Local use only. Never use this range for rules you distribute to others    |
| 900,000-999,999     | OWASP CRS                                                                  |
| 1,000,000-1,009,999 | Red Hat                                                                    |
| 1,010,000-1,999,999 | Kemp                                                                       |
| 2,000,000-2,999,999 | Trustwave SpiderLabs                                                       |
| 9,500,000-9,999,999 | CRS plugins, in blocks of 1,000 IDs. The incubator has 9,900,000-9,999,999 |

Sources: the [`id` action in the ModSecurity reference manual](https://modsecurity.org/docs/3-reference-manual/3-5-actions/), the [CRS plugin registry](https://github.com/coreruleset/plugin-registry) and the [CRS template plugin](https://github.com/coreruleset/template-plugin).

**BunkerWeb range: 9,800,000-9,899,999**

BunkerWeb ships its own rules in the 9,800,000-9,899,999 part of the CRS plugin range, which no registered plugin uses. The BunkerWeb core comes first, then the PRO plugins, the external plugins and the community templates:

| Range               | Used by                                                                                       |
| ------------------- | --------------------------------------------------------------------------------------------- |
| 9,800,000-9,809,999 | BunkerWeb OSS core                                                                            |
| 9,810,000-9,839,999 | BunkerWeb PRO plugins                                                                         |
| 9,840,000-9,849,999 | External plugins ([bunkerweb-plugins](https://github.com/bunkerity/bunkerweb-plugins))        |
| 9,850,000-9,899,999 | Community templates ([bunkerweb-templates](https://github.com/bunkerity/bunkerweb-templates)) |

Each component has one block of 1,000 IDs. Inside a block, `000`-`099` is for initialization rules, `100`-`499` for request rules and `500`-`999` for response rules. New blocks are taken in order. Allocated blocks:

| Block          | Component                                     | Kind               |
| -------------- | --------------------------------------------- | ------------------ |
| 9,800,000      | `modsecurity`                                 | OSS core           |
| 9,801,000      | `antibot`                                     | OSS core           |
| 9,802,000      | `ui`                                          | OSS core           |
| 9,803,000      | `templates` (built-in templates)              | OSS core           |
| 9,810,000      | `custom_pages`                                | PRO plugin         |
| 9,811,000      | `saml`                                        | PRO plugin         |
| 9,840,000      | `coraza`                                      | External plugin    |
| From 9,850,000 | One block per template, in alphabetical order | Community template |

The [bunkerweb-templates](https://github.com/bunkerity/bunkerweb-templates) project assigns the template blocks.

**What to do in your configurations**

- Give your own rules an ID from 1 to 99,999 that no other custom configuration of yours uses. BunkerWeb ships no rule in that range.
- Write runtime exclusions (`ctl:ruleRemoveById`, `ctl:ruleRemoveByTag`, `ctl:ruleRemoveTargetById` and the like) in a `modsec-crs` custom configuration, which is loaded before the CRS, with `phase:1,pass,t:none,nolog`. A runtime exclusion must run no later than the rule it targets.
- Write startup exclusions (`SecRuleRemoveById`, `SecRuleRemoveByTag`, `SecRuleUpdateTargetById` and `SecRuleUpdateTargetByTag`) in a `modsec` custom configuration, which is loaded after the CRS.
- Do not set again what BunkerWeb already sets: the allowed methods (rule `9800400`, use `ALLOWED_METHODS`) and, with HTTP/3 on CRS version 3, the allowed HTTP versions (rule `900230`). Both are `SecAction`, so a second rule with the same ID raises no error, and BunkerWeb's value wins over your `modsec-crs` one.

**IDs changed in 1.6.18**

Earlier versions used IDs from ranges owned by others. If one of your configurations refers to an old ID, for example `SecRuleRemoveById 200002`, replace it with the new one:

| Old ID                                      | New ID                                      |
| ------------------------------------------- | ------------------------------------------- |
| 1000                                        | 9800000                                     |
| 200000, 200001                              | 9800010, 9800011                            |
| 1007783                                     | 9800100                                     |
| 200002 - 200006                             | 9800200 - 9800204                           |
| 1010                                        | 9801500                                     |
| 1007770 - 1007782                           | 9802100 - 9802112                           |
| 2007771, 2007772, 2007773, 2007775, 2007778 | 9803100, 9803101, 9803102, 9803103, 9803104 |

## Running many services in production {#running-many-services-in-production}

### Global CRS

!!! warning "CRS plugins"
    When the CRS is loaded globally, **CRS plugins are not supported**. If you need to use them, you will need to load the CRS per service.

If you use BunkerWeb in production with a large number of services, and you enable the **ModSecurity feature globally** with CRS rules, the time required to load BunkerWeb configurations may become too long, potentially resulting in a timeout.

The workaround is to load the CRS rules globally rather than per service. This behavior is not enabled by default for backward compatibility reasons and because it has a drawback: if you enable global CRS rule loading, **it will no longer be possible to define modsec-crs rules** (executed before the CRS rules) on a per-service basis. However, this limitation can be bypassed by writing global `modsec-crs` exclusion rules like this:

```
SecRule REQUEST_FILENAME "@rx ^/somewhere$" "nolog,phase:4,allow,id:100,chain"
SecRule REQUEST_HEADERS:Host "@rx ^app1\.example\.com$" "nolog"
```

You can enable the global CRS loading by setting `USE_MODSECURITY_GLOBAL_CRS` to `yes`.

### Adjust max_allowed_packet for MariaDB/MySQL

It appears that the default value for the `max_allowed_packet` parameter in MariaDB and MySQL database servers is not sufficient when using BunkerWeb with a large number of services.

If you encounter errors like this, especially on the scheduler:

```
[Warning] Aborted connection 5 to db: 'db' user: 'bunkerweb' host: '172.20.0.4' (Got a packet bigger than 'max_allowed_packet' bytes)
```

You will need to increase the `max_allowed_packet` on your database server.

The recommended value is `67108864` bytes (64 MiB). When the database runs in a container, set it through the `command:` directive:

```yaml
bw-db:
    image: mariadb:11
    command: --max-allowed-packet=67108864
    ...
```

For a locally installed or external database, add the setting to the server configuration instead (for example, a dedicated file under `/etc/mysql/mariadb.conf.d/` or `/etc/my.cnf.d/`):

```ini
[mysqld]
max_allowed_packet = 64M
```

## Persistence of bans and reports {#persistence-of-bans-and-reports}

By default, BunkerWeb stores bans and reports in a local Lua datastore. While simple and efficient, this setup means that data is lost when the instance is restarted. To ensure that bans and reports persist across restarts, you can configure BunkerWeb to use a remote [Redis](https://redis.io/) or [Valkey](https://valkey.io/) server.

**Why Use Redis/Valkey?**

Redis and Valkey are powerful, in-memory data stores commonly used as databases, caches, and message brokers. They are highly scalable and support a variety of data structures, including:

- **Strings**: Basic key-value pairs.
- **Hashes**: Field-value pairs within a single key.
- **Lists**: Ordered collections of strings.
- **Sets**: Unordered collections of unique strings.
- **Sorted Sets**: Ordered collections with scores.

By leveraging Redis or Valkey, BunkerWeb can persistently store bans, reports, and cache data, ensuring durability and scalability.

**Enabling Redis/Valkey Support**

To enable Redis or Valkey support, configure the following settings in your BunkerWeb configuration file:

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

- **`USE_REDIS`**: Set to `yes` to enable Redis/Valkey integration.
- **`REDIS_HOST`**: Specify the hostname or IP address of the Redis/Valkey server.
- **`REDIS_PORT`**: Specify the port number for the Redis/Valkey server. Defaults to `6379`.
- **`REDIS_DATABASE`**: Specify the Redis/Valkey database number to use. Defaults to `0`.

If you require more advanced settings, such as authentication, SSL/TLS support, or Sentinel mode, refer to the [Redis plugin settings documentation](features.md#redis) for detailed guidance.

### Export bans as JSON

Run `bwcli bans --json` to print one JSON object to standard output, grouped by instance, with a `redis` entry when Redis bans are collected. Each source contains an array of ban records, sorted by `date`. Records retain the fields returned by the source, such as `ip`, `country`, `date`, `exp`, `permanent`, `reason`, `service`, `ban_scope`, and `kind`. The command exits with status 0 on success. On failure, it exits non-zero and writes an error to standard error. Without `--json`, `bwcli bans` keeps its formatted output.

## Protect UDP/TCP applications

!!! example "Experimental feature"

	  This feature is not production-ready. Feel free to test it and report us any bug using [issues](https://github.com/bunkerity/bunkerweb/issues) in the GitHub repository.

BunkerWeb offers the capability to function as a **generic UDP/TCP reverse proxy**, allowing you to protect any network-based applications operating at least on layer 4 of the OSI model. Instead of utilizing the "classical" HTTP module, BunkerWeb leverages the [stream module](https://nginx.org/en/docs/stream/ngx_stream_core_module.html) of NGINX.

It's important to note that **not all settings and security features are available when using the stream module**. Additional information on this can be found in the [features](features.md) sections of the documentation.

Configuring a basic reverse proxy is quite similar to the HTTP setup, as it involves using the same settings: `USE_REVERSE_PROXY=yes` and `REVERSE_PROXY_HOST=myapp:9000`. Even when BunkerWeb is positioned behind a Load Balancer, the settings remain the same (with **PROXY protocol** being the supported option due to evident reasons).

On top of that, the following specific settings are used :

- `SERVER_TYPE=stream` : activate `stream` mode (generic UDP/TCP) instead of `http` one (which is the default)
- `LISTEN_STREAM_PORT=4242` : the listening "plain" (without SSL/TLS) port that BunkerWeb will listen on
- `LISTEN_STREAM_PORT_SSL=4343` : the listening "ssl/tls" port that BunkerWeb will listen on
- `USE_UDP=no` : listen for and forward UDP packets instead of TCP

For complete list of settings regarding `stream` mode, please refer to the [features](features.md) section of the documentation.

!!! tip "multiple listening ports"

    Since the `1.6.0` version, BunkerWeb supports multiple listening ports for the `stream` mode. You can specify them using the `LISTEN_STREAM_PORT` and `LISTEN_STREAM_PORT_SSL` settings.

    Here is an example :

    ```conf
    ...
    LISTEN_STREAM_PORT=4242
    LISTEN_STREAM_PORT_SSL=4343
    LISTEN_STREAM_PORT_1=4244
    LISTEN_STREAM_PORT_SSL_1=4344
    ...
    ```

=== "All-in-one"

    You will need to add the settings to the environment variables when running the All-in-one container. You will also need to expose the stream ports.

    This example configures BunkerWeb to proxy two stream-based applications, `app1.example.com` and `app2.example.com`.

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

    Please note that if your container is already created, you will need to delete it and recreate it for the new environment variables to be applied.

    Your applications (`myapp1`, `myapp2`) should be running in separate containers (or be otherwise accessible) and their hostnames/IPs (e.g., `myapp1`, `myapp2` used in `_REVERSE_PROXY_HOST`) must be resolvable and reachable from the `bunkerweb-aio` container. This typically involves connecting them to a shared Docker network.

    !!! note "Deactivate UI Service"
        Deactivating the UI service (e.g., by setting `SERVICE_UI=no` as an environment variable) is recommended as the Web UI is not compatible with `SERVER_TYPE=stream`.

=== "Docker"

    When using Docker integration, the easiest way of protecting existing network applications is to add the services in the `bw-services` network :

    ```yaml
    x-bw-api-env: &bw-api-env
      # We use an anchor to avoid repeating the same settings for all services
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
      # Optional API token for authenticated API calls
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

    Before running the [Docker autoconf integration](integrations.md#docker-autoconf) stack on your machine, you will need to edit the ports :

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

    Once the stack is running, you can connect your existing applications to the `bw-services` network and configure BunkerWeb with labels :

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

    !!! example "Experimental feature"

        At the moment, [Ingresses](https://kubernetes.io/docs/concepts/services-networking/ingress/) does not support the `stream` mode. **What we are doing here is a workaround to make it work.**

        Feel free to test it and report us any bug using [issues](https://github.com/bunkerity/bunkerweb/issues) in the GitHub repository.

    Before running the [Kubernetes integration](integrations.md#kubernetes) stack on your machine, you will need to open the ports on your load balancer :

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

    Once the stack is running, you can create your ingress resources :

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

    You will need to add the settings to the `/etc/bunkerweb/variables.env` file :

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

    Now let's check the status of the Scheduler :

    ```shell
    systemctl status bunkerweb-scheduler
    ```

    If they are already running, we can reload it :

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

    Otherwise, we will need to start it :

    ```shell
    systemctl start bunkerweb-scheduler
    ```

=== "Swarm"

    !!! warning "Deprecated"
        The Swarm integration is deprecated and will be removed in a future release. Please consider using the [Kubernetes integration](integrations.md#kubernetes) instead.

        **More information can be found in the [Swarm integration documentation](integrations.md#swarm).**

    Before running the [Swarm integration](integrations.md#swarm) stack on your machine, you will need to edit the ports :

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

    Once the stack is running, you can connect your existing applications to the `bw-services` network and configure BunkerWeb with labels :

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

## PHP

!!! example "Experimental feature"
	  At the moment, PHP support with BunkerWeb is still in beta and we recommend you use a reverse-proxy architecture if you can. By the way, PHP is not supported at all for some integrations like Kubernetes.

BunkerWeb supports PHP using external or remote [PHP-FPM](https://www.php.net/manual/en/install.fpm.php) instances. We will assume that you are already familiar with managing that kind of services.

 The following settings can be used :

- `REMOTE_PHP` : Hostname of the remote PHP-FPM instance.
- `REMOTE_PHP_PATH` : Root folder containing files in the remote PHP-FPM instance.
- `REMOTE_PHP_PORT` : Port of the remote PHP-FPM instance (*default is 9000*).
- `LOCAL_PHP` : Path to the local socket file of PHP-FPM instance.
- `LOCAL_PHP_PATH` : Root folder containing files in the local PHP-FPM instance.

=== "All-in-one"

    When using the [All-in-one image](integrations.md#all-in-one-aio-image), to support PHP applications, you will need to :

    - Mount your PHP files into the `/var/www/html` folder of BunkerWeb.
    - Set up a PHP-FPM container for your application and mount the folder containing PHP files.
    - Use the specific settings `REMOTE_PHP` and `REMOTE_PHP_PATH` as environment variables when running BunkerWeb.

    If you enable the [multisite mode](features.md#multisite-mode), you will need to create separate directories for each of your applications. Each subdirectory should be named using the first value of `SERVER_NAME`. Here is a dummy example :

    ```
    www
    ├── app1.example.com
    │   └── index.php
    └── app2.example.com
        └── index.php

    2 directories, 2 files
    ```

    We will assume that your PHP apps are located into a folder named `www`. Please note that you will need to fix the permissions so BunkerWeb (UID/GID 101) can at least read files and list folders and PHP-FPM (UID/GID 33 if you use the `php:fpm` image) is the owner of the files and folders :

    ```shell
    chown -R 33:101 ./www && \
    find ./www -type f -exec chmod 0640 {} \; && \
    find ./www -type d -exec chmod 0750 {} \;
    ```

    You can now run BunkerWeb, configure it for your PHP application and also run the PHP apps. You will need to create a custom Docker network to allow BunkerWeb to communicate with your PHP-FPM containers.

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

    Please note that if your container is already created, you will need to delete it and recreate it for the new environment variables to be applied.

=== "Docker"

    When using the [Docker integration](integrations.md#docker), to support PHP applications, you will need to :

    - Mount your PHP files into the `/var/www/html` folder of BunkerWeb
    - Set up a PHP-FPM container for your application and mount the folder containing PHP files
    - Use the specific settings `REMOTE_PHP` and `REMOTE_PHP_PATH` as environment variables when starting BunkerWeb

    If you enable the [multisite mode](features.md#multisite-mode), you will need to create separate directories for each of your applications. Each subdirectory should be named using the first value of `SERVER_NAME`. Here is a dummy example :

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

    We will assume that your PHP apps are located into a folder named `www`. Please note that you will need to fix the permissions so BunkerWeb (UID/GID 101) can at least read files and list folders and PHP-FPM (UID/GID 33 if you use the `php:fpm` image) is the owner of the files and folders :

    ```shell
    chown -R 33:101 ./www && \
    find ./www -type f -exec chmod 0640 {} \; && \
    find ./www -type d -exec chmod 0750 {} \;
    ```

    You can now run BunkerWeb, configure it for your PHP application and also run the PHP apps :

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

    !!! info "Multisite mode enabled"
        The [Docker autoconf integration](integrations.md#docker-autoconf) integration implies the use of multisite mode : protecting one PHP application is the same as protecting multiple ones.

    When using the [Docker autoconf integration](integrations.md#docker-autoconf), to support PHP applications, you will need to :

    - Mount your PHP files into the `/var/www/html` folder of BunkerWeb
    - Set up a PHP-FPM containers for your applications and mount the folder containing PHP apps
    - Use the specific settings `REMOTE_PHP` and `REMOTE_PHP_PATH` as labels for your PHP-FPM container

    Since the Docker autoconf implies using the [multisite mode](features.md#multisite-mode), you will need to create separate directories for each of your applications. Each subdirectory should be named using the first value of `SERVER_NAME`. Here is a dummy example :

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

    Once the folders are created, copy your files and fix the permissions so BunkerWeb (UID/GID 101) can at least read files and list folders and PHP-FPM (UID/GID 33 if you use the `php:fpm` image) is the owner of the files and folders :

    ```shell
    chown -R 33:101 ./www && \
    find ./www -type f -exec chmod 0640 {} \; && \
    find ./www -type d -exec chmod 0750 {} \;
    ```

    When you start the BunkerWeb autoconf stack, mount the `www` folder into `/var/www/html` for the **Scheduler** container :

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

    You can now create your PHP-FPM containers, mount the correct subfolders and use labels to configure BunkerWeb :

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

    !!! warning "PHP is not supported for Kubernetes"
        Kubernetes integration allows configuration through [Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/) and the BunkerWeb controller only supports HTTP applications at the moment.

=== "Linux"

    We will assume that you already have the [Linux integration](integrations.md#linux) stack running on your machine.

    By default, BunkerWeb will search for web files inside the `/var/www/html` folder. You can use it to store your PHP applications. Please note that you will need to configure your PHP-FPM service to get or set the user/group of the running processes and the UNIX socket file used to communicate with BunkerWeb.

    First of all, you will need to make sure that your PHP-FPM instance can access the files inside the `/var/www/html` folder and also that BunkerWeb can access the UNIX socket file in order to communicate with PHP-FPM. We recommend to set a different user like `www-data` for the PHP-FPM service and to give the nginx group access to the UNIX socket file. Here is corresponding PHP-FPM configuration :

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

    Don't forget to restart your PHP-FPM service :

    ```shell
    systemctl restart php-fpm
    ```

    If you enable the [multisite mode](features.md#multisite-mode), you will need to create separate directories for each of your applications. Each subdirectory should be named using the first value of `SERVER_NAME`. Here is a dummy example :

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

    Please note that you will need to fix the permissions so BunkerWeb (group `nginx`) can at least read files and list folders and PHP-FPM (user `www-data` but it might be different depending on your system) is the owner of the files and folders :

    ```shell
    chown -R www-data:nginx /var/www/html && \
    find /var/www/html -type f -exec chmod 0640 {} \; && \
    find /var/www/html -type d -exec chmod 0750 {} \;
    ```

    You can now edit the `/etc/bunkerweb/variable.env` file :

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

    Now let's check the status of the Scheduler :

    ```shell
    systemctl status bunkerweb-scheduler
    ```

    If they are already running, we can reload it :

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

    Otherwise, we will need to start it :

    ```shell
    systemctl start bunkerweb-scheduler
    ```

=== "Swarm"

    !!! warning "Deprecated"
        The Swarm integration is deprecated and will be removed in a future release. Please consider using the [Kubernetes integration](integrations.md#kubernetes) instead.

        **More information can be found in the [Swarm integration documentation](integrations.md#swarm).**

    !!! info "Multisite mode enabled"
        The [Swarm integration](integrations.md#docker-autoconf) integration implies the use of multisite mode : protecting one PHP application is the same as protecting multiple ones.

    !!! info "Shared volume"
        Using PHP with the Docker Swarm integration needs a shared volume between all BunkerWeb and PHP-FPM instances which is not covered in this documentation.

    When using the [Swarm](integrations.md#swarm), to support PHP applications, you will need to :

    - Mount your PHP files into the `/var/www/html` folder of BunkerWeb
    - Set up a PHP-FPM containers for your applications and mount the folder containing PHP apps
    - Use the specific settings `REMOTE_PHP` and `REMOTE_PHP_PATH` as labels for your PHP-FPM container

    Since the Swarm integration implies using the [multisite mode](features.md#multisite-mode), you will need to create separate directories for each of your applications. Each subdirectory should be named using the first value of `SERVER_NAME`. Here is a dummy example :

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

    As an example, we will consider that you have a shared folder mounted on your worker nodes on the `/shared` endpoint.

    Once the folders are created, copy your files and fix the permissions so BunkerWeb (UID/GID 101) can at least read files and list folders and PHP-FPM (UID/GID 33 if you use the `php:fpm` image) is the owner of the files and folders :

    ```shell
    chown -R 33:101 /shared/www && \
    find /shared/www -type f -exec chmod 0640 {} \; && \
    find /shared/www -type d -exec chmod 0750 {} \;
    ```

    When you start the BunkerWeb stack, mount the `/shared/www` folder into `/var/www/html` for the **Scheduler** container :

    ```yaml
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        volumes:
          - /shared/www:/var/www/html
    ...
    ```

    You can now create your PHP-FPM services, mount the correct subfolders and use labels to configure BunkerWeb :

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

By default, BunkerWeb listens on IPv4 only. Set `USE_IPV6=yes` (the name is case-sensitive) to add IPv6 listeners next to the IPv4 ones for HTTP, HTTPS, HTTP/3 and stream services, and to let NGINX and the Lua resolver also query AAAA records. The setting does not configure your network: addresses, routing, published ports and firewall rules stay yours. The internal API, the Web UI and the public API have their own bind settings (see [IPv6-only networks](#ipv6-only)). A service can also be named by an IP address (see [IP addresses as service names](#ip-service-names)).

!!! info "Test coverage"

    The automated tests exercise IPv6 on Docker, on a dual-stack network and on an IPv6-only network: HTTP and HTTPS listeners, the real client IP taken from `X-Forwarded-For`, IP allow and block lists (compressed, expanded and IPv4-mapped spellings), bans through the internal API and `bwcli`, rate limiting, ModSecurity, IPv6 and AAAA-only upstreams, and a standalone Redis for bans and limits.

    Not tested on a live IPv6 setup: Linux packages, All-in-one, Autoconf, Swarm, Kubernetes and Gateway API (they need a dual-stack cluster, and `USE_KUBERNETES_FQDN=no` if your cluster DNS does not publish IPv6 pod names), HTTP/3 and stream services, Redis Sentinel and Cluster, the Web UI and the public API, country, ASN and DNSBL checks for public IPv6 clients, and certificate issuance. The same settings apply there. Test your setup before relying on it, and report problems through [issues](https://github.com/bunkerity/bunkerweb/issues) in the GitHub repository.

=== "Docker / Autoconf / Swarm"

    Docker enables IPv6 per network. On current releases (tested with Docker 29.9.2, without any `/etc/docker/daemon.json`), declaring `enable_ipv6: true` and an IPv6 subnet on the network that carries the client traffic is enough: no `experimental` flag and no Docker restart. The daemon options `ipv6`, `fixed-cidr-v6` and `ip6tables` mainly concern the default bridge network, and older Docker releases (not tested) may still need them for user-defined networks. Check the Docker documentation for your version.

    A private IPv6 subnet only gives containers IPv6 among themselves. Reaching the Internet, or accepting clients on published ports over IPv6, depends on the IPv6 routing, firewall and NAT setup of your host, which is out of scope here.

    Add the `USE_IPV6` setting to the scheduler and enable IPv6 on the `bw-services` network. If you declare an IPv4 `subnet` for the network, keep it in the same `ipam.config` list:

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

    You will need to add the settings to the `/etc/bunkerweb/variables.env` file :

    ```conf
    ...
    USE_IPV6=yes
    ...
    ```

    Let's check the status of BunkerWeb :

    ```shell
    systemctl status bunkerweb
    ```

    If they are already running, we can restart the scheduler so it re-renders the NGINX config with IPv6 enabled:

    ```shell
    systemctl restart bunkerweb-scheduler
    ```

    Otherwise, we will need to start it :

    ```shell
    systemctl start bunkerweb
    ```

### Check that IPv6 works

List the listeners, on the Linux host or inside the BunkerWeb container (`docker compose exec bunkerweb ss -6 -ltn`). The ports set by `HTTP_PORT` and `HTTPS_PORT` must appear on `[::]`:

```shell
ss -6 -ltn
```

Then send a request over IPv6 to the address of BunkerWeb, with the `Host` header of one of your services (`-g` stops curl from treating the brackets as a pattern):

```shell
curl -g -6 -H "Host: www.example.com" "http://[<BUNKERWEB_IPV6_ADDRESS>]:<HTTP_PORT>/"
```

The access log then shows the IPv6 address of the client.

### IP addresses as service names {#ip-service-names}

A service can be named by an IPv4 or an IPv6 address instead of a DNS name. Write an IPv6 address bare, in lowercase and compressed, the way a client sends it in the `Host` header and without the brackets: `2001:db8::1`, not `[2001:db8::1]`, `2001:DB8::1` or `2001:0db8::1`. BunkerWeb adds the bracketed form to the NGINX `server_name` itself. A name written any other way never matches the `Host` header, and BunkerWeb logs a warning with the canonical spelling. ModSecurity does not score the CRS rule 920350 ("Host header is a numeric IP address") for a request whose `Host` is one of the addresses of the service; any other numeric `Host` is still scored.

!!! warning "Per-service settings with Docker Compose"

    A Compose `env_file` cannot carry the per-service settings of an IPv6-named service: it splits `2001:db8::1_USE_ANTIBOT=yes` at the first colon and drops the setting without an error. Use `environment:` (map or list form), the Web UI or the API instead. The Linux `variables.env` file is not affected.

Let's Encrypt does not issue certificates for IPv6 addresses yet: the job skips an IPv6-named service and logs it.

### IPv6-only networks {#ipv6-only}

BunkerWeb also runs when its containers have no IPv4 address. This was tested on Docker, with the core and the scheduler on networks created with `enable_ipv4: false` (Docker 29.9.2, Compose 5.6.1). Both containers need the same settings, and fixed addresses so that the allowlist and `BUNKERWEB_INSTANCES` stay valid:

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

| Setting               | Why it is needed                                                                                                                       |
| :-------------------- | :------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_IPV6`            | IPv6 listeners and AAAA lookups.                                                                                                       |
| `API_LISTEN_IP`       | The internal API listens on `0.0.0.0` by default, which is IPv4 only.                                                                  |
| `API_WHITELIST_IP`    | The internal API only accepts loopback by default: list the IPv6 address of every caller (scheduler, and the UI or autoconf if used).  |
| `BUNKERWEB_INSTANCES` | Where the scheduler finds the core. An IPv6 address needs brackets and a port.                                                         |
| `DNS_RESOLVERS`       | The default is the IPv4 resolver of Docker. NGINX and Lua need an IPv6 resolver, in brackets.                                          |

The `dns:` entries matter too: the scheduler and the jobs use the resolver of the container, not `DNS_RESOLVERS`. Backends are then reached by IPv6 address or by a name that has an AAAA record: an upstream name with only an A record fails with a `502`.

Some outbound features contact servers that had no AAAA record when we checked (October 2026). Without IPv4 egress or NAT64/DNS64 their jobs fail or keep using cached data, while the rest of BunkerWeb keeps serving:

- BunkerNet and anonymous usage reports (turn them off with `USE_BUNKERNET=no` and `SEND_ANONYMOUS_REPORT=no`).
- PRO plugin downloads.
- The check for a new BunkerWeb version.
- Country and ASN database updates (the bundled or cached databases stay in use).
- Optional features: ZeroSSL certificates, ModSecurity CRS plugin downloads from GitHub, hCaptcha and the mCaptcha demo server.

Known limitation: on an IPv6-only network the core still opens IPv4 wildcard listeners on the HTTP and HTTPS TCP ports and on the HTTPS UDP port (HTTP/3). They carry no traffic when the network has no IPv4, but a scanner that rejects any IPv4 listener will report them. IPv4 loopback is also still used inside the containers (health check, local API listener). The tests did not cover the Web UI, a networked database or the other integrations on an IPv6-only network.

## Logging configuration options

BunkerWeb offers flexible logging configuration, allowing you to send logs to multiple destinations (like files, stdout/stderr, or syslog) simultaneously. This is particularly useful for integrating with external log collectors while keeping local logs for the Web UI.

There are two main categories of logs to configure:

1. **Service Logs**: Logs generated by BunkerWeb components (Scheduler, UI, Autoconf, etc.). Controlled per service by `LOG_TYPES` (and optionally `LOG_FILE_PATH`, `LOG_SYSLOG_ADDRESS`, `LOG_SYSLOG_TAG`).
2. **Access & Error Logs**: HTTP access and error logs generated by NGINX. Only the `bunkerweb` service uses these (`ACCESS_LOG` / `ERROR_LOG` / `LOG_LEVEL`).

### Service Logs

Service logs are controlled by the `LOG_TYPES` setting, which can accept multiple values separated by spaces (e.g., `LOG_TYPES="stderr syslog"`).

| Value    | Description                                                                                                                                                                                                                                                                                                                |
| :------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `file`   | Writes logs to a plain file. On Linux installs, external rotation is handled by `logrotate`. In a container, nothing rotates a file a service writes itself: retention is the operator's job, so mount the file to a volume and rotate it yourself, or prefer `stderr`/`syslog` there. Required for the Web UI log viewer. |
| `stderr` | Writes logs to standard error. Standard for containerized environments (`docker logs`).                                                                                                                                                                                                                                    |
| `syslog` | Sends logs to a syslog server. Requires `LOG_SYSLOG_ADDRESS` to be set.                                                                                                                                                                                                                                                    |

When using `file`, you should also configure:

- `LOG_FILE_PATH`: Path where log files are written when `LOG_TYPES` contains `file`.

When using `syslog`, you should also configure:

- `LOG_SYSLOG_ADDRESS`: The address of the syslog server (e.g., `udp://bw-syslog:514` or `/dev/log`).
- `LOG_SYSLOG_TAG`: A unique tag for the service (e.g., `bw-scheduler`) to distinguish its entries.

### Access and Error Logs {#access-and-error-logs}

These are standard NGINX logs, configured via **the `bunkerweb` service only**. They support multiple destinations by suffixing the setting name (e.g., `ACCESS_LOG`, `ACCESS_LOG_1` and matching `LOG_FORMAT`, `LOG_FORMAT_1` or `ERROR_LOG`, `ERROR_LOG_1` and their respective `LOG_LEVEL`, `LOG_LEVEL_1`).

- `ACCESS_LOG`: Destination for access logs (default: `/var/log/bunkerweb/access.log`). Accepts file path, `syslog:server=host[:port][,param=value]`, shared buffer `memory:name:size`, or `off` to disable. See [NGINX access_log documentation](https://nginx.org/en/docs/http/ngx_http_log_module.html#access_log) for details.
- `ERROR_LOG`: Destination for error logs (default: `/var/log/bunkerweb/error.log`). Accepts file path, `stderr`, `syslog:server=host[:port][,param=value]`, or shared buffer `memory:size`. See [NGINX error_log documentation](https://nginx.org/en/docs/ngx_core_module.html#error_log) for details.
- `LOG_LEVEL`: Verbosity of error logs (default: `notice`).

These settings accept standard NGINX values, including file paths, `stderr`, `syslog:server=...` (see [NGINX syslog documentation](https://nginx.org/en/docs/syslog.html)), or shared memory buffers. They support multiple destinations via numbered suffixes (see the [multiple settings convention](features.md#multiple-settings)). Other services (Scheduler, UI, Autoconf, etc.) rely solely on `LOG_TYPES`/`LOG_FILE_PATH`/`LOG_SYSLOG_*`.

**User field of the default access log:** the fifth field of the default `LOG_FORMAT` (`$bw_log_user`, in the place `$remote_user` used to take) shows who made the request. In this order, it is:

1. the name a login plugin set after a successful login: the authentication basic plugin, and the PRO login plugins such as LDAP, OpenID Connect or SAML;
2. when no plugin set one, the name sent in the `Authorization: Basic` header, **even if the password was wrong or the service has no authentication**;
3. `-` when there is no name, when the name holds anything but letters, digits and `. @ + _ % -`, or when it is longer than 256 characters.

The line keeps the same number of fields, so log parsers such as the CrowdSec `bunkerity/bunkerweb` collection keep working. The field is not proof that a request was authenticated: a failed Basic login shows the name that was tried. The name is personal data. It now reaches access logs, syslog destinations and SIEM pipelines for every PRO login, so apply your usual retention and privacy rules to them. A custom `LOG_FORMAT` is rendered as you wrote it: use `$bw_log_user` in it to print the same value (in a Docker Compose file, write `$$bw_log_user`). NGINX's own `$remote_user` stays the raw text sent by the client.

**Example with multiple access/error logs (bunkerweb only, numbered suffixes):**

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

### Log File Retention {#log-file-retention}

Only the integrations that keep real log files need retention, and both of them use the same mechanism: `logrotate`, with the policy BunkerWeb installs at `/etc/logrotate.d/bunkerweb`. It rotates every file matching `/var/log/bunkerweb/*.log` daily, or earlier if the file passes 100 MB, keeps fourteen numbered generations (`modsec_audit.log.1`, `.2.gz` and so on), and uses `copytruncate`.

- **Linux**: the packages depend on `logrotate` and the system runs it on its own timer. Nothing else to do.
- **All-in-one**: the image ships `logrotate` and runs it hourly under supervisor, using that same policy file.
- **Docker, Autoconf, Swarm and Kubernetes**: nothing to rotate. `src/bw/Dockerfile` replaces `access.log`, `error.log` and `modsec_audit.log` with symlinks to the container's own stdout and stderr at build time, so retention belongs to your container runtime's logging driver (see [Docker logging best practices](#docker-logging-best-practices) below).

`copytruncate` is what makes one policy fit all of them. It copies the file aside and empties the original in place instead of renaming it, so a writer that never reopens its log keeps writing to the right file. ModSecurity is exactly that writer: it opens the audit log once when the configuration loads and holds the descriptor. Rotating by rename would leave it writing to the archive forever, and the live file empty.

Edit `/etc/logrotate.d/bunkerweb` to change the threshold, the number of generations, or to add a `maxage`. On the All-in-one, mount your own file over that path.

Two directives there are load-bearing. `maxsize` is what keeps `daily` alive: the similar `size` is mutually exclusive with the interval directives, so it would rotate on size only. And adding `dateext` would name every archive after the date, which makes a second rotation on the same date fail with `destination ... already exists, skipping rotation`, leaving the live file unrotated until the date changes.

The audit log's location is set by `MODSECURITY_SEC_AUDIT_LOG` (multisite, default `/var/log/bunkerweb/modsec_audit.log`); see the [ModSecurity settings](features.md#modsecurity). Pointing it outside `/var/log/bunkerweb` takes it out of the policy above, and in a container integration it replaces the symlink with a real file that nothing rotates. If you move it, mount it on a volume and rotate it yourself. The setting only accepts a path under `/var/log/bunkerweb`, so it cannot point at `/data`: to keep the audit history across a container recreation, mount a volume on `/var/log/bunkerweb` itself, which persists the whole log set rather than the audit log alone.

With the default `MODSECURITY_SEC_AUDIT_LOG_PARTS` of `BCFH`, part `C` puts the request body in the audit log. Treat the file as sensitive before copying it anywhere.

### Integration Defaults & Examples

=== "Linux"

    **Default behavior**: `LOG_TYPES="file"`. Logs are written to `/var/log/bunkerweb/*.log`. Rotation is handled by the system `logrotate` config installed at `/etc/logrotate.d/bunkerweb` (daily or past 100 MB, fourteen generations, compressed via `copytruncate`).

    **Example**: Keep local files (for Web UI) and also mirror to the system syslog.

    ```conf
    # Service logs (set in /etc/bunkerweb/variables.env or specific service env files)
    LOG_TYPES="file syslog"
    LOG_SYSLOG_ADDRESS=/dev/log
    SCHEDULER_LOG_FILE_PATH=/var/log/bunkerweb/scheduler.log
    UI_LOG_FILE_PATH=/var/log/bunkerweb/ui.log
    # ...
    # LOG_SYSLOG_TAG is automatically set per service (override per-service if needed)

    # NGINX logs (bunkerweb service only; set in /etc/bunkerweb/variables.env)
    ACCESS_LOG_1=syslog:server=unix:/dev/log,tag=bunkerweb_access
    ERROR_LOG_1=syslog:server=unix:/dev/log,tag=bunkerweb
    ```

=== "Docker / Autoconf / Swarm"

    **Default behavior**: `LOG_TYPES="stderr"`. Logs are visible via `docker logs`.

    These images have no BunkerWeb-managed log files to bound: `src/bw/Dockerfile` deletes `access.log`, `error.log` and `modsec_audit.log` at build time and replaces all three with symlinks to the container's own stdout and stderr, so `ACCESS_LOG`, `ERROR_LOG` and `MODSECURITY_SEC_AUDIT_LOG` go straight to the container's log stream by default. Retention there is your container runtime's job, through the logging driver (see [Docker logging best practices](#docker-logging-best-practices) below) or an external collector; BunkerWeb ships no `logrotate` inside its images.

    **Example (Adapted from the quickstart guide)**: Keep `docker logs` (stderr) AND send to a central syslog container (needed for Web UI and CrowdSec).

    ```yaml
    x-bw-env: &bw-env
      # We use an anchor to avoid repeating the same settings for both services
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Make sure to set the correct IP range so the scheduler can send the configuration to the instance
      # Optional: set an API token and mirror it in both containers
      API_TOKEN: ""
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
      # Service Logs
      LOG_TYPES: "stderr syslog"
      LOG_SYSLOG_ADDRESS: "udp://bw-syslog:514"
      # LOG_SYSLOG_TAG will be automatically set per service (override per-service if needed)
      # NGINX Logs: Send to Syslog (bunkerweb only)
      ACCESS_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb_access"
      ERROR_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb"

    services:
      bunkerweb:
        # This is the name that will be used to identify the instance in the Scheduler
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # For QUIC / HTTP3 support
        environment:
          <<: *bw-env # We use the anchor to avoid repeating the same settings for all services
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Make sure to set the correct instance name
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

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.6.21-rc1
        environment:
          <<: *bw-env
        volumes:
          - bw-logs:/var/log/bunkerweb # This is used to read the syslog logs from the Web UI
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

      bw-syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # Bind to low ports
          - NET_BROADCAST  # Send broadcasts
          - NET_RAW  # Use raw sockets
          - DAC_READ_SEARCH  # Read files bypassing permissions
          - DAC_OVERRIDE  # Override file permissions
          - CHOWN  # Change ownership
          - SYSLOG  # Write to system logs
        volumes:
          - bw-logs:/var/log/bunkerweb # This is the volume used to store the logs
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # This is the syslog-ng configuration file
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
            - subnet: 10.20.30.0/24 # Make sure to set the correct IP range so the scheduler can send the configuration to the instance
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "All-in-one"

    **Default behavior**: same as Docker (`LOG_TYPES="stderr"`), but the All-in-one image keeps `ACCESS_LOG`, `ERROR_LOG` and `MODSECURITY_SEC_AUDIT_LOG` as real files under `/var/log/bunkerweb/` (same defaults as Linux), because the bundled CrowdSec and the Web UI log viewer both read them from disk.

    BunkerWeb bounds them for you there: the image ships `logrotate` and runs it hourly under supervisor, with the same policy the Linux packages install (see [Log File Retention](#log-file-retention) above). Because it rotates with `copytruncate`, the files keep their inode, so the CrowdSec parser and the log viewer follow them across a rotation without restarting.

=== "Kubernetes"

    **Default behavior**: Logs are written to `stderr` and visible via `kubectl logs`.

    **Example**: Enable the built-in syslog sidecar in the Helm chart to collect logs for the Web UI (requires BunkerWeb 1.6.7+).

    ```yaml
    ui:
      logs:
        # Enable log collection sidecar
        enabled: true

        # Syslog address for log forwarding
        # Automatically set to Sidecar service if empty
        syslogAddress: ""

        # Syslog-ng container for log collection
        repository: docker.io/balabit/syslog-ng
        pullPolicy: Always
        tag: 4.8.0

        # Persistent storage for logs
        persistence:
          size: 5Gi
          storageClass: ""
    ```

    See the full [logging.yaml example](https://github.com/bunkerity/bunkerweb-helm/blob/dev/examples/logging.yaml) in the [bunkerity/bunkerweb-helm repository](https://github.com/bunkerity/bunkerweb-helm).

### Syslog-ng configuration

Here is an example of a `syslog-ng.conf` file that you can use to forward the logs to a file:

```conf
@version: 4.10

# Source configuration to receive logs sent by BunkerWeb services (ACCESS_LOG / ERROR_LOG and LOG_TYPES=syslog)
source s_net {
  udp(
    ip("0.0.0.0")
  );
};

# Template to format log messages
template t_imp {
  template("$MSG\n");
  template_escape(no);
};

# Destination configuration to write logs to dynamically named files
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

# Log path to direct logs to dynamically named files
log {
  source(s_net);
  destination(d_dyna_file);
};
```

### Send logs to Splunk {#send-logs-to-splunk}

BunkerWeb needs no Splunk plugin: nothing is installed on BunkerWeb. The Splunk side uses the official [BunkerWeb Add-on for Splunk](https://splunkbase.splunk.com/app/10342) (`TA-bunkerweb`, [source on GitHub](https://github.com/bunkerity/bunkerweb-splunk-addon)). It defines the sourcetypes `bunkerweb:access`, `bunkerweb:error` and `bunkerweb:modsec_audit`, with timestamps, line breaking, search-time field extraction and CIM mappings for the Web and Intrusion Detection data models.

A Splunk Universal Forwarder reads the log files, and three settings make BunkerWeb write them in formats the add-on parses: a second access log in `key=value` format, the existing error log, and a ModSecurity audit log in JSON.

**1. Add an access log for Splunk.** Each `ACCESS_LOG_N` pairs with the `LOG_FORMAT_N` of the same suffix, so `access.log` keeps its default format (the Web UI reads it) and the new file gets its own. Add this to `/etc/bunkerweb/variables.env`, and use another suffix if `_1` is already taken:

```conf
ACCESS_LOG_1=/var/log/bunkerweb/access-splunk.log
LOG_FORMAT_1=time=$time_iso8601 host=$host client=$remote_addr request_id=$request_id method=$request_method uri="$request_uri" status=$status bytes=$body_bytes_sent ua="$http_user_agent" reason=$reason modsec_rules="$modsecurity_rules" modsec_score=$modsecurity_anomaly_score modsec_id=$modsecurity_unique_id
```

!!! warning "Write values exactly as shown"
    BunkerWeb reads `variables.env` literally: no quotes around a value, and no comment after a value on the same line. A trailing comment becomes part of the value. The setting is then ignored with `Ignoring variable ... doesn't match regex` in the scheduler log, and the default applies. Put comments on their own line.

**2. Optional: keep request bodies out of the audit log.** The default `MODSECURITY_SEC_AUDIT_LOG_PARTS` is `BCFH`, and part `C` writes the request body into every audit entry. Treat the file as sensitive, or drop that part:

```conf
MODSECURITY_SEC_AUDIT_LOG_PARTS=BFH
```

**3. Write the audit log as JSON.** Add this to `/etc/bunkerweb/variables.env`:

```conf
MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON
```

Earlier versions do not have this setting: put `SecAuditLogFormat JSON` in a custom configuration of type `modsec` instead (for example `/etc/bunkerweb/configs/modsec/audit-json.conf`, see [Custom configurations](#custom-configurations)).

**4. Restart the services.**

```shell
sudo systemctl restart bunkerweb && \
sudo systemctl restart bunkerweb-scheduler
```

**5. Check the files.** Send a request that ModSecurity blocks, for example a URL with `?q=<script>alert(1)</script>` and a browser-like `User-Agent` (a bare `User-Agent` is blocked by the Core Rule Set on its own). Then read the last line of each file. The audit log holds one JSON object per line:

```shell
sudo tail -n 1 /var/log/bunkerweb/access-splunk.log
sudo tail -n 1 /var/log/bunkerweb/modsec_audit.log | jq .transaction.unique_id
```

**6. Install the add-on in Splunk.** Install the [BunkerWeb Add-on for Splunk](https://splunkbase.splunk.com/app/10342) on the search head, and on the indexers (or the heavy forwarder that parses the data). The Universal Forwarder needs no `props.conf`, and the add-on needs no configuration. It sets `KV_MODE = json` for `bunkerweb:modsec_audit` and raises `TRUNCATE` to `100000` for it and for `bunkerweb:error`, so you write no `props.conf` yourself. Audit entries are long: one XSS probe wrote 7.3 KB, and a request with several attack payloads wrote 20 KB, while the default `TRUNCATE` cuts events at 10,000 bytes.

The add-on extracts the access log with one pattern that expects the field order of `LOG_FORMAT_1` above. Keep that format as shown.

**7. Configure the forwarder.** BunkerWeb log files belong to `nginx:nginx` and the packages restrict access to that user and group, so add the user that runs the forwarder to the `nginx` group. Then monitor the three files, one sourcetype each, in `inputs.conf`:

```conf
[monitor:///var/log/bunkerweb/access-splunk.log]
sourcetype = bunkerweb:access

[monitor:///var/log/bunkerweb/error.log]
sourcetype = bunkerweb:error

[monitor:///var/log/bunkerweb/modsec_audit.log]
sourcetype = bunkerweb:modsec_audit
```

`access-splunk.log` matches the `/var/log/bunkerweb/*.log` pattern of the [Log File Retention](#log-file-retention) policy, so `logrotate` covers it like the other files.

**Fields of the access log**

The add-on keeps the virtual host in `site` and `dest` in Splunk, because `host` is the name of the machine that sent the event. It also maps `client` to `src`.

| Field          | Content                                                                                                                                                      |
| :------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `time`         | `$time_iso8601`                                                                                                                                              |
| `host`         | `$host`                                                                                                                                                      |
| `client`       | `$remote_addr`                                                                                                                                               |
| `request_id`   | `$request_id`, the same value as the fourth field of the default `access.log` line                                                                           |
| `method`       | `$request_method`                                                                                                                                            |
| `uri`          | `$request_uri`, with the query string                                                                                                                        |
| `status`       | `$status`                                                                                                                                                    |
| `bytes`        | `$body_bytes_sent`                                                                                                                                           |
| `ua`           | `$http_user_agent`                                                                                                                                           |
| `reason`       | The plugin id when a plugin denied the request (`blacklist`, `limit`, ...). Empty otherwise, **including when ModSecurity denied it**                        |
| `modsec_rules` | Rule ids exposed by BunkerWeb’s CRS integration, space-separated with a leading space (ids can repeat). `-` when unset; not a complete record of every match |
| `modsec_score` | The anomaly score exposed by BunkerWeb’s CRS integration, `-` when unset                                                                                     |
| `modsec_id`    | The id exposed by BunkerWeb’s CRS integration, `-` when unset. When set, it equals `transaction.unique_id` of the matching audit entry                       |

Three requests, as they appear in `access-splunk.log`: an allowed one, one denied by the `blacklist` plugin, and one denied by ModSecurity (`ua` shortened).

```text
time=2026-11-10T08:11:02+00:00 host=www.example.com client=10.77.52.1 request_id=a1b31236225cf6d34fec07e089838f48 method=GET uri="/spl-allowed" status=404 bytes=69298 ua="Mozilla/5.0 ..." reason= modsec_rules="-" modsec_score=- modsec_id=-
time=2026-11-10T08:11:02+00:00 host=www.example.com client=10.77.52.1 request_id=260b845a6bb21e46656c42e7a682f2a1 method=GET uri="/spl-blacklisted" status=403 bytes=69297 ua="Mozilla/5.0 ..." reason=blacklist modsec_rules="-" modsec_score=- modsec_id=-
time=2026-11-10T08:11:02+00:00 host=www.example.com client=10.77.52.1 request_id=f3ddfff5a4652efdeb3daa645dee0827 method=GET uri="/spl-xss?q=<script>alert(1)</script>" status=403 bytes=69297 ua="Mozilla/5.0 ..." reason= modsec_rules=" 941100 941110 941160 941390" modsec_score=20 modsec_id=179429826266.143898
```

The first request returns `404` because the test stack has no backend. The matching audit entry, shortened, starts with the same id:

```json
{"transaction":{"client_ip":"10.77.52.1","time_stamp":"Tue Nov 10 08:11:02 2026","unique_id":"179429826266.143898","request":{"method":"GET","uri":"/spl-xss?q=<script>alert(1)</script>","body":""},"response":{"http_code":403},"messages":[{"message":"XSS Attack Detected via libinjection","details":{"ruleId":"941100","severity":"2"}}]}}
```

!!! warning "Limits"
    - **No JSON access log.** `LOG_FORMAT_N` is written between single quotes in the NGINX configuration and there is no place for `escape=json`. Use `key=value` for the access log, and JSON only for the audit log.
    - **No single quote in a `LOG_FORMAT_N` value.** NGINX rejects the configuration. NGINX escapes a double quote in a logged value as `\x22` (`ua="Mozilla/5.0 \x22quoted\x22"`).
    - **ModSecurity metadata depends on the rules.** Default CRS anomaly denials populate `modsec_id`, `modsec_rules` and `modsec_score`, with an empty `reason`. A custom `deny` rule without the corresponding `tx.bunkerweb_*` `setvar` actions can leave those fields as `-`. The access log alone cannot identify such a denial; consult the error or audit log.
    - **The audit log is not a request log or proof of blocking.** The default `MODSECURITY_SEC_AUDIT_ENGINE` (`RelevantOnly`) can also record allowed transactions when a rule logs a match (including `DetectionOnly` or a score below the blocking threshold), or when the status matches `SecAuditLogRelevantStatus`. In the test above, only the ModSecurity denials produced entries.
    - **Part `C` holds request bodies**, form fields and credentials included. Use `BFH` unless you need the bodies, and restrict who can read the index.

**Containers: Docker, Autoconf, Swarm, Kubernetes and All-in-one**

The steps above write real files. The `bunkerweb` container image does not: `access.log`, `error.log` and `modsec_audit.log` are symlinks to the container's stdout and stderr (see [Log File Retention](#log-file-retention)), which a forwarder cannot monitor. So write the three Splunk streams to **files of their own** on a volume that the `bunkerweb` container shares with a Splunk Universal Forwarder. The default streams stay where they are, and `docker logs` or `kubectl logs` keep working.

BunkerWeb can write to that volume: `/var/log/bunkerweb` is owned by `root:nginx` with mode `770`, and the container runs as `nginx` (UID and GID `101`). With a read-only root filesystem, mount the volume on `/var/log/bunkerweb`: that mount is then the only writable path there.

Set these on the **scheduler**, like any other setting. It renders the NGINX configuration and pushes it to the instances:

```conf
ACCESS_LOG_1=/var/log/bunkerweb/access-splunk.log
LOG_FORMAT_1=time=$time_iso8601 host=$host client=$remote_addr request_id=$request_id method=$request_method uri="$request_uri" status=$status bytes=$body_bytes_sent ua="$http_user_agent" reason=$reason modsec_rules="$modsecurity_rules" modsec_score=$modsecurity_anomaly_score modsec_id=$modsecurity_unique_id
ERROR_LOG_1=/var/log/bunkerweb/error-splunk.log
MODSECURITY_SEC_AUDIT_LOG=/var/log/bunkerweb/modsec_audit-splunk.log
MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON
```

`ERROR_LOG_1` adds a second error log next to the default one. `MODSECURITY_SEC_AUDIT_LOG` must be a file that ends in `.log`, directly under `/var/log/bunkerweb/`, and it needs another name than the default `modsec_audit.log`, which is a symlink. In a Compose file, write each `$` of `LOG_FORMAT_1` as `$$`. Before 1.6.18, replace `MODSECURITY_SEC_AUDIT_LOG_FORMAT` with the `modsec` custom configuration of step 3.

The forwarder monitors these files, one sourcetype each. The files belong to `nginx` (UID and GID `101`), so run the forwarder container with a user or group that can read them, and check it with `ls -ln` on the volume:

```conf
[monitor:///var/log/bunkerweb/access-splunk.log]
sourcetype = bunkerweb:access

[monitor:///var/log/bunkerweb/error-splunk.log]
sourcetype = bunkerweb:error

[monitor:///var/log/bunkerweb/modsec_audit-splunk.log]
sourcetype = bunkerweb:modsec_audit
```

The add-on repository has one setup example per integration: [BunkerWeb Add-on for Splunk, Setup](https://github.com/bunkerity/bunkerweb-splunk-addon#setup).

=== "Docker / Autoconf / Swarm"

    Mount one volume on the `bunkerweb` container and on the forwarder, and set the variables on the scheduler:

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

    On Swarm, a named volume is local to its node: run BunkerWeb and the forwarder as `global` services, so that the two tasks of a node share that node's volume.

    **You rotate these files.** The images ship no `logrotate`, and the container runtime only bounds the stdout and stderr streams. See "Rotate the files" below.

=== "Kubernetes"

    The BunkerWeb pods share an `emptyDir` volume between the `bunkerweb` container and a forwarder container in the same Pod. The Helm chart has `bunkerweb.volumes` and `bunkerweb.volumeMounts` for the volume, but no key for an extra container. On Kubernetes 1.29 or later, declare the forwarder in `bunkerweb.initContainers` with `restartPolicy: Always`, which Kubernetes runs as a sidecar. On older clusters, add the container with a Kustomize patch.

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

    The scheduler reads the settings, not the BunkerWeb pods. With the Helm chart, set them on `scheduler.extraEnvs`:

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

    **You rotate these files.** Nothing in the BunkerWeb image does. Add a second sidecar the same way, which mounts the volume without `readOnly` and runs `logrotate` in a loop, as the All-in-one image does (`while :; do logrotate ...; sleep 3600; done`). See "Rotate the files" below.

=== "All-in-one"

    The All-in-one image keeps `access.log`, `error.log` and `modsec_audit.log` as real files under `/var/log/bunkerweb/`. Share that directory with the forwarder through a volume, and set only the two settings that change the format: `ACCESS_LOG_1` with `LOG_FORMAT_1` from step 1, and `MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON`. Use the `inputs.conf` of step 7. The bundled CrowdSec also reads `modsec_audit.log`, and the format switch applies to that file.

    **BunkerWeb rotates these files.** The image runs `logrotate` hourly under supervisor, with the policy of the Linux packages (`/etc/logrotate.d/bunkerweb`). It matches `/var/log/bunkerweb/*.log`, so it covers `access-splunk.log` too, and it uses `copytruncate`, so the forwarder keeps reading across a rotation. See [Log File Retention](#log-file-retention).

**Rotate the files (Docker, Autoconf, Swarm, Kubernetes).** The rotation must use `copytruncate`. ModSecurity opens its audit log once and never reopens it, so a rotation that renames the file leaves ModSecurity writing to the archive and the live file empty. Match only the Splunk files, because `access.log`, `error.log` and `modsec_audit.log` may be symlinks on the same volume. This stanza keeps seven compressed generations of at most 100 MB each:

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

On a Docker host, use the volume's `Mountpoint` from `docker volume inspect` as the path and run the host's `logrotate`. In a rotation container, use `/var/log/bunkerweb/*-splunk.log`. `logrotate` checks `size` only when it runs, and most hosts run it once a day: run it more often if the files grow faster.

!!! info "Logging driver (fallback)"
    If you cannot share a volume, the [Docker `splunk` logging driver](https://docs.docker.com/engine/logging/drivers/splunk/) with an HTTP Event Collector token sends the container's streams. It sends access, error and audit lines together under one sourcetype, so only their content tells them apart. The add-on parses only `bunkerweb:access`, `bunkerweb:error` and `bunkerweb:modsec_audit`, so events sent as `bunkerweb:docker` get no field extraction and no CIM mapping. Set the `key=value` format on `LOG_FORMAT` (no suffix) so that the streamed access lines carry it. That replaces the default format in `access.log`. Set `MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON` on the scheduler: the audit entries then appear in `docker logs` among the error log lines, and the lines that start with `{` are the audit entries.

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

## Docker logging best practices {#docker-logging-best-practices}

When using Docker, it's important to manage container logs to prevent them from consuming excessive disk space. By default, Docker uses the `json-file` logging driver, which can lead to very large log files if left unconfigured.

To avoid this, you can configure log rotation. This can be done for specific services in your `docker-compose.yml` file, or globally for the Docker daemon.

**Per-service configuration**

You can configure the logging driver for your services in your `docker-compose.yml` file to automatically rotate the logs. Here is an example that keeps up to 10 log files of 20MB each:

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

This configuration ensures that logs are rotated, preventing them from filling up your disk. You can apply this to any service in your Docker Compose setup.

**Global settings (daemon.json)**

If you want to apply these logging settings to all containers on the host by default, you can configure the Docker daemon by editing (or creating) the `/etc/docker/daemon.json` file:

```json
{
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "20m",
    "max-file": "10"
  }
}
```

After modifying `daemon.json`, you need to restart the Docker daemon for the changes to take effect:

```shell
sudo systemctl restart docker
```

These global settings will be inherited by all containers. However, any logging configuration defined on a per-service basis in a `docker-compose.yml` file will override the global settings in `daemon.json`.

## Security tuning {#security-tuning}

BunkerWeb offers many security features that you can configure with [features](features.md). Even if the default values of settings ensure a minimal "security by default", we strongly recommend you tune them. By doing so you will be able to ensure the security level of your choice but also manage false positives.

!!! tip "Other features"
    This section only focuses on security tuning, see the [features](features.md) section of the documentation for other settings.

<figure markdown>
  ![Overview](assets/img/core-order.svg){ align=center }
  <figcaption>Overview and order of the core security plugins</figcaption>
</figure>

## CrowdSec Console integration

If you aren’t already familiar with CrowdSec Console integration, [CrowdSec](https://www.crowdsec.net/?utm_campaign=bunkerweb&utm_source=doc) leverages crowdsourced intelligence to combat cyber threats. Think of it as the "Waze of cybersecurity"—when one server is attacked, other systems worldwide are alerted and protected from the same attackers. You can learn more about it [here](https://www.crowdsec.net/about?utm_campaign=bunkerweb&utm_source=blog).

**Congratulations, your BunkerWeb instance is now enrolled in your CrowdSec Console!**

Pro tip: When viewing your alerts, click the "columns" option and check the "context" checkbox to access BunkerWeb-specific data.

<figure markdown>
  ![Overview](assets/img/crowdity4.png){ align=center }
  <figcaption>BunkerWeb data shown in the context column</figcaption>
</figure>

## Forward proxy for outgoing traffic {#forward-proxy-outgoing-traffic}

If your environment requires outbound HTTP(S) traffic to go through a forward proxy (for example a corporate proxy or Squid), you can rely on standard proxy environment variables. There is no dedicated BunkerWeb setting for this.

**NGINX itself does not use these variables for upstream traffic**, so the forward proxy configuration only matters for components that initiate outbound requests. In practice, set them on the **Scheduler**, because it handles periodic tasks like Let's Encrypt certificate renewals, external API calls, and webhooks.

The commonly used variables are:

- `HTTP_PROXY` / `HTTPS_PROXY`: proxy URL, optionally with credentials.
- `NO_PROXY`: comma-separated list of hosts, domains, or CIDRs that must bypass the proxy (match your integration: service names in Docker/Swarm, cluster domains in Kubernetes, or just localhost on Linux).
- `REQUESTS_CA_BUNDLE` / `SSL_CERT_FILE`: optional, needed when the proxy uses a custom CA. Mount the CA bundle into the container and point both variables to it so Python requests can validate TLS (adjust the path to match your base image).

!!! warning "NO_PROXY is required for internal traffic"
    If you omit internal ranges or service names, internal traffic can be sent to the proxy and fail. Tailor the list to your integration (for example Docker service names, Kubernetes cluster domains, or just localhost on Linux).

=== "Linux"

    Add the variables to `/etc/bunkerweb/variables.env`. This file is loaded by both services, but only the Scheduler will use them:

    ```conf
    HTTP_PROXY=http://proxy.example.local:3128
    HTTPS_PROXY=http://proxy.example.local:3128
    NO_PROXY=localhost,127.0.0.1
    REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
    ```

    Restart the services so the environment is reloaded:

    ```shell
    sudo systemctl restart bunkerweb && \
    sudo systemctl restart bunkerweb-scheduler
    ```

=== "All-in-one"

    Provide the variables at container creation time (and mount the CA bundle if needed). The All-in-one image includes the Scheduler, so this will cover outbound tasks:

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

    If the container already exists, recreate it to apply the new environment.

=== "Docker"

    Add the variables to the scheduler container:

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

    Apply the variables to the scheduler container:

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

    Add the variables to the Scheduler pod using `extraEnvs`. If you need a custom CA, mount it via `extraVolumes`/`extraVolumeMounts` and point the variables to the mounted path:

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

    !!! warning "Deprecated"
        The Swarm integration is deprecated and will be removed in a future release. Please consider using the [Kubernetes integration](integrations.md#kubernetes) instead.

        **More information can be found in the [Swarm integration documentation](integrations.md#swarm).**

    Add the variables to the scheduler service:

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

## Monitoring and reporting

### Monitoring <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

STREAM support :x:

The monitoring plugin lets you collect and retrieve metrics about BunkerWeb. By enabling it, your instance(s) will start collecting various data related to attacks, requests and performance. You can then retrieve them by calling the `/monitoring` API endpoint on regular basis or by using other plugins like the Prometheus exporter one.

**List of features**

- Enable collection of various BunkerWeb metrics
- Retrieve metrics from the API
- Use in combination with other plugins (e.g. Prometheus exporter)
- Dedicate UI page to monitor your instance(s)

**List of settings**

| Setting                        | Default | Context | Multiple | Description                                                                           |
| ------------------------------ | ------- | ------- | -------- | ------------------------------------------------------------------------------------- |
| `USE_MONITORING`               | `yes`   | global  | no       | Enable monitoring of BunkerWeb.                                                       |
| `MONITORING_METRICS_DICT_SIZE` | `10M`   | global  | no       | Size of the dict to store monitoring metrics.                                         |
| `MONITORING_IGNORE_URLS`       |         | global  | no       | Space-separated list of URL paths to exclude from monitoring (e.g. `/health /ready`). |

### Prometheus exporter <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

STREAM support :x:

The Prometheus exporter plugin adds a [Prometheus exporter](https://prometheus.io/docs/instrumenting/exporters/) on your BunkerWeb instance(s). When enabled, you can configure your Prometheus instance(s) to scrape a specific endpoint on Bunkerweb and gather internal metrics.

We also provide a [Grafana dashboard](https://grafana.com/grafana/dashboards/20755-bunkerweb/) that you can import into your own instance and connect to your own Prometheus datasource.

**Please note that the use of Prometheus exporter plugin requires to enable the Monitoring plugin (`USE_MONITORING=yes`)**

**List of features**

- Prometheus exporter providing internal BunkerWeb metrics
- Dedicated and configurable port, listen IP and URL
- Whitelist IP/network for maximum security

**List of settings**

| Setting                        | Default                                               | Context | Multiple | Description                                                              |
| ------------------------------ | ----------------------------------------------------- | ------- | -------- | ------------------------------------------------------------------------ |
| `USE_PROMETHEUS_EXPORTER`      | `no`                                                  | global  | no       | Enable the Prometheus export.                                            |
| `PROMETHEUS_EXPORTER_IP`       | `0.0.0.0`                                             | global  | no       | Listening IP of the Prometheus exporter.                                 |
| `PROMETHEUS_EXPORTER_PORT`     | `9113`                                                | global  | no       | Listening port of the Prometheus exporter.                               |
| `PROMETHEUS_EXPORTER_URL`      | `/metrics`                                            | global  | no       | HTTP URL of the Prometheus exporter.                                     |
| `PROMETHEUS_EXPORTER_ALLOW_IP` | `127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16` | global  | no       | List of IP/networks allowed to contact the Prometheus exporter endpoint. |

Enable `USE_MONITORING=yes` and `USE_PROMETHEUS_EXPORTER=yes`. Configure your scraper for port `9113` and path `/metrics` or the values you set. Restrict `PROMETHEUS_EXPORTER_ALLOW_IP` to the scraper addresses. For authenticated HTTPS scrapes, set `PROMETHEUS_EXPORTER_TOKEN` and `PROMETHEUS_EXPORTER_SSL=yes`, provide a certificate and key, and configure the scraper to trust the issuing CA.

### Reporting <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

STREAM support :x:

!!! warning "Monitoring plugin needed"
    This plugins requires the Monitoring Pro plugin to be installed and enabled with the `USE_MONITORING` setting set to `yes`.

The Reporting plugin provides a comprehensive solution for regular reporting of important data from BunkerWeb, including global statistics, attacks, bans, requests, reasons, and AS information. It offers a wide range of features, including automatic report creation, customization options, and seamless integration with monitoring pro plugin. With the Reporting plugin, you can easily generate and manage reports to monitor the performance and security of your application.

**List of features**

- Regular reporting of important data from BunkerWeb, including global statistics, attacks, bans, requests, reasons, and AS information.
- Integration with Monitoring Pro plugin for seamless integration and enhanced reporting capabilities.
- Support for webhooks (classic, Discord, and Slack) for real-time notifications.
- Support for SMTP for email notifications.
- Configuration options for customization and flexibility.

**List of settings**

| Setting                        | Default            | Context | Description                                                                        |
| ------------------------------ | ------------------ | ------- | ---------------------------------------------------------------------------------- |
| `USE_REPORTING_SMTP`           | `no`               | global  | Enable sending the report via email (HTML).                                        |
| `USE_REPORTING_WEBHOOK`        | `no`               | global  | Enable sending the report via webhook (Markdown).                                  |
| `REPORTING_SCHEDULE`           | `weekly`           | global  | Report cadence: `daily`, `weekly`, or `monthly`.                                   |
| `REPORTING_WEBHOOK_URLS`       |                    | global  | Space-separated webhook URLs; Discord and Slack are auto-detected.                 |
| `REPORTING_SMTP_EMAILS`        |                    | global  | Space-separated email recipients.                                                  |
| `REPORTING_SMTP_HOST`          |                    | global  | SMTP server hostname or IP.                                                        |
| `REPORTING_SMTP_PORT`          | `465`              | global  | SMTP port. Use `465` for SSL, `587` for TLS.                                       |
| `REPORTING_SMTP_FROM_EMAIL`    |                    | global  | Sender address (disable 2FA if required by your provider).                         |
| `REPORTING_SMTP_FROM_USER`     |                    | global  | SMTP username (falls back to the sender email when omitted and a password is set). |
| `REPORTING_SMTP_FROM_PASSWORD` |                    | global  | SMTP password.                                                                     |
| `REPORTING_SMTP_SSL`           | `SSL`              | global  | Connection security: `no`, `SSL`, or `TLS`.                                        |
| `REPORTING_SMTP_SUBJECT`       | `BunkerWeb Report` | global  | Subject line for email deliveries.                                                 |

!!! info "Behavior notes"
    - `REPORTING_SMTP_EMAILS` is required when SMTP delivery is enabled; `REPORTING_WEBHOOK_URLS` is required when webhook delivery is enabled.
    - If both webhooks and SMTP fail, delivery is retried on the next scheduled run.
    - HTML and Markdown templates live in `reporting/files/`; customize with caution to keep placeholders intact.

## Backup and restore

### Backup S3 <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

STREAM support :white_check_mark:

The Backup S3 tool seamlessly automates data protection, similar to the community backup plugin. However, it stands out by securely storing backups directly in an S3 bucket.

By activating this feature, you're proactively safeguarding your **data's integrity**. Storing backups **remotely** shields crucial information from threats like **hardware failures**, **cyberattacks**, or **natural disasters**. This ensures both **security** and **availability**, enabling swift recovery during **unexpected events**, preserving **operational continuity**, and ensuring **peace of mind**.

??? warning "Information for Red Hat Enterprise Linux (RHEL) 8.9 users"
    If you are using **RHEL 8.9** and plan on using an **external database**, you will need to install the `mysql-community-client` package to ensure the `mysqldump` command is available. You can install the package by executing the following commands:

    === "MySQL/MariaDB"

        1. **Install the MySQL repository configuration package**

            ```bash
            sudo dnf install https://dev.mysql.com/get/mysql80-community-release-el8-9.noarch.rpm
            ```

        2. **Enable the MySQL repository**

            ```bash
            sudo dnf config-manager --enable mysql80-community
            ```

        3. **Install the MySQL client**

            ```bash
            sudo dnf install mysql-community-client
            ```

    === "PostgreSQL"

        1. **Install the PostgreSQL repository configuration package**

            ```bash
            dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
            ```

        2. **Install the PostgreSQL client**

            ```bash
            dnf install postgresql<version>
            ```

**List of features**

- Automatic data backup to an S3 bucket
- Flexible scheduling options: daily, weekly, or monthly
- Rotation management for controlling the number of backups to keep
- Customizable compression level for backup files

**List of settings**

| Setting                       | Default | Context | Description                                  |
| ----------------------------- | ------- | ------- | -------------------------------------------- |
| `USE_BACKUP_S3`               | `no`    | global  | Enable or disable the S3 backup feature      |
| `BACKUP_S3_SCHEDULE`          | `daily` | global  | The frequency of the backup                  |
| `BACKUP_S3_ROTATION`          | `7`     | global  | The number of backups to keep                |
| `BACKUP_S3_ENDPOINT`          |         | global  | The S3 endpoint                              |
| `BACKUP_S3_BUCKET`            |         | global  | The S3 bucket                                |
| `BACKUP_S3_DIR`               |         | global  | The S3 directory                             |
| `BACKUP_S3_REGION`            |         | global  | The S3 region                                |
| `BACKUP_S3_ACCESS_KEY_ID`     |         | global  | The S3 access key ID                         |
| `BACKUP_S3_ACCESS_KEY_SECRET` |         | global  | The S3 access key secret                     |
| `BACKUP_S3_COMP_LEVEL`        | `6`     | global  | The compression level of the backup zip file |

#### Manual backup

To manually initiate a backup, execute the following command:

=== "Linux"

    ```bash
    bwcli plugin backup_s3 save
    ```

=== "Docker"

    ```bash
    docker exec -it <scheduler_container> bwcli plugin backup_s3 save
    ```

This command will create a backup of your database and store it in the S3 bucket specified in the `BACKUP_S3_BUCKET` setting.

You can also specify a custom S3 bucket for the backup by providing the `BACKUP_S3_BUCKET` environment variable when executing the command:

=== "Linux"

    ```bash
    BACKUP_S3_BUCKET=your-bucket-name bwcli plugin backup_s3 save
    ```

=== "Docker"

    ```bash
    docker exec -it -e BACKUP_S3_BUCKET=your-bucket-name <scheduler_container> bwcli plugin backup_s3 save
    ```

!!! note "MariaDB/MySQL client compatibility"

    BunkerWeb's Docker images include the MariaDB Connector/C authentication plugins required by MySQL's `caching_sha2_password`. On Linux, if the client reports that `caching_sha2_password` could not be loaded, install your distribution's MariaDB Connector/C authentication plugins or a compatible MySQL client. Do not downgrade the database account to `mysql_native_password`, which is unavailable in MySQL `v9`.

#### Manual restore

To manually initiate a restore, execute the following command:

=== "Linux"

    ```bash
    bwcli plugin backup_s3 restore
    ```

=== "Docker"

    ```bash
    docker exec -it <scheduler_container> bwcli plugin backup_s3 restore
    ```

This command will create a temporary backup of your database in the S3 bucket specified in the `BACKUP_S3_BUCKET` setting and restore your database to the latest backup available in the bucket.

You can also specify a custom backup file for the restore by providing the path to it as an argument when executing the command:

=== "Linux"

    ```bash
    bwcli plugin backup_s3 restore s3_backup_file.zip
    ```

=== "Docker"

    ```bash
    docker exec -it <scheduler_container> bwcli plugin backup_s3 restore s3_backup_file.zip
    ```

!!! example "In case of failure"

    Don't worry if the restore fails, you can always restore your database to the previous state by executing the command again as a backup is created before the restore:

    === "Linux"

        ```bash
        bwcli plugin backup_s3 restore
        ```

    === "Docker"

        ```bash
        docker exec -it <scheduler_container> bwcli plugin backup_s3 restore
        ```

## MCP server

The **BunkerWeb MCP server** enables AI assistants like **Claude Code** and **Claude Desktop** to manage your BunkerWeb installation through the [Model Context Protocol (MCP)](https://modelcontextprotocol.io/).

!!! warning "Requirement"
    The MCP server requires the **BunkerWeb external API** (`bunkerity/bunkerweb-api`) to be deployed. It communicates with BunkerWeb exclusively through this API.

### Features

- **43 tools** for managing instances, services, configs, bans, plugins, jobs, and cache
- **MCP resources** for read-only access (`@config://global`, `@bans://active`, etc.)
- **Multiple transports**: Stdio, HTTP, WebSocket

### Docker Compose Example

A complete example is available in [`examples/mcp-stack/`](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/examples/mcp-stack):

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

### Using with Claude Code

=== "Project Configuration"

    Add a `.mcp.json` file to your project root (or to `~/.claude/.mcp.json` for global configuration):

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

Example queries:

```
> List all BunkerWeb instances
> Show me the current bans
> Review @config://global for security improvements
```

### Kubernetes Integration

The MCP server can be deployed alongside BunkerWeb using the official Helm chart. A complete example is available in [`examples/mcp-integration.yaml`](https://github.com/bunkerity/bunkerweb-helm/blob/main/examples/mcp-integration.yaml).

#### Helm Values

```yaml
mcp:
  # Enable the MCP server
  enabled: true

  # Container image configuration
  repository: docker.io/bunkerity/bunkerweb-mcp
  tag: 0.2.0

  # MCP server settings
  config:
    logLevel: "INFO"
    enableDnsRebindingProtection: true
    allowedHosts: "localhost,127.0.0.1,mcp.example.com"
    cacheEnabled: true

  # Credentials for MCP to authenticate with the BunkerWeb API
  secrets:
    bunkerwebApiToken: "your-secure-api-token-here"

  # Ingress configuration (optional)
  ingress:
    enabled: false
    ingressClassName: "bunkerweb"
    serverName: "mcp.example.com"
    annotations:
      bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
      bunkerweb.io/USE_REVERSE_PROXY: "yes"
      bunkerweb.io/REVERSE_PROXY_URL: "/"
      bunkerweb.io/REVERSE_PROXY_HOST: "http://mcp-bunkerweb.bunkerweb.svc.cluster.local:8080"
      # SECURITY: Restrict access to trusted IPs only
      bunkerweb.io/USE_WHITELIST: "yes"
      bunkerweb.io/WHITELIST_IP: "10.0.0.0/8 192.168.0.0/16"
```

#### Deployment

```bash
# Deploy BunkerWeb with MCP enabled
helm install bunkerweb bunkerweb/bunkerweb -f mcp-integration.yaml

# Access MCP locally via port-forward (recommended for security)
kubectl port-forward svc/mcp-bunkerweb 8080:8080

# Configure Claude Code with http://localhost:8080/mcp
```

!!! warning "Security"
    The MCP server has no built-in authentication for the `/mcp` endpoint. Secure access using:

    - **IP whitelisting** via BunkerWeb annotations (`USE_WHITELIST`, `WHITELIST_IP`)
    - **Network policies** to restrict pod-to-pod communication
    - **Port-forward** instead of exposing externally (recommended for development)

For full documentation, visit the [BunkerWeb MCP repository](https://github.com/bunkerity/bunkerweb-mcp).

## Migration <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#migration-pro}

STREAM support :white_check_mark:

Use Migration to move BunkerWeb configuration and data between installations, including SQLite, MySQL, MariaDB and PostgreSQL. In the web UI, sign in as a **Super Admin** to download or restore a backup from the **Migration** page. Treat the archive as sensitive and keep it accessible only to the people performing the migration.

### Create a migration file

Pass a directory to `create`. The command writes `backup.zip` inside it.

=== "Linux"

    ```bash
    bwcli plugin migration create /path/to/backup-dir
    ```

=== "Docker"

    ```bash
    docker exec <scheduler_container> bwcli plugin migration create /tmp/bunkerweb-migration
    docker cp <scheduler_container>:/tmp/bunkerweb-migration/backup.zip ./backup.zip
    ```

!!! note "MariaDB/MySQL client compatibility"

    BunkerWeb's Docker images include the MariaDB Connector/C authentication plugins required by MySQL's `caching_sha2_password`. On Linux, if the client reports that `caching_sha2_password` could not be loaded, install your distribution's MariaDB Connector/C authentication plugins or a compatible MySQL client. Do not downgrade the database account to `mysql_native_password`, which is unavailable in MySQL `v9`.

### Initialize a migration

Back up the destination installation before restoring. Pass the ZIP file to `migrate` on the destination. After applying the restored configuration, check service routing and administrator access. Users must set up two-factor authentication again.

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

## Anti DDoS <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#anti-ddos-pro}

STREAM support :x:

The **Anti DDoS** Plugin provides advanced protection against Distributed Denial of Service (DDoS) attacks by monitoring, analyzing, and filtering suspicious traffic in real-time.

By employing a **sliding window mechanism**, the plugin maintains an in-memory dictionary of request timestamps to detect abnormal traffic spikes from individual IP addresses. Based on the configured security mode, it can either block offending connections or log the suspicious activity for further review.

### Features

- **Real-Time Traffic Analysis:** Continuously monitors incoming requests to detect potential DDoS attacks.
- **Sliding Window Mechanism:** Tracks recent request activity within a configurable time window.
- **Configurable Thresholds:** Allows you to define the maximum number of suspicious requests per IP.
- **Advanced Blocking Logic:** Evaluates both per-IP request counts and the number of distinct IPs exceeding the threshold.
- **Flexible Security Modes:** Choose between immediate connection blocking or detection-only (logging) mode.
- **Optimized In-Memory Datastore:** Ensures high-speed lookups and efficient metric tracking.
- **Automatic Housekeeping:** Periodically clears outdated data to maintain optimal performance.

### Configuration

Customize the plugin behavior using the following settings:

| Setting                      | Default       | Context | Multiple | Description                                                                                    |
| ---------------------------- | ------------- | ------- | -------- | ---------------------------------------------------------------------------------------------- |
| `USE_ANTIDDOS`               | `no`          | global  | no       | Enable or disable the Anti DDoS protection. Set to `"yes"` to activate the plugin.             |
| `ANTIDDOS_METRICS_DICT_SIZE` | `10M`         | global  | no       | Size of the in-memory datastore for tracking DDoS metrics (e.g., `10M`, `500k`).               |
| `ANTIDDOS_THRESHOLD`         | `100`         | global  | no       | Maximum number of suspicious requests allowed per IP within the defined time window.           |
| `ANTIDDOS_WINDOW_TIME`       | `10`          | global  | no       | Time window in seconds during which suspicious requests are tallied.                           |
| `ANTIDDOS_STATUS_CODES`      | `429 403 444` | global  | no       | HTTP status codes considered suspicious and used to trigger anti-DDoS actions.                 |
| `ANTIDDOS_DISTINCT_IP`       | `5`           | global  | no       | Minimum number of distinct IPs that must exceed the threshold before enforcing the block mode. |

### Best Practices

- **Threshold Tuning:** Adjust `ANTIDDOS_THRESHOLD` and `ANTIDDOS_WINDOW_TIME` based on your typical traffic patterns.
- **Status Code Review:** Regularly update `ANTIDDOS_STATUS_CODES` to capture new or evolving suspicious behaviors.
- **Monitoring:** Analyze logs and metrics periodically to fine-tune settings and improve overall protection.

## User Manager <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#user-manager-pro}

STREAM support :x:

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/EIohiUf9Fg4" title="User Manager" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

The **User Manager** plugin offers a robust interface for administering user accounts within your system.

With this plugin, administrators can effortlessly create, update, and disable user accounts, manage user roles, toggle two-factor authentication (2FA), and view detailed user information such as last login timestamps and account statuses (active or inactive). Designed with security and ease-of-use in mind, this plugin simplifies routine user management tasks while ensuring compliance and auditability.

### Features

- **User Account Operations:** Import in CSV/XLSX format, create, edit, and delete user accounts with ease.
- **Role-Based Access Control:** Assign and modify user roles to manage permissions and access levels.
- **2FA Management:** Disable two-factor authentication based on administrative decisions.
- **Comprehensive User Insights:** Monitor key user data including last login times, account creation dates, and active/inactive status.
- **Audit Logging:** Maintain an audit trail for all user management actions for enhanced security and compliance.

### Configuration

| Setting             | Default | Context | Multiple | Description                                      |
| ------------------- | ------- | ------- | -------- | ------------------------------------------------ |
| `USERS_REQUIRE_2FA` | `no`    | global  | no       | Require two-factor authentication for all users. |

<figure markdown>
  ![Overview](assets/img/user-manager.png){ align=center }
  <figcaption>User Manager page</figcaption>
</figure>

<figure markdown>
  ![Create user form](assets/img/user-manager-create.png){ align=center }
  <figcaption>User Manager - Create user form</figcaption>
</figure>

<figure markdown>
  ![Activities page](assets/img/user-manager-activities.png){ align=center }
  <figcaption>User Manager - Activities page</figcaption>
</figure>

## UI Single Sign-On <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#ui-single-sign-on-pro}

STREAM support :x:

The **UI Single Sign-On** plugin enables SSO authentication for the BunkerWeb web interface by reading headers set by an external authentication proxy (such as Authentik, Authelia, Keycloak, or Traefik Forward Auth) placed in front of the web UI.

Instead of managing separate credentials for BunkerWeb, administrators can delegate authentication to an existing identity provider. The authentication proxy handles user login and injects identity headers before forwarding requests to BunkerWeb's web UI.

!!! danger "Header spoofing risk"
    Restrict `UI_SSO_TRUSTED_IPS` to the authentication proxy addresses. Configure the proxy to remove incoming identity headers and set its own after authentication. Keep direct access to the web UI backend private. The default `127.0.0.1,::1` trusts loopback only. In Docker, Swarm or Kubernetes, use the proxy's IP or a CIDR reserved for the proxy. Never trust `0.0.0.0/0` or `::/0`.

### Features

- **Header-based authentication:** reads username, email, display name, and groups from authentication proxy headers.
- **Group-to-role mapping:** map IdP groups to BunkerWeb roles (admin, writer, reader).
- **Automatic user provisioning:** create local accounts on first SSO login with configurable default role.
- **Account linking:** match incoming SSO users to existing local accounts by username or email.
- **Trusted IP enforcement:** only accept SSO headers from configured IP addresses or CIDR ranges.
- **Fallback to normal login:** optionally allow password-based login when SSO headers are absent.
- **Logout redirect:** redirect users to the SSO provider logout endpoint after local logout.

### Configuration

| Setting                       | Default             | Context | Multiple | Description                                                                                 |
| ----------------------------- | ------------------- | ------- | -------- | ------------------------------------------------------------------------------------------- |
| `USE_UI_SSO`                  | `no`                | global  | no       | Enable or disable UI Single Sign-On authentication for the web interface.                   |
| `UI_SSO_HEADER_USERNAME`      | `X-User`            | global  | no       | HTTP header containing the authenticated username.                                          |
| `UI_SSO_HEADER_EMAIL`         | `X-Email`           | global  | no       | HTTP header containing the user's email address.                                            |
| `UI_SSO_HEADER_GROUPS`        | `X-Groups`          | global  | no       | HTTP header containing the user's groups (comma or space separated).                        |
| `UI_SSO_HEADER_NAME`          | `X-Name`            | global  | no       | HTTP header containing the user's display name.                                             |
| `UI_SSO_TRUSTED_IPS`          | `127.0.0.1,::1`     | global  | no       | Comma-separated list of trusted IP addresses or CIDR ranges allowed to send SSO headers.    |
| `UI_SSO_AUTO_CREATE_USERS`    | `yes`               | global  | no       | Automatically create new users when they authenticate via SSO for the first time.           |
| `UI_SSO_DEFAULT_ROLE`         | `reader`            | global  | no       | Default role assigned to new SSO users when no group mapping matches.                       |
| `UI_SSO_GROUP_ADMIN`          |                     | global  | no       | Group name that grants admin role (highest priority).                                       |
| `UI_SSO_GROUP_WRITER`         |                     | global  | no       | Group name that grants writer role.                                                         |
| `UI_SSO_GROUP_READER`         |                     | global  | no       | Group name that grants reader role.                                                         |
| `UI_SSO_FALLBACK_TO_LOGIN`    | `yes`               | global  | no       | Allow users to fall back to normal login when SSO headers are not present.                  |
| `UI_SSO_UPDATE_USER_ON_LOGIN` | `yes`               | global  | no       | Update the account's email address from SSO headers on login. |
| `UI_SSO_ACCOUNT_LINKING`      | `username_or_email` | global  | no       | How to match incoming SSO users to local accounts (`username_only` or `username_or_email`). |
| `UI_SSO_LOGOUT_REDIRECT_URL`  |                     | global  | no       | URL to redirect users to after logout (e.g., SSO provider logout endpoint).                 |

See the [full UI SSO settings](features.md#ui-single-sign-on-pro) for presets and role synchronization.

### Quick Start

1. Place an authentication proxy (Authentik, Authelia, Keycloak, etc.) in front of the BunkerWeb web UI.
2. Enable the plugin: `USE_UI_SSO=yes`.
3. Ensure the proxy sets the expected headers (`X-User`, `X-Email`, `X-Groups`, `X-Name`) — or adjust the header names via `UI_SSO_HEADER_*` settings.
4. Restrict trusted sources: set `UI_SSO_TRUSTED_IPS` to the IP address(es) of the authentication proxy.
5. Map groups to roles: set `UI_SSO_GROUP_ADMIN`, `UI_SSO_GROUP_WRITER`, and `UI_SSO_GROUP_READER` to match your IdP group names.

### Usage Tips

- Set `UI_SSO_FALLBACK_TO_LOGIN=no` in production to enforce SSO-only access. When left at `yes` (default), users can bypass SSO and log in with local credentials, skipping any MFA or session policies enforced by your identity provider.
- `UI_SSO_UPDATE_USER_ON_LOGIN` updates email addresses. To sync roles, set `UI_SSO_SYNC_ROLES=yes`, forward the groups header and configure at least one group mapping. Role sync can only lower the role of an account that existed before linking. `UI_SSO_SYNC_ROLES_PROTECT_ADMIN=yes` also prevents administrator downgrades.
- With `UI_SSO_ACCOUNT_LINKING=username_or_email`, the first SSO login matches the username first, then the email address. Existing administrator accounts without an SSO record require local login. Use `username_only` if your identity provider lets users change their email address without verifying it.

## Easy Resolve <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#easy-resolve-pro}

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/45vX0WJqjxo" title="Easy Resolve" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

The Easy Resolve Plugin lets you quickly remediate false positives and recurring issues directly from the Reports page. It turns guided "Resolve" actions into safe, scoped configuration updates—without manual editing.

### Features

- One‑click actions from Reports and report details.
- Context‑aware suggestions for ModSecurity, blacklist, DNSBL, Rate limiting, Allowed HTTP methods and whitelisted/blacklisted Country.
- Generates safe ModSecurity exclusions or updates ignore lists.
- Applies changes at service or global scope with permission checks.
- Optional auto‑open of the related configuration page after apply.

<figure markdown>
  ![Overview](assets/img/easy-resolve.png){ align=center }
  <figcaption>Reports page - with Easy Resolve</figcaption>
</figure>

## Load Balancer <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#load-balancer-pro}

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/cOVp0rAt5nw?si=iVhDio8o8S4F_uag" title="Load Balancer" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

The Load Balancer Plugin turns BunkerWeb into a traffic director with guardrails. Declare upstream pools once, point your reverse proxy at them, and let health-aware balancing keep users on responsive backends. Sticky cookie mode issues a `BWLBID` cookie automatically so sessions stay anchored where you want them.

### Features

- Per-upstream blocks: name pools and reuse them across reverse proxy hosts.
- Flexible balancing: round-robin by default, or sticky via IP or signed cookie.
- Smart targets: optional DNS resolution for hostname backends plus keepalive tuning.
- Built-in health: HTTP/HTTPS probes with custom paths, intervals, status codes, and SSL checks.
- Session continuity: automatic `BWLBID` cookie when sticky-cookie mode is enabled.

### Configuration

**Upstream definition**

| Setting                                   | Default       | Context | Multiple | Description                                                                     |
| ----------------------------------------- | ------------- | ------- | -------- | ------------------------------------------------------------------------------- |
| `LOADBALANCER_UPSTREAM_NAME`              |               | global  | yes      | Upstream identifier (referenced by `REVERSE_PROXY_HOST`).                       |
| `LOADBALANCER_UPSTREAM_SERVERS`           |               | global  | yes      | Space-separated list of backend addresses (e.g. `10.0.0.1:8080 10.0.0.2:8080`). |
| `LOADBALANCER_UPSTREAM_MODE`              | `round-robin` | global  | yes      | Balancing strategy (`round-robin` or `sticky`).                                 |
| `LOADBALANCER_UPSTREAM_STICKY_METHOD`     | `ip`          | global  | yes      | Sticky method (`ip` or `cookie`). Cookie mode issues `BWLBID`.                  |
| `LOADBALANCER_UPSTREAM_RESOLVE`           | `no`          | global  | yes      | Resolve upstream hostnames via DNS.                                             |
| `LOADBALANCER_UPSTREAM_KEEPALIVE`         |               | global  | yes      | Keepalive connections per worker.                                               |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIMEOUT` | `60s`         | global  | yes      | Idle timeout for keepalive connections.                                         |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIME`    | `1h`          | global  | yes      | Maximum lifetime for keepalive connections.                                     |

**Healthchecks**

| Setting                                   | Default   | Context | Multiple | Description                                          |
| ----------------------------------------- | --------- | ------- | -------- | ---------------------------------------------------- |
| `LOADBALANCER_HEALTHCHECK_DICT_SIZE`      | `10m`     | global  | no       | Shared dictionary size for healthcheck state.        |
| `LOADBALANCER_HEALTHCHECK_URL`            | `/status` | global  | yes      | Path to probe on each backend.                       |
| `LOADBALANCER_HEALTHCHECK_INTERVAL`       | `2000`    | global  | yes      | Interval between checks (ms).                        |
| `LOADBALANCER_HEALTHCHECK_TIMEOUT`        | `1000`    | global  | yes      | Timeout per check (ms).                              |
| `LOADBALANCER_HEALTHCHECK_FALL`           | `3`       | global  | yes      | Consecutive failures before marking down.            |
| `LOADBALANCER_HEALTHCHECK_RISE`           | `1`       | global  | yes      | Consecutive successes before marking up.             |
| `LOADBALANCER_HEALTHCHECK_VALID_STATUSES` | `200`     | global  | yes      | Space-separated list of valid HTTP status codes.     |
| `LOADBALANCER_HEALTHCHECK_CONCURRENCY`    | `10`      | global  | yes      | Maximum concurrent probes.                           |
| `LOADBALANCER_HEALTHCHECK_TYPE`           | `http`    | global  | yes      | Protocol for healthchecks (`http` or `https`).       |
| `LOADBALANCER_HEALTHCHECK_SSL_VERIFY`     | `yes`     | global  | yes      | Verify TLS certificates when using HTTPS checks.     |
| `LOADBALANCER_HEALTHCHECK_HOST`           |           | global  | yes      | Override Host header during checks (useful for SNI). |

### Quick Start

1. Define your pool: set `LOADBALANCER_UPSTREAM_NAME=my-app` and list targets in `LOADBALANCER_UPSTREAM_SERVERS` (e.g. `10.0.0.1:8080 10.0.0.2:8080`).
2. Point traffic: set `REVERSE_PROXY_HOST=http://my-app` so the reverse proxy uses the named upstream.
3. Pick a mode: keep default round-robin or set `LOADBALANCER_UPSTREAM_MODE=sticky` with `LOADBALANCER_UPSTREAM_STICKY_METHOD=cookie` or `ip`.
4. Add health: keep `/status` or adjust URLs, intervals, and valid statuses to mirror your app behavior.
5. Tune connections: configure keepalive values to reuse backend connections and reduce handshake overhead.

### Usage Tips

- Match `REVERSE_PROXY_HOST` to `LOADBALANCER_UPSTREAM_NAME` when using sticky cookies so clients pin to the right pool.
- Keep healthcheck intervals and timeouts balanced to avoid flapping on slow links.
- Enable `LOADBALANCER_UPSTREAM_RESOLVE` when pointing to hostnames that may change via DNS.
- Tune keepalive values to mirror backend capacity and connection reuse goals.

## Custom Pages <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#custom-pages-pro}

The Custom Pages plugin lets you replace BunkerWeb's built-in pages (error pages, default server page, and antibot challenge pages) with your own custom HTML or Lua templates. This allows you to maintain consistent branding across all user-facing pages served by BunkerWeb.

For Maintenance behavior and customization, see the [Maintenance advanced guide](advanced.md#maintenance-pro).

### Features

- **Per-service custom error pages** and **antibot challenge pages** (captcha, JavaScript check, reCAPTCHA, hCaptcha, Turnstile, mCaptcha, Cap.js).
- **Global custom default server page** for the fallback/default vhost.
- **HTML parsing and Lua template tag balance checks** before a template is accepted.
- **Automatic caching** to `/var/cache/bunkerweb/custom_pages` with change detection to trigger reloads.
- **Per-site or global configuration** through settings/UI or environment variables.

### How It Works

1. On start (or when settings change), the `custom-pages.py` job reads the configured template paths.
2. Each file must exist and be readable by the scheduler; the job validates HTML structure and balanced Lua template tags (`{% %}`, `{{ }}`, `{* *}`).
3. Accepted files are cached under `/var/cache/bunkerweb/custom_pages/<type>.html`; missing/empty settings remove the cached file.
4. NGINX is pointed to the cache directory via `$template_root` when at least one cached page exists, so your templates are served instead of the defaults.

### Configuration Settings

| Setting                          | Default | Context   | Description                                                 |
| -------------------------------- | ------- | --------- | ----------------------------------------------------------- |
| `CUSTOM_MAINTENANCE_PAGE`        |         | multisite | Absolute path to the custom Maintenance page template.      |
| `CUSTOM_ERROR_PAGE`              |         | multisite | Absolute path to the custom error page template.            |
| `CUSTOM_DEFAULT_SERVER_PAGE`     |         | global    | Absolute path to the custom default server page template.   |
| `CUSTOM_ANTIBOT_CAPTCHA_PAGE`    |         | multisite | Absolute path to the custom antibot CAPTCHA challenge page. |
| `CUSTOM_ANTIBOT_JAVASCRIPT_PAGE` |         | multisite | Absolute path to the custom antibot JavaScript check page.  |
| `CUSTOM_ANTIBOT_RECAPTCHA_PAGE`  |         | multisite | Absolute path to the custom antibot reCAPTCHA page.         |
| `CUSTOM_ANTIBOT_HCAPTCHA_PAGE`   |         | multisite | Absolute path to the custom antibot hCaptcha page.          |
| `CUSTOM_ANTIBOT_TURNSTILE_PAGE`  |         | multisite | Absolute path to the custom antibot Turnstile page.         |
| `CUSTOM_ANTIBOT_MCAPTCHA_PAGE`   |         | multisite | Absolute path to the custom antibot mCaptcha page.          |
| `CUSTOM_ANTIBOT_CAPJS_PAGE`      |         | multisite | Absolute path to the custom antibot Cap.js page.            |

### Template Variables Reference

BunkerWeb templates use the [lua-resty-template](https://github.com/bungle/lua-resty-template) engine. The following variables are available depending on the page type:

#### Error Page Variables

These variables are available in custom error page templates (`CUSTOM_ERROR_PAGE`):

| Variable         | Type   | Description                                                  |
| ---------------- | ------ | ------------------------------------------------------------ |
| `title`          | string | Full page title (e.g., `403 - Forbidden`)                    |
| `error_title`    | string | Error title text (e.g., `Forbidden`)                         |
| `error_code`     | string | HTTP status code (e.g., `403`, `404`, `500`)                 |
| `error_text`     | string | Descriptive error message                                    |
| `error_type`     | string | Error category: `client` (4xx) or `server` (5xx)             |
| `error_solution` | string | Suggested solution text                                      |
| `nonce_script`   | string | Nonce value for inline `<script>` tags (CSP compliance)      |
| `nonce_style`    | string | Nonce value for inline `<style>` tags (CSP compliance)       |
| `request_id`     | string | Unique request identifier for debugging                      |
| `client_ip`      | string | Client's IP address                                          |
| `request_time`   | string | Timestamp of the request (format: `YYYY-MM-DD HH:MM:SS UTC`) |

#### Default Server Page Variables

These variables are available in custom default server page templates (`CUSTOM_DEFAULT_SERVER_PAGE`):

| Variable      | Type   | Description                                            |
| ------------- | ------ | ------------------------------------------------------ |
| `nonce_style` | string | Nonce value for inline `<style>` tags (CSP compliance) |

#### Antibot Challenge Page Variables

These variables are available in antibot challenge page templates:

**Common variables (all antibot pages):**

| Variable       | Type   | Description                                             |
| -------------- | ------ | ------------------------------------------------------- |
| `antibot_uri`  | string | Form action URI for submitting the challenge            |
| `nonce_script` | string | Nonce value for inline `<script>` tags (CSP compliance) |
| `nonce_style`  | string | Nonce value for inline `<style>` tags (CSP compliance)  |

**JavaScript challenge (`CUSTOM_ANTIBOT_JAVASCRIPT_PAGE`):**

| Variable | Type   | Description                                  |
| -------- | ------ | -------------------------------------------- |
| `random` | string | Random string used for proof-of-work solving |

**Captcha (`CUSTOM_ANTIBOT_CAPTCHA_PAGE`):**

| Variable  | Type   | Description                                |
| --------- | ------ | ------------------------------------------ |
| `captcha` | string | Base64-encoded captcha image (JPEG format) |

**reCAPTCHA (`CUSTOM_ANTIBOT_RECAPTCHA_PAGE`):**

| Variable            | Type    | Description                                       |
| ------------------- | ------- | ------------------------------------------------- |
| `recaptcha_sitekey` | string  | Your reCAPTCHA site key                           |
| `recaptcha_classic` | boolean | `true` if using classic reCAPTCHA, `false` for v3 |

**hCaptcha (`CUSTOM_ANTIBOT_HCAPTCHA_PAGE`):**

| Variable           | Type   | Description            |
| ------------------ | ------ | ---------------------- |
| `hcaptcha_sitekey` | string | Your hCaptcha site key |

**Turnstile (`CUSTOM_ANTIBOT_TURNSTILE_PAGE`):**

| Variable            | Type   | Description                        |
| ------------------- | ------ | ---------------------------------- |
| `turnstile_sitekey` | string | Your Cloudflare Turnstile site key |

**mCaptcha (`CUSTOM_ANTIBOT_MCAPTCHA_PAGE`):**

| Variable           | Type   | Description            |
| ------------------ | ------ | ---------------------- |
| `mcaptcha_sitekey` | string | Your mCaptcha site key |
| `mcaptcha_url`     | string | Your mCaptcha URL      |

**Cap.js (`CUSTOM_ANTIBOT_CAPJS_PAGE`):**

| Variable        | Type   | Description                   |
| --------------- | ------ | ----------------------------- |
| `capjs_sitekey` | string | Your Cap.js site key          |
| `capjs_url`     | string | Your Cap.js frontend base URL |

### Template Syntax

Templates use Lua template syntax with the following delimiters:

- `{{ variable }}` – Output a variable (HTML-escaped)
- `{* variable *}` – Output a variable (raw, unescaped)
- `{% lua_code %}` – Execute Lua code (conditionals, loops, etc.)
- `{-raw-}` ... `{-raw-}` – Raw block (no processing)

**Important**: Always use nonce attributes for inline scripts and styles to comply with Content Security Policy (CSP):

```html
<style nonce="{*nonce_style*}">
  /* Your CSS here */
</style>
<script nonce="{*nonce_script*}">
  // Your JavaScript here
</script>
```

### Examples

=== "Custom Error Page"

    Create a custom error page template at `/etc/bunkerweb/templates/error.html`:

    ```html
    {-raw-}<!doctype html>
    <html lang="en">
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
            <p>Request ID: <code>{{ request_id }}</code></p>
            {% end %}
            {% if request_time %}
            <p>Time: {{ request_time }}</p>
            {% end %}
          </div>
        </div>
      </body>
    </html>
    {-raw-}
    ```

=== "Custom Captcha Page"

    Create a custom captcha challenge page at `/etc/bunkerweb/templates/captcha.html`:

    ```html
    {-raw-}<!doctype html>
    <html lang="en">
      <head>
        <meta charset="utf-8" />
        <title>Security Check</title>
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
          <h1>🔒 Security Check</h1>
          <p>Please enter the text you see below to continue.</p>
          {-raw-}
          <form method="POST" action="{*antibot_uri*}">
            <img class="captcha-img" src="data:image/jpeg;base64,{*captcha*}" alt="Captcha" />
            {-raw-}
            <input type="text" name="captcha" placeholder="Enter the code" required autocomplete="off" />
            <button type="submit">Verify</button>
          </form>
        </div>
      </body>
    </html>
    {-raw-}
    ```

=== "Custom Default Server Page"

    Create a custom default server page at `/etc/bunkerweb/templates/default.html`:

    ```html
    {-raw-}<!doctype html>
    <html lang="en">
      <head>
        <meta charset="utf-8" />
        <title>Welcome</title>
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
          <h1>🛡️ Protected by BunkerWeb</h1>
          <p>This server is secure and ready.</p>
        </div>
      </body>
    </html>
    {-raw-}
    ```

### Deployment Examples

=== "Linux"

    1. Create your template files in a directory of your choice (e.g., `/opt/bunkerweb/templates/`):

        ```bash
        sudo mkdir -p /opt/bunkerweb/templates
        sudo nano /opt/bunkerweb/templates/error.html
        # Paste your custom error page template
        ```

    2. Configure BunkerWeb by editing `/etc/bunkerweb/variables.env`:

        ```conf
        # Custom error page for all services (or use per-service with prefix)
        CUSTOM_ERROR_PAGE=/opt/bunkerweb/templates/error.html

        # Custom default server page (global only)
        CUSTOM_DEFAULT_SERVER_PAGE=/opt/bunkerweb/templates/default.html

        # Custom captcha page (per-service or global)
        CUSTOM_ANTIBOT_CAPTCHA_PAGE=/opt/bunkerweb/templates/captcha.html
        ```

    3. Reload the BunkerWeb scheduler so it picks up the new templates:

        ```bash
        sudo systemctl reload bunkerweb-scheduler
        ```

=== "Docker"

    The **scheduler** is responsible for reading, validating, and caching your custom templates. Only the scheduler needs access to the template files—BunkerWeb receives the validated configuration automatically.

    1. Create your template files in a local directory (e.g., `./templates/`) and set the correct permissions:

        ```bash
        mkdir templates && \
        chown root:101 templates && \
        chmod 770 templates
        ```

        !!! info "Why UID/GID 101?"
            The scheduler container runs as an **unprivileged user with UID 101 and GID 101**. The directory must be readable by this user for the scheduler to access your templates.

        If the folder already exists:

        ```bash
        chown -R root:101 templates && \
        chmod -R 770 templates
        ```

        When using [Docker in rootless mode](https://docs.docker.com/engine/security/rootless) or [Podman](https://podman.io/), container UIDs/GIDs are remapped. Check your subuid/subgid ranges:

        ```bash
        grep ^$(whoami): /etc/subuid && \
        grep ^$(whoami): /etc/subgid
        ```

        For example, if the range starts at **100000**, the effective GID becomes **100100** (100000 + 100):

        ```bash
        mkdir templates && \
        sudo chgrp 100100 templates && \
        chmod 770 templates
        ```

    2. Mount the templates directory to the **scheduler** and configure the settings on the scheduler (the scheduler acts as the manager and distributes the configuration to BunkerWeb workers). You can mount the templates to any path inside the container:

        ```yaml
        services:
          bunkerweb:
            image: bunkerity/bunkerweb:1.6.21-rc1
            # ... other settings (no environment variables needed here for custom pages)

          bw-scheduler:
            image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
            volumes:
              - ./templates:/custom_templates:ro
            environment:
              - CUSTOM_ERROR_PAGE=/custom_templates/error.html
              - CUSTOM_DEFAULT_SERVER_PAGE=/custom_templates/default.html
              - CUSTOM_ANTIBOT_CAPTCHA_PAGE=/custom_templates/captcha.html
              # ... other settings
        ```

    !!! warning "Scheduler Access Required"
        If the scheduler cannot read the template files (due to missing mount or incorrect permissions), the templates will be silently ignored and the default pages will be used instead. Check the scheduler logs for validation errors.

=== "Kubernetes"

    The **scheduler** is responsible for reading, validating, and caching your custom templates. You need to mount the templates to the scheduler pod.

    1. Create a ConfigMap with your templates:

        ```yaml
        apiVersion: v1
        kind: ConfigMap
        metadata:
          name: bunkerweb-custom-templates
        data:
          error.html: |
            {-raw-}<!doctype html>
            <html lang="en">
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
            <html lang="en">
              <head>
                <meta charset="utf-8" />
                <title>Security Check</title>
                {-raw-}
                <style nonce="{*nonce_style*}">
                  body { font-family: sans-serif; text-align: center; padding: 2rem; }
                </style>
                {-raw-}
              </head>
              <body>
                <h1>Please verify you are human</h1>
                {-raw-}
                <form method="POST" action="{*antibot_uri*}">
                  <img src="data:image/jpeg;base64,{*captcha*}" alt="Captcha" />
                  {-raw-}
                  <input type="text" name="captcha" placeholder="Enter the code" required />
                  <button type="submit">Verify</button>
                </form>
              </body>
            </html>
            {-raw-}
        ```

    2. Mount the templates ConfigMap to the **scheduler** pod and configure the settings as environment variables:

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
                    # ... other settings
                  volumeMounts:
                    - name: custom-templates
                      mountPath: /custom_templates
                      readOnly: true
                  # ... other container settings
              volumes:
                - name: custom-templates
                  configMap:
                    name: bunkerweb-custom-templates
              # ... other pod settings
        ```

    !!! tip "Using the BunkerWeb Ingress Controller"
        If you are using the BunkerWeb Ingress Controller, the scheduler is embedded in the controller. Mount the ConfigMap to the controller pod instead.

### Notes and Troubleshooting

- **Paths must be absolute** and end with a filename; blank values disable the corresponding custom page and remove its cache.
- **If validation fails** (bad HTML or unbalanced Lua tags), the template is skipped and the default page stays active. Check the scheduler logs for details.
- **Cached files** live in `/var/cache/bunkerweb/custom_pages`; updating the source file is enough—the job detects the new hash and reloads NGINX automatically.
- **CSP compliance**: Always use the `nonce_script` and `nonce_style` variables for inline scripts and styles to ensure proper Content Security Policy handling.
- **Testing templates**: You can test your templates locally by rendering them with a Lua template engine before deploying to BunkerWeb.

## Maintenance <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#maintenance-pro}

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/CdBKM77po_c" title="Maintenance" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Maintenance replaces responses from standard reverse-proxy locations with a maintenance page while the application is unavailable. It is opt-in per service, returns `503 Service Unavailable`, and never reaches the upstream. The multisite setting defaults to `no`.

### Enable and apply maintenance mode

Set `USE_MAINTENANCE` to `yes` on an existing multisite service that uses the standard reverse proxy. This fragment shows the relevant environment keys; merge it into your scheduler configuration rather than treating it as a complete Compose file:

```yaml
# Fragment: scheduler environment for one reverse-proxied service
environment:
  app.example.com_USE_REVERSE_PROXY: "yes"
  app.example.com_REVERSE_PROXY_HOST: "http://app:8080"
  app.example.com_USE_MAINTENANCE: "yes"
```

Apply through your normal BunkerWeb integration. The scheduler generates the service configuration and reloads workers. Set `app.example.com_USE_MAINTENANCE` to `no` and apply again to restore proxying. If the reverse-proxy settings already exist, only this setting is needed.

The web UI provides two quick toggles: the wrench icon button in the **Maintenance** column on the services page and the floating wrench button on a service's edit page. Both update the service setting and apply it without a page reload. The edit form remains synchronized, including Easy/Advanced mode and the raw editor, while unrelated unsaved edits stay in place.

The toggles require a writable database and service write access. They are disabled for read-only users, read-only databases, and `USE_UI=yes` services so the built-in UI remains available. They refuse to overwrite an externally managed `USE_MAINTENANCE` value; change it through its owner instead. A toggle is rejected while an application is in progress.

### Request behavior and scope

Maintenance applies only to locations generated from BunkerWeb's standard reverse-proxy configuration, including `REVERSE_PROXY_HOST` and its numbered variants. It does not add proxy locations, modify custom locations, or take ownership of manual rewrite handlers. If custom configuration replaces those handlers or backend variables, integrate the maintenance response yourself.

Maintenance preserves the existing HTTPS policy, so an enabled HTTP-to-HTTPS redirect happens first. On the effective HTTPS origin it returns `503` with `Cache-Control: no-store`, a restrictive Content Security Policy, and `X-Content-Type-Options: nosniff`.

GET, POST, OPTIONS, and WebSocket handshakes receive the maintenance page. BunkerWeb discards the request body, so a POST body is never forwarded or replayed. HEAD receives the same status and headers without a body. Existing WebSockets are not explicitly closed; normal worker shutdown during reload applies.

Maintenance runs before authentication, antibot, and other access checks, so whitelisted clients and detection-mode services still receive it. Local NGINX locations, the internal API, and health endpoints keep their normal behavior. The same applies to `/.well-known/acme-challenge/` and configured Let's Encrypt passthrough. Maintenance preserves this exception; it neither issues certificates nor creates an ACME handler.

### Customize the maintenance page

The bundled page works without Custom Pages. To customize it with Custom Pages, open the Custom Pages editor and choose **Maintenance**. **Easy Mode** edits the maintenance title and message, favicon, footer logo/text, and SVG illustration. The title updates the browser title and heading; an empty title or illustration keeps the default. Preserve the `maintenance-top` and `maintenance-tool` SVG classes for the illustration animation.

In **Advanced Mode**, edit the complete HTML/Lua template. The available variables are:

| Variable       | Purpose                                                          |
| -------------- | ---------------------------------------------------------------- |
| `title`        | `Site under maintenance`, the page title supplied by the plugin. |
| `nonce_style`  | Per-response CSP nonce for inline `<style>` elements.            |
| `nonce_script` | Per-response CSP nonce for inline `<script>` elements.           |

Use the nonce values in every inline style and script, for example `nonce="{* nonce_style *}"`. The response permits embedded images, SVG, and fonts through `data:` URLs and blocks other origins. Embed assets inline or as data URLs; application asset URLs also receive maintenance and cannot load dependencies.

For a file-managed page, set `CUSTOM_MAINTENANCE_PAGE` to an absolute scheduler-readable path. It takes precedence over a UI template and locks that scope in the editor. Without it, a service uses its own UI template or inherits the global template. **Delete** removes a service override and restores inheritance. **Reset** removes the UI template and forces the shipped page, even when a global customization exists. Saving a new service override clears its reset marker. Enable or disable maintenance separately with `USE_MAINTENANCE`.

The Custom Pages job validates HTML and guards against known Lua-template compilation hazards before caching. Invalid source leaves the last accepted cache. An unavailable or failing active page falls back to the bundled page, then a minimal emergency page. Rendering failure never restores proxy traffic.

### Maintenance troubleshooting

- **The toggle is disabled or rejected:** check write permissions, `USE_UI`, and external ownership of `USE_MAINTENANCE`; change externally managed values through their owner.
- **The application still responds:** confirm a standard reverse-proxy location has `USE_REVERSE_PROXY=yes` and `USE_MAINTENANCE=yes`. Local and ACME paths are exceptions.
- **You receive a redirect instead of `503`:** the existing HTTPS policy redirects first; follow the HTTPS URL.
- **The page is bundled:** verify the scheduler-readable file, template validation, and scheduler log; a file setting locks out the UI template.
- **Inline assets or scripts are missing:** embed them and use `nonce_style` or `nonce_script`; application URLs are unavailable.

## OpenID Connect <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#openid-connect-pro}

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/0e4lcXTIIfs" title="OpenID Connect" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

The **OpenID Connect** plugin (PRO) adds Single Sign-On (SSO) in front of your application using the standard OAuth 2.0 / OIDC **Authorization Code** flow.

It runs inside BunkerWeb (NGINX/Lua) and enforces authentication during the **access phase**, so unauthenticated requests are stopped *before* they reach your upstream.

### How the request flow works

When a browser requests a protected URL:

1. If there is no valid session, BunkerWeb redirects the user to the Identity Provider (IdP).
2. The IdP authenticates the user and redirects back to BunkerWeb on `OPENIDC_REDIRECT_URI` (default: `/callback`) with an authorization code.
3. BunkerWeb exchanges the code for tokens at the IdP token endpoint.
4. Tokens are validated (issuer, audience, expiry, `iat` with slack, and signature using JWKS).
5. A session is created and the browser is redirected back to the original URL.

```mermaid
sequenceDiagram
  participant B as Browser
  participant BW as BunkerWeb (OpenIDC)
  participant IdP as Identity Provider
  participant Up as Upstream

  B->>BW: GET /protected
  alt Not authenticated
    BW-->>B: 302 Redirect to IdP authorize endpoint
    B->>IdP: Authorization request (nonce/PKCE optional)
    IdP-->>B: 302 Redirect to /callback?code=...
    B->>BW: GET /callback?code=...
    BW->>IdP: Token request (code exchange)
    IdP-->>BW: ID token + access token (+ refresh token)
    BW-->>B: 302 Redirect back to original URL
  end
  B->>BW: GET /protected (authenticated)
  BW->>Up: Forward request (+ optional identity header)
  Up-->>BW: Response
  BW-->>B: Response
```

!!! warning "Callback URL must match the IdP client configuration"
    Register the full callback URL on the IdP side (scheme + host + path). For example with default settings: `https://app.example.com/callback`.

### Settings (explained)

!!! info "Required settings"
    At minimum, `OPENIDC_DISCOVERY` and `OPENIDC_CLIENT_ID` must be set for the plugin to operate.

#### Core enablement

- `USE_OPENIDC` (default: `no`): enable or disable OpenID Connect authentication for the site.

#### Identity Provider (IdP) + client registration

- `OPENIDC_DISCOVERY`: discovery URL (e.g. `https://idp.example.com/.well-known/openid-configuration`).
- `OPENIDC_CLIENT_ID`: OAuth 2.0 client identifier registered with the IdP.
- `OPENIDC_CLIENT_SECRET`: OAuth 2.0 client secret (used by `basic`, `post`, and `secret_jwt`).

#### Callback / redirect

- `OPENIDC_REDIRECT_URI` (default: `/callback`): callback path used by the IdP after authentication (must be registered on the IdP).

#### Scopes and authorization parameters

- `OPENIDC_SCOPE` (default: `openid email profile`): space-separated list of scopes to request.
- `OPENIDC_AUTHORIZATION_PARAMS`: extra authorization parameters as comma-separated `key=value` pairs.

#### Security hardening

- `OPENIDC_USE_NONCE` (default: `yes`): add a nonce to authorization requests.
- `OPENIDC_USE_PKCE` (default: `no`): enable PKCE for the Authorization Code flow.
- `OPENIDC_IAT_SLACK` (default: `120`): allowed clock skew in seconds for token validation.
- `OPENIDC_ACCEPT_UNSUPPORTED_ALG` (default: `no`): accept tokens with unsupported algorithms (not recommended).
- `OPENIDC_FORCE_REAUTHORIZE` (default: `no`): force re-authorization on every request (debug-only).

#### Claim-based access control (ACL)

Claims are key-value pairs in the OIDC token that describe the user (e.g. `email`, `groups`, `sub`). The ACL feature lets you restrict access based on specific claim values.

| Setting                   | Default | Context   | Multiple | Description                                                                                                                             |
| ------------------------- | ------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `OPENIDC_USE_ACL`         | `no`    | multisite | no       | Enable claim-based access control after OIDC authentication. Only users whose claims match the configured rules will be granted access. |
| `OPENIDC_ACL_MATCH_MODE`  | `all`   | multisite | no       | How multiple ACL rules are evaluated. `all` = every rule must pass (AND). `any` = at least one rule must pass (OR).                     |
| `OPENIDC_ACL_DENIED_URL`  |         | multisite | no       | URL to redirect to when access is denied by ACL. If empty, returns a 403 Forbidden response.                                            |
| `OPENIDC_ACL_CLAIM`       |         | multisite | yes      | Name of the OIDC claim to check (e.g. `groups`, `email`, `sub`). Paired with `OPENIDC_ACL_CLAIM_VALUE`.                                 |
| `OPENIDC_ACL_CLAIM_VALUE` |         | multisite | yes      | Expected value for the claim. For array claims (e.g. `groups`), checks membership. For string claims, checks strict equality.           |

!!! tip "Multiple ACL rules"
    Use numeric suffixes to define multiple rules. Each `OPENIDC_ACL_CLAIM` / `OPENIDC_ACL_CLAIM_VALUE` pair forms one rule:

    ```yaml
    OPENIDC_USE_ACL: "yes"
    OPENIDC_ACL_MATCH_MODE: "any"
    OPENIDC_ACL_CLAIM: "groups"
    OPENIDC_ACL_CLAIM_VALUE: "engineering"
    OPENIDC_ACL_CLAIM_1: "email"
    OPENIDC_ACL_CLAIM_VALUE_1: "admin@example.com"
    ```

    With `OPENIDC_ACL_MATCH_MODE=any`, access is granted if the user is in the `engineering` group **or** has the email `admin@example.com`. With `all`, both conditions must be true.

#### Session/token lifecycle

- `OPENIDC_REFRESH_SESSION_INTERVAL`: interval in seconds to silently re-authenticate/refresh the session (empty disables).
- `OPENIDC_ACCESS_TOKEN_EXPIRES_IN` (default: `3600`): default access token lifetime if not provided by the IdP.
- `OPENIDC_RENEW_ACCESS_TOKEN_ON_EXPIRY` (default: `yes`): renew access token using refresh token when expired.

#### Token endpoint authentication settings

- `OPENIDC_TOKEN_ENDPOINT_AUTH_METHOD` (default: `basic`): `basic`, `post`, `secret_jwt`, `private_key_jwt`.
- `OPENIDC_CLIENT_RSA_PRIVATE_KEY`: required when using `private_key_jwt`.
- `OPENIDC_CLIENT_RSA_PRIVATE_KEY_ID`: optional `kid` for `private_key_jwt`.
- `OPENIDC_CLIENT_JWT_ASSERTION_EXPIRES_IN`: JWT assertion lifetime in seconds.

#### Logout behavior

- `OPENIDC_LOGOUT_PATH` (default: `/logout`): local logout path handled by BunkerWeb.
- `OPENIDC_REVOKE_TOKENS_ON_LOGOUT` (default: `no`): revoke tokens at the IdP during logout.
- `OPENIDC_REDIRECT_AFTER_LOGOUT_URI`: redirect after local logout (empty uses IdP default behavior).
- `OPENIDC_POST_LOGOUT_REDIRECT_URI`: redirect after IdP logout completes (if supported).

#### Connectivity and TLS to the IdP

- `OPENIDC_TIMEOUT_CONNECT|SEND|READ` (default: `10000` ms each): timeouts for IdP HTTP calls.
- `OPENIDC_SSL_VERIFY` (default: `yes`): verify IdP TLS certificates.
- `OPENIDC_KEEPALIVE` (default: `yes`): keepalive for IdP connections.
- `OPENIDC_HTTP_PROXY` / `OPENIDC_HTTPS_PROXY`: proxies for IdP calls.

#### Forwarding identity to upstreams

- `OPENIDC_USER_HEADER` (default: `X-User`): header used to pass identity to the upstream (empty disables).
- `OPENIDC_USER_HEADER_CLAIM` (default: `sub`): claim to extract for the user header value.
- `OPENIDC_DISPLAY_CLAIM` (default: `preferred_username`): claim used for display in logs/metrics.

#### Caching

- `OPENIDC_DISCOVERY_DICT_SIZE` (default: `1m`): shared dict size for discovery cache.
- `OPENIDC_JWKS_DICT_SIZE` (default: `1m`): shared dict size for JWKS cache.

!!! tip "Redis session storage"
    When `USE_REDIS=yes` is configured globally in BunkerWeb, the OpenIDC plugin stores sessions in Redis instead of cookies (with automatic fallback to cookies if Redis becomes unavailable). This is the recommended mode for multi-instance / HA deployments.

### Discovery + JWKS caching

The plugin uses `OPENIDC_DISCOVERY` (the IdP `.well-known/openid-configuration` URL) to discover endpoints, then fetches and caches JWKS keys to validate token signatures.

Discovery and JWKS data are cached in NGINX shared dictionaries. If you have many tenants/IdPs or large key sets, increase:

- `OPENIDC_DISCOVERY_DICT_SIZE` (global)
- `OPENIDC_JWKS_DICT_SIZE` (global)

### Sessions (cookies vs Redis)

By default, sessions are stored as secure cookies managed by the OpenID Connect library.

If `USE_REDIS=yes` is enabled globally in BunkerWeb and Redis is configured, the plugin automatically switches to **Redis-backed sessions** (with automatic fallback to cookie sessions if Redis is temporarily unavailable). This is recommended for load-balanced / HA deployments and avoids cookie size limits when token payloads are large.

### Forwarding user identity to the upstream

If `OPENIDC_USER_HEADER` is set (default: `X-User`), the plugin injects a header value extracted from a claim (default: `OPENIDC_USER_HEADER_CLAIM=sub`).

Important security behavior:

- The plugin **clears any incoming** header matching `OPENIDC_USER_HEADER` to prevent client-side spoofing.
- If the configured claim is missing, the header is not set.
- Set `OPENIDC_USER_HEADER` to an empty value to disable identity forwarding.

!!! tip "Choosing a claim"
    Prefer stable identifiers that are present in tokens (e.g. `sub`, `email`, `preferred_username`). Claims are read from the ID token first, then from userinfo if present.

### Logout

Logout requests are handled on `OPENIDC_LOGOUT_PATH` (default: `/logout`).

- To revoke tokens at the IdP during logout, set `OPENIDC_REVOKE_TOKENS_ON_LOGOUT=yes`.
- Use `OPENIDC_REDIRECT_AFTER_LOGOUT_URI` and `OPENIDC_POST_LOGOUT_REDIRECT_URI` to control browser redirects after logout.

### Token endpoint authentication

Most IdPs work with the default `OPENIDC_TOKEN_ENDPOINT_AUTH_METHOD=basic` (client secret in HTTP Basic auth). Advanced methods are also supported:

- `post`
- `secret_jwt`
- `private_key_jwt` (requires `OPENIDC_CLIENT_RSA_PRIVATE_KEY`, optional `OPENIDC_CLIENT_RSA_PRIVATE_KEY_ID`)

### Minimal configuration examples

Minimum required settings per protected service:

- `USE_OPENIDC=yes`
- `OPENIDC_DISCOVERY=...`
- `OPENIDC_CLIENT_ID=...`
- `OPENIDC_CLIENT_SECRET=...` (or a JWT key configuration for `private_key_jwt`)

Common hardening/tuning options:

- `OPENIDC_USE_NONCE=yes` (default)
- `OPENIDC_USE_PKCE=yes`
- `OPENIDC_IAT_SLACK=...` if you have clock skew
- `OPENIDC_TIMEOUT_CONNECT|SEND|READ` to match IdP latency
- `OPENIDC_SSL_VERIFY=yes` (default)

### Troubleshooting

- **403 with "Authentication failed"**: most commonly a wrong discovery URL, a callback URL mismatch on the IdP side, or the IdP being unreachable.
- **Clock skew / "token not yet valid"**: ensure NTP is enabled; tune `OPENIDC_IAT_SLACK` if needed.
- **No user header injected**: verify the claim name in `OPENIDC_USER_HEADER_CLAIM` exists in the ID token/userinfo.
- **Multi-instance deployments**: enable `USE_REDIS=yes` and configure `REDIS_HOST` (or Sentinel) so sessions are shared.

## SAML <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#saml-pro}

The **SAML** plugin (PRO) makes BunkerWeb a SAML 2.0 service provider (SP) for browser SSO. It accepts an IdP response whose assertion is covered by a trusted signature, creates a session, and can expose selected attributes to the protected upstream as headers. It supports BunkerWeb 1.6.14 and later 1.6.x releases.

### Prerequisites and trust material

Use a public HTTPS origin for each protected service, such as `https://app.example.com`, with no trailing slash, path, or query string. A nonstandard HTTPS port is allowed. SAML needs three pieces of PEM material:

- an **unencrypted RSA private key** for the SP;
- the matching SP certificate in PEM format; and
- the IdP's PEM signing certificate, which BunkerWeb trusts when it verifies assertions.

The SP key and certificate must match and must be RSA keys of at least 2048 bits. The IdP SSO URL and, when supplied, the IdP SLO URL must use HTTPS. Keep the private key secret; BunkerWeb uses it to sign authentication and logout requests.

### Configure SAML in the UI

Open **SAML** for the target service and choose its scope. The form groups settings into IdP, SP, session, identity headers, and ACL sections. Use this order:

1. Enable `USE_SAML` for the service.
2. Enter the public SP origin, SP entity ID, SP certificate, and unencrypted RSA private key.
3. Enter the IdP entity ID, HTTPS SSO URL, trusted PEM signing certificate, and optional HTTPS SLO URL. An empty SLO URL uses the SSO URL.
4. Keep the default local paths unless they conflict with an existing route. Save and apply the configuration.
5. Use **Export metadata** to download or display BunkerWeb's SP metadata, then register that metadata and the exact ACS/SLO URLs with the IdP.
6. Configure identity attributes and ACL rules, then save and apply again.

BunkerWeb exports SP metadata; it does not import or automatically refresh IdP metadata. Configure the IdP fields and certificates first, then export metadata to avoid a circular setup.

### Browser request flow

An SP-initiated login signs the AuthnRequest with the SP private key and sends it to the IdP using HTTP-Redirect. The IdP returns a response whose assertion is covered by its signature to the ACS with HTTP-POST. BunkerWeb validates correlation, destination, issuer, assertion timestamps, signature, and replay state before creating a session. The original request body is not replayed.

```mermaid
sequenceDiagram
  participant B as Browser
  participant BW as BunkerWeb (SAML SP)
  participant IdP as Identity Provider
  participant Up as Upstream

  B->>BW: GET /protected
  BW-->>B: 302 signed HTTP-Redirect AuthnRequest
  B->>IdP: GET SSO URL with SAMLRequest
  IdP-->>B: 200/POST SAMLResponse with signature-protected assertion
  B->>BW: POST ACS with SAMLResponse
  BW->>BW: Validate signature, issuer, destination, expiry, replay
  BW-->>B: 302 /protected with session cookie
  B->>BW: GET /protected
  BW->>Up: Request plus configured identity headers
  Up-->>BW: Response
  BW-->>B: Response
```

### Endpoints

All endpoint paths are local paths on the public SP origin. The defaults are multisite settings and can be changed when available to the service.

| Endpoint                         | Setting              | Default          | Method and purpose                                                                  |
| -------------------------------- | -------------------- | ---------------- | ----------------------------------------------------------------------------------- |
| SP metadata                      | `SAML_METADATA_PATH` | `/saml/metadata` | `GET` or `HEAD`; publishes SP entity, ACS, SLO, and signing certificate metadata.   |
| Assertion Consumer Service (ACS) | `SAML_ACS_PATH`      | `/saml/acs`      | `POST`; receives the IdP response whose assertion is covered by its signature.      |
| Local logout                     | `SAML_LOGOUT_PATH`   | `/saml/logout`   | Starts local logout; an authenticated session triggers a signed IdP logout request. |
| Single Logout Service (SLS)      | `SAML_SLS_PATH`      | `/saml/sls`      | `GET` or `POST`; receives an IdP logout request or response.                        |

`SAML_LOGOUT_REDIRECT` (default `/`) is the local path used after logout. Keep all four endpoint paths distinct and free of query strings, fragments, backslashes, whitespace, or traversal segments.

### Keycloak 26.5.2 registration

The [Keycloak 26.5.2 SAML client guide](https://github.com/keycloak/keycloak/blob/26.5.2/docs/documentation/server_admin/topics/clients/saml/proc-creating-saml-client.adoc) uses the **Settings**, **Keys**, and **Advanced** client tabs. Use the following values for BunkerWeb's default endpoint layout. Replace `https://app.example.com` with the exact `SAML_SP_BASE_URL`.

Create an enabled SAML client with these registration values. In the Keycloak UI, **Enabled** and **Front channel logout** are on (`true`); the client protocol is `SAML`.

| Client setting       | Value                                                                     |
| -------------------- | ------------------------------------------------------------------------- |
| Client ID            | `https://app.example.com/saml/metadata`                                   |
| Protocol             | `SAML`                                                                    |
| Enabled              | `true`                                                                    |
| Front channel logout | `true`                                                                    |
| Valid redirect URIs  | `https://app.example.com/saml/acs` and `https://app.example.com/saml/sls` |

In the client settings, require signed assertions and documents, require client signatures, select **RSA_SHA256**, and enable **Force POST Binding**. Leave **Encrypt Assertions** off: BunkerWeb requires the assertion to be covered by a trusted IdP signature, either on the assertion or on the entire response, and does not accept encrypted assertions. On **Keys**, enable **Client Signature Required**. Set **Use metadata descriptor URL** to **OFF** and provide the SP certificate manually, so Keycloak can verify BunkerWeb's signed requests without an IdP metadata import cycle. In **Advanced**, set the **Assertion Consumer Service POST Binding URL** to `/saml/acs` and both the **Logout Service POST Binding URL** and **Logout Service Redirect Binding URL** to `/saml/sls` on the public origin. Set the Name ID format to `username` and force that format.

The corresponding client attributes are:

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

Add protocol mappers for `email`, `groups`, and `name`. For each mapper, use `protocol: "saml"`, `protocolMapper: "saml-user-attribute-mapper"`, and `consentRequired: false`; set `config.user.attribute` and `config.attribute.name` to the same attribute, and `config.attribute.nameformat` to `Basic`. Ensure the IdP user actually has these attributes; a missing claim produces no corresponding upstream header.

### Settings (explained)

Defaults below come from the SAML plugin settings. Empty defaults are shown as `empty`.

#### Enablement, trust, and routes

| Setting                | Default          | Purpose                                             |
| ---------------------- | ---------------- | --------------------------------------------------- |
| `USE_SAML`             | `no`             | Enable SAML for the service.                        |
| `SAML_SP_ENTITY_ID`    | `empty`          | SP issuer and client identifier.                    |
| `SAML_SP_BASE_URL`     | `empty`          | Public HTTPS origin with no path or query.          |
| `SAML_IDP_ENTITY_ID`   | `empty`          | Trusted IdP issuer.                                 |
| `SAML_IDP_SSO_URL`     | `empty`          | HTTPS IdP login endpoint.                           |
| `SAML_IDP_SLO_URL`     | `empty`          | HTTPS IdP logout endpoint; empty uses SSO.          |
| `SAML_SP_CERT`         | `empty`          | Matching SP certificate in PEM format.              |
| `SAML_SP_PRIVATE_KEY`  | `empty`          | Unencrypted matching RSA private key in PEM format. |
| `SAML_IDP_CERT`        | `empty`          | Trusted IdP signing certificate in PEM format.      |
| `SAML_ACS_PATH`        | `/saml/acs`      | Local ACS path.                                     |
| `SAML_LOGOUT_PATH`     | `/saml/logout`   | Local logout path.                                  |
| `SAML_SLS_PATH`        | `/saml/sls`      | Local SLS callback path.                            |
| `SAML_METADATA_PATH`   | `/saml/metadata` | Local SP metadata path.                             |
| `SAML_LOGOUT_REDIRECT` | `/`              | Local path after logout.                            |

#### Sessions and identity headers

| Setting                         | Default  | Purpose                                                              |
| ------------------------------- | -------- | -------------------------------------------------------------------- |
| `SAML_CLOCK_SKEW`               | `60`     | Allowed assertion clock skew in seconds; valid range is 0–300.       |
| `SAML_SESSION_IDLE_TIMEOUT`     | `900`    | Idle session lifetime in seconds; valid range is 1–86400.            |
| `SAML_SESSION_ABSOLUTE_TIMEOUT` | `3600`   | Maximum session lifetime in seconds; valid range is 1–86400.         |
| `SAML_USER_HEADER`              | `X-User` | Upstream header for the user value; empty disables it.               |
| `SAML_USER_ATTRIBUTE`           | `NameID` | Attribute for the user value; `NameID` means the subject identifier. |
| `SAML_EMAIL_HEADER`             | `empty`  | Upstream header for email; empty disables it.                        |
| `SAML_EMAIL_ATTRIBUTE`          | `email`  | Attribute for email; `NameID` means the subject identifier.          |
| `SAML_GROUPS_HEADER`            | `empty`  | Upstream header for groups; empty disables it.                       |
| `SAML_GROUPS_ATTRIBUTE`         | `groups` | Attribute for groups; `NameID` means the subject identifier.         |
| `SAML_NAME_HEADER`              | `empty`  | Upstream header for display name; empty disables it.                 |
| `SAML_NAME_ATTRIBUTE`           | `name`   | Attribute for display name; `NameID` means the subject identifier.   |
| `SAML_GROUPS_SEPARATOR`         | `,`      | Joins multiple values in a header.                                   |

Before authentication, BunkerWeb clears each configured SAML identity header from the incoming request. It adds a header only after a valid response and only when the mapped attribute exists. Header names must be unique, syntactically valid, and cannot use routing or security-sensitive prefixes such as `X-Forwarded-*`, `Proxy-*`, or `Sec-*`. These headers carry identity to the protected upstream; they do not log a user into the BunkerWeb Web UI.

#### Attribute ACL

| Setting               | Default | Purpose                                                      |
| --------------------- | ------- | ------------------------------------------------------------ |
| `SAML_ACL_RULE_COUNT` | `empty` | Explicit numbered rule count; `0` clears the list.           |
| `SAML_USE_ACL`        | `no`    | Enable attribute-based access control after SAML validation. |
| `SAML_ACL_MATCH_MODE` | `all`   | Combine rules with `all` or `any`.                           |
| `SAML_ACL_DENIED_URL` | `empty` | Redirect on denial; empty returns the deny status.           |
| `SAML_ACL_ATTRIBUTE`  | `empty` | Attribute name for an ACL rule.                              |
| `SAML_ACL_VALUE`      | `empty` | Required value for an ACL rule.                              |

For example, this service requires both membership in `engineering` and the administrator email:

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

The first pair is `_1` and the second is `_2`; the UI numbers rules from 1. With an explicit count of `2`, both pairs are required; an absent attribute denies access, while an empty configured value is a denial. With `all`, every rule must match; with `any`, one matching rule is enough. With no rules, all authenticated users are allowed. At a service scope, the UI inherits the global rule list until you choose a service list; saving a service list replaces that inherited list, including when the replacement is explicitly empty. Leave `SAML_ACL_RULE_COUNT` empty to discover numbered rules up to the first 100 slots. Set it to `0` to clear all rules. An invalid mode or malformed explicit list fails closed. `SAML_ACL_DENIED_URL` redirects when set; otherwise BunkerWeb returns its denial status.

#### Replay protection

| Setting                 | Default | Context | Purpose                                                       |
| ----------------------- | ------- | ------- | ------------------------------------------------------------- |
| `SAML_REPLAY_DICT_SIZE` | `10m`   | global  | Shared-memory capacity for replay protection on one instance. |

Each accepted assertion ID is added atomically to the replay store for the time it could still be accepted. The pending AuthnRequest ID is a separate session correlation value. On one instance, increase `SAML_REPLAY_DICT_SIZE` when the shared dictionary is too small. For replicas, enable the core `USE_REDIS=yes` session mode and point every instance at the same Redis service so replay keys use the shared store. Also keep the core `SESSIONS_SECRET` identical on every replica; otherwise a session created by one worker cannot be read by another. Sessions use secure, host-only cookies by default, with `HttpOnly`, `Secure`, and `SameSite=None`. With Redis enabled, session data moves to a namespaced Redis store instead of the cookie. The IdP's `SessionNotOnOrAfter` can end a session earlier than the configured timeouts. A consumed assertion remains consumed if a later callback step fails.

### Logout

Requesting `SAML_LOGOUT_PATH` clears the authenticated state, saves a pending logout correlation, and starts front-channel SLO. BunkerWeb sends a signed Redirect-binding logout request. After a valid signed LogoutResponse, it destroys the local session and redirects the browser to `SAML_LOGOUT_REDIRECT`. An IdP-initiated LogoutRequest can arrive at `SAML_SLS_PATH`; the SLS validates the issuer, destination, NameID, session index, and replay state, destroys the local session, and returns a signed response to the IdP. If no local session exists, the logout route destroys the empty session and redirects locally.

### Limits and troubleshooting

SAML currently supports SP-initiated browser login with a signed Redirect AuthnRequest and a POST ACS response. It does not support IdP-initiated login, encrypted assertions, or automatic IdP metadata import and refresh. Keep the IdP configured to sign documents/assertions and send the response with POST binding. Authentication and logout POST bodies are limited to 256 KiB; oversized requests are rejected before processing.

- **The UI will not enable SAML:** check the HTTPS origin, all three certificates/keys, matching RSA key and certificate, IdP entity/SSO values, and the four distinct local paths. An invalid configuration is rejected and the request fails closed with `503`; no request reaches the upstream.
- **The IdP rejects the AuthnRequest:** compare the SP entity ID, exact ACS/SLS URLs, SP certificate, RSA-SHA256 setting, and client-signature requirement. In Keycloak, check **Use metadata descriptor URL** is off and the manually supplied SP certificate is current.
- **The ACS returns an error or 503:** verify the IdP signing certificate, assertion signature coverage, issuer, destination, clock synchronization, response binding, pending request correlation, and that the assertion ID has not already been consumed. Check that the IdP sends the mapped attributes.
- **A user authenticates but receives a denial:** enable the expected ACL attributes, confirm numbered pairs and `SAML_ACL_RULE_COUNT`, and check `all` versus `any`. An empty attribute value or missing claim can deny by design.
- **A session disappears behind a load balancer:** use the same Redis store and core session secret on every replica. Redis must be available when `USE_REDIS=yes`; replay protection and sessions do not silently fall back to per-worker state.

## LDAP SSO <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#ldap-sso-pro}

STREAM support :x:

The **LDAP SSO** plugin adds LDAP-based Single Sign-On to your BunkerWeb services. It provides a login form, authenticates users against an LDAP directory, creates a session, and optionally forwards the authenticated username to your upstream via a configurable header.

The plugin supports two authentication modes:

- **Search-then-bind mode** (recommended, also called "enterprise search mode"): a service account searches the directory for the user, then binds as the found DN to verify the password. Enabled when `LDAP_USER_SEARCH_BASE_DN` is set.
- **Direct bind mode**: constructs the user DN from a template (`LDAP_USER_DN_TEMPLATE`) and binds directly. Used as fallback when search mode is not configured.

### Features

- **LDAP/LDAPS/STARTTLS:** connect over plain LDAP, LDAPS (TLS from start), or STARTTLS upgrade.
- **Search-then-bind mode:** service account performs user discovery with configurable search base, filter, scope, and size/time limits.
- **Direct bind fallback:** DN template-based authentication when search mode is not needed.
- **Authorization filter:** optional extra LDAP filter to restrict access beyond basic authentication.
- **Connection pooling:** keepalive with configurable pool size and timeout to reduce LDAP round-trips.
- **Session management:** configurable TTL with automatic session cleanup.
- **User header forwarding:** pass the authenticated username to upstreams via a configurable header (default: `X-User`).
- **Login/logout paths:** dedicated endpoints for authentication and session termination.

!!! danger "Credentials are sent in plaintext by default"
    With the default settings (`LDAP_LDAPS=no`, `LDAP_STARTTLS=no`), user passwords are transmitted in cleartext to the LDAP server. **Always enable `LDAP_LDAPS=yes` (with `LDAP_PORT=636`) or `LDAP_STARTTLS=yes` in production.** Keep `LDAP_SSL_VERIFY=yes` to prevent TLS downgrade attacks.

### Configuration

**Core settings**

| Setting           | Default | Context   | Multiple | Description                                              |
| ----------------- | ------- | --------- | -------- | -------------------------------------------------------- |
| `USE_LDAP`        | `no`    | multisite | no       | Enable or disable LDAP SSO authentication.               |
| `LDAP_HOST`       |         | multisite | no       | LDAP server hostname or IP address.                      |
| `LDAP_PORT`       | `389`   | multisite | no       | LDAP server port (389 for LDAP/STARTTLS, 636 for LDAPS). |
| `LDAP_LDAPS`      | `no`    | multisite | no       | Use LDAPS (TLS from connection start).                   |
| `LDAP_STARTTLS`   | `no`    | multisite | no       | Use STARTTLS upgrade on LDAP connection.                 |
| `LDAP_SSL_VERIFY` | `yes`   | multisite | no       | Verify server TLS certificate.                           |
| `LDAP_TIMEOUT`    | `10000` | multisite | no       | LDAP socket timeout in milliseconds.                     |

**Connection pooling**

| Setting                    | Default | Context   | Multiple | Description                               |
| -------------------------- | ------- | --------- | -------- | ----------------------------------------- |
| `LDAP_KEEPALIVE_TIMEOUT`   | `60000` | multisite | no       | LDAP keepalive timeout in milliseconds.   |
| `LDAP_KEEPALIVE_POOL_SIZE` | `10`    | multisite | no       | LDAP keepalive connection pool size.      |
| `LDAP_KEEPALIVE_POOL_NAME` |         | multisite | no       | Optional custom LDAP keepalive pool name. |

**Enterprise search mode**

| Setting                           | Default                                                                                                                 | Context   | Multiple | Description                                                                                                                                                                    |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `LDAP_BIND_DN`                    |                                                                                                                         | multisite | no       | Service account DN used to perform LDAP user searches.                                                                                                                         |
| `LDAP_BIND_PASSWORD`              |                                                                                                                         | multisite | no       | Password for the LDAP bind DN service account.                                                                                                                                 |
| `LDAP_USER_SEARCH_BASE_DN`        |                                                                                                                         | multisite | no       | Base DN for user discovery search (enables enterprise search mode when set).                                                                                                   |
| `LDAP_USER_SEARCH_FILTER`         | `(&(objectClass=person)(\|(uid={username})(mail={username})(sAMAccountName={username})(userPrincipalName={username})))` | multisite | no       | LDAP user search filter template. Use `{username}` placeholder.                                                                                                                |
| `LDAP_AUTHZ_FILTER`               |                                                                                                                         | multisite | no       | Optional extra LDAP authorization filter (AND-ed with user search filter).                                                                                                     |
| `LDAP_USER_SEARCH_SCOPE`          | `subtree`                                                                                                               | multisite | no       | LDAP search scope: `base`, `onelevel`, or `subtree`.                                                                                                                           |
| `LDAP_USER_SEARCH_DEREF_ALIASES`  | `always`                                                                                                                | multisite | no       | LDAP alias dereferencing mode: `always`, `never`, `in_searching`, or `finding_base`.                                                                                           |
| `LDAP_USER_SEARCH_SIZE_LIMIT`     | `10`                                                                                                                    | multisite | no       | Maximum number of LDAP entries returned by user search.                                                                                                                        |
| `LDAP_USER_SEARCH_TIME_LIMIT`     | `10`                                                                                                                    | multisite | no       | Maximum LDAP user search time in seconds.                                                                                                                                      |
| `LDAP_USER_SEARCH_ATTRIBUTES`     | `dn`                                                                                                                    | multisite | no       | Attributes requested during user search (space separated).                                                                                                                     |
| `LDAP_USER_SEARCH_DN_FIELD`       | `object_name`                                                                                                           | multisite | no       | Field name in search response to extract user DN. The default `object_name` is the DN field returned by the underlying LDAP library; you typically do not need to change this. |
| `LDAP_USER_SEARCH_REQUIRE_UNIQUE` | `yes`                                                                                                                   | multisite | no       | Require exactly one search result before authenticating user.                                                                                                                  |

**Direct bind mode**

| Setting                 | Default                                      | Context   | Multiple | Description                                                                |
| ----------------------- | -------------------------------------------- | --------- | -------- | -------------------------------------------------------------------------- |
| `LDAP_USER_DN_TEMPLATE` | `uid={username},ou=people,dc=example,dc=com` | multisite | no       | User DN template used for direct bind. Must include `{username}` when set. |

**Session and paths**

| Setting                      | Default              | Context   | Multiple | Description                                                                        |
| ---------------------------- | -------------------- | --------- | -------- | ---------------------------------------------------------------------------------- |
| `LDAP_USERNAME_REGEX`        | `^[A-Za-z0-9@._-]+$` | multisite | no       | PCRE regex used to validate submitted usernames.                                   |
| `LDAP_LOGIN_PATH`            | `/ldap/login`        | multisite | no       | Login page path exposed by the LDAP plugin.                                        |
| `LDAP_LOGOUT_PATH`           | `/ldap/logout`       | multisite | no       | Logout path exposed by the LDAP plugin.                                            |
| `LDAP_SESSION_TTL`           | `3600`               | multisite | no       | LDAP session validity duration in seconds.                                         |
| `LDAP_REALM`                 | `LDAP SSO`           | multisite | no       | Authentication realm displayed on LDAP login form.                                 |
| `LDAP_USER_HEADER`           | `X-User`             | multisite | no       | Header to pass authenticated username to upstream (empty to disable).              |
| `LDAP_REDIRECT_AFTER_LOGIN`  | `/`                  | multisite | no       | Fallback relative path after successful login when no redirect target is provided. |
| `LDAP_REDIRECT_AFTER_LOGOUT` | `/`                  | multisite | no       | Relative path to redirect users to after logout.                                   |

### Quick Start

1. Set the minimum values per protected service:
    - `USE_LDAP=yes`
    - `LDAP_HOST=ldap.example.com`
2. For enterprise search mode (recommended), also set:
    - `LDAP_BIND_DN=cn=readonly,dc=example,dc=com`
    - `LDAP_BIND_PASSWORD=secret` (use [Docker secrets](integrations.md#docker) in production)
    - `LDAP_USER_SEARCH_BASE_DN=ou=people,dc=example,dc=com`
3. For direct bind mode, adjust `LDAP_USER_DN_TEMPLATE` to match your directory structure.
4. Optionally restrict access with `LDAP_AUTHZ_FILTER` (e.g. `(memberOf=cn=allowed,ou=groups,dc=example,dc=com)`).

### Usage Tips

- Prefer search-then-bind mode over direct bind — it supports flexible user lookups across multiple attributes (uid, mail, sAMAccountName, UPN).
- Use LDAPS (`LDAP_LDAPS=yes`) or STARTTLS (`LDAP_STARTTLS=yes`) in production to encrypt credentials in transit.
- When enabling LDAPS (`LDAP_LDAPS=yes`), remember to also set `LDAP_PORT=636`. The port does not change automatically.
- Keep `LDAP_SSL_VERIFY=yes` unless testing with self-signed certificates.
- Tune `LDAP_KEEPALIVE_POOL_SIZE` to match expected concurrent user volume and reduce LDAP connection overhead.
- Set `LDAP_USER_HEADER` to an empty value to disable identity forwarding to upstreams.

## OpenAPI Validator <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#openapi-validator-pro}

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/3oZOO1XdSlc" title="OpenAPI Validator" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

The **OpenAPI Validator** plugin enforces your API contract by validating incoming requests against an OpenAPI / Swagger specification. It ensures the requested path exists, the HTTP method is allowed, and optionally validates query, header, cookie, and path parameters against their schema definitions.

### How It Works

1. A scheduled job (`openapi-download.py`) runs hourly. It fetches and caches the document when the cache is missing or the source or base path has changed.
2. At NGINX init time, the plugin compiles routes from the cached spec and stores them in shared internal storage.
3. During request processing, the plugin matches the request against compiled routes and applies validation.

### Features

- Path and method validation with a `405` response when the method is not allowed.
- Optional parameter validation for query, header, cookie, and path parameters.
- Base path override via `OPENAPI_BASE_PATH` or auto-derivation from the spec.
- Allow or deny requests to paths not listed in the spec.
- Configurable ignore list for endpoints like docs or spec files.
- Requests use cached routes without fetching the spec.

### Configuration

| Setting                      | Default                              | Context   | Multiple | Description                                                               |
| ---------------------------- | ------------------------------------ | --------- | -------- | ------------------------------------------------------------------------- |
| `USE_OPENAPI_VALIDATOR`      | `no`                                 | multisite | no       | Enable OpenAPI route validation for this site.                            |
| `OPENAPI_SPEC`               |                                      | multisite | no       | Absolute path or HTTP(S) URL to the OpenAPI document in JSON/YAML format. |
| `OPENAPI_BASE_PATH`          |                                      | multisite | no       | Optional base path prefix to prepend to every path in the spec.           |
| `OPENAPI_ALLOW_UNSPECIFIED`  | `no`                                 | multisite | no       | Allow requests to paths not listed in the specification.                  |
| `OPENAPI_ALLOW_INSECURE_URL` | `no`                                 | multisite | no       | Allow fetching the OpenAPI spec over plain HTTP (not recommended).        |
| `OPENAPI_IGNORE_URLS`        | `^/docs$ ^/redoc$ ^/openapi\\.json$` | multisite | no       | Space-separated list of URL regexes to bypass OpenAPI validation.         |
| `OPENAPI_MAX_SPEC_SIZE`      | `2M`                                 | global    | no       | Maximum allowed size of the OpenAPI document (accepts suffix k/M/G).      |
| `OPENAPI_VALIDATE_PARAMS`    | `yes`                                | multisite | no       | Validate query, header, cookie, and path parameters against the spec.     |

### Behavior Notes

- `OPENAPI_SPEC` can be a local file or HTTPS URL. HTTP URLs are blocked unless `OPENAPI_ALLOW_INSECURE_URL=yes`.
- If `OPENAPI_BASE_PATH` is empty, the plugin derives the base path from `servers[*].url` (OpenAPI 3) or `basePath` (Swagger 2) when present.
- `HEAD` requests are accepted when `GET` is defined for the same path, and path matching tolerates a trailing slash.
- When a path is missing from the spec and `OPENAPI_ALLOW_UNSPECIFIED=no`, the request is denied using the configured deny status.
- Parameter validation failures are denied and only the first error is recorded to keep logs concise.

### Quick Start

Set the minimum values per protected service:

- `USE_OPENAPI_VALIDATOR=yes`
- `OPENAPI_SPEC=/path/to/openapi.yaml` (or `https://...`)

Optionally allow unknown paths during rollout:

- `OPENAPI_ALLOW_UNSPECIFIED=yes`

In `SECURITY_MODE=block`, the validator denies requests subject to validation while it has no routes and `OPENAPI_ALLOW_UNSPECIFIED=no`. A cached specification that fails decoding or raises a compilation error causes a denial even with `OPENAPI_ALLOW_UNSPECIFIED=yes`. If a download fails, the plugin keeps the previous cached specification. Check the `openapi-download` job on the **Jobs** page.

The hourly `openapi-download` job reuses the cached spec while `OPENAPI_SPEC` and `OPENAPI_BASE_PATH` match. To load an updated spec, give `OPENAPI_SPEC` a new URL or file path.

## Cache <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#cache-pro}

STREAM support :x:

The Cache PRO plugin enables response caching at the reverse proxy level using NGINX `proxy_cache*` directives. It is useful when you want to absorb repeated reads for cacheable content, shield upstreams from bursts, or serve stale content during short backend failures.

**How it works**

1. Each global `CACHE_PATH*` value creates a `proxy_cache_path` directive in the HTTP context.
2. A service starts using the cache only when `CACHE_ZONE` is set to one of the zones declared in `CACHE_PATH*`.
3. Service-level settings then control the cache key, methods, bypass conditions, stale behavior, locking, and validity rules.
4. If `CACHE_HEADER` is set, BunkerWeb adds a response header exposing `$upstream_cache_status` such as `HIT`, `MISS`, `BYPASS`, `EXPIRED`, or `STALE`.

**List of features**

- Reverse-proxy response caching with configurable cache paths and zones.
- Per-service cache activation through `CACHE_ZONE`.
- Optional cache status response header with `$upstream_cache_status`.
- Fine-grained cache controls for bypass, no-cache, keying, methods, locking, stale handling, and revalidation.
- Multiple cache validity rules via repeated `CACHE_VALID*` settings.

**List of settings**

| Setting                     | Default                           | Context   | Multiple | Description                                                              |
| --------------------------- | --------------------------------- | --------- | -------- | ------------------------------------------------------------------------ |
| `CACHE_PATH`                |                                   | global    | yes      | Path and parameters for a cache.                                         |
| `CACHE_ZONE`                |                                   | multisite | no       | Name of cache zone to use (specified in a `CACHE_PATH` setting).         |
| `CACHE_HEADER`              | `X-Cache`                         | multisite | no       | Add a header exposing cache status.                                      |
| `CACHE_BACKGROUND_UPDATE`   | `no`                              | multisite | no       | Refresh expired cache entries in background while serving stale content. |
| `CACHE_BYPASS`              |                                   | multisite | no       | Variables that force a request to skip reading from cache.               |
| `CACHE_NO_CACHE`            | `$http_pragma$http_authorization` | multisite | no       | Variables that prevent storing the upstream response in cache.           |
| `CACHE_KEY`                 | `$scheme$host$request_uri`  | multisite | no       | Cache key used to identify objects.                                      |
| `CACHE_CONVERT_HEAD_TO_GET` | `yes`                             | multisite | no       | Convert `HEAD` requests to `GET` when caching.                           |
| `CACHE_LOCK`                | `no`                              | multisite | no       | Serialize concurrent misses for the same key.                            |
| `CACHE_LOCK_AGE`            | `5s`                              | multisite | no       | Maximum age of a cache lock before requests are allowed upstream.        |
| `CACHE_LOCK_TIMEOUT`        | `5s`                              | multisite | no       | Maximum time to wait on a cache lock before bypassing it.                |
| `CACHE_METHODS`             | `GET HEAD`                        | multisite | no       | HTTP methods eligible for caching.                                       |
| `CACHE_MIN_USES`            | `1`                               | multisite | no       | Number of identical requests before storing the response.                |
| `CACHE_REVALIDATE`          | `no`                              | multisite | no       | Revalidate expired entries with conditional upstream requests.           |
| `CACHE_USE_STALE`           | `off`                             | multisite | no       | Conditions that allow serving stale content.                             |
| `CACHE_VALID`               | `10m`                             | multisite | yes      | Cache duration, optionally scoped to one or more status codes.           |

**Usage example**

1. Define a global cache path and zone:

   ```yaml
   CACHE_PATH: "/var/cache/bunkerweb/proxy levels=1:2 keys_zone=htmlcache:10m max_size=1g inactive=60m use_temp_path=off"
   ```

2. Enable the reverse proxy and attach the zone to a service:

   ```yaml
   www.example.com_USE_REVERSE_PROXY: "yes"
   www.example.com_REVERSE_PROXY_HOST: "http://app:8080"
   www.example.com_CACHE_ZONE: "htmlcache"
   www.example.com_CACHE_HEADER: "X-Cache"
   www.example.com_CACHE_VALID: "200 301 302 10m"
   www.example.com_CACHE_VALID_1: "404 1m"
   ```

3. Add optional controls when needed:

   ```yaml
   www.example.com_CACHE_BYPASS: "$cookie_nocache $arg_nocache"
   www.example.com_CACHE_NO_CACHE: "$http_pragma $http_authorization"
   www.example.com_CACHE_LOCK: "yes"
   www.example.com_CACHE_BACKGROUND_UPDATE: "yes"
   www.example.com_CACHE_USE_STALE: "error timeout updating http_500 http_502 http_503 http_504"
   ```

!!! info "Important behavior"
    - This plugin only applies to reverse-proxied traffic. It does not cache content served directly from local static files or stream/TCP services.
    - `CACHE_ZONE` must match a zone defined in a `CACHE_PATH*` value through `keys_zone=<name>:<size>`.
    - If `CACHE_ZONE` is empty for a service, cache directives are not applied for that service.
    - Use numeric suffixes for repeated values such as `CACHE_PATH_1`, `CACHE_PATH_2`, `CACHE_VALID_1`, and `CACHE_VALID_2`.
    - Keep authenticated or user-specific traffic out of cache unless your `CACHE_KEY` explicitly varies on that state.
    - `CACHE_LOCK=yes` and `CACHE_BACKGROUND_UPDATE=yes` help reduce origin stampedes on hot keys.

## ACME <img src='../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#acme}

STREAM support :white_check_mark:

The **ACME** plugin provides advanced certificate management using the ACME protocol with support for custom Certificate Authorities (Step CA, Vault PKI, Sectigo, Google Trust Services, etc.). It complements the built-in Let's Encrypt plugin by adding custom CA support, DNS-01 and TLS-ALPN-01 challenges, wildcard certificates, certificate monitoring with expiry alerting, Certificate Transparency log monitoring, and enhanced OCSP stapling.

!!! tip "When to use ACME vs the built-in Let's Encrypt plugin"
    Use the built-in Let's Encrypt plugin for Let's Encrypt certificates, including DNS-01 and wildcard certificates. Choose ACME PRO for a custom CA, TLS-ALPN-01, or the certificate dashboard and alerts.

### Features

- **Custom CA support:** use any ACME-compatible Certificate Authority, not just Let's Encrypt.
- **Multiple challenge types:** HTTP-01, DNS-01 (required for wildcards), and TLS-ALPN-01.
- **DNS provider integration:** built-in support for Cloudflare, Route53, DigitalOcean, OVH, and more.
- **External Account Binding (EAB):** for CAs that require pre-registered keys (Sectigo, Google Trust Services).
- **Wildcard certificates:** via DNS-01 challenge.
- **Certificate monitoring:** tracks expiry of all managed certificates (including OSS Let's Encrypt) with configurable alert thresholds.
- **Expiry alerting:** send alerts via webhook or email when certificates approach expiry.
- **Certificate Transparency monitoring:** queries crt.sh to detect unauthorized certificate issuance for your domains.
- **Enhanced OCSP stapling:** proactive OCSP response fetching and caching.
- **Configurable key types:** ECDSA (256/384) or RSA (2048/4096).

### Prerequisites

#### HTTP-01 challenge requires `LETS_ENCRYPT_PASSTHROUGH=yes`

When using `ACME_CHALLENGE=http` (the default), you **must** set `LETS_ENCRYPT_PASSTHROUGH=yes` on the same service.

BunkerWeb's core Let's Encrypt plugin includes both an NGINX location block and a Lua access handler for `/.well-known/acme-challenge/`. Because the NGINX location block matches before any Lua plugin code runs, it intercepts challenge requests before ACME PRO can serve them. Setting `LETS_ENCRYPT_PASSTHROUGH=yes` disables both mechanisms so ACME PRO can handle HTTP-01 challenge tokens correctly.

This is **only needed for HTTP-01**. DNS-01 and TLS-ALPN-01 challenges are not affected.

#### Upstream ACME passthrough (`ACME_PASSTHROUGH`)

If the upstream server behind BunkerWeb already runs its own ACME client and should handle HTTP-01 validation itself, set `ACME_PASSTHROUGH=yes` on the service. ACME PRO will then skip rendering its `/.well-known/acme-challenge/` location block and will not whitelist challenge paths in the `access` phase, so upstream-served validation files reach the CA untouched.

Leave `ACME_PASSTHROUGH=no` (the default) whenever you want ACME PRO to obtain and renew certificates itself. The standard HTTP-01 combo for ACME PRO-managed services is `LETS_ENCRYPT_PASSTHROUGH=yes` (so the OSS core Let's Encrypt plugin yields its challenge location) together with `ACME_PASSTHROUGH=no`. Flip `ACME_PASSTHROUGH=yes` only when the upstream owns the certificate lifecycle — BunkerWeb will not attempt to issue a certificate for that service in this mode.

This setting mirrors the behavior of the OSS core `LETS_ENCRYPT_PASSTHROUGH` and only affects HTTP-01; DNS-01 and TLS-ALPN-01 are unaffected.

#### Plugin execution order

The ACME plugin automatically reorders itself to execute first in the `ssl_certificate` NGINX phase, ensuring TLS-ALPN-01 challenge certificates are served before other certificate-providing plugins (selfsigned, letsencrypt, customcert) can short-circuit the loop.

When using ACME alongside other PRO plugins that depend on valid TLS (e.g., OpenID Connect, UI SSO), it is recommended to explicitly add `acme` right after `customcert` in the relevant phase ordering settings:

```env
PLUGINS_ORDER_SSL_CERTIFICATE=customcert acme letsencrypt selfsigned
PLUGINS_ORDER_INIT=sessions whitelist blacklist greylist bunkernet limit authbasic securitytxt robotstxt crowdsec dnsbl headers customcert acme letsencrypt selfsigned
```

External/PRO plugins not listed in `PLUGINS_ORDER_*` settings are appended alphabetically after explicitly ordered core plugins.

!!! warning "Do not enable both `USE_ACME` and `AUTO_LETS_ENCRYPT` on the same service"
    The ACME plugin and the built-in Let's Encrypt plugin use separate storage and challenge paths, but enabling both on the same service will cause conflicts. Use one or the other per service. In multisite mode, different services can use different plugins — for example, `app1.example.com_USE_ACME=yes` and `app2.example.com_AUTO_LETS_ENCRYPT=yes`.

### Configuration

**Core ACME settings**

| Setting                | Default | Context   | Multiple | Description                                                                                         |
| ---------------------- | ------- | --------- | -------- | --------------------------------------------------------------------------------------------------- |
| `USE_ACME`             | `no`    | multisite | no       | Enable ACME certificate management for this service.                                                |
| `ACME_PASSTHROUGH`     | `no`    | multisite | no       | Pass through HTTP-01 challenge requests to the upstream server (upstream runs its own ACME client). |
| `ACME_DIRECTORY_URL`   |         | multisite | no       | ACME directory URL of the Certificate Authority.                                                    |
| `ACME_EMAIL`           |         | multisite | no       | Email address for ACME account registration and notifications.                                      |
| `ACME_CHALLENGE`       | `http`  | multisite | no       | ACME challenge type: `http`, `dns`, or `alpn`.                                                      |
| `ACME_KEY_TYPE`        | `ecdsa` | multisite | no       | Key type for the certificate: `ecdsa` or `rsa`.                                                     |
| `ACME_KEY_SIZE`        | `256`   | multisite | no       | Key size in bits. ECDSA: `256` or `384`. RSA: `2048` or `4096`.                                     |
| `ACME_RENEWAL_DAYS`    | `30`    | multisite | no       | Renewal threshold in days for TLS-ALPN-01. Certbot uses its own schedule. |
| `ACME_SSL_VERIFY`      | `yes`   | multisite | no       | Verify SSL certificates when communicating with the ACME server.                                    |
| `ACME_WILDCARD`        | `no`    | multisite | no       | Request wildcard certificate (requires DNS-01 challenge).                                           |
| `ACME_MUST_STAPLE`     | `no`    | multisite | no       | Request the OCSP Must-Staple extension in the certificate.                                          |
| `ACME_MAX_RETRIES`     | `3`     | multisite | no       | Number of times to retry certificate generation on failure (0 disables retries).                    |
| `ACME_PREFERRED_CHAIN` |         | multisite | no       | Preferred certificate chain issuer CN when the CA provides multiple chains.                         |
| `ACME_CA_CERT_PATH`    |         | multisite | no       | File path to the root CA certificate for private ACME servers.                                      |

**External Account Binding (EAB)**

| Setting             | Default | Context   | Multiple | Description                                             |
| ------------------- | ------- | --------- | -------- | ------------------------------------------------------- |
| `ACME_EAB_KID`      |         | multisite | no       | External Account Binding Key ID (required by some CAs). |
| `ACME_EAB_HMAC_KEY` |         | multisite | no       | External Account Binding HMAC key (base64-encoded).     |

**DNS-01 challenge**

| Setting                             | Default   | Context   | Multiple | Description                                                                                                                                                                                        |
| ----------------------------------- | --------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ACME_DNS_PROVIDER`                 |           | multisite | no       | DNS provider for DNS-01. Hosttech requires BunkerWeb 1.6.18 or newer. |
| `ACME_DNS_CREDENTIAL_ITEM`          |           | multisite | yes      | DNS provider credential in `key value` format (e.g. `cloudflare_api_token YOUR_TOKEN`). Use numeric suffixes for multiple items (e.g. `ACME_DNS_CREDENTIAL_ITEM_1`). Values can be base64 encoded. |
| `ACME_DNS_CREDENTIAL_DECODE_BASE64` | `yes`     | multisite | yes      | Automatically decode base64 encoded DNS provider credentials. Disable if your credentials are plain text that happens to be valid base64.                                                          |
| `ACME_DNS_PROPAGATION`              | `default` | multisite | no       | Time to wait for DNS propagation in seconds (`default` or a number).                                                                                                                               |

**Certificate monitoring**

| Setting               | Default     | Context | Multiple | Description                                                                                      |
| --------------------- | ----------- | ------- | -------- | ------------------------------------------------------------------------------------------------ |
| `USE_ACME_MONITORING` | `yes`       | global  | no       | Enable certificate expiry monitoring for all managed certificates (including OSS Let's Encrypt). |
| `ACME_ALERT_DAYS`     | `30 14 7 1` | global  | no       | Space-separated list of day thresholds that trigger expiry alerts.                               |

**Alerting (webhook)**

| Setting                   | Default | Context | Multiple | Description                                      |
| ------------------------- | ------- | ------- | -------- | ------------------------------------------------ |
| `USE_ACME_ALERT_WEBHOOK`  | `no`    | global  | no       | Send certificate alerts via webhook.             |
| `ACME_ALERT_WEBHOOK_URLS` |         | global  | no       | Space-separated list of webhook URLs for alerts. |

**Alerting (email)**

| Setting                         | Default | Context | Multiple | Description                                  |
| ------------------------------- | ------- | ------- | -------- | -------------------------------------------- |
| `USE_ACME_ALERT_EMAIL`          | `no`    | global  | no       | Send certificate alerts via email.           |
| `ACME_ALERT_SMTP_EMAILS`        |         | global  | no       | Space-separated list of email recipients.    |
| `ACME_ALERT_SMTP_HOST`          |         | global  | no       | SMTP host for certificate alert emails.      |
| `ACME_ALERT_SMTP_PORT`          | `465`   | global  | no       | SMTP port (SSL=465, TLS=587).                |
| `ACME_ALERT_SMTP_FROM_EMAIL`    |         | global  | no       | Sender email address for certificate alerts. |
| `ACME_ALERT_SMTP_FROM_USER`     |         | global  | no       | SMTP authentication user.                    |
| `ACME_ALERT_SMTP_FROM_PASSWORD` |         | global  | no       | SMTP authentication password.                |
| `ACME_ALERT_SMTP_SSL`           | `SSL`   | global  | no       | Connection type: `no`, `SSL`, or `TLS`.      |

**Certificate Transparency monitoring**

| Setting                     | Default | Context | Multiple | Description                                                                      |
| --------------------------- | ------- | ------- | -------- | -------------------------------------------------------------------------------- |
| `USE_ACME_CT_MONITORING`    | `no`    | global  | no       | Enable CT log monitoring via crt.sh to detect unauthorized certificate issuance. |
| `ACME_CT_MONITORED_DOMAINS` |         | global  | no       | Space-separated list of domains to monitor. Leave empty to auto-detect.          |

**OCSP stapling**

| Setting                  | Default | Context   | Multiple | Description                                                                 |
| ------------------------ | ------- | --------- | -------- | --------------------------------------------------------------------------- |
| `USE_ACME_OCSP_STAPLING` | `no`    | multisite | no       | Enable enhanced OCSP stapling with proactive response fetching and caching. |
| `ACME_OCSP_CACHE_SIZE`   | `1m`    | global    | no       | Size of the shared dictionary for OCSP response caching.                    |

### Quick Start

1. Set the minimum values per protected service:
    - `USE_ACME=yes`
    - `ACME_DIRECTORY_URL=https://ca.example.com/acme/directory`
    - `ACME_EMAIL=admin@example.com`
2. For wildcard certificates, switch to DNS-01 challenge:
    - `ACME_CHALLENGE=dns`
    - `ACME_DNS_PROVIDER=cloudflare`
    - `ACME_DNS_CREDENTIAL_ITEM=cloudflare_api_token YOUR_TOKEN` (use [Docker secrets](integrations.md#docker) in production)
    - `ACME_WILDCARD=yes`
3. For CAs requiring External Account Binding:
    - `ACME_EAB_KID=your-key-id`
    - `ACME_EAB_HMAC_KEY=your-base64-hmac-key` (use [Docker secrets](integrations.md#docker) in production)
4. For private CAs with self-signed root certificates:
    - `ACME_CA_CERT_PATH=/path/to/ca-root.pem`
    - `ACME_SSL_VERIFY=yes` (providing `ACME_CA_CERT_PATH` allows verification to succeed against private CAs without disabling SSL verify)

### Usage Tips

- Certificate monitoring (`USE_ACME_MONITORING`) is enabled by default and also tracks OSS Let's Encrypt certificates. Configure `ACME_ALERT_DAYS` thresholds and at least one alert channel (webhook or email) to receive expiry warnings.
- Enable CT monitoring (`USE_ACME_CT_MONITORING=yes`) to detect unauthorized certificates issued for your domains via Certificate Transparency logs.
- Use ECDSA keys (default) for smaller, faster certificates. Switch to RSA only when compatibility with older clients is required.
- When using DNS-01 challenges, adjust `ACME_DNS_PROPAGATION` if your DNS provider is slow to propagate records.
- Set `ACME_MAX_RETRIES=0` to disable automatic retries if you prefer to investigate failures manually.

### Coexistence with built-in Let's Encrypt

ACME PRO and the OSS Let's Encrypt plugin use fully separate storage, API endpoints, and cache keys. Both can be active simultaneously on different services in multisite mode:

```yaml
MULTISITE: "yes"
SERVER_NAME: "app1.example.com app2.example.com"

# ACME PRO for app1 (private CA)
app1.example.com_USE_ACME: "yes"
app1.example.com_ACME_DIRECTORY_URL: "https://ca.internal:9000/acme/acme/directory"
app1.example.com_ACME_CA_CERT_PATH: "/certs/step-ca-root.pem"
app1.example.com_LETS_ENCRYPT_PASSTHROUGH: "yes"  # needed for HTTP-01

# Built-in Let's Encrypt for app2
app2.example.com_AUTO_LETS_ENCRYPT: "yes"
```

### Troubleshooting

- **HTTP-01 challenge failing**: ensure `LETS_ENCRYPT_PASSTHROUGH=yes` is set — without it, BunkerWeb's core location block intercepts challenge requests before ACME PRO can serve them. Also verify port 80 is accessible from the ACME server and that `AUTO_LETS_ENCRYPT` is not also enabled for the same service.
- **TLS-ALPN-01 challenge failing**: ensure port 443 is accessible from the ACME server and that no other plugin is serving a certificate before ACME in the `ssl_certificate` phase. Check `PLUGINS_ORDER_SSL_CERTIFICATE` if in doubt.
- **DNS-01 challenge failing**: verify the DNS provider credentials in `ACME_DNS_CREDENTIAL_ITEM` and adjust `ACME_DNS_PROPAGATION` if your provider is slow to propagate records.
- **Certificate not renewing**: Check `acme-renew` in the scheduler logs. For TLS-ALPN-01, also check `ACME_RENEWAL_DAYS`. Certbot uses its own schedule.

## Wildcard <img src="../assets/img/pro-icon.svg" alt="crown pro icon" height="24px" width="24px" style="transform: translateY(3px);"> (PRO) {#wildcard-pro}

STREAM support :x:

The **Wildcard** plugin lets a single BunkerWeb service respond to:

* its exact hostname
* any **direct subdomain** of that hostname

When enabled, the plugin takes the **first entry** from `SERVER_NAME` and adds a wildcard `server_name` to the generated NGINX configuration.

For example, if the first entry is `example.com`, the plugin adds:

```nginx
server_name *.example.com;
```

This makes the service respond to:

* `example.com`
* `www.example.com`
* `api.example.com`

This is a minimal, config-only plugin:

* no jobs
* no Lua
* no UI

---

### How it works

The plugin derives the wildcard hostname from the **first value** in `SERVER_NAME` and injects a standard NGINX wildcard server name during config generation.

It does not change request handling logic beyond hostname matching.

!!! info "Wildcard hosts are not wildcard certificates"
    This plugin only affects **HTTP routing**. It tells NGINX which hostnames the service should accept.

    It does **not** provision a wildcard TLS certificate.

    To serve `*.example.com` over HTTPS, you still need a matching wildcard certificate, typically with one of these options:

    - `USE_LETS_ENCRYPT_WILDCARD=yes` with the built-in Let's Encrypt plugin
    - `ACME_WILDCARD=yes` with the [ACME PRO](#acme) plugin using a DNS-01 challenge

---

### Features

* **Simple activation**: enable wildcard routing with `USE_WILDCARD=yes`
* **Automatic derivation**: the wildcard host is built from the first entry in `SERVER_NAME`
* **Native NGINX semantics**: matching follows standard `server_name` behavior
* **Multisite-aware**: each service can enable or disable wildcard routing independently

---

### Configuration

| Setting        | Default | Context   | Multiple | Description                                                                                           |
| -------------- | ------- | --------- | -------- | ----------------------------------------------------------------------------------------------------- |
| `USE_WILDCARD` | `no`    | multisite | no       | Enable wildcard `server_name` for the service by adding `*.domain` for the first `SERVER_NAME` entry. |

---

### Quick start

1. Put the domain you want to wildcard **first** in `SERVER_NAME`
2. Set `USE_WILDCARD=yes`
3. Point the wildcard DNS record to BunkerWeb, usually with a wildcard `A` or `AAAA` record
4. If you need HTTPS, provision a wildcard certificate separately
5. Reload or restart BunkerWeb

---

### Examples

#### Single-site

```yaml
SERVER_NAME: "example.com"
USE_WILDCARD: "yes"
```

This service will answer:

* `example.com`
* `www.example.com`
* `api.example.com`
* any other `*.example.com` hostname that resolves to BunkerWeb

#### Multisite

```yaml
MULTISITE: "yes"
SERVER_NAME: "app.example.com docs.example.org"

# Only app.example.com gets wildcard routing
app.example.com_USE_WILDCARD: "yes"
```

In this setup:

* `app.example.com` and `*.app.example.com` go to the first service
* `docs.example.org` keeps exact-match routing only

---

### Important behavior

!!! warning "Only the first domain is wildcarded"
    If `SERVER_NAME` is:

    ```yaml
    SERVER_NAME: "example.com example.org"
    ```

    only `*.example.com` is added.

    Put the domain you want to wildcard first.

!!! note "Existing wildcard entries are preserved"
    If the first domain already starts with `*.`, for example:

    ```yaml
    SERVER_NAME: "*.example.com"
    ```

    the plugin emits nothing.

!!! note "Wildcard matching is single-label only"
    `*.example.com` matches `foo.example.com`, but not `a.b.example.com`.

    For deeper subdomains, use an explicit `SERVER_NAME` entry or a separate service.

!!! note "Exact matches take precedence"
    If another service explicitly defines `foo.example.com`, NGINX routes that hostname to the exact match first.

---

### Recommended with Let's Encrypt wildcard certificates

If you use this plugin together with `USE_LETS_ENCRYPT_WILDCARD=yes`, use this pattern:

```yaml
SERVER_NAME: "<root_domain> <any_app>.<root_domain>"
```

The **root domain must come first**.

Example:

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

!!! tip "Why this pattern matters"
    - **Only the first `SERVER_NAME` entry is wildcarded**

    If `example.com` comes first, the plugin emits `*.example.com`.

    If `app.example.com` comes first, it emits `*.app.example.com`, which is usually the wrong wildcard level.

    - **The second entry helps Let's Encrypt detect the correct base domain**
      With only a bare apex domain, wildcard certificate detection can fail on some public-suffix domains such as `example.co.uk`.

    - **The second hostname does not need a real backend**
      Use any stable value such as `app.example.com` or `www.example.com`.

#### Multisite with Let's Encrypt wildcard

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

### Usage tips

* **Plan TLS separately**
  Wildcard routing is not enough for HTTPS. You still need certificate coverage for subdomains.

* **Keep `SERVER_NAME` ordering stable**
  Reordering entries changes which domain becomes the wildcard target.

* **Works well with `REVERSE_PROXY_HOST`**
  This is useful when many subdomains are routed through a shared upstream such as a tenant router.

* **Be careful with overlapping services**
  NGINX always prefers the most specific `server_name` match.
