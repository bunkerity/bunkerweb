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
    - 依赖：共享 BunkerWeb 数据库并通过 API 进行重载、封禁或查询实例

## 安全清单

- 在内部网络通过 BunkerWeb 暴露 UI；选择难猜的 `REVERSE_PROXY_URL` 并限制来源 IP。
- 设置强 `ADMIN_USERNAME` / `ADMIN_PASSWORD`；仅在需要时开启 `OVERRIDE_ADMIN_CREDS=yes` 来重置。
- 为管理员启用 TOTP 并妥善保存恢复码。加密密钥会在首次启动时生成，因此只有在无法持久化 UI 卷时才需要设置 `TOTP_ENCRYPTION_KEYS`。
- 使用 TLS（在 BunkerWeb 终止或 `UI_SSL_ENABLED=yes` 并提供证书/密钥路径）；将 `UI_FORWARDED_ALLOW_IPS` 设为可信代理。
- 持久化秘密：容器中请挂载卷到 `/data`（镜像里 `/var/lib/bunkerweb` 是指向 `/data/lib` 的软链接），以保留 `FLASK_SECRET`、Biscuit 密钥与 TOTP 加密密钥。没有该卷时，重建 UI 容器会清除所有 2FA 绑定。
- 保持 `CHECK_PRIVATE_IP=yes`（默认）以绑定会话到客户端 IP；若无长期会话需求，将 `ALWAYS_REMEMBER` 维持为 `no`。
- 确保 `/var/log/bunkerweb` 对 UID/GID 101（或 rootless 映射 UID）可读，便于 UI 读取日志。

## 运行方式

UI 需要可访问的 scheduler /（BunkerWeb）API / redis / 数据库。

=== "快速开始（向导）"

    使用已发布镜像与[快速入门](quickstart-guide.md#__tabbed_1_3)的布局启动栈，然后在浏览器完成向导。

    访问 scheduler 主机名（如 `https://www.example.com/changeme`），运行 `/setup` 向导以配置 UI、scheduler 与实例。

    在创建管理员之前，任何能访问 `/setup` 的人都可以创建该账户：请参阅[如何保护设置向导](quickstart-guide.md#protect-the-setup-wizard)。

=== "高级（预设环境变量）"

    预置凭据和网络以跳过向导；下面是带 syslog sidecar 的 Compose 示例：

    ```yaml
    x-service-env: &service-env
      # 使用锚点复用环境变量，避免重复
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # 请为数据库设置更强的密码
      LOG_TYPES: "stderr syslog" # 配套组件的服务日志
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
          # 保护 API 访问时可选的 API 令牌
          API_TOKEN: "" # 请确保与 scheduler 中设置的一致
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *service-env
          BUNKERWEB_INSTANCES: "bunkerweb" # 请确保设置正确的实例名称
          SERVER_NAME: "www.example.com"
          MULTISITE: "yes"
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
          # 保护 API 访问时可选的 API 令牌
          API_TOKEN: "" # 请确保与 bunkerweb 服务中设置的一致
          ACCESS_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb_access"
          ERROR_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb"
          DISABLE_DEFAULT_SERVER: "yes"
          www.example.com_USE_TEMPLATE: "ui"
          www.example.com_USE_REVERSE_PROXY: "yes"
          www.example.com_REVERSE_PROXY_URL: "/changeme" # 改成难以猜测的 URI
          www.example.com_REVERSE_PROXY_HOST: "http://bw-ui:7000"
        volumes:
          - bw-storage:/data # 用于持久化缓存以及备份等其他数据
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.6.21-rc1
        environment:
          <<: *service-env
          ADMIN_USERNAME: "admin"
          ADMIN_PASSWORD: "Str0ng&P@ss!" # 请为管理员用户设置更强的密码
          # TOTP_ENCRYPTION_KEYS: "changeme" # 可选：未设置时会在 bw-ui-data 卷中生成；密钥长度为 43 个字符
          UI_FORWARDED_ALLOW_IPS: "10.20.30.0/24"
        volumes:
          - bw-logs:/var/log/bunkerweb # 用于存储日志的卷
          - bw-ui-data:/data # 用于持久化 Web UI 的密钥（Flask secret、TOTP 加密密钥、Biscuit 密钥）
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-db:
        image: mariadb:11
        # 设置最大允许数据包大小，避免大查询出现问题
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # 请为数据库设置更强的密码
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      bw-syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # 绑定低位端口
          - NET_BROADCAST  # 发送广播
          - NET_RAW  # 使用原始套接字
          - DAC_READ_SEARCH  # 绕过权限读取文件
          - DAC_OVERRIDE  # 覆盖文件权限
          - CHOWN  # 更改所有者
          - SYSLOG  # 写入系统日志
        volumes:
          - bw-logs:/var/log/bunkerweb # 用于存储日志的卷
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # syslog-ng 配置文件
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
- 秘密与状态：`/var/lib/bunkerweb` 保存 `FLASK_SECRET`、Biscuit 密钥和 TOTP 加密密钥。容器中该路径是指向 `/data/lib` 的软链接，因此请挂载卷到 `/data`；Linux 由包脚本创建管理。
- 日志：`/var/log/bunkerweb` 需对 UID/GID 101（或 rootless 映射 UID）可读。包会创建路径；容器需挂载权限正确的卷。
- 向导行为：Linux easy-install 自动启动 UI 和向导；Docker 需通过反代 URL 访问向导，除非预置环境变量。

## 认证与会话

- 管理员账户：通过向导或 `ADMIN_USERNAME` / `ADMIN_PASSWORD` 创建。密码必须包含大小写字母、数字和特殊字符。`OVERRIDE_ADMIN_CREDS=yes` 会在已有账户时强制重置。
- 密码长度限制：bcrypt 只使用秘密的前 **72 字节**，因此所有设置密码的位置（设置向导、个人资料页面、`ADMIN_PASSWORD` / `API_PASSWORD`）都会将密码限制为 72 字节。更长的值会被拒绝，并给出明确的错误或日志，而不是静默截断。请注意，非 ASCII 字符（重音字符、emoji）每个都会占用多个字节；由这些字符组成的“72 字符”口令可能超过该限制。预哈希的 bcrypt 值不受影响（哈希本身已经编码了该限制）。
- 角色：`admin`、`writer`、`reader` 会自动创建；账户存储在数据库。开源界面只按读和写授权，因此 `admin` 与 `writer` 拥有相同能力，`reader` 是唯一受限的角色。`reader` 在设置页面和服务导出中看到的是 `[REDACTED]`，而不是机密设置的值。更细粒度的区分，包括限制谁可以管理用户和安全设置，需要 PRO 插件 `user_manager`，详见[高级用法](advanced.md#user-manager-pro)文档。
- 秘密：`FLASK_SECRET` 存于 `/var/lib/bunkerweb/.flask_secret`；Biscuit 密钥位于同目录。与 API 相同，环境变量提供的 `BISCUIT_PUBLIC_KEY` / `BISCUIT_PRIVATE_KEY` 密钥对会替换密钥文件，同时设置两者即可轮换密钥。只设置其中一个，或两个密钥不匹配，启动会因错误而中止。两者都未设置时，继续使用现有密钥文件。
- 2FA：TOTP 秘钥加密后存放在数据库，解密用的密钥保存在 `/var/lib/bunkerweb/.totp_encryption_keys.json`。UI 会在首次启动时生成它们，只要该文件被持久化就无需额外配置。若要提供自己的密钥，可设置 `TOTP_ENCRYPTION_KEYS`（空格分隔或 JSON 映射）；此时每个密钥必须正好 **43 个字符**，其他长度会被丢弃并记录 `Invalid TOTP secret for key` 警告，然后用随机密钥替代。生成密钥：

    ```bash
    python3 -c "from passlib import totp; print(totp.generate_secret())"
    ```

    恢复码在 UI 中仅显示一次；若丢失加密密钥，已存的 TOTP 秘钥将无法读取（恢复访问的方法见下方警告）。
- 会话：默认空闲时长 12 小时（`SESSION_LIFETIME_HOURS`），每次请求刷新。`SESSION_ABSOLUTE_HOURS`（默认 `168` = 7 天）设定绝对上限——无论是否活跃，超过即强制登出。可选的会话 ID 轮换（`SESSION_ROLLING_HOURS`，默认 `0` = 关闭）按该间隔重新生成会话 ID。会话绑定 IP 与 User-Agent；`CHECK_PRIVATE_IP=no` 仅对私网放宽 IP 检查。`ALWAYS_REMEMBER=yes` 始终启用持久 Cookie。
- 会话存储：当 `USE_REDIS=yes` 时会话存放在 Redis 中，否则存放在 `/var/lib/bunkerweb` 下的本地缓存中。Redis 停止响应，或因达到 `maxmemory` 而拒绝写入，都不再导致 Web UI 不可用：受影响的会话会转入该本地缓存；该缓存先于 Redis 读取，因此从未写入 Redis 的修改或删除不会被 Redis 仍持有的旧副本遮蔽，并会在 Redis 恢复响应后回写到 Redis。停机期间的登出或会话 ID 轮换也不会被恢复过程撤销，即使 Redis 停机时无法读取该会话本身。每次吊销都会同时写入两个存储，因此在两种情况下都持续生效。逐出不在覆盖范围内，因为 Redis 会报告成功，只是不再持有该键，所以请按你要保留的键来设置 `maxmemory`。当 Redis 拒绝一次更新时，该会话转入本地存储，并立即删除 Redis 中仍持有的副本，使该修改不会被旧版本遮蔽，也使 2FA 这类多步流程不会停留在此前状态上循环。该本地缓存按主机隔离，这在运行多个 Web UI 副本时很重要：其他副本在该副本把已转入其本地缓存的会话回写到 Redis 之前将看不到该会话，Redis 不可用期间发出的吊销仅由发出它的副本执行，而已经从自身本地缓存提供某个会话的副本，在另一个副本通过 Redis 删除该会话后，仍可能继续提供它长达 `SESSION_LIFETIME_HOURS`。`UI_USE_REDIS=no` 只让 Web UI 停用 Redis，而全局的 `USE_REDIS` 还会停止在各实例之间共享封禁与报告。
- Redis TLS：UI 像 WAF 一样读取全局设置 `REDIS_SSL` 和 `REDIS_SSL_VERIFY`，用于它所有的 Redis TLS 连接。`REDIS_SSL_VERIFY` 默认为 `no`。若要验证位于私有 CA 之后的 Redis 或 Sentinel，请设置 `REDIS_SSL_VERIFY=yes`，并让 UI 信任签发该证书的 CA。
- 登录限流：失败的登录（密码、TOTP 验证码或恢复码错误）按客户端 IP 和用户名在数据库中计数，因此所有 worker 和 UI 副本共享同一个计数。在 `LOGIN_WINDOW_MINUTES` 分钟（默认 `15`）内失败 `LOGIN_MAX_ATTEMPTS` 次（默认 `5`），该 IP 或该用户名会被锁定，直到最后一次失败后的 `LOGIN_LOCKOUT_MINUTES` 分钟（默认 `15`）。被锁定的尝试会收到 `429`，附带通用的凭据无效提示和等待时间，且不会校验密码。完整登录成功后会清除该用户名的计数。不存在的用户名也会计数，因此锁定不会泄露账户是否存在；代价是任何人都可以通过对已知用户名反复失败来锁定它。客户端 IP 是通过 `PROXY_NUMBERS` 从 `X-Forwarded-*` 解析出的 IP：如果用户直接访问 UI、前面没有代理，请设置 `PROXY_NUMBERS=0`，否则客户端可以伪造自己的 IP，只有按用户名的限制仍然有效。`LOGIN_THROTTLE=no` 可关闭限流。数据库为只读时无法记录失败，因此不会产生新的锁定。
- 若多级代理附加 `X-Forwarded-*`，请设置 `PROXY_NUMBERS`。

!!! warning "重建容器后 2FA 消失"
    TOTP 秘钥以加密形式存放在数据库，而解密它们的密钥存放在**磁盘上**，不在数据库里。每次启动时 UI 按顺序取第一个可用来源：`/var/lib/bunkerweb/.totp_encryption_keys.json`，然后是 `TOTP_ENCRYPTION_KEYS`（别名 `TOTP_SECRETS`）。若两者都未设置，它会生成一组全新的随机密钥：已存储的秘钥再也无法解密，管理员的绑定会从数据库中删除，所有用户都必须重新绑定。

    重启容器不会有问题。真正丢失密钥的是丢失容器文件系统：先 `docker compose down` 再 `up`、修改镜像或环境变量后重建、`docker rm`，或新建 Pod。在 `bw-ui` 容器上挂载持久卷到 `/data` 即可，本页所有示例都这么做：密钥在首次启动时生成并保存在 `/data/lib`，因此 `TOTP_ENCRYPTION_KEYS` 是可选的。

    仅当该卷无法持久化，或你想自行控制轮换时，才需要设置该变量。此时注意长度：像 `changeme` 这样的占位值**不是**有效密钥——密钥为 43 个字符，与 `passlib` 的 `generate_secret()` 生成的一致。无效值会被丢弃并替换为随机密钥；与未设置该变量不同，它不会删除管理员绑定，但已存储的秘钥仍无法读取，TOTP 验证码会被拒绝，直到原来的密钥恢复。若还有原密钥，请恢复它们。否则，用恢复码登录。在个人资料中，用当前密码刷新恢复码（不需要验证码），再用密码和一个新恢复码关闭双因素认证，然后重新绑定。只有在既无法恢复密钥、也无法登录时，才需要[手动重置](troubleshooting.md#web-ui)。可以用 JSON 映射做轮换：把旧密钥与新密钥一起保留，已有绑定仍然有效。

!!! tip "预哈希管理员密码"
    `ADMIN_PASSWORD` 接受 **bcrypt 哈希**（`$2a$`/`$2b$`/`$2y$`）并按原样存储，明文不再留在环境文件或密钥中。跳过强度策略（源密码由你负责）；成本因子低于 `10` 会被拒绝，`10`–`11` 会记录警告（推荐 `12`+）。仅限环境创建和 `OVERRIDE_ADMIN_CREDS`；向导和个人资料页面仍需明文。

    生成哈希：

    ```bash
    python3 -c "import bcrypt; print(bcrypt.hashpw(b'Str0ng&P@ss!', bcrypt.gensalt(rounds=13)).decode())"
    ```

!!! warning "错误的哈希会将你锁定"
    仅在知道哈希对应的明文时才使用。首次创建时使用有效但错误的哈希不可逆，重启也无法修复；需用不同的 `ADMIN_PASSWORD` 配合 `OVERRIDE_ADMIN_CREDS=yes` 恢复。

## 配置来源与优先级

1. 环境变量（含 Docker/Compose `environment:`）
2. `/run/secrets/<VAR>` 中的秘密（Docker）
3. `/etc/bunkerweb/ui.env`（Linux 包）
4. 内置默认值

## RAW 编辑器中的草稿

服务或全局设置的 RAW 编辑器可以将某个设置保留为**草稿**：值会被保存但不会生效，实际生效的值仍然是继承的（全局）值或默认值。将光标放在 `KEY=value` 行的开头，按 `#` 切换草稿状态，或在草稿行上按 `Backspace` 将其激活，然后保存。草稿行会高亮显示，并在多次保存之间保留其值，因此可以先准备好修改，稍后通过一次保存激活。无法在 UI 中编辑的设置（由 autoconf 管理，或不可覆盖的插件默认值）不能更改草稿状态。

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

| 设置                                        | 描述                                                                              | 可接受值                                               | 默认值         |
| ------------------------------------------- | --------------------------------------------------------------------------------- | ------------------------------------------------------ | -------------- |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD`          | 初始化管理员账户（执行密码策略；`ADMIN_PASSWORD` 也接受 bcrypt 哈希，按原样存储） | 字符串 / bcrypt 哈希                                   | 未设           |
| `OVERRIDE_ADMIN_CREDS`                      | 强制用环境变量更新管理员凭据                                                      | `yes` 或 `no`                                          | `no`           |
| `FLASK_SECRET`                              | 会话签名密钥（存于 `/var/lib/bunkerweb/.flask_secret`）                           | 十六进制/Base64/不透明字符串                           | 自动生成       |
| `TOTP_ENCRYPTION_KEYS` (`TOTP_SECRETS`)     | TOTP 秘钥加密键（空格或 JSON）                                                    | 字符串 / JSON                                          | 缺失时自动生成 |
| `BISCUIT_PUBLIC_KEY`, `BISCUIT_PRIVATE_KEY` | 可选的 Biscuit 密钥对，用于 UI token；两者都设置时会替换密钥文件                  | 同一密钥对的 `ed25519-private/…` 与 `ed25519/…` 字符串 | 自动生成并存储 |
| `SESSION_LIFETIME_HOURS`                    | 会话空闲时长（滑动 TTL，每次请求刷新）                                            | 数值（小时）                                           | `12`           |
| `SESSION_ABSOLUTE_HOURS`                    | 与活动无关的绝对会话上限                                                          | 数值（小时）                                           | `168`          |
| `SESSION_ROLLING_HOURS`                     | 会话 ID 轮换间隔（`0` 关闭轮换）                                                  | 数值（小时）                                           | `0`            |
| `ALWAYS_REMEMBER`                           | 总是启用 “remember me”                                                            | `yes` 或 `no`                                          | `no`           |
| `CHECK_PRIVATE_IP`                          | 绑定会话到 IP（`no` 时放宽私网变更）                                              | `yes` 或 `no`                                          | `yes`          |
| `PROXY_NUMBERS`                             | 信任的 `X-Forwarded-*` 代理层数                                                   | 整数                                                   | `1`            |
| `LOGIN_THROTTLE`                            | 统计失败的登录，并锁定失败过多的 IP 或用户名                                      | `yes` 或 `no`                                          | `yes`          |
| `LOGIN_MAX_ATTEMPTS`                        | 窗口内触发锁定 IP 或用户名的失败次数                                              | 整数                                                   | `5`            |
| `LOGIN_WINDOW_MINUTES`                      | 统计失败次数的时间窗口                                                            | 整数（分钟）                                           | `15`           |
| `LOGIN_LOCKOUT_MINUTES`                     | 锁定时长，从最后一次失败起算                                                      | 整数（分钟）                                           | `15`           |
| `UI_USE_REDIS`                              | 仅让 Web UI 停用 Redis，不改动全局 `USE_REDIS`                                    | `yes` 或 `no`                                          | `yes`          |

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
| `MAX_REQUESTS`                  | Worker 回收前的请求数（Gunicorn，防止内存膨胀） | 整数                                    | `200`                                                 |
| `UI_MAX_REQUESTS`               | 同上，仅用于 Web UI（优先于 `MAX_REQUESTS`）    | 整数                                    | `200`                                                 |
| `UI_LIMIT_REQUEST_FIELD_SIZE` | 单个 HTTP 请求头字段的最大字节数（Gunicorn 解析器） | 整数 | `32768` |
| `ENABLE_HEALTHCHECK`            | 暴露 `GET /healthcheck`                         | `yes` 或 `no`                           | `no`                                                  |
| `FORWARDED_ALLOW_IPS`           | 代理允许列表的别名                              | IP/CIDR                                 | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `PROXY_ALLOW_IPS`               | PROXY 允许列表的别名                            | IP/CIDR                                 | `FORWARDED_ALLOW_IPS`                                 |
| `DISABLE_CONFIGURATION_TESTING` | 应用配置时跳过测试 reload                       | `yes` 或 `no`                           | `no`                                                  |
| `IGNORE_REGEX_CHECK`            | 跳过设置的正则校验                              | `yes` 或 `no`                           | `no`                                                  |
| `MAX_CONTENT_LENGTH`            | 最大上传大小（Flask `MAX_CONTENT_LENGTH`）      | 带单位的大小（`50M`、`1G`、`52428800`） | `50MB`                                                |

## 日志访问

UI 从 `/var/log/bunkerweb` 读取 NGINX/服务日志。通过 syslog 守护或卷填充该目录：

- 容器 UID/GID 为 101。宿主上设置权限：`chown root:101 bw-logs && chmod 770 bw-logs`（rootless 需调整）。
- 使用 `ACCESS_LOG` / `ERROR_LOG` 将 BunkerWeb 访问/错误日志发送到 syslog sidecar；组件日志用 `LOG_TYPES=syslog`。

写入按程序分文件的 `syslog-ng.conf` 示例：

```conf
@version: 4.10

# 用于接收 Docker 容器日志的源配置
source s_net {
  udp(
    ip("0.0.0.0")
  );
};

# 用于格式化日志消息的模板
template t_imp {
  template("$MSG\n");
  template_escape(no);
};

# 将日志写入动态命名文件的目标配置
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

# 将日志导向动态命名文件的日志路径
log {
  source(s_net);
  destination(d_dyna_file);
};
```

## 功能

- 请求、封禁、缓存和任务的仪表板；重启/重载实例。
- 创建/更新/删除服务和全局设置，并按插件模式校验。
- 上传和管理自定义配置（NGINX/ModSecurity）与插件（外部或 PRO）。
- 搜索报表、检查缓存制品。从 1.6.19 起，仅超级管理员可以查看、实时跟踪或下载日志。
- 管理 UI 用户、角色、会话及 TOTP（含恢复码）。
- 升级到 BunkerWeb PRO 并在专页查看许可证状态。

## 升级到 PRO {#upgrade-to-pro}

!!! tip "BunkerWeb PRO 免费试用"
    通过 [BunkerWeb 面板](https://panel.bunkerweb.io/store/bunkerweb-pro?language=chinese&utm_campaign=self&utm_source=doc)开始 BunkerWeb PRO 的 30 天免费试用：订购一个方案，然后在结账时保持选中 **Free 30 Days Trial** 作为付款方式（[分步指南](index.md#pro-version)）。

将 PRO 许可证粘贴到 UI 的 **PRO** 页面（或预先设置 `PRO_LICENSE_KEY` 供向导使用）。升级由 scheduler 在后台下载；应用后在 UI 中查看到期时间和服务上限。

<figure markdown>
  ![PRO upgrade](assets/img/ui-pro.png){ align=center, width="700" }
  <figcaption>PRO 许可证信息</figcaption>
</figure>

## 翻译（i18n）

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
