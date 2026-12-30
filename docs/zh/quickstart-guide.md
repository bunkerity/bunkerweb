# 快速入门指南

!!! info "先决条件"

    我们希望您已经熟悉[核心概念](concepts.md)并已按照[集成说明](integrations.md)为您的环境进行了操作。

    本快速入门指南假设 BunkerWeb 可以从互联网访问，并且您已经配置了至少两个域：一个用于 Web UI，一个用于您的 Web 服务。

    **系统要求**

    BunkerWeb 的最低推荐规格是具有 2 个（虚拟）CPU 和 8 GB RAM 的机器。请注意，这对于测试环境或服务很少的设置应该足够了。

    对于需要保护大量服务的生产环境，我们建议至少配备 4 个（虚拟）CPU 和 16 GB RAM。应根据您的用例、网络流量以及您可能面临的潜在 DDoS 攻击来调整资源。

    如果您处于 RAM 有限的环境中或在拥有大量服务的生产环境中，强烈建议启用 CRS 规则的全局加载（通过将 `USE_MODSECURITY_GLOBAL_CRS` 参数设置为 `yes`）。更多详细信息可以在文档的[高级用法](advanced.md#running-many-services-in-production)部分找到。

本快速入门指南将帮助您快速安装 BunkerWeb 并使用 Web 用户界面保护 Web 服务。

保护已经可以通过 HTTP(S) 协议访问的现有 Web 应用程序是 BunkerWeb 的主要目标：它将充当一个带有额外安全功能的经典[反向代理](https://en.wikipedia.org/wiki/Reverse_proxy)。

有关真实世界的示例，请参阅仓库的 [examples 文件夹](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/examples)。

## 使用 AI 智能体

### skills.sh 上的 BunkerWeb 技能

如果您使用 AI 编程智能体，可以安装 [skills.sh 上的官方 BunkerWeb 技能](https://skills.sh/bunkerity/bunkerweb-skills/bunkerweb)，获取部署和配置指导。请按照适用于您所用智能体的[安装说明](https://github.com/bunkerity/bunkerweb-skills#installation)操作。

### 通过 Context7 获取 BunkerWeb 文档

您还可以将智能体连接到 [Context7](https://context7.com/docs)，在配置过程中获取 [BunkerWeb 文档](https://context7.com/bunkerity/bunkerweb)。请在提示中注明您的 BunkerWeb 版本和集成方式，以便智能体使用适用的设置和示例。

提示示例：

```text
请帮我配置使用 <集成方式> 的 BunkerWeb <版本>，以保护我的应用。use context7
```

## 基本设置

!!! warning "在创建管理员之前，设置页面是开放的"

    只要还没有管理员账户，第一个提交 `/setup` 表单的人无需登录即可成为管理员。请在启动 BunkerWeb 之前就限制对服务器的访问（防火墙、专用网络），并保持到完成向导为止。您也可以在 Web UI 首次启动之前同时设置 `ADMIN_USERNAME` 和 `ADMIN_PASSWORD`：在 `bw-ui` 容器上、在 All-In-One 容器上，或在 Linux 上写入 `/etc/bunkerweb/ui.env`（软件包在安装过程中就会启动 Web UI，因此请事先创建该文件）。之后向导会要求您先使用这些凭据登录，然后才创建服务。
    {: #protect-the-setup-wizard }

=== "一体化"

    要部署一体化容器，请运行以下命令：

    ```shell
    docker run -d \
      --name bunkerweb-aio \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    默认情况下，容器暴露：

    *   8080/tcp 用于 HTTP
    *   8443/tcp 用于 HTTPS
    *   8443/udp 用于 QUIC
    *   7000/tcp 用于在没有 BunkerWeb 前置的情况下的 Web UI 访问（不建议在生产环境中使用）

    一体化镜像内置了几个服务，可以通过环境变量来控制。有关更多详细信息，请参阅集成页面的[一体化 (AIO) 镜像部分](integrations.md#all-in-one-aio-image)。

=== "Linux"

    使用简易安装脚本在支持的 Linux 发行版上设置 BunkerWeb。它会自动安装和配置 NGINX，添加 BunkerWeb 仓库，并设置所需的服务。

    ```bash
    # 下载脚本及其校验和
    curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.7.0-alpha/install-bunkerweb.sh
    curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.7.0-alpha/install-bunkerweb.sh.sha256

    # 验证校验和
    sha256sum -c install-bunkerweb.sh.sha256

    # 如果检查成功，则运行脚本
    chmod +x install-bunkerweb.sh
    sudo ./install-bunkerweb.sh
    ```

    !!! danger "安全提示"
        在执行脚本之前，请务必使用提供的校验和验证脚本的完整性。

    #### Easy Install 亮点

    - 在更改系统之前，会预先检测您的 Linux 发行版和 CPU 架构，并在超出支持矩阵时发出警告。
    - 交互提示采用由 [gum](https://github.com/charmbracelet/gum) 提供的内联 TUI —— 支持方向键菜单（带 `❯` 光标）、掩码密码字段。首次进入交互模式时，脚本会从 [GitHub 发布页](https://github.com/charmbracelet/gum/releases)下载官方 `gum` 二进制（SHA256 已固定校验；若已安装 cosign，则额外校验 cosign 签名），从临时目录运行，并在脚本退出时删除该临时目录 —— **不会安装任何系统包，不会添加 apt/dnf 源，不会在系统上残留任何二进制**。若无法获取 gum，安装器会使用系统中已存在的 `whiptail`；二者都不可用时退化到纯文本提示。
    - 两个标志控制 TUI：`--no-tui`（或 `BW_INSTALL_TUI=no`）跳过所有 TUI 层级，使用纯文本提示；`--tui` 要求必须有可用的 TUI，并会在无法获取 gum 且系统中没有现成 whiptail 时中止。
    - 当安装器通过管道运行（`curl … | bash`）或 stdin 不是 TTY 时，会以清晰的错误退出，而不会静默接受每个默认值。对于非交互式安装，请使用 `--yes` 配合相应的 `--*` 标志 / `*_INPUT` 环境变量。
    - 交互式流程允许选择安装配置（Full Stack、Manager、Worker 等）；Manager 模式会将内部 API 监听器绑定到 `0.0.0.0`、禁用设置向导并要求提供白名单 IP（非交互式运行可通过 `--manager-ip` 传入），而 Worker 模式会强制收集 Manager IP 以填充其白名单。
    - 即使向导被禁用，Manager 安装仍可决定是否启动 Web UI 服务。
    - 汇总信息会显示 FastAPI 服务是否会启动。调度器通过它工作，因此在运行调度器的主机上它总是启动，除非使用 `--no-api` 改用另一台主机上的 API。
    - 交互式安装只会在 Full Stack 模式下询问 CrowdSec。通过 CLI 使用时，`--crowdsec` 和 `--crowdsec-appsec` 适用于 Full Stack 和 Manager；Worker、Scheduler-only、UI-only 和 API-only 模式会拒绝这些选项。

    有关高级安装方法（包管理器、安装类型、非交互式标志、CrowdSec 集成等），请参阅[Linux 集成](integrations.md#linux)。

=== "Docker"

    这是您可以使用的完整 docker compose 文件；请注意，我们稍后会将 Web 服务连接到 `bw-services` 网络：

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

    !!! info "`bw-ui-data` 卷不是可选项"
        它保存着解密已存储 TOTP 密钥所需的密钥。缺少它，下一次重建容器时 2FA 就会丢失——参见[重建容器后 2FA 会丢失](web-ui.md)。

    !!! warning "设置您自己的 API 令牌"
        `API_TOKEN` 是各组件向 API 认证所用的密钥。示例不附带默认值：`BW_API_TOKEN` 为必填项，因此在您导出自己的随机值之前，Compose 会拒绝启动堆栈，例如 `export BW_API_TOKEN="$(openssl rand -hex 32)"`。请勿将其纳入版本控制（Compose 也会从 Compose 文件旁的 `.env` 文件读取它）。

    !!! warning "保留 `bw-worker-storage` 卷，并将其视为机密"
        对每个实例，Worker 会保存该实例最后一次接受的配置的恢复副本，并在实例拒绝重载或推送中途失败时将其放回。这些副本包含每个服务的设置，包括私钥。请在重建容器时保留该卷，并将它及其备份视为机密。

        **何时重启不安全。** NGINX 会继续在内存中提供其最后接受的配置，但实例的磁盘上可能留有它从未接受过的文件，而使用默认 `KEEP_CONFIG_ON_RESTART` 的重启会加载磁盘上的内容。以下情况就是如此：

        - 在 Worker 没有恢复副本的实例上，重载被拒绝（首次安装、Worker 卷丢失或被重建为空卷，或从未保存恢复副本的版本升级后的首次运行）：没有任何内容被放回。Worker 会在推送前记录 `This worker holds no recovery copy of <instance>`；
        - 推送中途失败，且放回操作无法到达该实例：`Left with an incomplete tree after the failed push: <instance>`；
        - 重载被拒绝后的放回操作本身也失败了：`Failover restore failed for <instance>; marking them as failover`；
        - Worker 在推送中途被终止（内存不足，或容器停止超过宽限期）：它无法放回任何内容，也无法记录该失败，因此已被推送到的实例会保留推送了一半的文件，直到下一次推送运行交付该变更或将其恢复；
        - 由作业发起的缓存推送（例如证书续期），其重载在某个实例上被拒绝或始终未被确认。只有当 Worker 记录了 `Put the last accepted cache back on <instance>: its reload was not confirmed` 时，该实例的磁盘才恢复为最后接受的缓存。如果它记录的是失败行，例如 `Could not put the last accepted cache back on <instance>` 或 `<instance> reads this worker's own cache directory`（放回操作从不会针对位于 Worker 自身主机上的实例，如 all-in-one 或 Linux，也不会针对 Worker 无法解析其名称的实例），被拒绝的缓存仍在该实例的磁盘上，重启会加载它。Worker 没有该实例的恢复副本、副本不含缓存、或放回时抛出错误，也是同样的情况：每种情况都会记录各自的日志行，被拒绝的缓存会一直保留到下一次推送。在 `their disk holds a cache no reload confirmed` 之后列出的每个实例也是如此：这是 Worker 在发送缓存后丢失重载锁时记录的，此时并未请求任何重载。

        在每种情况下，运行都会失败（或永不结束），变更不会被确认，仍处于待处理状态，实例也可能在实例页面显示为 failover。该标记在实例响应健康检查后就会清除，因此请以日志行为准，而不是以标记为准。

        **该怎么做。** 先不要重启该实例。再次保存，并在 Worker 日志中等待 `Push and reload completed successfully`（或 `Push completed successfully, applied without a reload`）。此时实例的磁盘上正是它接受的内容，此后重启才是安全的。Worker 在该行之后的单独步骤中生成恢复副本，该步骤可能失败。如果 Worker 日志紧接着出现 `Could not keep the confirmed state`，则保存已成功，重启仍然安全，但 Worker 没有该实例的恢复副本：下一次被拒绝的重载将没有可放回的内容（即上文第一种情况），直到之后某次保存在没有该警告的情况下结束。

        **BunkerWeb 会自行恢复缺失的副本。** 失败或未得到确认的下发可能使实例没有可用的恢复副本。此时 Worker 会请求一次完整推送：1 分钟后进行，之后再隔 5 分钟和 15 分钟，直到副本重新可用。如果三次尝试都未能恢复，它会记录 `stays without a recovery copy`，在某次推送成功之前，被拒绝的重载在这些实例上没有任何内容可以放回。推送进行期间，实例会拒绝通过其 API 发来的重载请求（见下文）；推送期间也不要用其他方式重载它（`systemctl reload bunkerweb`、向容器发送 `HUP`）。

        **保留在实例上的备份。** 当推送错误显示 `swap failed and the restore failed too` 时，实例对每个目标最多保留两份副本：`/var/tmp/bunkerweb/backup_<name>.first`（最早的）和 `/var/tmp/bunkerweb/backup_<name>.last`（最新的）。复制您需要的内容后请删除它们：其中可能包含私钥。如果错误显示 `until a push succeeds`，或实例日志显示 `an earlier push to <path> never finished`（某个 NGINX worker 在推送中途停止），则该次推送之前的内容保存在 `/var/tmp/bunkerweb/backup_<name>.unfinished` 中。下一次成功推送到该目录时会删除它，如需保留请在此之前复制。其中同样可能包含私钥。

        **推送期间重载被拒绝。** 从一次推送的第一个文件开始，直到该次推送完成重载，实例会拒绝其他重载请求，API 返回 `409` 和 `a configuration push is running, try again`。配置本身没有问题：推送结束后重新发送请求即可。如果 worker 在推送过程中停止或断网，实例会在收到最后一个文件 5 分钟后重新接受重载。

=== "Docker autoconf"

    这是您可以使用的完整 docker compose 文件；请注意，我们稍后会将 Web 服务连接到 `bw-services` 网络：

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

    !!! warning "设置您自己的 API 令牌，并保留 Worker 卷"
        与 Docker 选项卡一样，请在启动堆栈前导出您自己的 `BW_API_TOKEN`（`export BW_API_TOKEN="$(openssl rand -hex 32)"`），并在重建容器时保留 `bw-worker-storage` 卷：它保存每个实例的恢复副本，包括私钥，因此请将它及其备份视为机密。Worker 没有恢复副本时适用的限制，见 Docker 选项卡下的说明。

=== "Kubernetes"

    安装 Kubernetes 的推荐方法是使用位于 `https://repo.bunkerweb.io/charts` 的 Helm chart：

    ```shell
    helm repo add bunkerweb https://repo.bunkerweb.io/charts
    ```

    然后您可以使用该仓库中的 `bunkerweb` helm chart：

    ```shell
    helm install mybw bunkerweb/bunkerweb --namespace bunkerweb --create-namespace
    ```

    安装后，您可以获取 `LoadBalancer` 的 IP 地址来设置您的域：

    ```shell
    kubectl -n bunkerweb get svc mybw-bunkerweb-external -o=jsonpath='{.status.loadBalancer.ingress[0].ip}'
    ```

=== "Swarm"

    Docker Swarm 在 1.7 中重新获得支持。参考技术栈——包含 Swarm 部署所需的 API、Worker 和任务代理服务，以及仅 Swarm 才有的节点标签、`mode: global` 和 `mode: host` 要求——位于 [Swarm 集成小节](integrations.md#swarm)，而不在此处：它不适合本页简短的快速入门篇幅，若在两处重复维护会导致内容逐渐脱节。请使用 `docker stack deploy` 部署它，而不是 `docker compose up`。

## 完成设置向导 {#complete-the-setup-wizard}

!!! tip "访问设置向导"

    您可以通过浏览服务器的 `https://your-fqdn-or-ip-addresss/setup` URI 来访问设置向导。

### 创建一个管理员帐户

您应该会看到一个像这样的设置页面：
<figure markdown>
  ![设置向导登录页面](assets/img/ui-wizard-step1.png){ align=center }
  <figcaption>设置向导登录页面</figcaption>
</figure>

进入设置页面后，您可以输入**管理员用户名、电子邮件和密码**，然后点击“下一步”按钮。

### 配置反向代理、HTTPS 和其他高级设置

=== "基本设置"

    下一步将要求您输入 Web UI 将使用的**服务器名称**（域名/FQDN）。

    您还可以选择启用 [Let's Encrypt](features.md#lets-encrypt)

    <figure markdown>
      ![设置向导第 2 步](assets/img/ui-wizard-step2.png){ align=center }
      <figcaption>设置向导第 2 步</figcaption>
    </figure>

=== "高级设置"

    下一步将要求您输入 Web UI 将使用的**服务器名称**（域名/FQDN）。

    您还可以选择启用 [Let's Encrypt](features.md#lets-encrypt)。

    如果您展开 **高级** 部分，您还可以配置以下选项：

    *   **反向代理**：调整您的管理员界面的反向代理设置（例如，如果您想使用一个路径）。
    *   [**真实 IP**](features.md#real-ip)：配置真实 IP 设置以正确识别客户端的 IP 地址（例如，如果您位于负载均衡器或 CDN 之后）。
    *   [**自定义证书**](features.md#custom-ssl-certificate)：如果您不想使用 Let's Encrypt，可以上传自定义 TLS 证书。

    <figure markdown>
      ![设置向导第 2 步](assets/img/ui-wizard-step2-advanced.png){ align=center }
      <figcaption>设置向导第 2 步（高级）</figcaption>
    </figure>

### PRO 激活

如果您拥有 PRO 许可证，可以在 **升级到 PRO** 步骤中输入您的许可证密钥来激活它。这将启用 BunkerWeb 的 PRO 功能。

<figure markdown>
  ![设置向导 PRO 步骤](assets/img/ui-wizard-step3.png){ align=center }
  <figcaption>设置向导 PRO 步骤</figcaption>
</figure>

### 您的设置概览

最后一步将为您提供您所输入设置的概览。您可以点击 **完成设置** 按钮来完成设置。

<figure markdown>
  ![设置向导最后一步](assets/img/ui-wizard-step4.png){ align=center }
  <figcaption>设置向导最后一步</figcaption>
</figure>


## 访问 Web 界面

您现在可以通过浏览您在上一步中配置的域以及如果您更改了 URI（默认为 `https://your-domain/`）来访问 Web 界面。

<figure markdown>
  ![Web 界面登录页面](assets/img/ui-login.png){ align=center }
  <figcaption>Web 界面登录页面</figcaption>
</figure>

您现在可以使用您在设置向导期间创建的管理员帐户登录。

<figure markdown>
  ![Web 界面主页](assets/img/ui-home.png){ align=center }
  <figcaption>Web 界面主页</figcaption>
</figure>

## 创建一个新服务

=== "Web UI"

    您可以通过导航到 Web 界面的 **服务** 部分并点击 **新建服务** 按钮来创建一个新服务。

    该按钮会打开一个四步页面：

    1. **服务**：输入**服务器名称**（一个或多个以空格分隔的域名；第一个即为服务名称）。您还可以选择一个现有的**上游**，请求会在 `/` 上代理到它（请先在 **配置 → 上游** 中创建），以及**重定向**。
    2. **模板**：为每个要应用的模板点击 **添加图层**，或将列表留空。
    3. **证书**：选择 **现有**、**自动**（Let's Encrypt 或 ZeroSSL）、**上传** 或 **无**。
    4. **审阅**：检查服务，然后点击 **创建草稿**。

    新草稿会在其服务页面打开。如果您没有选择上游，请在下面的某个模式中设置请求的去向。然后点击 **上线** 并确认。

    !!! tip "草稿服务"

        新服务始终以草稿创建：在您将其上线之前它不会接收流量，因此您可以稍后再回来处理。服务页面上的 **移至草稿** 会让它重新下线。

    !!! info "固定的 `默认服务器` 条目"

        在 `MULTISITE=yes` 下，列表的第一行不是您的某个服务：它是保留的 **默认服务器**，用于响应不匹配任何已配置服务的请求。打开它以设置其使用的证书、TLS、HTTP 头和错误页面。它不提供删除、克隆或草稿——参见[配置默认服务器](features.md#miscellaneous)。在 `MULTISITE=no` 下这一行不存在，列表从您自己的服务开始。

    === "简单模式"

        此模式一次显示服务模板的一个步骤。当服务的某个模板包含步骤时可用。

        <figure markdown>
          ![Web 界面创建服务简单模式](assets/img/ui-create-service-easy.png){ align=center }
          <figcaption>Web 界面创建服务简单模式</figcaption>
        </figure>

        *   填写字段，并使用 **下一步** 和 **上一步** 按钮在步骤之间切换。
        *   完成后，点击 **保存并应用** 按钮保存配置。

    === "撰写模式"

        这是默认模式，它列出插件，您可以启用或禁用它们。

        <figure markdown>
          ![Web 界面创建服务撰写模式](assets/img/ui-create-service-advanced.png){ align=center }
          <figcaption>Web 界面创建服务撰写模式</figcaption>
        </figure>

        *   要打开某个插件的设置，请点击其所在行末尾的箭头。例如，**反向代理** 插件用于设置应用的后端。
        *   每个设置都有一小段信息，可以帮助您了解它的作用。
        *   完成后，点击 **保存并应用** 按钮保存配置。

    === "原始模式"

        在此模式下，您可以直接输入配置，就像编辑 `variables.env` 文件一样。

        <figure markdown>
          ![Web 界面创建服务原始模式](assets/img/ui-create-service-raw.png){ align=center }
          <figcaption>Web 界面创建服务原始模式</figcaption>
        </figure>

        *   配置完服务后，点击 **保存** 按钮保存配置。

    🚀 服务上线且配置应用后，BunkerWeb 即开始为其提供服务。

    <figure markdown>
      ![Web 界面服务页面](assets/img/ui-services.png){ align=center }
      <figcaption>Web 界面服务页面</figcaption>
    </figure>

    如果您希望编辑服务，可以点击服务名称或其所在行的 **配置服务** 按钮。

=== "一体化"

    当使用一体化镜像时，新服务是通过向 `bunkerweb-aio` 容器的 `docker run` 命令添加环境变量来配置的。如果容器已经在运行，您必须停止并删除它，然后用更新的环境变量重新运行它。

    假设您想保护一个应用程序 `myapp`（在另一个容器中运行，并可以从 BunkerWeb 作为 `http://myapp:8080` 访问），并使其在 `www.example.com` 上可用。您将在您的 `docker run` 命令中添加或修改以下环境变量：

    ```shell
    # 首先，如果现有容器正在运行，请停止并删除它：
    # docker stop bunkerweb-aio
    # docker rm bunkerweb-aio

    # 然后，用额外/更新的环境变量重新运行 bunkerweb-aio 容器：
    docker run -d \
      --name bunkerweb-aio \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
      # --- 为您的新服务添加/修改这些环境变量 ---
      -e MULTISITE=yes \
      -e SERVER_NAME="www.example.com" \
      -e "www.example.com_USE_REVERSE_PROXY=yes" \
      -e "www.example.com_REVERSE_PROXY_HOST=http://myapp:8080" \
      -e "www.example.com_REVERSE_PROXY_URL=/" \
      # --- 包括任何其他现有的用于 UI、Redis、CrowdSec 等的环境变量 ---
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    您的应用程序容器 (`myapp`) 和 `bunkerweb-aio` 容器必须在同一个 Docker 网络上，以便 BunkerWeb 能够使用主机名 `myapp` 访问它。

    **网络设置示例：**
    ```shell
    # 1. 创建一个自定义 Docker 网络（如果还没有的话）：
    docker network create my-app-network

    # 2. 在此网络上运行您的应用程序容器：
    docker run -d --name myapp --network my-app-network your-app-image

    # 3. 将 --network my-app-network 添加到 bunkerweb-aio 的 docker run 命令中：
    docker run -d \
      --name bunkerweb-aio \
      --network my-app-network \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
    #   ... （如上主示例所示的所有其他相关环境变量）...
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    请确保将 `myapp` 替换为您的应用程序容器的实际名称或 IP，并将 `http://myapp:8080` 替换为其正确的地址和端口。

=== "Linux variables.env 文件"

    我们假设您已经按照[基本设置](#__tabbed_1_2)进行了操作，并且 Linux 集成正在您的机器上运行。

    您可以通过编辑位于 `/etc/bunkerweb/` 目录中的 `variables.env` 文件来创建一个新服务。

    ```shell
    nano /etc/bunkerweb/variables.env
    ```

    然后您可以添加以下配置：

    ```shell
    SERVER_NAME=www.example.com
    MULTISITE=yes
    www.example.com_USE_REVERSE_PROXY=yes
    www.example.com_REVERSE_PROXY_URL=/
    www.example.com_REVERSE_PROXY_HOST=http://myapp:8080
    ```

    然后您可以重新加载 `bunkerweb-scheduler` 服务以应用更改。

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

=== "Docker"

    我们假设您已经按照[基本设置](#__tabbed_1_3)进行了操作，并且 Docker 集成正在您的机器上运行。

    您必须有一个名为 `bw-services` 的网络，以便您可以连接您现有的应用程序并配置 BunkerWeb：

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

    之后，您可以在您在上一步中创建的 docker compose 文件中手动添加服务：

    ```yaml
    ...

    services:
      ...
      bw-scheduler:
        ...
        environment:
          ...
          SERVER_NAME: "www.example.com" # 当使用 Docker 集成时，您可以直接在调度器中设置配置，确保设置正确的域名
          MULTISITE: "yes" # 启用多站点模式，以便您可以添加多个服务
          www.example.com_USE_REVERSE_PROXY: "yes"
          www.example.com_REVERSE_PROXY_URL: "/"
          www.example.com_REVERSE_PROXY_HOST: "http://myapp:8080"
          ...
    ```

    然后您可以重启 `bw-scheduler` 服务以应用更改。

    ```shell
    docker compose down bw-scheduler && docker compose up -d bw-scheduler
    ```

=== "Docker autoconf 标签"

    我们假设您已经按照[基本设置](#__tabbed_1_4)进行了操作，并且 Docker autoconf 集成正在您的机器上运行。

    您必须有一个名为 `bw-services` 的网络，以便您可以连接您现有的应用程序并使用标签配置 BunkerWeb：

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

    这样做将自动创建一个新服务，并使用提供的标签作为配置。

=== "Kubernetes 注解"

    我们假设您已经按照[基本设置](#__tabbed_1_5)进行了操作，并且 Kubernetes 堆栈正在您的集群上运行。

    假设您有一个典型的 Deployment，并带有一个 Service，以便从集群内部访问 Web 应用程序：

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

    这是相应的 Ingress 定义，用于服务和保护 Web 应用程序：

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

=== "Swarm 标签"

    我们假设您已经按照[基本设置](#__tabbed_1_5)进行了操作，并且 Swarm 堆栈正在您的集群上运行，并连接到一个名为 `bw-services` 的网络，以便您可以连接您现有的应用程序并使用标签配置 BunkerWeb：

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

## 更进一步

恭喜！您刚刚安装了 BunkerWeb 并保护了您的第一个 Web 服务。请注意，BunkerWeb 在安全性和与其他系统和解决方案的集成方面提供了更多功能。以下是一些资源和行动，可以帮助您继续加深对该解决方案的了解：

- 加入 Bunker 社区：[Discord](https://discord.com/invite/fTf46FmtyD)、[LinkedIn](https://www.linkedin.com/company/bunkerity/)、[GitHub](https://github.com/bunkerity)、[X (Formerly Twitter)](https://x.com/bunkerity)
- 查看[官方博客](https://www.bunkerweb.io/blog?utm_campaign=self&utm_source=doc)
- 探索文档中的[高级用例](advanced.md)
- [与我们联系](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc)讨论您组织的需求
