# Web 界面

## Web 界面的角色

Web 界面是 BunkerWeb 的可视化控制平面。它无需 CLI 即可管理服务、全局设置、封禁、插件、任务、缓存、日志和升级。它是 Flask + Gunicorn 应用，通常部署在 BunkerWeb 反向代理之后。

!!! warning "请放在 BunkerWeb 后面"
    UI 可以更改配置、运行任务并部署自定义片段。请放在受信任的网络中，通过 BunkerWeb 暴露，并使用强凭据与 2FA 保护。

!!! info "要点"
    - 默认监听：容器 `0.0.0.0:7000`，包版 `127.0.0.1:7000`（可用 `UI_LISTEN_ADDR` / `UI_LISTEN_PORT` 修改）
    - 反代感知：通过 `UI_FORWARDED_ALLOW_IPS` 信任 `X-Forwarded-*`；若多级代理附加头部，请设置 `PROXY_NUMBERS`
    - 认证：本地管理员（密码策略强制），可选角色，TOTP 2FA 依赖 `TOTP_ENCRYPTION_KEYS`
    - 会话：由 `FLASK_SECRET` 签名，默认 12 小时，绑定 IP 与 User-Agent；`ALWAYS_REMEMBER` 控制持久 Cookie
    - 日志：`/var/log/bunkerweb/ui.log`（捕获时包含 access log），容器内 UID/GID 为 101
    - 健康检查：`ENABLE_HEALTHCHECK=yes` 时提供 `GET /healthcheck`
    - 依赖：通过 API 访问配置和数据；UI 不直接访问数据库，API 管理数据并触发实例操作

## 安全清单

- 在内部网络通过 BunkerWeb 暴露 UI；选择难猜的 `REVERSE_PROXY_URL` 并限制来源 IP。
- 设置强 `ADMIN_USERNAME` / `ADMIN_PASSWORD`；仅在需要时开启 `OVERRIDE_ADMIN_CREDS=yes` 来重置。
- 提供 `TOTP_ENCRYPTION_KEYS` 并为管理员启用 TOTP；妥善保存恢复码。
- 优先使用通行密钥：设置 `UI_WEBAUTHN_RP_ID`（或单一 `UI_ALLOWED_HOSTS` 条目），每个帐户至少注册两枚，以免设备丢失后无法登录。通行密钥不会为错误来源签名，可抵御钓鱼。
- 使用 TLS（在 BunkerWeb 终止或 `UI_SSL_ENABLED=yes` 并提供证书/密钥路径）；将 `UI_FORWARDED_ALLOW_IPS` 设为可信代理。
- 持久化秘密：挂载 `/var/lib/bunkerweb` 以保留 `FLASK_SECRET`、Biscuit 密钥与 TOTP 数据。
- 保持 `CHECK_PRIVATE_IP=yes`（默认）以绑定会话到客户端 IP；若无长期会话需求，将 `ALWAYS_REMEMBER` 维持为 `no`。
- 确保 `/var/log/bunkerweb` 对 UID/GID 101（或 rootless 映射 UID）可读，便于 UI 读取日志。

## 运行方式

UI 需要能够访问 BunkerWeb API；控制平面堆栈还需要调度器、任务 Worker、任务代理和共享数据库。

=== "快速开始（向导）"

    使用已发布镜像与[快速入门](quickstart-guide.md#__tabbed_1_3)的布局启动栈，然后在浏览器完成向导。

=== "高级（预设环境变量）"

    预置凭据和网络以跳过向导；下面是带 syslog sidecar 的 Compose 示例：

    ```yaml
    x-service-env: &service-env
      # We anchor the environment variables to avoid duplication
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Remember to set a stronger password for the database
      API_URL: "http://bw-api:8888"
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      LOG_TYPES: "stderr syslog" # Service logs from supporting components
      LOG_SYSLOG_ADDRESS: "udp://bw-syslog:514"

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # QUIC
        environment:
          <<: *service-env
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
        volumes:
          - bw-instance-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        restart: "unless-stopped"
        environment:
          <<: *service-env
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
          # recreations, and treat it and its backups as secret. The SQLite stack (docker.yml) does share it, because there
          # the database IS a file under /data.
          - bw-worker-storage:/data
        environment:
          <<: *service-env
          BUNKERWEB_INSTANCES: "bunkerweb"
        networks:
          - bw-universe
          - bw-db

      bw-jobs-broker:
        image: valkey/valkey:8-alpine
        # noeviction on purpose: a broker that evicts under memory pressure drops queued
        # jobs on the floor, and nothing upstream would notice.
        # appendonly on purpose: a broker restart must not vaporise queued jobs.
        # AOF, not RDB ("--save" stays empty) — a 60s RDB loss window on a job queue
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

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *service-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Make sure to set the correct instance name
          SERVER_NAME: "www.example.com"
          MULTISITE: "yes"
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
          ACCESS_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb_access"
          ERROR_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb"
          DISABLE_DEFAULT_SERVER: "yes"
          www.example.com_USE_TEMPLATE: "ui"
          www.example.com_USE_REVERSE_PROXY: "yes"
          www.example.com_REVERSE_PROXY_URL: "/changeme" # Change it to a hard-to-guess URI
          www.example.com_REVERSE_PROXY_HOST: "http://bw-ui:7000"
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.7.0-alpha
        environment:
          <<: *service-env
          ADMIN_USERNAME: "admin"
          ADMIN_PASSWORD: "Str0ng&P@ss!" # Remember to set a stronger password for the admin user
          # TOTP_ENCRYPTION_KEYS: "changeme" # Optional: generated in the bw-ui-data volume when unset; a key must be 43 characters
          UI_FORWARDED_ALLOW_IPS: "10.20.30.0/24"
        volumes:
          - bw-logs:/var/log/bunkerweb # This is the volume used to store the logs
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
      bw-instance-data:
      bw-worker-storage:
      bw-jobs-broker-data:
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

=== "Docker Autoconf"

    添加 `bunkerweb-autoconf`，并在 UI 容器上使用标签而不是显式的 `BUNKERWEB_INSTANCES`。Scheduler 仍通过 `ui` 模板和秘密的 `REVERSE_PROXY_URL` 为 UI 做反代。

=== "Linux"

    软件包提供 `bunkerweb-ui` systemd 服务。通过 easy-install 会自动启用（向导默认也会启动）。需要调整时编辑 `/etc/bunkerweb/ui.env`，然后：

    ```bash
    sudo systemctl enable --now bunkerweb-ui
    sudo systemctl restart bunkerweb-ui  # 修改后
    ```

    通过 BunkerWeb 做反代（模板 `ui`，`REVERSE_PROXY_URL=/changeme`，上游 `http://127.0.0.1:7000`）。挂载 `/var/lib/bunkerweb` 和 `/var/log/bunkerweb` 以持久化秘密和日志。

### Linux 与 Docker 差异

- 监听默认值：Docker 镜像在 `0.0.0.0:7000`，Linux 包在 `127.0.0.1:7000`。可用 `UI_LISTEN_ADDR` / `UI_LISTEN_PORT` 覆盖。
- 代理头：`UI_FORWARDED_ALLOW_IPS` 默认 `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16`；`UI_PROXY_ALLOW_IPS` 默认取 `FORWARDED_ALLOW_IPS` 的值。在 Linux 安装中将其设为反代 IP 以更严格。
- 秘密与状态：`/var/lib/bunkerweb` 保存 `FLASK_SECRET`、Biscuit 密钥和 TOTP 数据。Docker 需挂载；Linux 由包脚本创建管理。
- 日志：`/var/log/bunkerweb` 需对 UID/GID 101（或 rootless 映射 UID）可读。包会创建路径；容器需挂载权限正确的卷。
- 向导行为：Linux easy-install 自动启动 UI 和向导；Docker 需通过反代 URL 访问向导，除非预置环境变量。

## 认证与会话

- 管理员账户：通过向导或 `ADMIN_USERNAME` / `ADMIN_PASSWORD` 创建。密码必须包含大小写字母、数字和特殊字符。`OVERRIDE_ADMIN_CREDS=yes` 会在已有账户时强制重置。
- 密码长度限制：bcrypt 只使用秘密的前 **72 字节**，因此所有设置密码的位置（设置向导、个人资料页面、`ADMIN_PASSWORD` / `API_PASSWORD`）都会将密码限制为 72 字节。更长的值会被拒绝，并给出明确的错误或日志，而不是静默截断。请注意，非 ASCII 字符（重音字符、emoji）每个都会占用多个字节；由这些字符组成的“72 字符”口令可能超过该限制。预哈希的 bcrypt 值不受影响（哈希本身已经编码了该限制）。
- 角色：`admin`、`writer`、`reader` 会自动创建；账户存储在数据库。
- 秘密：`FLASK_SECRET` 存于 `/var/lib/bunkerweb/.flask_secret`；Biscuit 密钥位于同目录。环境中的 `BISCUIT_PUBLIC_KEY` / `BISCUIT_PRIVATE_KEY` 密钥对会替换已存储的密钥文件，与 API 中一样：要么两个都设置，要么都不设置（只设置其一，或两个密钥不匹配，Web UI 会停止运行并在其日志中记录错误），并在 API 和 Web UI 上使用同一个密钥对。
- 2FA：用 `TOTP_ENCRYPTION_KEYS`（空格分隔或 JSON）开启 TOTP。生成密钥：

    ```bash
    python3 -c "from passlib import totp; print(totp.generate_secret())"
    ```

    恢复码在 UI 中仅显示一次；若丢失加密密钥，将清除已存的 TOTP 秘钥。
- 通行密钥（WebAuthn / FIDO2）：`UI_WEBAUTHN_RP_ID` 解析成功后，个人资料的**安全**选项卡显示**通行密钥**卡片。已注册通行密钥可不输入用户名或密码直接登录，由认证器本地验证用户，也无需 TOTP。可注册多枚，通常每个设备一枚；每枚可命名，并显示创建和最近使用时间。较旧的不可发现 FIDO2 安全密钥不能独立登录，但可在输入密码后替代 TOTP。

    通行密钥是替代登录方式，不是额外关卡。注册后不会要求密码登录再提供通行密钥，因为它没有恢复代码，丢失设备可能永久锁定帐户。密码和 TOTP 保持原有行为；需要强制第二因素时，请使用带恢复代码的 TOTP。
- 会话：默认空闲时长 12 小时（`SESSION_LIFETIME_HOURS`），每次请求刷新。`SESSION_ABSOLUTE_HOURS`（默认 `168` = 7 天）设定绝对上限——无论是否活跃，超过即强制登出。可选的会话 ID 轮换（`SESSION_ROLLING_HOURS`，默认 `0` = 关闭）按该间隔重新生成会话 ID。会话绑定 IP 与 User-Agent；`CHECK_PRIVATE_IP=no` 仅对私网放宽 IP 检查。`ALWAYS_REMEMBER=yes` 始终启用持久 Cookie。
- 记住我：“记住我”未勾选（且 `ALWAYS_REMEMBER=no`）的登录会得到一个没有过期日期的会话 Cookie，浏览器关闭时会丢弃它；用户在重启浏览器后需要重新登录。上述服务器端有效期不变。升级前存储的会话和 PRO SSO 登录保留其 Cookie。TOTP 验证码或安全密钥被接受后，会话 ID 会被更新。
- 被拒绝的 `TOTP_ENCRYPTION_KEYS` 值（没有 43 个字符的密钥）会记录到 Web UI 日志中。当前密钥无法读取的双因素密钥不再阻止恢复码：请使用恢复码登录，然后重新绑定。
- 会话存储：当 `USE_REDIS` 为 `yes` 且 Redis 有响应时，会话保存在 Redis 中，否则保存在本地文件存储中。如果 Web UI 启动后 Redis 停止响应或拒绝写入，受影响的会话会回退到该主机的本地存储，并在 Redis 恢复后回到 Redis，而不是让每个请求一直失败直到 worker 重启。存在多个 Web UI 副本时，其他副本看不到已转移到本地存储的会话，并会要求重新登录。Redis 的静默淘汰不在覆盖范围内。在 Redis 不可用期间被撤销的会话仍保持撤销状态：撤销标记同时保存在本地存储中。在 Web UI 的环境中设置 `UI_USE_REDIS=no`（Linux 安装为 `/etc/bunkerweb/ui.env`），即可仅在该实例上让 Web UI 的会话不使用 Redis；`USE_REDIS` 仍然适用于其他所有组件。默认 `yes`。
- 登录限流：失败的登录（密码、TOTP 验证码或恢复码错误）按客户端 IP 和用户名在数据库中计数，因此所有 worker 和 UI 副本共享同一个计数。在 `LOGIN_WINDOW_MINUTES` 分钟（默认 `15`）内失败 `LOGIN_MAX_ATTEMPTS` 次（默认 `5`），该 IP 或该用户名会被锁定，直到最后一次失败后的 `LOGIN_LOCKOUT_MINUTES` 分钟（默认 `15`）。被锁定的尝试会收到 `429`，附带通用的凭据无效提示和等待时间，且不会校验密码。完整登录成功后会清除该用户名的计数。不存在的用户名也会计数，因此锁定不会泄露账户是否存在；代价是任何人都可以通过对已知用户名反复失败来锁定它。客户端 IP 是通过 `PROXY_NUMBERS` 从 `X-Forwarded-*` 解析出的 IP：如果用户直接访问 UI、前面没有代理，请设置 `PROXY_NUMBERS=0`，否则客户端可以伪造自己的 IP，只有按用户名的限制仍然有效。`LOGIN_THROTTLE=no` 可关闭限流。数据库为只读时无法记录失败，因此不会产生新的锁定。 个人资料页面上的*当前密码*输入（修改密码、管理 2FA 与 passkey、清除其他会话）使用同一组计数并受同一锁定约束，因此被盗的会话无法在那里猜测密码。passkey 或安全密钥属于持有物而非可猜测的密钥：它们既不计数也不被阻止，使用 passkey 登录会清除该用户名的计数。这些设置从 Web UI 自身的环境中读取。限流采用故障关闭策略：如果 Web UI 无法访问 API 的限流端点，它会返回 `503` 且不检查密码，而不是放行未计数的尝试。若被锁定，请等待锁定结束，或在 Web UI 的环境中（Linux 安装为 `/etc/bunkerweb/ui.env`）设置 `LOGIN_THROTTLE=no` 并重启。每次记录新的失败时都会清理旧记录；遗留的记录（例如关闭限流之后）由每日任务 `cleanup-expired-ui-sessions` 在 `DATABASE_MAX_SESSION_AGE_DAYS` 之后删除。
- 若多级代理附加 `X-Forwarded-*`，请设置 `PROXY_NUMBERS`。

!!! tip "预哈希管理员密码"
    `ADMIN_PASSWORD` 接受 **bcrypt 哈希**（`$2a$`/`$2b$`/`$2y$`）并按原样存储，明文不再留在环境文件或密钥中。跳过强度策略（源密码由你负责）；成本因子低于 `10` 会被拒绝，`10`–`11` 会记录警告（推荐 `12`+）。仅限环境创建和 `OVERRIDE_ADMIN_CREDS`；向导和个人资料页面仍需明文。

    生成哈希：

    ```bash
    python3 -c "import bcrypt; print(bcrypt.hashpw(b'Str0ng&P@ss!', bcrypt.gensalt(rounds=13)).decode())"
    ```

!!! warning "错误的哈希会将你锁定"
    仅在知道哈希对应的明文时才使用。首次创建时使用有效但错误的哈希不可逆，重启也无法修复；需用不同的 `ADMIN_PASSWORD` 配合 `OVERRIDE_ADMIN_CREDS=yes` 恢复。

!!! warning "重建容器后 2FA 会丢失"
    TOTP 密钥以加密形式存储在数据库中，但用于解密它们的密钥保存在**磁盘上**，而不是数据库里。每次启动时，界面会采用第一个可用来源：`/var/lib/bunkerweb/.totp_encryption_keys.json`，然后是旧的 `.totp_secrets.json`，再然后是 `TOTP_ENCRYPTION_KEYS`（别名 `TOTP_SECRETS`）。若都不可用，它会生成一组新的随机密钥，已存储的密钥将无法再解密，管理员的绑定会从数据库中移除，所有用户都必须重新绑定。

    重启容器没有影响。真正导致密钥丢失的是丢掉容器文件系统：先 `docker compose down` 再 `up`、镜像或环境变更后的重建、`docker rm`，或者一个新的 Pod。只需在 `bw-ui` 容器的 `/data` 上挂载持久卷即可，本页的每个示例都这样做——镜像中 `/var/lib/bunkerweb` 是指向 `/data/lib` 的符号链接——因此 `TOTP_ENCRYPTION_KEYS` 是可选的。

    只有在该卷无法持久化，或需要自行控制轮换时，才手动设置该变量。若要设置，请注意长度：像 `changeme` 这样的占位符**不是**有效密钥——密钥长度为 43 个字符，由 `passlib` 的 `generate_secret()` 生成。无效值会被丢弃并替换为随机密钥；并且与未设置该变量不同，它还会阻止管理员绑定被重置，因此在手动清除之前 2FA 将一直不可用。轮换可通过 JSON 映射完成：把旧密钥与新密钥一并保留，已有的绑定仍然有效。

## 配置来源与优先级

1. 环境变量（含 Docker/Compose `environment:`）
2. `/run/secrets/<VAR>` 中的秘密（Docker）
3. `/etc/bunkerweb/ui.env`（Linux 包）
4. 内置默认值

## RAW 编辑器中的草稿

RAW 编辑器会用带底色的行和边栏中的红色标记标出每一条被拒绝的行（不是设置的键、没有 `=` 的行，或重复出现的键），在编辑器下方列出它们并为每一行提供跳转链接，同时把“保存”按钮变成点名这些行的拒绝提示。搜索框会统计匹配数（`2 / 7`）。服务或全局设置的 RAW 编辑器可以把某个设置保留为**草稿**：该值会被存储但不会被应用，生效值仍然是继承的（全局）值、模板值或默认值。把光标放在 `KEY=value` 行的开头并按 `#` 可切换草稿状态，或在草稿行上按 `Backspace` 将其激活，然后保存。草稿行会高亮显示并在多次保存之间保留其值，因此可以先准备更改，之后在一次保存中激活；删除草稿行会删除该草稿。其他编辑器显示草稿设置的生效值，并保持草稿不变。无法在 UI 中编辑的设置（由 autoconf 管理，或不可覆盖的插件默认值）不能更改草稿状态，结构性设置（`SERVER_NAME`、`MULTISITE`、`USE_TEMPLATE`）永远不能成为草稿。这与把整个服务设为草稿是两回事。

用 1.6.15 创建的草稿在升级后仍然是草稿。如果无法从 API 读取草稿，RAW 页面会拒绝打开，而不是显示生效值。API 公开了相同的状态：`PUT /global_settings/config` 接受 `draft_settings` 映射（`true` 将某个键设为草稿，`false` 将其激活，`null` 删除该草稿），`GET /global_settings` 和 `GET /services/{service}` 只有在使用 `with_setting_drafts=true` 请求时才会返回草稿及其存储的值。

## 配置参考

### 运行时与时区

| 设置 | 描述                    | 可接受值                             | 默认值               |
| ---- | ----------------------- | ------------------------------------ | -------------------- |
| `TZ` | UI 日志和计划任务的时区 | TZ 名称（如 `UTC`、`Asia/Shanghai`） | 未设（容器通常 UTC） |

### 监听与 TLS

| 设置                                | 描述                         | 可接受值              | 默认值                                                |
| ----------------------------------- | ---------------------------- | --------------------- | ----------------------------------------------------- |
| `UI_LISTEN_ADDR`                    | UI 监听地址                  | IP 或主机名           | `0.0.0.0`（Docker） / `127.0.0.1`（包）               |
| `UI_LISTEN_PORT`                    | UI 监听端口                  | 整数                  | `7000`                                                |
| `LISTEN_ADDR`, `LISTEN_PORT`        | UI 变量缺失时的备用          | IP/主机名，整数       | `0.0.0.0`, `7000`                                     |
| `UI_SSL_ENABLED`                    | 在 UI 容器中启用 TLS         | `yes` 或 `no`         | `no`                                                  |
| `UI_SSL_CERTFILE`, `UI_SSL_KEYFILE` | 启用 TLS 时的证书/密钥路径   | 文件路径              | 未设                                                  |
| `UI_SSL_CA_CERTS`                   | 可选 CA/链                   | 文件路径              | 未设                                                  |
| `UI_FORWARDED_ALLOW_IPS`            | 信任的代理 IP/CIDR           | 空格/逗号分隔 IP/CIDR | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `UI_PROXY_ALLOW_IPS`                | PROXY 协议的可信代理 IP/CIDR | 空格/逗号分隔 IP/CIDR | `FORWARDED_ALLOW_IPS`                                 |

### 认证、会话与 Cookie

| 设置                                        | 描述                                                                              | 可接受值                     | 默认值         |
| ------------------------------------------- | --------------------------------------------------------------------------------- | ---------------------------- | -------------- |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD`          | 初始化管理员账户（执行密码策略；`ADMIN_PASSWORD` 也接受 bcrypt 哈希，按原样存储） | 字符串 / bcrypt 哈希         | 未设           |
| `OVERRIDE_ADMIN_CREDS`                      | 强制用环境变量更新管理员凭据                                                      | `yes` 或 `no`                | `no`           |
| `FLASK_SECRET`                              | 会话签名密钥（存于 `/var/lib/bunkerweb/.flask_secret`）                           | 十六进制/Base64/不透明字符串 | 自动生成       |
| `TOTP_ENCRYPTION_KEYS` (`TOTP_SECRETS`)     | TOTP 秘钥加密键（空格或 JSON）                                                    | 字符串 / JSON                | 缺失时自动生成 |
| `BISCUIT_PUBLIC_KEY`, `BISCUIT_PRIVATE_KEY` | Biscuit 密钥（hex），用于 UI token                                                | Hex 字符串                   | 自动生成并存储 |
| `SESSION_LIFETIME_HOURS`                    | 会话空闲时长（滑动 TTL，每次请求刷新）                                            | 数值（小时）                 | `12`           |
| `SESSION_ABSOLUTE_HOURS`                    | 与活动无关的绝对会话上限                                                          | 数值（小时）                 | `168`          |
| `SESSION_ROLLING_HOURS`                     | 会话 ID 轮换间隔（`0` 关闭轮换）                                                  | 数值（小时）                 | `0`            |
| `ALWAYS_REMEMBER`                           | 总是启用 “remember me”                                                            | `yes` 或 `no`                | `no`           |
| `CHECK_PRIVATE_IP`                          | 绑定会话到 IP（`no` 时放宽私网变更）                                              | `yes` 或 `no`                | `yes`          |
| `UI_USE_REDIS` | 仅在该实例上让 Web UI 会话不使用 Redis（`USE_REDIS` 仍适用于其他所有组件） | `yes` 或 `no` | `yes` |
| `PROXY_NUMBERS`                             | 信任的 `X-Forwarded-*` 代理层数                                                   | 整数                         | `1`            |
| `LOGIN_THROTTLE` | 统计失败的登录，并锁定失败过多的 IP 或用户名 | `yes` 或 `no` | `yes` |
| `LOGIN_MAX_ATTEMPTS` | 窗口内触发锁定 IP 或用户名的失败次数 | 整数 | `5` |
| `LOGIN_WINDOW_MINUTES` | 统计失败次数的时间窗口 | 整数（分钟） | `15` |
| `LOGIN_LOCKOUT_MINUTES` | 锁定时长，从最后一次失败起算 | 整数（分钟） | `15` |
| `UI_WEBAUTHN_RP_ID` | WebAuthn 依赖方 ID，不带协议或端口；默认取唯一非通配 `UI_ALLOWED_HOSTS` 条目 | 域名 | 可推导则使用，否则关闭 |
| `UI_WEBAUTHN_ORIGINS` | 认证流程接受的精确来源 | 空格或逗号分隔的 URL | `https://<RP ID>` |

!!! warning "RP ID 是安全边界的一部分"
    WebAuthn 凭据与依赖方 ID 加密绑定，绝不从攻击者可控的请求 `Host` 头推导。解析顺序：显式 `UI_WEBAUTHN_RP_ID`；否则唯一且非通配的 `UI_ALLOWED_HOSTS` 条目（去掉 `:port`）；否则关闭通行密钥并在启动时记录原因。

    **改变 UI 域名会让所有已注册通行密钥失效。** RP ID 由认证器写入凭据，不能迁移；用户须在新域名重新注册。迁移域名前保留 TOTP 或密码登录方式。认证流程要求 HTTPS 安全上下文，规范豁免的 `localhost` 除外，因此开发堆栈 `http://localhost:7000` 可用。

### 证书管理器

| 设置 | 说明 | 接受的值 | 默认值 |
| ---- | ---- | -------- | ------ |
| `CERTIFICATE_ENCRYPTION_KEYS` | 用 AES-256-GCM 加密已存证书私钥的密钥环 | 密钥 ID 到 base64 编码 32 字节密钥的 JSON 对象 | 未设置 |
| `CERTIFICATE_ENCRYPTION_ACTIVE_KEY` | 新导入或生成私钥使用的密钥 ID | 密钥环中已有的密钥 | 未设置 |

创建、导入和续期自签名证书需要这两个变量。只要已存证书仍使用旧密钥 ID，就必须保留它；所有处理证书的 API 和 Worker 进程应使用相同密钥环。证书下载端点永不提供私钥。

`/certificates` 管理共享清单（列表、元数据、分配、非托管证书删除、公开下载）。生命周期由提供者插件负责：`/selfsigned/certificates` 创建和续期自签名证书，`/customcert/certificates/upload` 导入 PEM，`/letsencrypt/certificates` 调度 ACME 任务并提供孤立状态只读查询。UI 始终通过 API 操作。

证书管理器中的服务分配用于组织清单，不替代控制实际 TLS 部署的逐服务 Let's Encrypt 或自定义证书设置。

Let's Encrypt 清单从 certbot 缓存同步。在证书 Worker 能持久确认并重试定向缓存操作前，不提供由提供者管理的删除操作；移除 ACME 状态尚不会自动删除对应托管清单记录。

### 日志

| 设置                            | 描述                                                       | 可接受值                                        | 默认值                                        |
| ------------------------------- | ---------------------------------------------------------- | ----------------------------------------------- | --------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | 日志级别 / 覆盖                                            | `debug`, `info`, `warning`, `error`, `critical` | `info`                                        |
| `LOG_TYPES`                     | 目标                                                       | 空格分隔 `stderr`/`file`/`syslog`               | `stderr`                                      |
| `LOG_FILE_PATH`                 | 文件日志路径（`file` 或 `CAPTURE_OUTPUT=yes` 时）          | 文件路径                                        | 启用文件/捕获时为 `/var/log/bunkerweb/ui.log` |
| `CAPTURE_OUTPUT`                | 将 Gunicorn stdout/stderr 发给日志处理                     | `yes` 或 `no`                                   | `no`                                          |
| `LOG_SYSLOG_ADDRESS`            | Syslog 目标（`udp://host:514`、`tcp://host:514` 或套接字） | 主机:端口 / URL / 套接字路径                    | 未设                                          |
| `LOG_SYSLOG_TAG`                | Syslog 标签                                                | 字符串                                          | `bw-ui`                                       |

### 其他运行时

| 设置                            | 描述                                            | 可接受值                                | 默认值                                                |
| ------------------------------- | ----------------------------------------------- | --------------------------------------- | ----------------------------------------------------- |
| `MAX_WORKERS`, `MAX_THREADS`    | Gunicorn worker/线程数                          | 整数                                    | `cpu_count()-1`（至少 1），`workers*2`                |
| `MAX_REQUESTS`                  | Worker 回收前的请求数（Gunicorn，防止内存膨胀） | 整数                                    | `1000`                                                |
| `ENABLE_HEALTHCHECK`            | 暴露 `GET /healthcheck`                         | `yes` 或 `no`                           | `no`                                                  |
| `FORWARDED_ALLOW_IPS`           | 代理允许列表的别名                              | IP/CIDR                                 | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `PROXY_ALLOW_IPS`               | PROXY 允许列表的别名                            | IP/CIDR                                 | `FORWARDED_ALLOW_IPS`                                 |
| `DISABLE_CONFIGURATION_TESTING` | 应用配置时跳过测试 reload                       | `yes` 或 `no`                           | `no`                                                  |
| `IGNORE_REGEX_CHECK`            | 跳过设置的正则校验                              | `yes` 或 `no`                           | `no`                                                  |
| `MAX_CONTENT_LENGTH`            | 最大上传大小（Flask `MAX_CONTENT_LENGTH`）      | 带单位的大小（`50M`、`1G`、`52428800`） | `50MB`                                                |

Web UI 会根据浏览器支持的编码，使用 Brotli 或 gzip 压缩其静态资源（CSS、JavaScript、JSON、SVG、字体）以及超过 1 KiB 的 JSON 响应。它从不压缩 HTML 页面：这些页面包含 CSRF 令牌并回显请求中的值，压缩会使其暴露于 BREACH 类攻击。API 同样使用 gzip 压缩超过 1 KiB 的 JSON 响应。当 BunkerWeb 位于 UI 前方时，它对该服务压缩什么仍由其自身的 `USE_GZIP` 和 `USE_BROTLI` 设置决定。

## 日志访问

UI 从 `/var/log/bunkerweb` 读取 NGINX/服务日志。通过 syslog 守护或卷填充该目录：

- 容器 UID/GID 为 101。宿主上设置权限：`chown root:101 bw-logs && chmod 770 bw-logs`（rootless 需调整）。
- 使用 `ACCESS_LOG` / `ERROR_LOG` 将 BunkerWeb 访问/错误日志发送到 syslog sidecar；组件日志用 `LOG_TYPES=syslog`。

写入按程序分文件的 `syslog-ng.conf` 示例：

```conf
@version: 4.10

# Source configuration to receive logs from Docker containers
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

## 功能

- 请求、封禁、缓存和任务的仪表板；重启/重载实例。
- 创建/更新/删除服务和全局设置，并按插件模式校验。
- 上传和管理自定义配置（NGINX/ModSecurity）与插件（外部或 PRO）。
- 查看日志、搜索报表、检查缓存制品。
- 管理 UI 用户、角色、会话及 TOTP（含恢复码）。
- 升级到 BunkerWeb PRO 并在专页查看许可证状态。

### 默认服务器条目 {#the-default-server-entry}

`MULTISITE=yes` 时，服务列表顶部固定显示**默认服务器**，带一行说明；`MULTISITE=no` 时没有此保留条目。它是保留服务 `default-server`，处理不匹配任何服务的请求，如未知主机名、裸 IP、无人提供服务的 `Host`。

打开它可配置证书、TLS、响应头、错误页面和白名单。它没有可路由的主机名或可绑定的服务身份，因此不提供反向代理、gRPC、重定向、会话、Antibot、mTLS、CORS 或 HTTP 基本认证，也没有删除、克隆或转换操作。此服务永久存在且不占 PRO 服务配额。

### 创建服务

**服务 → New service** 会打开一个四步页面，而不是对话框：**Service**（服务器名称、一个现有的上游池以及要附加的重定向）、**Templates**（模板层，从可搜索的列表中添加、重新排序和移除；不在列表中的模板不会被应用，“Use Medium”可一键添加 `medium` 模板）、**Certificate**（无、一个现有证书、自动的 Let's Encrypt 或 ZeroSSL 申请，或上传的 PEM 密钥对）和 **Review**。服务始终以**草稿**创建：在您从其页面将其上线之前，它不会接收流量。已被某个服务（包括草稿）或某个别名使用的名称，会在创建任何内容之前被拒绝。模板页面的**使用模板**链接会以该模板作为第一层打开此页面。`Import` 仍会打开服务列表的导入对话框，`/services/new?clone=<service>` 仍会打开克隆的设置表单。

该页面先创建服务，然后依次附加上游、重定向和证书，最后写入 `USE_TEMPLATE`。如果配置在您操作期间发生了变化，或名称被拒绝，则不会创建任何内容，页面会保留您输入的内容。如果创建之后的某个步骤失败，草稿会被保留，页面会列出哪些步骤已完成、哪些失败（附 API 的消息）以及哪些被跳过，并附带一个指向可完成该工作的选项卡的链接。模板定义了步骤的服务以**简单**模式打开，其他服务以**撰写**模式打开。

### 服务页面

服务页面有三种并排的模式：**简单**、**撰写**（默认）和**原始**。

- **简单**一次显示服务模板的一个步骤（有多个模板时，由原生选择器选择模板）。每个字段都会显示其值的来源（`Set by <template>`、`Overrides`、`Overridden by`、`Plugin default`）。当最后一个模板层覆盖了更早的层时，显示的是最后一层的值。您更改的值会保存为普通的服务设置，显示为 **Overridden**，其下方是模板的值，**Reset to template** 会在下次保存时移除该覆盖。没有模板或模板没有步骤的服务不提供简单模式，新服务和默认服务器也不提供。步骤中的自定义配置和文件类设置不能在简单模式中编辑：请使用配置页面或撰写选项卡。
- 页眉可在确认后将服务在**阻止**和**检测**（`SECURITY_MODE`）之间切换。该按钮会保存整个撰写表单，因此页面上其他未保存的更改也会一并保存。当 `SECURITY_MODE` 由其他方法掌管时，该按钮被禁用并给出原因；对只读账户和默认服务器则隐藏。页眉中可搜索的选择器可跳转到另一个服务；草稿会被标记。
- **Template** 选项卡按顺序列出 `USE_TEMPLATE` 的各层。拖动某一层的手柄（或使用上移和下移按钮）可重新排序，打开其详情可查看它的设置数量、哪些后面的层会覆盖它，以及它胜过哪些前面的层。执行顺序选项卡以同样的方式对有序插件重新排序。
- **Attachments** 选项卡默认打开 **All**，这是一个包含所有已附加的上游、重定向和证书的表格，每行有一个 Detach 按钮。**Plugins** 视图列出已启用的插件；分离其中一个会要求确认，关闭它并保存撰写表单。上游的行会打开一个对话框，显示每台服务器的地址、权重和角色。重定向超过八个时，该选项卡会增加搜索框、状态筛选器、分页器（每页 10 条）和带 **Detach** 的批量选择；批量分离对每个重定向发起一次 API 调用，并在第一次被拒绝时停止，已完成的分离会保留。

撰写的插件架按插件列出服务或全局配置设置了多少项：服务页面还会增加胜出的模板（`USE_TEMPLATE` 中设置了该插件的最后一层，有多个时带 `+N`），全局页面则增加覆盖该插件的服务数量（Active、Overridden 或 Inherit，没有多站点设置的插件显示 *Global only*）。

当另一次保存发生在请求读取配置令牌与其保存之间时，该保存会被拒绝并给出提示，且不保存任何内容（API 返回 `409`）：请重复操作。在另一次保存之前打开的页面不会因此被拒绝。这适用于服务表单、批量转换和批量删除。

### 服务模式 {#service-mode}

服务的模式是 `standard` 或 `redirect_only` 二者之一。redirect-only 服务只做重定向：不带反向代理、不提供文件服务、无自定义 NGINX 片段、无模板，也不附加任何上游池或工作流——一旦 redirect-only 计费上线，它将不再占用 PRO 服务配额。除此之外它仍是普通服务：保留自己的页面、指标和在服务列表中的位置。

该声明是显式的，从不从重定向设置中推断，且通过服务设置页上的**服务模式**卡片完成，而非设置表单。如果该服务仍带有 redirect-only 服务不允许保留的内容，或缺少必须具备的内容——例如未设置 `REDIRECT_TO` 目标，或未将 `SERVE_FILES` 显式设为 `no`（否则默认即为 `yes`）——卡片会列出每条原因，操作在这些原因消除之前保持禁用。草稿状态的服务不显示此卡片——草稿本来就不计入配额——但通过 API 转换草稿的模式仍然有效。

服务列表会为每个符合条件的服务打上标记，无需逐个打开页面即可发现可节省的服务。

### 实例注册 {#instance-enrollment}

**实例** 页面上显示的实例可以获得专属于自己的控制面凭据，而不必共用全局 `API_TOKEN`。该行的钥匙按钮（或历史菜单）会签发一个仅显示一次的一次性注册码，实例在启动时通过 `INSTANCE_ENROLLMENT_CODE` 兑换该码；此后它只响应控制面为其铸造的凭据。完整机制，包括 API 端点以及 `manual` 与 `autoconf` 的区别，见 [API 参考](api.md#enrollment-an-alternative-to-setting-credential-by-hand)。

注册适用于通过 UI 或 API 创建的行，也适用于通过环境变量声明的行（`BUNKERWEB_INSTANCES` / `BUNKERWEB_INSTANCE_*`）——这是 Docker 或 Linux 部署的默认形态。它**不**适用于由 autoconf 发现的行：该行在每次协调时都会从活动的编排器重新取值，这会让环境变量中的令牌重新覆盖已铸造的凭据，因此该行上的注册、轮换和撤销按钮均被禁用。

声明了自己的 `BUNKERWEB_INSTANCE_API_TOKEN_<n>` 的实例，会显示与通过注册码注册相同的**已注册**徽标，因为该页面读取的是"拥有按实例凭据"，而声明的令牌正是以这种方式存储的。此时按钮并非危险操作，但几乎无效：调度器下一次保存配置时会重新取用声明的令牌，这会覆盖已铸造的凭据，并且无论如何都会解除撤销状态。对于给定实例，请二选一——要么注册它，要么为它声明令牌，不要两者都做。

!!! warning "为实例提供持久卷"
    凭据保存在 `/var/lib/bunkerweb` 下，Docker 镜像将其符号链接到 `/data`。如果容器在**没有**为 `/data` 挂载卷的情况下被重新创建，它会丢失凭据，也会丢失本可检测到这种丢失的标记：它会以一个全新、未注册的实例身份回来，而控制面仍然认为它已注册，此后向它推送的每一次配置都会被拒绝，且不会说明原因。挂载了卷之后，实例会自行检测到丢失并**拒绝启动**，并指出原因和修复方法。Linux 软件包本就会持久化 `/var/lib/bunkerweb`，因此这只是容器场景下的注意事项——参见[快速入门指南](quickstart-guide.md)以及 `misc/integrations/` 下的 compose 文件，它们都挂载了该卷。

!!! note "`manual` 行仍然无法在此处删除"
    在此页面上可以注册、轮换或撤销环境中声明的行，但无法删除它——下一次配置保存会依据 `BUNKERWEB_INSTANCES` / `BUNKERWEB_INSTANCE_*` 重新创建该行。请改为从环境变量中移除该主机名，这同时也会取消其注册。

### 资源组

打开**配置 → 资源组**可维护可复用的 IP/CIDR、国家、ASN、反向 DNS 后缀、User-Agent 模式和 URI 模式列表。每项带有类型和可选注释。编辑器按类型逐一处理：每种类型是一张带有各自值字段的卡片（用逗号、分号、制表符或换行分隔各个值，或导入 `.txt` 或 `.csv` 文件），每个值都是一个带有移除按钮的标签，**Add kind** 会增加一张卡片。服务器会拒绝的值会在卡片中指出并且永远不会被添加，一个组至少需要一个值才能保存。值上已存储的注释会被保留（显示在标签上），但不能在卡片中编辑。可以克隆、导出 JSON，并在修改前检查所有引用。

支持的列表设置通过 `@alias` 引用，例如 `@office 203.0.113.5`。白名单、黑名单、灰名单、Real IP、DNSBL 和 Antibot 支持这些引用。数据库保留别名，生成配置时按设置类型展开，修改资源组后下一次推送会更新所有使用方。工作流通过编辑器选择资源组并保存稳定 ID。

别名包含 1 到 64 个字母、数字、下划线或连字符；`@EU`、`@G7`、`@SCHENGEN` 等内置国家别名被保留。不存在或不含所需类型条目的资源组会被拒绝；被设置或工作流引用的组不能删除。

#### 内置资源组

| ID | 类型 | 用途 |
| --- | --- | --- |
| `ai-search-crawlers` | `user_agent` | 为 AI 辅助搜索抓取内容的爬虫声明的 User-Agent 标记；标记可以伪造。 |
| `ai-training-crawlers` | `user_agent` | 为 AI 模型训练或可复用数据集收集内容的爬虫声明的 User-Agent 标记；标记可以伪造。 |
| `ai-user-fetchers` | `user_agent` | 按用户请求获取内容的 AI 服务声明的 User-Agent 标记；标记可以伪造。 |
| `good-bots` | `rdns` / `asn` | 通过反向 DNS 后缀和爬虫 ASN 识别的合法爬虫。 |
| `private-ranges` | `ip` | 用于非公共网络的私有、回环和链路本地 IP 范围。 |

### 上游池

打开**配置 → 上游池**可维护同时附加到多个服务的可复用 HTTP、gRPC 或 stream 后端池。每个池包括名称、协议 (`http`、`grpc`、`stream`)、负载均衡方式 (`round_robin`、`least_conn`、`ip_hash`)、最多 64 个成员（各自的权重、最大失败次数、失败超时，以及主用/备用/停用角色）、可选 keepalive 连接数和 `backend_ssl` 开关。附加时记录反向代理路径，默认为 `/`；一个池最多附加到 100 个服务。

服务器通过两个字段输入为**地址**和**端口**（括在方括号中的 IPv6 地址，如 `[2001:db8::1]`，保留其方括号；端口为 1 到 65535 或留空）。协议从五个选项的选择器中选取：HTTP、HTTPS、gRPC、gRPCs 和 Stream (TCP/UDP)。HTTPS 和 gRPCs 是到后端使用 TLS 的 HTTP 和 gRPC 协议，因此 TLS 随协议而定，没有单独的开关。

页面使用 API `/upstreams`：`GET /upstreams` 列出，`POST /upstreams` 创建，`PATCH /upstreams/{id}` 编辑，`DELETE /upstreams/{id}` 删除，`POST/DELETE /upstreams/{id}/attachments[/{service}]` 附加或解除服务。

### 模板

打开**配置 → 模板**可浏览、创建和管理通过 `USE_TEMPLATE` 应用到服务的设置、有序配置步骤和自定义配置。图库显示使用数量（包括草稿服务）和功能徽章；编辑器使用与服务相同的多站点设置目录，可从空白创建或克隆现有模板。社区**模板目录**提供预建模板；安装需要 `admin`，普通 `write` 不够，因为模板可能含未做内容校验的自定义 NGINX 配置。安装或保存时仍会检查所有设置是否存在于当前版本的实时设置表，未知设置会被拒绝。

编辑器在其选项卡（Settings、Configs、Steps、Review）上方有一个 **ID and name** 页眉。Settings 选项卡有一个显示每个插件设置数量的插件侧栏、一个设置的快速添加框、**Remove defaults** 和 **Reset all**。Steps 选项卡有撤销、搜索框、带批量分配的 **Not in any step** 区块，以及每个设置行上的步骤选择器。问题会在保存之前以横幅列出，每个问题都带有指向其字段的链接。Review 选项卡可以显示模板的只读 **Easy mode** 预览。编辑时，编辑器每 10 秒在浏览器中保留一份草稿，并在您重新打开页面时提供恢复或丢弃的选项；草稿只保留结构（ID、名称、设置的键和值、步骤、每个配置的类型和名称），绝不保留配置正文，也绝不保留密码、令牌、机密或密钥类设置的值。当模板仍然匹配时，恢复会从已保存的页面取回这些内容，否则会警告它们为空。没有描述字段：模板没有描述列。

从 1.7 起，每个服务可按顺序使用多个模板，冲突设置以后者为准。

任何模板——无论是在 UI 中创建的，还是插件或目录模板的副本——都可以导出为 `bunkerweb-template/1` JSON 文件并重新导入，可通过图库的导出/导入操作，或通过 API 的 `GET /templates/{id}/export` 和 `POST /templates/import` 完成。无论导出模板原本的所有权如何，导入后始终作为普通 UI 模板；导入并覆盖已有 id 需要明确的"替换"确认，且只会替换属于 UI 的模板。目录模板安装后，一旦目录中的副本与已安装版本不同，图库就会显示**更新**操作——在应用前预览发生的变化（设置、步骤和配置），刷新节奏与插件页面的目录相同。

### 插件

**Plugins** 页面列出已安装和可用的插件。其 **Upload** 菜单有 **From a file**，用于打开上传对话框（`.zip`、`.tar.gz` 或 `.tar.xz`），以及 **From a URL**，它显示为灰色，因为不提供从 URL 安装。**Browse marketplace** 在目录可访问时显示，会滚动到目录网格。上传的归档会放在属于您登录账户的文件夹中，直到您用**添加插件**确认：另一位管理员打开该页面，或您自己打开某个插件页面，都不再会清空它们；旧版本留在旧的共享文件夹中的归档必须重新上传。插件按其 `plugin.json` 中声明的 ID 打包，与归档文件的名称无关。

**配置 → Plugins usage**（`/plugin-usage`）回答“谁在使用这个插件”：在列表中选择一个插件，然后查看 **Services** 选项卡（每个服务一行，带有 *Overridden*、*Own on/off* 和 *Disabled* 的筛选器，以及排序和每页 10、25、50 或 100 行的分页）或 **Global** 选项卡。当服务为该插件的某个设置存储了自己的值时，它被视为覆盖；来自模板的值不算覆盖。行上的齿轮会打开该服务的插件设置。该页面只读：不会更改任何内容。没有开关设置的插件显示 *Always on*，只有全局设置的插件显示 *Global*。

### Web 缓存管理

**Web 缓存**页面管理反向代理使用的 NGINX 响应缓存。显示实例报告状态、磁盘条目数和大小、实际启用 `USE_PROXY_CACHE` 的服务，以及指标插件提供的 `HIT`、`MISS`、`BYPASS`、`STALE` 等计数器。

可清除一个绝对 HTTP(S) URL 或完整缓存。按 URL 清除会重建精确 `PROXY_CACHE_KEY`；若服务使用自定义键模板，请提供该模板。API 每次最多接受 100 个 URL。

!!! warning "完整清除影响所有使用缓存的服务"
    `scope: "all"` 清除每个可达实例的共享 `proxycache` 区域，不针对单个服务，也不触发 NGINX 重载。不可达实例会被跳过，不会为其排队；请检查逐实例结果后再确认整个集群已清除。

### 首页仪表盘

**首页**是登录后的落地页。其页眉包含一个**重新加载**按钮、一个日期范围选择器（默认最近 7 天），用于驱动趋势徽标和被拦截请求时间线，以及一个**获取支持**链接。

- **状态栏**：套餐（免费版或 PRO 版，PRO 版带有续订日期和已授权服务数量）、**系统 RAM** 卡片，以及过去 7 天内被拦截请求的占比，并与所选范围的上一周期进行趋势对比。
- **实例**、**服务**、**上游池**和**证书**卡片：正常、宕机和加载中的实例数（处于 `failover` 状态的实例计为宕机）、上线和草稿状态的服务数、上游池数量，以及已过期或将在 30 天内过期的证书数。
- **活跃封禁**、**已拦截唯一 IP**、**计划任务**和**总请求数**小卡片。封禁数量来自数据库，因此不会在实例重启后归零。当某个任务上次运行失败时，页面顶部会出现红色横幅。
- 图表：所选范围内的被拦截请求、HTTP 状态码分布、拦截量前 10 的 IP、主要报告原因、按国家/地区划分的被拦截请求世界地图（带有指向实时[威胁地图](#threatmap)的链接）、随时间变化的被拦截请求，以及 BunkerWeb 新闻源。重量级聚合数据在页面显示后才加载，因此指标后端较慢只会延迟图表，而不会延迟页面本身。

**系统 RAM** 卡片在设置了内存限制时读取 Web UI 所在容器的内存限制，否则读取宿主机的内存。可回收的页面缓存不计入已用内存，与 `docker stats` 的计算方式相同。其颜色仅取决于已用百分比：

| 已用     | 颜色   |
| -------- | ------ |
| < 70%    | 绿色   |
| 70-85%   | 中性   |
| 85-95%   | 警告   |
| >= 95%   | 危险   |

图表卡片（除拦截量最高的 IP 卡片外）和新闻卡片可以从各自的菜单中隐藏。该选择按账户保存，因此会跨浏览器保留；仅当至少有一张卡片被隐藏时，页眉中才会出现**恢复隐藏卡片**按钮。

### 封禁

**封禁**页面列出所有活跃的封禁。该列表从数据库中读取，即[封禁和报告的持久化](advanced.md#persistence-of-bans-and-reports)中所述的真实数据源：无论是在此处、通过 API、`bwcli` 还是通过自动决策添加的封禁，都会先存储，再发送到各实例，`sync-bans` 任务每分钟将各实例与数据库进行一次协调。

- 页眉显示活跃封禁数量、一小时内到期的封禁、来源国家/地区数量、永久封禁数量、最常见的五个原因，以及所选范围内按时间间隔统计的活跃封禁图表。重新封禁会重写封禁的起始日期，因此该图表展示的是占用情况，而不是封禁事件的历史记录。
- 该表格可按封禁日期、范围（全局或某个服务）、结束日期和服务进行搜索和过滤，并可导出为 CSV 或 Excel。工具栏的**范围**按钮可显示所有封禁、全局封禁或服务封禁；筛选后的操作和导出都遵循它。**Unban all**（在页眉中）会要求您输入 `unban all`，然后移除每一条封禁，无论范围按钮显示的是什么。
- **添加封禁**接受一个或多个 IP 地址、一个结束日期或**永久**、一个原因（默认 `ui`）以及一个范围：所有服务，或从列表中选择的某个服务。
- **解除封禁**会移除所选的封禁，每一条都在各自的范围内生效。**更新时长**可将封禁切换为永久、1 小时、24 小时、1 周或自定义结束日期，并保留其原始原因。
- 解除封禁和时长修改会应用于您所选的行，或应用于符合当前筛选条件的所有封禁。
- 每一条 CrowdSec 封禁（原因为 `crowdsec`）所在的行都带有一个**调查**按钮，可打开该 IP 的 [CrowdSec](#crowdsec-investigation) 页面。
- 由 CrowdSec 决策创建的封禁（`CROWDSEC_BAN_REFRESH` 大于 0）会显示 **CrowdSec 租约**徽章，CSV 和 Excel 导出也会增加一个 `Kind` 列。存在时间不足一分钟的租约会直接从实例显示，即使数据库尚未获知它。
- 解除 CrowdSec 封禁时，BunkerWeb 会先列出其背后的 CrowdSec 决策，并对来自社区或列表来源的决策（列表刷新时它们会重新出现）以及覆盖网络范围的决策给出警告。确认后会删除这些决策并移除封禁；如果不删除决策，封禁会在下一次请求时重新出现。这需要在每个相关的 CrowdSec 连接上拥有 `crowdsec_delete` 权限。

添加、移除和修改封禁需要写入权限，并要求数据库可写；在只读模式下按钮会被禁用。**报告**页面同样可以封禁其中列出的违规者。

### CrowdSec 调查

**CrowdSec** 页面（`/crowdsec`，也可从某条封禁或报告记录的**调查**按钮进入）展示了连接到您实例的 CrowdSec 引擎所了解的信息，并允许管理员在源头移除某条决策。它需要启用 `crowdsec` 插件；每个运行该插件的实例都会报告其连接。

- **连接**：每个 CrowdSec 连接一张卡片，显示其实例、所覆盖的服务、其模式、其决策同步是最新的还是过期的、上次成功同步时间，以及在使用 AppSec 时的最近一次 AppSec 观测。无法读取的实例会连同其错误一起列出。所选连接适用于其下方的所有内容。
- **活跃决策**：所选引擎当前持有的决策，可按 IP、来源和场景过滤，每页 50 条。这是从 CrowdSec 实时读取的状态，而非副本。
- **调查某个 IP**：跨越所选引擎的当前决策和告警证据、BunkerWeb 自身针对该连接所覆盖服务的当前封禁和近期报告，以及该引擎白名单的一体化视图。每部分都有上限（200 条决策、50 条告警、50 条报告），并会标明何时被截断；无法读取的部分会显示为不可用，而不是显示为空。报告携带的是请求发生时捕获的 CrowdSec 证据（来源、处置方式、场景、服务范围），描述的是当时发生的情况，而非当前的决策状态。
- **白名单**：该引擎的白名单以及针对某个 IP 的检查。该页面仅用于读取；请在 CrowdSec 引擎上使用 `cscli`（CrowdSec 1.7 或更高版本）添加或移除条目，或在 CrowdSec 控制台中管理由控制台管理的名单。

告警、白名单和决策移除需要专用的 CrowdSec 机器账户：请在 `crowdsec` 插件上设置 `CROWDSEC_MANAGEMENT_LOGIN` 和 `CROWDSEC_MANAGEMENT_PASSWORD`。若未设置，该页面仍会通过 bouncer 密钥列出连接和决策，其他操作则会提示管理凭据未配置。

!!! warning "移除决策会影响所有 bouncer"
    **移除**会直接在 CrowdSec 引擎上删除所选决策，因此该决策将对连接到该引擎的所有 bouncer 失效，而不仅仅是 BunkerWeb。此操作仅限管理员使用，需要数据库可写和写入权限，并要求进行明确的确认，需注明范围、目标、类型、场景和来源。移除操作不会解除本地 BunkerWeb 的封禁、更大范围内的其他决策，或 AppSec 匹配结果，且实例在下次同步之前可能仍保留缓存的决策。每一次发送到 CrowdSec 的移除操作都会记录用户、连接、决策和结果。通过 API 进行移除需要 `crowdsec_delete` 权限（参见 [API 参考](api.md#api-surface-capability-map)）。

### 报告仪表盘

**报告**页面涵盖被阻断的 HTTP 请求和 STREAM 会话。**概览**绘制所选时段的活动，**攻击模式**按 ModSecurity 规则和攻击类别分组，**主要攻击源**对客户端 IP、国家、ASN 排名，**事件日志**提供服务端搜索、筛选、列排序、事件详情以及 CSV 或 Excel 导出。管理员可封禁单个攻击源、所选行或当前筛选结果中的所有 IP。

报告包括插件阻断的每个请求（4xx）、`SECURITY_MODE=detect` 下仅检测到的请求，以及被阻断的 STREAM 会话。另有三种非阻断状态码的安全动作按其原因保留：由 BunkerWeb 自行返回 200 而不转发到应用的 CrowdSec 1.8 机器人检测挑战页面；返回 3xx 的 `workflows` 重定向规则；以及同样直接提供的 Antibot 挑战页。Antibot 会向受保护服务的每个未识别访客显示挑战，并不限于攻击者，因此繁忙服务会为每次挑战增加报告。首先达到容量上限的是 `METRICS_MAX_BLOCKED_REQUESTS`（每 Worker 内存缓冲区，默认 `1k`；使用 Redis 时为 `METRICS_MAX_BLOCKED_REQUESTS_REDIS`）；满后先淘汰最旧项，真实阻断请求也可能为挑战报告腾出空间。应先增加该值，再调整 `METRICS_RETENTION_DAYS` 和 `METRICS_RETENTION_MAX_ROWS`。分析选项卡不受影响：**概览**、**主要攻击源**和威胁地图仅统计阻断及检测请求，不统计已提供的挑战。

插件记录决策时，**原因**列会显示语句，例如 “CrowdSec AppSec: bot-detection challenge”、“CrowdSec LAPI: request blocked (scenario: …)”、“Antibot challenge (captcha) served” 或 “Security workflow api-shield: redirect”，而不仅是 `crowdsec`、`antibot`、`workflows`。事件详情仍保留原始字段。排序和原因筛选仍使用底层值，因此已保存筛选条件的含义不变。

`METRICS_PERSIST_TO_DB=yes` 默认提供可持久、集中查询的事件日志；`METRICS_RETENTION_DAYS` 和 `METRICS_RETENTION_MAX_ROWS` 限制历史保留。关闭持久化时报告留在实例内存或 Redis，可能更早过期。指标 API 不可用时，事件日志回退到旧的实例/Redis 查询；分析选项卡显示空状态，直到指标恢复。

### 威胁地图 {#threatmap}

**威胁地图**是面向个人和大屏的持久报告视图：世界地图上的弧线从被阻断请求的来源国家连到象征性中心，表示来源而非地理定位攻击；不收集坐标，服务名也没有地理位置。页面还有按国家着色的流量图、主要攻击源面板和近期事件滚动条。需要 `METRICS_PERSIST_TO_DB=yes`；关闭时会说明原因。全屏可隐藏应用外框，数据从 `GET /threatmap/data` 刷新，比实际流量晚约一到两分钟，即底层报告采集任务的间隔。

### 耗时

**耗时**页面展示 `METRICS_COLLECT_TIMINGS` 数据，按插件和阶段汇总整个集群的请求耗时，并按总开销排序。百分比分母是指标插件始终记录的 `request` 阶段整请求时长。不是每请求运行一次的阶段（`init`、`init_worker(s)`、`timer`、内部 API）没有百分比，因为无法分摊到单个请求。没有实例报告时，页面会区分功能未启用（查询 `METRICS_COLLECT_TIMINGS`）与 API 不可达。

### 延迟的任务运行

**任务** 页面除了常见的绿色成功和红色失败徽标外，还可能显示第三种运行结果：**已延迟**，采用警告色并带有时钟图标。当某个任务在交付完成之前刻意停止，而不是直接失败时，就会出现这种情况：更改尚未应用，任务本身没有出错，交付会自动重试。原因各不相同。常见情形是 `push-configs` 发现所有已注册实例均不可达，缓存推送被拒绝或失败时也以同样方式记录。将鼠标悬停在徽标上可查看具体原因（`交付已推迟:<原因>`）；该简短标签也是页面状态筛选器所匹配的内容。

成功运行后的首次延迟还会在每个页面顶部触发一个可关闭的警告横幅，与现有的（更严重的）"推送失败"横幅相区分。横幅显示"配置尚未应用——交付已推迟，将自动重试。"，并链接到任务页面查看原因，这样仅仅是在等待交付的更改就不会显得像出了故障。

### 实例：最近一次重载错误

**实例**页面有一个 **Last reload error** 列，默认可见，当实例最近一次重载被接受时为空。它显示实例拒绝重载时的回答。每条消息在 8192 个字符处截断，所有实例的已存储状态在 65000 字节处截断，因此一个带有巨大拒绝信息的实例不会遮蔽其他实例。

### NGINX 故障转移横幅

当某个实例拒绝了其配置、NGINX 回退到上一份配置（故障转移）时，Web 界面会显示一个横幅。该横幅**按实例**跟踪：被拒绝的重载会触发它，无论重载来自 worker 的缓存推送、API 还是 Web 界面；同一实例被接受的重载会清除它。繁忙或不可达的实例不会改变它，因此永远不会被报告为故障转移。横幅为每个实例列出一个区块，并保留 NGINX 的换行。旧版本触发的横幅会保留其文本，直到整个集群有一次重载成功。

### 个人资料偏好设置

**个人资料**页面有一张 **Preferences** 卡片，包含主题、**Code editors and logs**（Auto 跟随页面主题，也可强制 Light 或 Dark）、语言以及 **Countries**（在每个表格以及威胁地图和主要攻击源视图中，将国家显示为旗帜或 ISO 代码；默认是旗帜）。这些设置按用户存储。只读数据库会拒绝更改并给出说明。

**会话**选项卡列出每个会话及其操作系统和浏览器。**Revoke** 会在您重新输入密码后结束另一个会话（不能用这种方式撤销当前会话；**注销其他会话**仍会结束所有其他会话）。安全选项卡的恢复码以掩码显示，带有**显示**、**隐藏**、**复制**和**下载**，TOTP 设置密钥以每四个字符一组显示（认证器应用接受带空格的形式）。**Delete account** 显示为灰色：API 没有删除用户的路由。

### 证书、日志和其他列表

- **证书**把 **Plugin**（管理该证书的来源，悬停时有说明）与**颁发者**（证书颁发机构）分开。行操作被分组：最多两个按钮和一个 **⋯** 菜单，**Delete** 排在最后，当证书附加到服务时被禁用并给出原因。在社区版中，**New certificate** 菜单里的**安排 ACME 颁发**显示为灰色并带有 PRO 标签，其对话框无法提交。
- **服务**列表显示附加到每个服务的 **Upstream** 和 **Certificate**（有多个时显示为 `first +1`）；这些单元格会打开上游池和证书页面。
- **日志**保持最旧的行在前并跟随底部；**Oldest first / Newest first** 按钮会反转顺序并跟随顶部，该选择在浏览器标签页内保持有效。
- **Web 缓存**按类型和缓存状态筛选实例表。**耗时**显示每个请求花费的时间，并筛选运行（每个请求一次，或在启动时、按定时器或通过 API）。
- **工作流**：在规则编辑器的列表视图中，页面较宽时，选中某条规则会在卡片旁边的侧面板中打开其 If/Then 编辑器（再次选中或按 `Escape` 关闭）。页面较窄时，卡片会像以前一样内联展开。
- **首页**：地图的 **Details** 表按国家列出旗帜（或代码）、数量和占比。

## 引导式演示

新安装会通过顶部栏的火箭图标打开一个**入门指引**抽屉。它列出剩余待办事项，逐项自动勾选，并在全部完成后消失——或者在你关闭它时立即消失。

系统不会记录你*看过*什么：每次打开抽屉时，每个条目都会根据当前运行的配置重新计算。通过 API 或 Docker 标签注册一个服务后，下次查看时对应条目已被勾选。反之，删除最后一个服务会让该条目重新出现。

你看到的内容取决于你的角色：

| 角色 | 引导指引提供的内容 |
| --- | --- |
| Admin | 安装、首个服务、HTTPS、首次拦截的请求、MFA，以及可选的 workflow 和 PRO 条目 |
| Writer | 与上相同，但没有仅限 admin 的 PRO 条目 |
| Reader | 提供导览而非任务：dashboard、reports、bans 和 logs 在哪里，以及如何解读它们 |

Reader 首次访问这四个页面时会各获得一条简短提示；点击**知道了**确认即可勾选对应条目。任何指向界面某处的条目还带有**带我去看看**按钮，会在导航中高亮该处。

可选条目——安全 workflow、PRO——从不影响进度计数：Community 版安装无需它们也能达到"全部完成"。

!!! info "不小心关闭了？"
    **个人资料 → 引导式演示 → 重新开始引导** 可以重新打开抽屉。在只读数据库上该按钮被禁用，因为无法保存任何内容。

## 升级后的新变化

升级后，你打开的第一个页面会显示你上次使用的版本与当前运行版本之间的变化摘要。它基于镜像内附带的 `CHANGELOG.md` 生成——不会从互联网获取任何内容，因此隔离网络（air-gapped）安装显示的摘要与联网安装相同。

该摘要按用户和版本区分：关闭它只会将该版本标记为你的账户已读。所有内容始终可在 **/whats-new** 查看，点击侧边栏底部的版本号即可访问——关闭摘要不会丢失任何内容。

有两个行为值得了解：

- **从未看过摘要的账户会被静默标记为已是最新。** 启用此功能不会用完整历史记录"欢迎"已有用户；你将从下一次升级开始看到摘要。
- **降级不显示任何内容。** 运行比记录版本更旧的构建时不显示摘要，而不是宣布当前运行的二进制文件并不包含的发布内容。

在只读数据库上无法保存任何内容，因此摘要会在下次登录时再次出现。

## 升级到 PRO {#upgrade-to-pro}

!!! tip "BunkerWeb PRO 免费试用"
    通过 [BunkerWeb 面板](https://panel.bunkerweb.io/store/bunkerweb-pro?language=chinese&utm_campaign=self&utm_source=doc)开始 BunkerWeb PRO 的 30 天免费试用：订购一个方案，然后在结账时保持选中 **Free 30 Days Trial** 作为付款方式（[分步指南](index.md#pro-version)）。

将 PRO 许可证粘贴到 UI 的 **PRO** 页面（或预先设置 `PRO_LICENSE_KEY` 供向导使用）。升级由 scheduler 在后台下载；应用后在 UI 中查看到期时间和服务上限。

<figure markdown>
  ![PRO upgrade](assets/img/ui-pro.png){ align=center, width="700" }
  <figcaption>PRO 许可证信息</figcaption>
</figure>

## 翻译（i18n） {#translations-i18n}

Web 界面支持多种语言，这得益于社区的贡献。翻译内容以按语言划分的 JSON 文件形式存储（例如 `en.json`、`fr.json` 等）。每种语言都会明确标注其来源（人工翻译或由 AI 生成）以及审核状态。

### 可用语言与贡献者

| 语言         | Locale | 创建者                         | 审核者                    |
| ------------ | ------ | ------------------------------ | ------------------------- |
| 阿拉伯语     | `ar`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |
| 孟加拉语     | `bn`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |
| 布列塔尼语   | `br`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |
| 德语         | `de`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |
| 英语         | `en`   | 人工（@TheophileDiot）         | 人工（@TheophileDiot）    |
| 西班牙语     | `es`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |
| 法语         | `fr`   | 人工（@TheophileDiot）         | 人工（@TheophileDiot）    |
| 印地语       | `hi`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |
| 意大利语     | `it`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |
| 韩语         | `ko`   | 人工（@rayshoo）               | 人工（@rayshoo）          |
| 波兰语       | `pl`   | 人工（@tomkolp，经由 Weblate） | 人工（@tomkolp）          |
| 葡萄牙语     | `pt`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |
| 俄语         | `ru`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |
| 土耳其语     | `tr`   | 人工（@wiseweb-works）         | 人工（@wiseweb-works）    |
| 中文（繁体） | `tw`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |
| 乌尔都语     | `ur`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |
| 中文（简体） | `zh`   | AI（Google:Gemini-2.5-pro）    | AI（Google:Gemini-3-pro） |

> 💡 部分翻译可能尚不完整。强烈建议对关键界面元素进行人工校对。

### 如何参与贡献

翻译贡献遵循 BunkerWeb 的标准贡献流程：

1. **创建或更新翻译文件**
   - 复制 `src/ui/app/static/locales/en.json`，并将其重命名为对应的语言代码（例如 `de.json`）。
   - **仅翻译值**，不要修改任何键名。

2. **注册语言**
   - 在 `src/ui/app/lang_config.py` 中添加或更新语言条目（语言代码、显示名称、国旗、英文名称）。
     该文件是支持语言的唯一权威来源。

3. **更新文档与来源说明**
   - `src/ui/app/static/locales/README.md` → 在来源表中添加新语言（创建者 / 审核者）。
   - `README.md` → 更新项目的总体文档，以反映新增的支持语言。
   - `docs/web-ui.md` → 更新 Web 界面文档（本翻译章节）。
   - `docs/*/web-ui.md` → 在对应语言的 Web 界面文档中同步更新相同的翻译章节。

4. **提交 Pull Request**
   - 明确说明翻译是人工完成还是使用了 AI 工具。
   - 对于较大的改动（新增语言或大规模更新），建议先创建一个 issue 进行讨论。

通过参与翻译工作，您将帮助 BunkerWeb 触达更广泛的国际用户群体。
