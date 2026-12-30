# Quickstart guide

!!! info "Prerequisites"

    We expect that you're already familiar with the [core concepts](concepts.md) and have followed the [integrations instructions](integrations.md) for your environment.

    This quickstart guide assumes that BunkerWeb is accessible from the Internet and that you have configured at least two domains: one for the web UI and one for your web service.

    **System requirements**

    The minimum recommended specifications for BunkerWeb are a machine with 2 (v)CPUs and 8 GB of RAM. Please note that this should be sufficient for testing environments or setups with very few services.

    For production environments with many services to protect, we recommend at least 4 (v)CPUs and 16 GB of RAM. Resources should be adjusted based on your use case, network traffic, and potential DDoS attacks you may face.

    It is highly recommended to enable global loading of CRS rules (by setting the `USE_MODSECURITY_GLOBAL_CRS` parameter to `yes`) if you are in environments with limited RAM or in production with many services. More details can be found in the [advanced usages](advanced.md#running-many-services-in-production) section of the documentation.

This quickstart guide will help you to quickly install BunkerWeb and secure a web service using the web User Interface.

Protecting existing web applications already accessible with the HTTP(S) protocol is the main goal of BunkerWeb: it will act as a classical [reverse proxy](https://en.wikipedia.org/wiki/Reverse_proxy) with extra security features.

See the [examples folder](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/examples) of the repository to get real-world examples.

## Using an AI agent

### BunkerWeb skills on skills.sh

If you use an AI coding agent, install the official [BunkerWeb skill on skills.sh](https://skills.sh/bunkerity/bunkerweb-skills/bunkerweb) for deployment and configuration guidance. Follow the [installation instructions](https://github.com/bunkerity/bunkerweb-skills#installation) for your agent.

### BunkerWeb documentation with Context7

You can also connect your agent to [Context7](https://context7.com/docs) to fetch [BunkerWeb documentation](https://context7.com/bunkerity/bunkerweb) during setup. Include your BunkerWeb version and integration in your prompt so the agent uses the relevant settings and examples.

Example prompt:

```text
Help me configure BunkerWeb <version> with <integration> to protect my application. use context7
```

## Basic setup

!!! warning "The setup page is open until an administrator exists"

    As long as no administrator account exists, the first person to submit the `/setup` form becomes the administrator, without signing in. Restrict access to the server (firewall, private network) before you start BunkerWeb, and until you have finished the wizard. You can also set both `ADMIN_USERNAME` and `ADMIN_PASSWORD` before the web UI first starts: on the `bw-ui` container, on the All-In-One container, or in `/etc/bunkerweb/ui.env` on Linux (the package starts the web UI during installation, so create the file beforehand). The wizard then asks you to sign in with these credentials before it creates the service.
    {: #protect-the-setup-wizard }

=== "All-in-one"

    To deploy the all-in-one container, run the following command:

    ```shell
    docker run -d \
      --name bunkerweb-aio \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    By default, the container exposes:

    * 8080/tcp for HTTP
    * 8443/tcp for HTTPS
    * 8443/udp for QUIC
    * 7000/tcp for the web UI access without BunkerWeb in front (not recommended for production)

    The All-In-One image comes with several built-in services, which can be controlled using environment variables. See the [All-In-One (AIO) Image section](integrations.md#all-in-one-aio-image) of the integrations page for more details.

=== "Linux"

    Use the Easy Install script to set up BunkerWeb on supported Linux distributions. It automatically installs and configures NGINX, adds the BunkerWeb repository, and sets up the required services.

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

    !!! danger "Security Notice"
        Always verify the script integrity with the provided checksum before executing it.

    #### Easy Install Highlights

    - Detects your Linux distribution and CPU architecture up front and warns if you are outside the supported matrix before making any change.
    - Interactive prompts use an inline TUI via [gum](https://github.com/charmbracelet/gum) — arrow-key menus with a `❯` cursor, masked password fields. On first interactive run the installer downloads the official `gum` binary from the [GitHub release](https://github.com/charmbracelet/gum/releases) (SHA256-pinned, with optional cosign signature verification when cosign is installed), runs it from a tempdir, and removes the tempdir on exit — **no system package is installed, no apt/dnf source is added, no binary is left behind**. If gum cannot be obtained, the installer uses any pre-installed `whiptail` for boxed dialogs; if neither is available it falls back to plain text prompts.
    - TUI behavior is controlled by two flags: `--no-tui` (or `BW_INSTALL_TUI=no`) skips every TUI tier and uses plain text prompts; `--tui` requires a working TUI and aborts if gum cannot be fetched and no existing whiptail is available.
    - When the installer is piped (`curl … | bash`) or stdin is not a TTY, it exits with a clear error instead of falling through every default. Use `--yes` together with the appropriate `--*` flags / `*_INPUT` env vars for non-interactive installs.
    - The interactive flow lets you pick the installation profile (Full Stack, Manager, Worker, etc.); Manager mode binds the internal API listener to `0.0.0.0`, disables the setup wizard, and asks for the whitelist IP (pass it with `--manager-ip` for non-interactive runs), while Worker mode requires the Manager IPs for its whitelist.
    - Manager installations can still decide whether the Web UI service should start even though the wizard remains disabled.
    - The summary shows whether the FastAPI service will run. It always does where the Scheduler runs, which works through it, unless you pass `--no-api` to use an API on another host.
    - CrowdSec is prompted interactively for Full Stack installs. On the CLI, `--crowdsec` and `--crowdsec-appsec` are valid for Full Stack and Manager installs; Worker, Scheduler-only, UI-only, and API-only modes reject them.

    For advanced installation methods (package manager, installation types, non-interactive flags, CrowdSec integration, etc.), see the [Linux Integration](integrations.md#linux).

=== "Docker"

    Here is the full docker compose file that you can use; please note that we will later connect the web service to the `bw-services` network:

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

    !!! info "The `bw-ui-data` volume is not optional"
        It holds the keys that decrypt stored TOTP secrets. Drop it and 2FA is lost on the next container recreation — see [2FA is gone after recreating the container](web-ui.md).

    !!! warning "Set your own API token"
        `API_TOKEN` is the secret every component uses to authenticate to the API. The example does not ship one: `BW_API_TOKEN` is required, so Compose refuses to start the stack until you export your own random value, for example `export BW_API_TOKEN="$(openssl rand -hex 32)"`. Keep it out of version control (Compose also reads it from a `.env` file next to the Compose file).

    !!! warning "Keep the `bw-worker-storage` volume, and treat it as secret"
        For each instance, the worker keeps a recovery copy of the last configuration that instance accepted, and puts it back when the instance refuses a reload or a push fails part way. The copies hold every service's settings, private keys included. Keep the volume across recreations, and treat it and its backups as secret.

        **When a restart is not safe.** NGINX serves its last accepted configuration from memory, but the instance's disk can hold files it never accepted, and a restart with the default `KEEP_CONFIG_ON_RESTART` loads what is on disk. That is the case after:

        - a reload refused on an instance for which the worker holds no recovery copy (a first install, a worker volume that was lost or recreated empty, or the first run after an upgrade from a build that kept none): nothing is put back. The worker logs `This worker holds no recovery copy of <instance>` before the push;
        - a push that failed part way when the put-back could not reach the instance: `Left with an incomplete tree after the failed push: <instance>`;
        - a put-back after a refused reload that itself failed: `Failover restore failed for <instance>; marking them as failover`;
        - a worker that was killed in the middle of a push (out of memory, a container stop that outlasts its grace period): it cannot put anything back and cannot log the failure, so the instances it had already reached keep the half-pushed files until the next push run delivers the change or restores them;
        - a cache push started by a job (for example a certificate renewal) whose reload was refused or never confirmed on an instance. The instance's disk is back on its last accepted cache only when the worker logged `Put the last accepted cache back on <instance>: its reload was not confirmed`. When it logged a failure line instead, such as `Could not put the last accepted cache back on <instance>` or `<instance> reads this worker's own cache directory` (the put-back is never made to an instance on the worker's own host, as in all-in-one or Linux, or to one whose name the worker cannot resolve), the refused cache is still on that instance's disk and a restart loads it. The same holds when the worker holds no recovery copy of the instance, when the copy holds no cache, or when the put-back raised an error: each logs its own line, and the refused cache stays until the next push. It also holds for every instance named after `their disk holds a cache no reload confirmed`, which the worker logs when it loses its reload lock after sending the cache: no reload was requested.

        In each case the run fails (or never finishes), the change is not acknowledged and stays pending, and the instance may show as failover on the instances page. That mark clears as soon as the instance answers a health check, so go by the log lines, not the mark.

        **What to do.** Do not restart that instance yet. Save again and wait for `Push and reload completed successfully` (or `Push completed successfully, applied without a reload`) in the worker log: the instance's disk then holds exactly what it accepted, and only then is a restart safe. The worker builds its recovery copy in a separate step that runs after that line, and the step can fail. If the worker log shows `Could not keep the confirmed state` right after it, the save succeeded and a restart is still safe, but the worker holds no recovery copy for that instance: the next refused reload has nothing to put back (the first case above) until a later save ends without that warning.

        **BunkerWeb restores missing copies itself.** A delivery that failed or was not confirmed can leave instances without a usable recovery copy. The worker then asks for a full push: 1 minute later, then after 5 and after 15 more minutes, until the copies are usable again. If three attempts do not restore them, it logs `stays without a recovery copy`, and a refused reload has nothing to put back on those instances until a push succeeds. An instance refuses a reload sent through its API while a push is running (see below); do not reload it another way (`systemctl reload bunkerweb`, a container `HUP`) during a push.

        **Backup kept on the instance.** When the error of a push says `swap failed and the restore failed too`, the instance keeps at most two copies per destination: `/var/tmp/bunkerweb/backup_<name>.first` (the oldest) and `/var/tmp/bunkerweb/backup_<name>.last` (the latest). Copy what you need, then delete them: they can hold private keys. If the error says `until a push succeeds`, or the instance log says `an earlier push to <path> never finished` (an NGINX worker stopped in the middle of a push), the content from before that push is in `/var/tmp/bunkerweb/backup_<name>.unfinished`. The next push to that folder that succeeds removes it, so copy it before then if you need it. It can hold private keys too.

        **Reload refused during a push.** From the first file of a push until that push has reloaded it, an instance refuses other reloads, and the API answers `409` with `a configuration push is running, try again`. Nothing is wrong with the configuration: send the request again after the push. If the worker stopped or lost the network during the push, the instance accepts reloads again 5 minutes after the last file it received.

=== "Docker autoconf"

    Here is the full docker compose file that you can use; please note that we will later connect the web service to the `bw-services` network:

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

    !!! warning "Set your own API token and keep the worker volume"
        As in the Docker tab, export your own `BW_API_TOKEN` (`export BW_API_TOKEN="$(openssl rand -hex 32)"`) before starting the stack, and keep the `bw-worker-storage` volume across recreations: it holds the recovery copy of every instance, private keys included, so treat it and its backups as secret. The limit that applies when a worker has no recovery copy is described under the Docker tab.

=== "Kubernetes"

    The recommended way to install Kubernetes is to use the Helm chart available at `https://repo.bunkerweb.io/charts`:

    ```shell
    helm repo add bunkerweb https://repo.bunkerweb.io/charts
    ```

    You can then use the `bunkerweb` helm chart from that repository:

    ```shell
    helm install mybw bunkerweb/bunkerweb --namespace bunkerweb --create-namespace
    ```

    Once installed, you can get the IP address of the `LoadBalancer` to set up your domains:

    ```shell
    kubectl -n bunkerweb get svc mybw-bunkerweb-external -o=jsonpath='{.status.loadBalancer.ingress[0].ip}'
    ```

=== "Swarm"

    Docker Swarm is supported again in 1.7. The reference stack — with the API, Worker and job broker services a Swarm deployment needs, plus the node labelling, `mode: global` and `mode: host` requirements Swarm alone has — lives in the [Swarm integration section](integrations.md#swarm), not here: it does not fit this page's short quickstart shape, and duplicating it in two places would let them drift apart. Deploy it with `docker stack deploy`, not `docker compose up`.

## Complete the setup wizard {#complete-the-setup-wizard}

!!! tip "Accessing the setup wizard"

    You can access the setup wizard by browsing the `https://your-fqdn-or-ip-addresss/setup` URI of your server.

### Create an Administrator account

You should see a setup page just like this one:
<figure markdown>
  ![Setup Wizard landing page](assets/img/ui-wizard-step1.png){ align=center }
  <figcaption>Setup Wizard landing page</figcaption>
</figure>

Once you're on the setup page, you can enter the **administrator username, email, and password** and click on the "Next" button.

### Configure the Reverse Proxy, HTTPS and other advanced settings

=== "Basic setup"

    The next step will ask you to enter the **server name** (domain/FQDN) that the web UI will use.

    You can also choose to enable [Let's Encrypt](features.md#lets-encrypt)

    <figure markdown>
      ![Setup Wizard step 2](assets/img/ui-wizard-step2.png){ align=center }
      <figcaption>Setup Wizard step 2</figcaption>
    </figure>

=== "Advanced setup"

    The next step will ask you to enter the **server name** (domain/FQDN) that the web UI will use.

    You can also choose to enable [Let's Encrypt](features.md#lets-encrypt).

    If you expand the **Advanced** section, you can also configure the following options:

    * **Reverse Proxy**: Tweak the Reverse Proxy settings for your administrator interface (e.g., if you want to use a path).
    * [**Real IP**](features.md#real-ip): Configure the Real IP settings to properly identify the client's IP address (e.g., if you are behind a load balancer or a CDN).
    * [**Custom Certificate**](features.md#custom-ssl-certificate): Upload a custom TLS certificate if you don't want to use Let's Encrypt.

    <figure markdown>
      ![Setup Wizard step 2](assets/img/ui-wizard-step2-advanced.png){ align=center }
      <figcaption>Setup Wizard step 2 (advanced)</figcaption>
    </figure>

### PRO activation

If you have a PRO license, you can activate it by entering your license key in the **Upgrade to PRO** step. This will enable the PRO features of BunkerWeb.

<figure markdown>
  ![Setup Wizard PRO step](assets/img/ui-wizard-step3.png){ align=center }
  <figcaption>Setup Wizard PRO step</figcaption>
</figure>

### Overview of your settings

The last step will give you an overview of the settings you've entered. You can click on the **Complete setup** button to complete the setup.

<figure markdown>
  ![Setup Wizard final step](assets/img/ui-wizard-step4.png){ align=center }
  <figcaption>Setup Wizard final step</figcaption>
</figure>


## Accessing the web interface

You can now access the web interface by browsing to the domain you configured in the previous step and the URI if you changed it (default is `https://your-domain/`).

<figure markdown>
  ![Web interface login page](assets/img/ui-login.png){ align=center }
  <figcaption>Web interface login page</figcaption>
</figure>

You can now log in with the administrator account you created during the setup wizard.

<figure markdown>
  ![Web interface home](assets/img/ui-home.png){ align=center }
  <figcaption>Web interface home</figcaption>
</figure>

## Creating a new service

=== "Web UI"

    You can create a new service by navigating to the **Services** section of the web interface and clicking on the **New service** button.

    The button opens a page with four steps:

    1. **Service**: enter the **Server Name** (one or more domains separated by spaces; the first one names the service). You can also pick an existing **Upstream**, which requests are proxied to on `/` (create it first in **Configure → Upstreams**), and **Redirects**.
    2. **Templates**: click **Add a layer** for each template you want to apply, or leave the list empty.
    3. **Certificate**: choose **Existing**, **Automatic** (Let's Encrypt or ZeroSSL), **Upload** or **None**.
    4. **Review**: check the service, then click **Create draft**.

    The new draft opens on its service page. If you did not pick an upstream, set where requests go in one of the modes below. Then click **Put online** and confirm.

    !!! tip "Draft service"

        A new service is always created as a draft: it receives no traffic until you put it online, so you can come back to it later. **Move to draft** on the service page takes it offline again.

    !!! info "The pinned `Default server` entry"

        With `MULTISITE=yes`, the first row of the list is not one of your services: it is the reserved **Default server**, which answers requests matching no configured service. Open it to set the certificate, TLS, headers and error pages it uses. It offers no delete, no clone and no draft — see [Configuring the Default Server](features.md#miscellaneous). With `MULTISITE=no` this row does not exist and the list starts with your own services.

    === "Easy mode"

        This mode shows the steps of the service's templates one at a time. It is available when a template of the service has steps.

        <figure markdown>
          ![Web interface create service easy](assets/img/ui-create-service-easy.png){ align=center }
          <figcaption>Web interface create service easy</figcaption>
        </figure>

        * Fill in the fields, and move between the steps with the **Next** and **Previous** buttons.
        * Once you're done, click on the **Save & apply** button to save the configuration.

    === "Compose mode"

        This mode, the default one, lists the plugins so that you can turn them on or off.

        <figure markdown>
          ![Web interface create service compose](assets/img/ui-create-service-advanced.png){ align=center }
          <figcaption>Web interface create service compose</figcaption>
        </figure>

        * To open the settings of a plugin, click on the arrow at the end of its row. For example, the **Reverse proxy** plugin sets the backend of your application.
        * Each setting has a small piece of information that will help you understand what it does.
        * Once you're done, click on the **Save & apply** button to save the configuration.

    === "Raw mode"

        In this mode, you can enter the configuration directly like editing the `variables.env` file.

        <figure markdown>
          ![Web interface create service RAW](assets/img/ui-create-service-raw.png){ align=center }
          <figcaption>Web interface create service RAW</figcaption>
        </figure>

        * Once you're done configuring the service, click on the **Save** button to save the configuration.

    🚀 Once the service is online and the configuration is applied, BunkerWeb serves it.

    <figure markdown>
      ![Web interface services page](assets/img/ui-services.png){ align=center }
      <figcaption>Web interface services page</figcaption>
    </figure>

    If you wish to edit the service, you can click on the service name or on the **Configure service** button of its row.

=== "All-in-one"

    When using the All-in-One image, new services are configured by adding environment variables to the `docker run` command for the `bunkerweb-aio` container. If the container is already running, you must stop and remove it, then re-run it with the updated environment variables.

    Suppose you want to protect an application `myapp` (running in another container and accessible as `http://myapp:8080` from BunkerWeb) and make it available at `www.example.com`. You would add or modify the following environment variables in your `docker run` command:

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

    Your application container (`myapp`) and the `bunkerweb-aio` container must be on the same Docker network for BunkerWeb to reach it using the hostname `myapp`.

    **Network Setup Example:**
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

    Make sure to replace `myapp` with the actual name or IP of your application container and `http://myapp:8080` with its correct address and port.

=== "Linux variables.env file"

    We assume that you followed the [Basic setup](#__tabbed_1_2) and that the Linux integration is running on your machine.

    You can create a new service by editing the `variables.env` file located in the `/etc/bunkerweb/` directory.

    ```shell
    nano /etc/bunkerweb/variables.env
    ```

    You can then add the following configuration:

    ```shell
    SERVER_NAME=www.example.com
    MULTISITE=yes
    www.example.com_USE_REVERSE_PROXY=yes
    www.example.com_REVERSE_PROXY_URL=/
    www.example.com_REVERSE_PROXY_HOST=http://myapp:8080
    ```

    You can then reload the `bunkerweb-scheduler` service to apply the changes.

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

=== "Docker"

    We assume that you followed the [Basic setup](#__tabbed_1_3) and that the Docker integration is running on your machine.

    You must have a network called `bw-services` so that you can connect your existing application and configure BunkerWeb:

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

    After that, you can manually add the service in the docker compose file that you created in the previous step:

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

    You can then restart the `bw-scheduler` service to apply the changes.

    ```shell
    docker compose down bw-scheduler && docker compose up -d bw-scheduler
    ```

=== "Docker autoconf labels"

    We assume that you followed the [Basic setup](#__tabbed_1_4) and that the Docker autoconf integration is running on your machine.

    You must have a network called `bw-services` so that you can connect your existing application and configure BunkerWeb with labels:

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

    Doing so will automatically create a new service with the provided labels as configuration.

=== "Kubernetes annotations"

    We assume that you followed the [Basic setup](#__tabbed_1_5) and that the Kubernetes stack is running on your cluster.

    Let's assume that you have a typical Deployment with a Service to access the web application from within the cluster:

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

    Here is the corresponding Ingress definition to serve and protect the web application:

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

=== "Swarm labels"

    We assume that you followed the [Basic setup](#__tabbed_1_5) and that the Swarm stack is running on your cluster and connected to a network called `bw-services` so that you can connect your existing application and configure BunkerWeb with labels:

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

## Going further

Congratulations! You have just installed BunkerWeb and secured your first web service. Please note that BunkerWeb offers much more, both in terms of security and integrations with other systems and solutions. Here's a list of resources and actions that may help you continue to deepen your knowledge of the solution:

- Join the Bunker community: [Discord](https://discord.com/invite/fTf46FmtyD), [LinkedIn](https://www.linkedin.com/company/bunkerity/), [GitHub](https://github.com/bunkerity), [X (Formerly Twitter)](https://x.com/bunkerity)
- Check out the [official blog](https://www.bunkerweb.io/blog?utm_campaign=self&utm_source=doc)
- Explore [advanced use cases](advanced.md) in the documentation
- [Get in touch with us](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc) to discuss your organization's needs
