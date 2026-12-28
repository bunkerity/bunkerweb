# API

## API 角色

BunkerWeb API 是用于管理实例、服务、封禁、插件、任务和自定义配置的控制平面。它运行在 Gunicorn 后的 FastAPI 上，应放在可信的内部网络。交互式文档位于 `/docs`（或 `<API_ROOT_PATH>/docs`），OpenAPI 模型在 `/openapi.json`。

!!! warning "保持私有"
    不要将 API 直接暴露到公网。置于内网，限制来源 IP，并要求认证。

!!! info "快速要点"
    - 健康检查：`GET /ping` 和 `GET /health`
    - 根路径：反向代理挂载子路径时设置 `API_ROOT_PATH`，确保 docs 和 OpenAPI 链接可用
    - 认证必需：Biscuit token、管理员 Basic 或 override Bearer token
    - IP 白名单默认是 RFC1918 范围（`API_WHITELIST_IPS`）；仅在上游已控制访问时禁用
    - 可选的 `Host` 头白名单（`API_ALLOWED_HOSTS`），默认关闭
    - 速率限制默认开启；`/auth` 始终有自己的限制

## 安全清单

- 网络：保持内部流量；绑定到回环或内网接口，并用 `API_WHITELIST_IPS` 限制来源 IP（默认启用）。
- 认证到位：设置 `API_TOKEN`（调度器、worker、autoconf 和 UI 使用它进行认证），并设置 `API_USERNAME`/`API_PASSWORD`（管理员），需要时用 `API_ACL_BOOTSTRAP_FILE` 添加更多用户/ACL。
- ACL 范围：config、service、plugin 和 global settings 的**写**权限等同于管理员（其内容会原样渲染进 NGINX/Lua 配置，即代码执行）：只授予完全可信的用户。`instances_create` 和 `instances_update` 也一样，只是路径不同：对已注册实例的每次调用都会带上 `API_TOKEN` 管理员覆盖令牌，且 scheduler 会把生成的配置和缓存（含 TLS 私钥）推送到每个已注册实例。参见“权限与 ACL”一节。
- 隐藏路径：反向代理时选择不易猜到的 `API_ROOT_PATH`，并在代理上同步。
- 速率限制：保持启用，除非其他层有同等限制；`/auth` 始终限速。
- Host 头：如果 API 只能通过已知名称访问，请在 `API_ALLOWED_HOSTS` 中列出这些名称，使携带其他 `Host` 的请求在认证之前就被拒绝。参见“Host 头白名单”一节。
- TLS：在代理终止，或设置 `API_SSL_ENABLED=yes` 并提供证书/密钥路径。

## 运行方式

选择适合你环境的方式。

=== "Docker"

    最小化的 Compose 风格，API 在 BunkerWeb 后面。使用前调整版本和密码。

    ```yaml
    x-bw-env: &bw-env
      # 使用锚点避免在多个服务重复相同配置
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # 设置正确的 IP 范围以便调度器把配置推到实例（内部 BunkerWeb API）
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      API_URL: "http://bw-api:8888"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # 请使用更强的数据库密码

    services:
      bunkerweb:
        # 调度器识别实例的名称
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # 支持 QUIC / HTTP3
        environment:
          <<: *bw-env # 复用锚点避免重复
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # 确保填写正确的实例名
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
          - bw-storage:/data # 持久化缓存和备份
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
          FORWARDED_ALLOW_IPS: "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16" # 小心使用：仅在 reverse proxy 为唯一入口时开启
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
        # noeviction 和 appendonly：broker 淘汰数据或重启时不得丢失排队中的任务。
        command: ["valkey-server", "--save", "", "--appendonly", "yes", "--maxmemory", "256mb", "--maxmemory-policy", "noeviction"]
        volumes:
          - bw-jobs-broker-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-db:
        image: mariadb:11
        # 提高 max allowed packet 以避免大查询问题
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # 请设置更强的 DB 密码
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      redis: # Redis 用于持久化报告/封禁/统计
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
            - subnet: 10.20.30.0/24 # 设置正确的 IP 范围以便调度器把配置推到实例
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

    DEB/RPM 包含 `bunkerweb-api.service`，通过 `/usr/share/bunkerweb/scripts/bunkerweb-api.sh` 管理。

    - 启用/启动：`sudo systemctl enable --now bunkerweb-api.service`
    - 重载：`sudo systemctl reload bunkerweb-api.service`
    - 日志：journal 加 `/var/log/bunkerweb/api.log`
    - 默认监听：`127.0.0.1:8888`，`API_WHITELIST_IPS=127.0.0.1`
    - 配置文件：`/etc/bunkerweb/api.env`（首次启动生成带注释默认值）和 `/etc/bunkerweb/api.yml`
    - 环境来源：`api.env`、`variables.env`、`/run/secrets/<VAR>`，随后导出到 Gunicorn 进程

    编辑 `/etc/bunkerweb/api.env` 设置 `API_USERNAME`/`API_PASSWORD`、白名单、TLS、速率限制或 `API_ROOT_PATH`，然后 `systemctl restart bunkerweb-api`。

## 认证与授权

- `/auth` 签发 Biscuit token。凭据可来自 Basic auth、表单字段、JSON body，或 Bearer 头等于 `API_TOKEN`（管理员 override）。
- 管理员也可直接用 HTTP Basic 调用受保护路由（无需 Biscuit）。每个携带 Basic 凭据的请求都会计入 `API_RATE_LIMIT_AUTH`（参见[速率限制](#rate-limiting)），因此需要调用多个路由的脚本应先调用一次 `POST /auth`，再发送该 token。
- `POST /auth` 的响应带有 `Cache-Control: no-store` 和 `Pragma: no-cache`，因此浏览器、代理和缓存都不会保留该 token。
- Bearer 与 `API_TOKEN` 匹配则拥有完全/管理员访问，否则 Biscuit guard 执行 ACL。当 `API_TOKEN` 短于 16 个字符时，API 在启动时会记录一条警告；不会拒绝任何内容，但请使用较长的随机值。
- Biscuit 负载包含用户、时间、客户端 IP、主机、版本、粗粒度 `role("api_user", ["read", "write"])`，以及 `admin(true)` 或精细 `api_perm(resource_type, resource_id|*, permission)`。
- TTL 为 `API_BISCUIT_TTL_SECONDS`（0/off 关闭过期）。密钥存放在 `/var/lib/bunkerweb/.api_biscuit_private_key` 与 `.api_biscuit_public_key`，除非通过 `BISCUIT_PRIVATE_KEY`/`BISCUIT_PUBLIC_KEY` 提供。
- 轮换密钥：同时设置 `BISCUIT_PRIVATE_KEY` 和 `BISCUIT_PUBLIC_KEY`（同一密钥对的 `ed25519-private/…` 与 `ed25519/…` 字符串）并重启 API：它们会替换密钥文件，之后用旧密钥签发的所有 token 都会被拒绝并返回 `401`。只设置其中一个，或两个密钥不匹配，启动会终止并在日志中报错。两者都未设置时，继续使用现有的密钥文件。
- 只有当数据库里至少存在一个 API 用户时，Auth 端点才会暴露。

!!! tip "Auth 快速开始"
    1. 设置 `API_USERNAME` 和 `API_PASSWORD`（如需重新播种则加 `OVERRIDE_API_CREDS=yes`）。
    2. 以 Basic 调用 `POST /auth`；从响应中读取 `.token`。
    3. 后续调用使用 `Authorization: Bearer <token>`。

## 权限与 ACL

- 粗粒度角色：GET/HEAD/OPTIONS 需要 `read`；写操作需要 `write`。
- 当路由声明权限时启用精细 ACL；`admin(true)` 可跳过检查。
- 资源类型：`instances`、`global_config`、`services`、`configs`、`plugins`、`cache`、`bans`、`jobs`。
- 权限名称：
  - `instances_*`: `instances_read`, `instances_update`, `instances_delete`, `instances_create`, `instances_execute`
  - `global_config_*`: `global_config_read`, `global_config_update`
  - `services`: `service_read`, `service_create`, `service_update`, `service_delete`, `service_convert`, `service_export`
  - `configs`: `configs_read`, `config_read`, `config_create`, `config_update`, `config_delete`
  - `plugins`: `plugin_read`, `plugin_create`, `plugin_delete`
  - `cache`: `cache_read`, `cache_delete`
  - `bans`: `ban_read`, `ban_update`, `ban_delete`, `ban_created`，另加用于 `/crowdsec` 路由的 `crowdsec_read` 和 `crowdsec_delete`（可用连接的 id 作为 `resource_id`，把授权限制到单个 CrowdSec 连接）
  - `jobs`: `job_read`, `job_run`
- `resource_id` 通常是第二个路径段（如 `/services/{id}`）；"*" 表示全局访问。
- 更改资源所在位置时，还需要拥有目标位置的权限。带有不同 `service` 的 `PATCH /configs/{service}/{type}/{name}`（以及 `.../upload`）除了源服务外，还需要目标服务上的 `config_update`；请求体不带 `service` 时，配置保留在当前服务中。附加或分离重定向、上游池、证书或工作流，以及在创建它们时指定目标服务（`service_ids`、`services`），除了资源本身的权限外，还需要每个目标服务上的 `service_update`。没有该权限的调用方会收到 `403`。
- 通过 `API_ACL_BOOTSTRAP_FILE` 或挂载的 `/var/lib/bunkerweb/api_acl_bootstrap.json` 启动非管理员用户和权限。每个用户可使用明文 `password` 或预先哈希的 `password_hash`/`password_bcrypt`（参见下面的提示）。
- 该文件列出要添加的授权，与通过 API 授予的授权并存；它不是完整的期望状态。每次启动时，设为 `true` 的权限会被授予，设为 `false` 的权限（`"config_update": false`，列表形式为 `"granted": false`）会被撤销。只有 JSON 的 `true` 才授予，只有 JSON 的 `false` 才撤销：任何其他值（`0`、`null`、`"false"`、`"no"`、`1`、`"true"`）都会被忽略，并在 API 日志中给出警告。文件未提及的权限保持不变。
- `false` 只移除它所指明的授权：全局授权（`"*"`）仍然覆盖每个资源 ID，限定到某个 ID 的授权在全局授权被撤销后仍然有效。要移除全部访问，请两者都撤销。
- 对已有管理员设置 `"admin": false` 会移除其管理员标志；缺少 `admin` 键不会改变任何内容，`"admin": true` 也绝不会提升已有用户。通过文件降级是单向的。要移交管理员角色，请把要降级的用户列在新管理员之前：文件仅在不存在管理员时才把新用户创建为管理员，否则创建为非管理员，安装将因此没有管理员。

!!! warning "撤销的权限和降级只对新 token 生效"
    撤销或降级之前签发的 token 会保留其权限（或 `admin(true)`），直到过期（`API_BISCUIT_TTL_SECONDS`）或 Biscuit 密钥被轮换。

!!! danger "这些写权限等同于管理员权限"
    授予以下任一权限都等同于授予完整的管理员访问权限。它们写入的内容 — 自定义配置、服务变量（例如 `REVERSE_PROXY_URL`）、上传的插件和全局设置 — 会**原样**写入在 BunkerWeb 工作进程和调度器上运行的原始 NGINX / OpenResty Lua 配置。因此，持有其中任一权限的令牌可以以 BunkerWeb 进程用户身份执行任意代码。实例写权限因另一原因等同于管理员权限：每次调用已注册实例时都会携带管理员覆盖令牌 `API_TOKEN`，调度器还会将生成的配置和缓存（包括 TLS 私钥）推送到数据库中的每个实例，因此注册单个端点即可收集全部内容：

    - `instances`: `instances_create`, `instances_update`
    - `configs`: `config_create`, `config_update`, `config_delete` (and `POST /configs/upload`)
    - `services`: `service_create`, `service_update`, `service_convert`
    - `plugins`: `plugin_create`
    - `global_config`: `global_config_update`

    请将这些权限完全按管理员权限对待：**绝不要将其授予您不会像信任管理员一样信任的对象。** 将读取权限范围（`*_read`、`service_export`、`cache_read`、…）保留给受限令牌或自动化令牌。向非管理员用户授予其中任一权限会在 API 日志中发出警告。

!!! tip "预先哈希的启动密码"
    通过 `password_hash`（或 `password_bcrypt`）将用户的明文 `password` 替换为 **bcrypt 哈希**，这样凭据就不会以明文形式留在文件中。该哈希必须是有效的 bcrypt 哈希（`$2a$`/`$2b$`/`$2y$`），且其成本因子至少为 `10`（建议 `12`+）。格式错误或强度过弱的哈希将**被忽略**：加载器会回退到该用户的明文 `password`（若存在）；否则，新用户会获得一个你无法得知的安全随机密码，而已存在的用户则保留其当前密码。明文 `password` 会进行强度校验（至少 8 个字符，包含大写、小写、数字和特殊字符）。管理员的 `API_PASSWORD` 环境变量仅接受明文——预先哈希仅适用于这些 ACL 用户。

    生成哈希：

    ```bash
    python3 -c "import bcrypt; print(bcrypt.hashpw(b'Str0ng&P@ss!', bcrypt.gensalt(rounds=13)).decode())"
    ```

    然后在启动文件中用它代替 `password`：

    ```json
    "password_hash": "$2b$13$replace-with-the-hash-printed-above"
    ```

??? example "最小 ACL 启动"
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

!!! warning "上面的示例授予了等同于管理员的权限范围"
    `config_update` 是可执行代码的权限，因此用户 `ci` 对配置写入拥有与管理员相同的能力 — 仅向完全信任的自动化程序发放此类令牌。对于只读集成，请删除 `config_update`，仅保留 `*_read` 权限范围。

## 按实例凭据与 TLS 指纹固定

每条实例记录都可以覆盖控制平面调用所使用的全局 `API_TOKEN`。可在 `POST /instances` 或 `PATCH /instances/{hostname}` 中设置 `credential`。API 使用共享 AES-256-GCM 密钥环保存该值，且绝不返回明文；`GET /instances` 只公开 `credential_set` 和 `credential_updated_at`。按实例凭据优先用于 API 扇出、Worker 操作、配置与缓存推送，以及写入该实例生成配置中的 `API_TOKEN`。在 PATCH 中发送空的 `credential` 可恢复使用全局 token。

自动化集成可以通过分组环境变量声明相同字段。每组以 `BUNKERWEB_INSTANCE_HOST` 开始，并使用 `BUNKERWEB_INSTANCE_API_TOKEN`、`BUNKERWEB_INSTANCE_LISTEN_HTTPS`、`BUNKERWEB_INSTANCE_HTTPS_PORT`、`BUNKERWEB_INSTANCE_SERVER_NAME`、`BUNKERWEB_INSTANCE_TLS_MODE` 和 `BUNKERWEB_INSTANCE_TLS_FINGERPRINT`。如需更多实例，请为同组所有键添加相同的数字后缀，例如 `_1` 和 `_2`。旧的 `BUNKERWEB_INSTANCES` 列表仍会让所有主机使用全局 API 设置。

TLS 信任也按实例存储：

- `tls_mode: "off"` 保留兼容行为。设置了 `listen_https: true` 的实例会使用 HTTPS，但不验证证书；TLS 连接错误后还会改用明文 HTTP 重试。
- `tls_mode: "pinned"` 会把叶证书与 `tls_fingerprint` 中的 SHA-256 摘要进行比对。允许冒号和大写十六进制，保存时会进行规范化。缺少指纹或指纹不匹配都会让调用失败，BunkerWeb 也绝不会把该实例降级到 HTTP。

!!! warning "指纹固定是唯一会验证的 TLS 模式"
    当前没有按实例 CA 验证模式。即使端点使用 HTTPS，`off` 也不会验证证书。HTTP 端点在 `pinned` 模式下没有证书可供检查，因此必须同时设置 `listen_https: true`。实例证书轮换时请更新已保存的指纹，否则控制平面对该实例的调用会失败。`POST` 和 `PATCH /instances` 对缺少 `listen_https: true` 的 `tls_mode: "pinned"` 返回 `422`。在环境变量中以这种组合声明的实例会以 HTTPS 保存，并在日志中记录该冲突。

### 注册：手动设置 `credential` 的替代方式 {#enrollment-an-alternative-to-setting-credential-by-hand}

通过 UI、API 或环境（`method="manual"`）注册的实例可使用注册代码。操作员调用 `POST /instances/{hostname}/enroll` 签发有时限的一次性代码，仅显示一次；可选 `ttl_seconds` 默认为 900 秒，上限为 3600 秒。实例在启动时自行调用 `POST /instances/enroll`，请求体为 `{hostname, code}`，兑换凭据。此时实例尚无凭据，因此这是该路由器唯一没有认证守卫的端点；保护来自代码的一次性使用、TTL、静态 SHA-512 哈希，以及共享限流器和 API IP 白名单。之后实例保存并只接受新签发的凭据，操作员不必看到或手动设置它。

`POST /instances/{hostname}/rotate` 和 `/revoke` 可轮换或撤销凭据；撤销状态由所有控制平面调用共用的连接入口检查。注册后若持久凭据文件丢失而注册标记仍在，实例会拒绝启动，不会回退到全局 `API_TOKEN`。完全没有数据卷地重建容器会同时丢失标记，因此不在此保护范围内。代码注册与显式 `credential` 独立，按实例部署方式选择即可。

## 速率限制 {#rate-limiting}

默认启用两个字符串：`API_RATE_LIMIT`（全局，默认 `100r/m`）和 `API_RATE_LIMIT_AUTH`（默认 `10r/m` 或 `off`）。支持 NGINX 风格（`3r/s`、`40r/m`、`200r/h`）或冗长格式（`100/minute`、`200 per 30 minutes`）。携带 HTTP Basic 凭据的请求在任何路由上也会计入 `API_RATE_LIMIT_AUTH`，每个客户端在所有路由间共用一个额度，并叠加在路由限制之上；显式规则不会解除它。每次调用都发送 Basic 凭据的脚本会受到 `10r/m` 而不是 `100r/m` 的限制：请提高 `API_RATE_LIMIT_AUTH`，或先调用一次 `POST /auth`，再把返回的 token 作为 `Bearer` 发送。通过以下方式配置：

- `API_RATE_LIMIT`, `API_RATE_LIMIT_AUTH`
- `API_RATE_LIMIT_ENABLED`, `API_RATE_LIMIT_HEADERS_ENABLED`
- `API_RATE_LIMIT_RULES`（CSV/JSON/YAML 字符串或文件路径）
- `API_RATE_LIMIT_STRATEGY`, `API_RATE_LIMIT_KEY`, `API_RATE_LIMIT_EXEMPT_IPS`
- 存储：内存或 Redis/Valkey（`USE_REDIS=yes` + `REDIS_*`，支持 Sentinel）。

使用管理员 `API_TOKEN` 认证的请求始终不受这些限制。该 token 本身已授予完整管理员权限。BunkerWeb 自身的 Web UI、Scheduler 和 Worker 都从同一网络使用它；按 IP 限流会把整个控制平面视为一个客户端。其他 Bearer token 仍像普通调用方一样受到限制。

限流策略（`limits` 提供）：

- `fixed-window`（默认）：桶在每个时间窗口边界重置；最省资源，适合粗粒度限制。
- `moving-window`：真实滑动窗口，使用精确时间戳；更平滑但对存储操作更重。
- `sliding-window-counter`：用前一窗口的加权计数平滑；比 moving 轻，比 fixed 更平滑。

更多细节与权衡：<https://limits.readthedocs.io/en/stable/strategies.html>

??? example "内联 CSV"
    ```
    API_RATE_LIMIT_RULES='POST /auth 10r/m, GET /instances* 200r/m, POST|PATCH /services* 40r/m'
    ```

??? example "YAML 文件"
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

## 配置来源与优先级

1. 环境变量（包含 Docker/Compose 的 `environment:`）
2. `/run/secrets/<VAR>` 下的 secrets（Docker）
3. `/etc/bunkerweb/api.yml` 的 YAML
4. `/etc/bunkerweb/api.env` 的 env 文件
5. 内置默认值

### 运行时与时区

| Setting | 描述                                                         | 接受的值                                 | 默认值                        |
| ------- | ------------------------------------------------------------ | ---------------------------------------- | ----------------------------- |
| `TZ`    | API 日志和基于时间的声明（如 Biscuit TTL、日志时间戳）的时区 | TZ 数据库名称（如 `UTC`、`Europe/Paris`) | unset（容器默认，通常为 UTC） |

将 docs 或 schema 的 URL 设为 `off|disabled|none|false|0` 可禁用它们。设置 `API_SSL_ENABLED=yes` 并提供 `API_SSL_CERTFILE`、`API_SSL_KEYFILE` 以在 API 终止 TLS。反向代理时，将 `API_FORWARDED_ALLOW_IPS` 设为代理 IP，使 Gunicorn 信任 `X-Forwarded-*` 头。

### 配置参考（高级）

#### 表面与文档

| Setting                                            | 描述                                                                    | 接受的值          | 默认值                             |
| -------------------------------------------------- | ----------------------------------------------------------------------- | ----------------- | ---------------------------------- |
| `API_DOCS_URL`, `API_REDOC_URL`, `API_OPENAPI_URL` | Swagger、ReDoc、OpenAPI 的路径；设为 `off/disabled/none/false/0` 可禁用 | 路径或 `off`      | `/docs`, `/redoc`, `/openapi.json` |
| `API_ROOT_PATH`                                    | 反向代理时的挂载前缀                                                    | 路径（如 `/api`） | 空                                 |
| `API_FORWARDED_ALLOW_IPS`                          | 可信的代理 IP（用于 `X-Forwarded-*`）                                   | 逗号分隔 IP/CIDR  | `127.0.0.1,::1`（包默认值）        |
| `API_PROXY_ALLOW_IPS`                              | 可信的 PROXY 协议代理 IP                                                | 逗号分隔 IP/CIDR  | `FORWARDED_ALLOW_IPS`              |

#### Auth、ACL、Biscuit

| Setting                                     | 描述                                   | 接受的值                                                     | 默认值           |
| ------------------------------------------- | -------------------------------------- | ------------------------------------------------------------ | ---------------- |
| `API_USERNAME`, `API_PASSWORD`              | 引导管理员用户                         | 字符串；非调试环境需强密码                                   | unset            |
| `OVERRIDE_API_CREDS`                        | 启动时重新应用管理员凭据               | `yes/no/on/off/true/false/0/1`                               | `no`             |
| `API_TOKEN`                                 | 管理员 override Bearer token           | 不透明字符串                                                 | unset            |
| `API_ACL_BOOTSTRAP_FILE`                    | 用户/权限的 JSON 路径                  | 文件路径或挂载的 `/var/lib/bunkerweb/api_acl_bootstrap.json` | unset            |
| `BISCUIT_PRIVATE_KEY`, `BISCUIT_PUBLIC_KEY` | Biscuit 密钥（hex），若不使用文件      | 十六进制字符串                                               | 自动生成并持久化 |
| `API_BISCUIT_TTL_SECONDS`                   | Token 生命周期；`0/off` 禁用过期       | 整型秒数或 `off/disabled`                                    | `3600`           |
| `CHECK_PRIVATE_IP`                          | 将 Biscuit 绑定到客户端 IP（私网除外） | `yes/no/on/off/true/false/0/1`                               | `yes`            |

#### 白名单

| Setting                 | 描述                    | 接受的值                       | 默认值                |
| ----------------------- | ----------------------- | ------------------------------ | --------------------- |
| `API_WHITELIST_ENABLED` | 切换 IP 白名单中间件    | `yes/no/on/off/true/false/0/1` | `yes`                 |
| `API_WHITELIST_IPS`     | 空格/逗号分隔的 IP/CIDR | IP/CIDR                        | 代码中的 RFC1918 范围 |

#### Host 头白名单

| Setting             | 描述                                     | 接受的值                                       | 默认值        |
| ------------------- | ---------------------------------------- | ----------------------------------------------- | ------------- |
| `API_ALLOWED_HOSTS` | API 会响应的 `Host` 头取值；为空则禁用检查 | 空格/逗号分隔的主机名；通配符仅支持 `*` 或 `*.example.com` | 空（禁用） |

设置后，`Host` 头不在列表中的请求会在任何路由或令牌检查之前收到 `400 Invalid host header`（纯文本）。唯一例外：当列表中有 `www.example.com` 但没有 `example.com` 时，针对 `example.com` 的请求会改为收到指向它的 `307` 重定向。scheduler 和各实例用来访问 API 的内部名称（`API_SERVER_NAME`，默认 `bwapi`）总会被加入列表，因此启用该检查不会切断控制平面。API 启动时会记录 `API Host header allowlist enabled: [...]`。通配符位置错误的条目，例如 `api.*.com` 或 `*example.com`，会禁用整个白名单而不是只忽略这一条，并且 API 会在 `ERROR` 级别记录 `Invalid API_ALLOWED_HOSTS entries [...] (wildcards must be like '*.example.com'); host allowlist NOT enabled`：修改该设置后请检查这条日志。

#### 证书上传大小限制

`POST /customcert/certificates/upload` 接受的请求体最大为 2 MiB，另加 64 KiB 的 multipart 开销。更大的请求会在解析上传内容之前就被拒绝，返回 `413` 和 `{"status": "error", "message": "Certificate upload exceeds the 2 MiB request limit"}`：先检查声明的 `Content-Length`，若请求体在流式传输过程中实际更大，也会以同样方式被截断拒绝。在这个总限额内，证书文件和私钥文件各自最大为 1 MiB，否则端点返回 `422`。该限制是固定的，没有对应设置；其他端点不受影响。

#### 速率限制

| Setting                          | 描述                                 | 接受的值                                                  | 默认值         |
| -------------------------------- | ------------------------------------ | --------------------------------------------------------- | -------------- |
| `API_RATE_LIMIT`                 | 全局限制（NGINX 风格字符串）         | `3r/s`, `100/minute`, `500 per 30 minutes`                | `100r/m`       |
| `API_RATE_LIMIT_AUTH`            | `/auth` 限制，以及任意路由上携带 Basic 凭据的请求（或 `off`） | 同上或 `off/disabled/none/false/0`                        | `10r/m`        |
| `API_RATE_LIMIT_ENABLED`         | 启用限流                             | `yes/no/on/off/true/false/0/1`                            | `yes`          |
| `API_RATE_LIMIT_HEADERS_ENABLED` | 注入限流头部                         | 同上                                                      | `yes`          |
| `API_RATE_LIMIT_RULES`           | 路径规则（CSV/JSON/YAML 或文件路径） | 字符串或路径                                              | unset          |
| `API_RATE_LIMIT_STRATEGY`        | 算法                                 | `fixed-window`, `moving-window`, `sliding-window-counter` | `fixed-window` |
| `API_RATE_LIMIT_KEY`             | 键选择器                             | `ip`, `header:<Name>`                                     | `ip`           |
| `API_RATE_LIMIT_EXEMPT_IPS`      | 这些 IP/CIDR 跳过限流（此外管理员 `API_TOKEN` 始终豁免） | 空格/逗号分隔                                             | unset          |
| `API_RATE_LIMIT_STORAGE_OPTIONS` | 合并到存储配置的 JSON                | JSON 字符串                                               | unset          |

#### Redis/Valkey（用于限流）

| Setting                                              | 描述                | 接受的值                       | 默认值             |
| ---------------------------------------------------- | ------------------- | ------------------------------ | ------------------ |
| `USE_REDIS`                                          | 启用 Redis 后端     | `yes/no/on/off/true/false/0/1` | `no`               |
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_DATABASE`         | 连接信息            | 主机，端口，数据库             | unset, `6379`, `0` |
| `REDIS_USERNAME`, `REDIS_PASSWORD`                   | 认证                | 字符串                         | unset              |
| `REDIS_SSL`, `REDIS_SSL_VERIFY`                      | TLS 与校验          | `yes/no/on/off/true/false/0/1` | `no`, `yes`        |
| `REDIS_TIMEOUT`                                      | 超时（毫秒）        | 整数                           | `1000`             |
| `REDIS_KEEPALIVE_POOL`                               | 连接池 keepalive    | 整数                           | `10`               |
| `REDIS_SENTINEL_HOSTS`                               | Sentinel 主机       | 空格分隔的 `host:port`         | unset              |
| `REDIS_SENTINEL_MASTER`                              | Sentinel 主节点名称 | 字符串                         | unset              |
| `REDIS_SENTINEL_USERNAME`, `REDIS_SENTINEL_PASSWORD` | Sentinel 认证       | 字符串                         | unset              |

!!! info "DB 提供的 Redis"
    如果 BunkerWeb 数据库配置中存在 Redis/Valkey 设置，即使未在环境中设置 `USE_REDIS`，API 也会自动复用它们用于限流。需要不同后端时可通过环境变量覆盖。

!!! warning "没有 Redis 时，每个 Worker 独立限流"
    回退存储位于各 Gunicorn Worker 的进程内存中，因此每个 Worker 都会单独执行配置的限制。例如 `MAX_WORKERS=4` 且 `API_RATE_LIMIT_AUTH=10r/m` 时，分散到各 Worker 的同一客户端每分钟最多可尝试 40 次。当限流属于安全控制时，请使用 Redis/Valkey 或只运行一个 Worker。

#### Listener 与 TLS

| Setting                               | 描述                   | 接受的值                       | 默认值                        |
| ------------------------------------- | ---------------------- | ------------------------------ | ----------------------------- |
| `API_LISTEN_ADDR`, `API_LISTEN_PORT`  | Gunicorn 绑定地址/端口 | IP 或主机名，整型              | `127.0.0.1`, `8888`（包脚本） |
| `API_SSL_ENABLED`                     | 在 API 内启用 TLS      | `yes/no/on/off/true/false/0/1` | `no`                          |
| `API_SSL_CERTFILE`, `API_SSL_KEYFILE` | PEM 证书与密钥路径     | 文件路径                       | unset                         |
| `API_SSL_CA_CERTS`                    | 可选 CA/链             | 文件路径                       | unset                         |

#### 日志与运行时（包默认）

| Setting                         | 描述                                                                    | 接受的值                                        | 默认值                                                            |
| ------------------------------- | ----------------------------------------------------------------------- | ----------------------------------------------- | ----------------------------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | 基础日志级别 / 覆盖                                                     | `debug`, `info`, `warning`, `error`, `critical` | `info`                                                            |
| `LOG_TYPES`                     | 目标                                                                    | 空格分隔的 `stderr`/`file`/`syslog`             | `stderr`                                                          |
| `LOG_FILE_PATH`                 | 日志文件位置（当 `LOG_TYPES` 含 `file` 或 `CAPTURE_OUTPUT=yes` 时使用） | 文件路径                                        | 当启用 file/capture 时为 `/var/log/bunkerweb/api.log`，否则 unset |
| `LOG_SYSLOG_ADDRESS`            | Syslog 目标（`udp://host:514`、`tcp://host:514`、socket）               | Host:port、带协议前缀的主机或 socket 路径       | unset                                                             |
| `LOG_SYSLOG_TAG`                | Syslog tag                                                              | 字符串                                          | `bw-api`                                                          |
| `MAX_WORKERS`, `MAX_THREADS`    | Gunicorn worker/线程                                                    | 整数或 unset 表示自动                           | unset                                                             |
| `MAX_REQUESTS`                  | Worker 回收前的请求数（Gunicorn，防止内存膨胀）                         | 整数                                            | `1000`                                                            |
| `CAPTURE_OUTPUT`                | 将 Gunicorn stdout/stderr 汇入配置的处理器                              | `yes` 或 `no`                                   | `no`                                                              |

## API 面（能力映射） {#api-surface-capability-map}

- **Core**
  - `GET /ping`, `GET /health`: API 自身存活检查。
- **Auth**
  - `POST /auth`: 签发 Biscuit token；接受 Basic、表单、JSON，或当 `API_TOKEN` 匹配时的 Bearer override。
- **Instances**
  - `GET /instances`: 列出实例及创建/最近_seen 元数据。
  - `POST /instances`: 注册实例（hostname/port/server_name/method）。 名称和 server_name 最长 256 个字符，端口范围为 1–65535；其他值会在写入前被拒绝。
  - `GET/PATCH/DELETE /instances/{hostname}`: 查看、更新可变字段或删除 API 管理的实例。
  - `DELETE /instances`: 批量删除 API 管理的实例；非 API 条目会被跳过。
  - 健康/操作：`GET /instances/ping`, `GET /instances/{hostname}/ping`, `GET /instances/{hostname}/health`, `POST /instances/reload?test=yes|no`, `POST /instances/{hostname}/reload`, `POST /instances/stop`, `POST /instances/{hostname}/stop`。针对单个实例的调用（ping、health、reload、stop、凭据轮换），如果其保存的 API 端口不可用，会返回 `409` 并指出该实例。
  - `GET /instances/{hostname}/health` 转发实例报告的状态：`ok`、`loading` 或 `reloading`；`ping` 只表示是否可达。实例重启后会保持 `loading`，直到收到配置；其定时插件在此状态下不会运行。Scheduler 据此决定是否重新推送。两个路由都需要 `instances_read`。
  - 对繁忙实例的 reload 会被重试而不是直接报告失败，因此 `POST /instances/{hostname}/reload`（以及面向整个集群的 `POST /instances/reload`）的最坏情况延迟约为 54 秒，而不是固定锁读取所暗示的约 35 秒——超时时间较短的调用方可能会看到某次 reload 被报告为失败，而它实际上只是较慢。
  - reload 路由根据服务数量确定对实例的等待时间（最多 10 个服务时为 30 秒，之后每个服务 3 秒，最长 120 秒），并将其告知实例（`read_timeout`）；实例在该时间减去 5 秒内作出响应，因此大型配置不会因 `nginx -t` 较慢而被拒绝。每次尝试最多等待这么长时间。
  - `PUT /instances/bulk`：按 `method` 批量同步实例（autoconf 使用）。拒绝 `method="ui"` 或 `method="manual"`，避免删除重建已注册行并清除其凭据。
  - 注册：`POST /instances/{hostname}/enroll`（需要 `instances_enroll`）签发只显示一次、有时限的注册代码，可用 `ttl_seconds` 覆盖时限。`POST /instances/enroll` 接受 `{hostname, code}`，由启动中的实例兑换凭据；这是本路由器唯一没有 `Depends(guard)` 的路由，由代码的一次性使用、TTL、哈希、共享限流和 IP 白名单保护。之后实例只接受自己的凭据。`POST /instances/{hostname}/rotate` 和 `POST /instances/{hostname}/revoke` 需要 `instances_rotate`；轮换分两阶段进行，实例不可达时返回 `502`，撤销后所有连接均被拒绝。
  - `PATCH /instances/{hostname}/status`：直接设置 `up`/`down`/`failover`（调度器健康检查循环使用）。
- **Global settings**
  - `GET /global_settings`: 默认只返回非默认值；加 `full=true` 查看全部，加 `methods=true` 包含来源。 对无权修改的调用方，机密设置（密码、私钥、令牌、URL 中的凭据）会被掩码为 `********`。
  - `PATCH /global_settings`: upsert API 拥有的全局设置；只读键被拒绝。由其他来源拥有的设置（`scheduler`，即环境变量，以及 `autoconf`、`manual` 或 `wizard`）不能转交给 API：整个负载会以 `409` 拒绝，并列出每个键及其所有者。重复发送外部所有者键当前已有的值不会产生冲突。 只写入负载中的键，因此从 Web UI 或安装向导保存的值会保留。如果在请求应用期间有另一次保存落地而无法获取写锁，调用会返回 `409` 且不保存任何内容。值违反其设置规则时返回 `400` 并指出键名，但仅当该值发生变化时才检查：原样回写已存储的值不会被拒绝。`API_HTTP_PORT` 和 `API_HTTPS_PORT` 必须为 1–65535。为机密设置回传掩码 `********` 会以 `400` 拒绝，已存储的机密不会被覆盖。
  - `GET /global_config`、`PATCH /global_config`：`GET`/`PATCH /global_settings` 的兼容别名。
  - `POST /global_settings/validate`：用 `is_valid_setting` 验证设置名及可选候选值，不持久化任何内容。
  - `GET /global_settings/config_token`：已存储的 UI 和 API 配置的版本，格式为 `{"status": "success", "token": "..."}`。需要全局配置的写权限（否则返回 `403`），因为该摘要涵盖只读调用方不得获知的值。请在读取用于构建 `PUT` 的配置之前先读取它，并把它作为 `config_token` 发回。
  - `PUT /global_settings/config`：一次替换完整配置环境（autoconf 和 UI 配置编辑器使用）。载荷代表完整期望状态，范围内未包含的键会被删除。会导致服务 http-01 验证不可达的配置返回 `400`；`method="autoconf"` 例外，记录冲突后仍保存，避免阻塞其余集群配置。可选的 `config_token`（参见 `GET /global_settings/config_token`）会使保存在配置自读取 token 后发生变化时返回 `409`：不保存任何内容，可使用新的 token 安全重试。不带 token 时行为不变。它还会拒绝（`400`）与另一个服务共享设置前缀的服务 ID，以及选择了挑战提供商但缺少其密钥的服务（参见 `POST /services`）；使用共享 `API_TOKEN` 发送 `method="autoconf"` 时例外，冲突会被记录并仍然保存。
- **Services**
  - `GET /services`: 列出服务（默认包含草稿）。
  - `GET /services/{service}`: 获取非默认或完整配置（`full=true`）；`methods=true` 包含来源。 对无权修改的调用方，机密设置会被掩码为 `********`，与 `GET /global_settings` 相同。
  - `POST /services`: 创建服务（draft 或 online），设置变量，并原子更新 `SERVER_NAME` 清单。当新 ID 与现有 ID 共享设置前缀时（`app` 和 `app_api`，无论顺序）返回 `400`。把服务重命名为冲突 ID 的 `PATCH`，以及加入这种 ID 的 `PUT /global_settings/config`，同样返回 `400`。
  - `POST /services`、`PATCH /services/{service}`、`POST /configs` 和 `POST /resource_groups` 接受可选的 `method`，取值为 `ui` 或 `api`（默认 `api`）。只有使用 `API_TOKEN`（Web UI 使用的凭据）发起的请求才会记录为 `ui`；其他任何凭据都记录为 `api`。其他取值会以 `422` 拒绝。
  - `PATCH /services/{service}`: 重命名、更新变量、切换 draft。当新 ID 与另一个服务共享设置前缀时，重命名与 `POST` 一样返回 `400`。
  - `DELETE /services/{service}`: 删除服务及派生的配置键。
  - `POST /services/{service}/convert?convert_to=online|draft&mode=standard|redirect_only`: 切换 draft/online 和/或声明服务模式——两个轴相互独立，至少需传一个，两者都不传时返回 `400`（此前 `convert_to` 为必填参数时返回 `422`）。`mode=redirect_only` 在服务仍带有 redirect-only 白名单禁止的内容时返回 `409` 及 `reasons` 数组；`mode=standard` 始终被接受。对保留的 `default-server` 返回 `403`，与该服务上的其他转换操作一致。
  - `/services` 上的 `POST`、`PATCH`、`DELETE` 和 `convert` 在配置于读取与保存之间发生变化时返回 `409`：未保存任何内容，请求可安全重试。API 会先最多尝试三次保存，因此在繁忙的 MariaDB 或 MySQL 上，响应可能需要长达三次锁等待的时间。
  - 当保存使某个服务（包括转为 online 的 draft）选择了挑战提供商（reCAPTCHA、hCaptcha、Turnstile、mCaptcha 或 Cap.js）却缺少其密钥时，`POST /services`、`PATCH /services/{service}`、`POST /services/{service}/convert?convert_to=online`、`PATCH /global_settings` 和 `PUT /global_settings/config` 返回 `400`，并指出相关服务和缺少的设置。保存没有改变其 antibot 设置的服务仍可保存，`PUT /global_settings/config` 也不会评判指向 `draft_settings` 键的值。
  - `GET /services/redirect-candidates`（需要 `service_read`）：返回除保留的 `default-server` 外、尚未声明为 `redirect_only` 的每个非草稿服务，各自带有 `would_qualify` 和 `blocking_reasons`（符合条件时为空），格式为 `{"status": "success", "candidates": [{"service": ..., "would_qualify": ..., "blocking_reasons": [...]}]}`。只读接口，不改变任何内容，也不产生计费。
  - 保留服务 `default-server` 仅在 `MULTISITE=yes` 时由 `GET /services` 返回，并标记 `reserved: true`；`MULTISITE=no` 时无此行，默认服务器与 1.6 相同。它处理不匹配任何服务的请求，并允许配置证书、TLS、响应头和错误页。创建同名服务、`DELETE /services/default-server`、改名（包括把另一服务改为此名）、设为草稿或调用 `POST /services/default-server/convert?convert_to=draft` 均返回 `403`。用 `PATCH /services/default-server` 的 `variables` 配置它；它不占 PRO 服务配额。两种变量返回 `400`：任何值的 `SERVER_TYPE`（包括已存值；读取后回写的客户端须移除该键，因为保留 ID 没有可切换的 `server{}` 块），以及未包含在 `DEFAULT_SERVER_STREAM_PORTS` 中的 `DEFAULT_SERVER_STREAM_PORTS_SSL` 端口。
- **Custom configs**
  - `GET /configs`: 列出片段（默认服务 `global`）；`with_data=true` 内嵌可打印内容。
  - `POST /configs`, `POST /configs/upload`: 通过 JSON 或文件上传创建片段。
  - `GET /configs/{service}/{type}/{name}`: 获取片段；`with_data=true` 返回内容。
  - `PATCH /configs/{service}/{type}/{name}`, `PATCH .../upload`: 更新或移动 API 管理的片段。
  - `DELETE /configs` 或 `DELETE /configs/{service}/{type}/{name}`: 删除 API 管理的片段；模板管理的会被跳过。
  - 支持类型：`http`, `server_http`, `default_server_http`, `modsec`, `modsec_crs`, `stream`, `server_stream`，以及 CRS/插件钩子。
  - `PUT /configs/bulk`：一次替换带指定 `method` 的全部自定义配置（autoconf 同步使用）。仅建议性质的失败（行已提交，只有消息）仍返回 `200`；实际拒绝返回 `400`，不返回 `500`，因为调用方 HTTP 客户端会丢弃 `5xx` 响应体。
- **Bans**
  - `GET /bans`: 从数据库列出活动封禁（持久列表）。**1.7 中已变更**：过去会汇总实例内存中的封禁，实例重启后可能少报。 每一行都带有 `kind`：BunkerWeb 根据 CrowdSec 决策创建的封禁为 `crowdsec_lease`（原因为 `crowdsec`，参见[解除 CrowdSec 封禁](#unbanning-a-crowdsec-ban)），其他封禁为 `ban`。
  - `GET /bans/instances`: 在独立端点保留旧行为，显示每个实例当前实际执行的封禁。
  - `POST /bans` 或 `/bans/ban`: 应用一个或多个封禁；负载可为对象、数组或字符串化 JSON。封禁会先持久化，再发送给实例。
  - `POST /bans/unban` 或 `DELETE /bans`: 全局或按服务解除封禁。如果撤销无法持久化，API 会拒绝操作，因为未收到撤销的实例之后可能把该封禁重新带回集群。 解除 CrowdSec 封禁需要经过预览和确认，参见[解除 CrowdSec 封禁](#unbanning-a-crowdsec-ban)。
  - `GET /bans/timeseries?start=...&end=...&bucket=hour`：`[start, end)` 各区间的活动封禁占用数量。`bw_bans` 对每个 `(ip, ban_scope, service_id)` 只保留一行，再次封禁会改写 `created_at`；因此这是时点占用计数，不是事件或创建历史。
- **CrowdSec**（调查与决策管理，通过已注册实例的 `crowdsec` 插件转发）
  - `GET /crowdsec`（需要 `crowdsec_read`）：已注册实例报告的每个 CrowdSec 连接，各带一个不透明的 `id`、其 `instance` 及所覆盖的服务，另加一个 `errors` 映射，列出无法读取的实例。标记为 `down` 的实例会在这里报告，而不会被查询。
  - `GET /crowdsec/{connection}/decisions?ip=&origin=&scenario=&offset=&limit=`（需要 `crowdsec_read`）：直接从该 CrowdSec 引擎读取的活动决策，默认每页 50 条，最多 200 条。
  - `GET /crowdsec/{connection}/ips/{ip}`（需要 `crowdsec_read`）：跨该引擎的决策与告警、该连接所覆盖服务的 BunkerWeb 自身 report 与封禁、以及该引擎的白名单，对一个 IP 进行综合调查。无法读取的部分会列在 `errors` 中，其余部分仍会返回。
  - `GET /crowdsec/{connection}/alerts/{alert_id}`、`GET /crowdsec/{connection}/allowlists`、`GET /crowdsec/{connection}/allowlists/check?ip=`（需要 `crowdsec_read`）：告警证据和白名单。这些路由通过管理用的机器账号查询引擎，在设置 `CROWDSEC_MANAGEMENT_LOGIN` 和 `CROWDSEC_MANAGEMENT_PASSWORD` 之前会返回 `403`；决策查询只需要 bouncer key。
  - `DELETE /crowdsec/{connection}/decisions/{decision_id}`（需要 `crowdsec_delete`，`ban_delete` 不包含该权限）：在 CrowdSec 引擎上移除一条决策。请求体 `{"scope": "Ip"|"Range", "value": "...", "decision_type": "..."}` 必须重新给出要移除的决策，若 scope 与 value 不匹配（范围缺少 `/`、IP 带了 `/`）则会被拒绝。该移除会应用到该引擎的每个 bouncer；每条到达引擎的移除操作都会记录调用者、连接、决策和结果。
- **Plugins（UI 插件）**
  - `GET /plugins`: 列出插件；`with_data=true` 包含可用的打包字节。
  - `POST /plugins/upload`: 从 `.zip`、`.tar.gz`、`.tar.xz` 安装 UI 插件。tar 归档的成员带何种前缀都可以接受（`plugin.json`、`bundle/plugin.json`、`./plugin.json`、`./bundle/plugin.json`）；只有名称恰好为 `plugin.json` 的成员才会被读取为清单。`replace=true` 会覆盖同 id 的现有插件，并丢弃新 `plugin.json` 不再声明的设置——只有通过 `ui` 安装的插件（上传或从目录安装）才能这样被替换；其他已存在的 id 会返回 `409`。目录更新插件正是通过这种方式实现的。
  - `DELETE /plugins/{id}`: 按 ID 删除插件。
  - `PUT /plugins/external`：批量替换数据库中的外部/PRO 插件，`delete_missing` 删除载荷未包含的插件；归档通过 JSON 以 base64 传输。
  - `GET /plugins/{id}/page`：返回插件 UI 页面数据的 `tar.gz`，无页面则返回 `404`。
  - `GET /plugins/{id}/icon`：返回插件附带图标；只有 `@file/<name>` 标记对应文件，静态资源名、boxicon 类或无图标均返回 `404`。响应带 `Content-Security-Policy: default-src 'none'; sandbox`、`X-Content-Type-Options: nosniff` 和加引号的 `Content-Disposition: inline`，防止直接打开 SVG 执行脚本；超过 512KB 返回 `413`。
- **Cache（任务制品）**
  - `GET /cache`: 按筛选 (`service`, `plugin`, `job_name`) 列出缓存文件；`with_data=true` 内嵌可打印内容。
  - `GET /cache/{service}/{plugin}/{job}/{file}`: 获取/下载特定缓存文件（`download=true`）。
  - `DELETE /cache` 或 `DELETE /cache/{service}/{plugin}/{job}/{file}`: 删除缓存文件并通知调度器。
  - 敏感条目（存储名称为 `secret` 或以 `.secret` 结尾，另有保存私钥或凭据的核心条目：证书私钥、DNS 提供商凭据和 Let's Encrypt 归档、上游 mTLS 客户端密钥、CrowdSec 配置以及故障转移备份归档）：除非调用方使用 HTTP Basic 的 API 管理员身份或 `API_TOKEN`，否则 `GET /cache/{service}/{plugin}/{job}/{file}` 返回 `403`，`GET /cache?with_data=true` 省略 `data` 和 `printable`（元数据保留）。即使 Biscuit 令牌是为管理员签发的，也会被拒绝。对于不存在的敏感名称同样返回 `403`。Web UI 对其缓存页面应用相同规则：除非用户是超级管理员，否则查看和下载返回 `403`。`DELETE` 不变，仍需要 `cache_delete`。参见[敏感的作业缓存条目](plugins.md#sensitive-job-cache-entries)。
- **Jobs**
  - `GET /jobs`: 列出作业、计划和缓存摘要。
  - `POST /jobs/run`: 将插件标记为已变更以触发关联作业。

  - `GET /jobs/{name}/last-run`：任务最新的持久运行记录。
  - `POST /jobs/dispatch`：直接派发到 Celery Worker，绕过调度器触发路径；未配置代理时返回 `503`。每个任务的 `run_id` 是日志关联标记，作为此次运行每行 Worker 日志的前缀，不是可轮询句柄。应用没有 Celery 结果后端，因此没有查询此派发结果的端点。 每个任务对象可带可选的 `env` 映射（最多 16 项），Worker 会在该次运行中将其覆盖在自身环境之上。只保留 `DISABLE_CONFIGURATION_TESTING` 和 `IGNORE_FAIL_SENDING_CONFIG`（`yes` 或 `no`）以及 `RELOAD_MIN_TIMEOUT`（1 到 120 秒的时长；更长的值会被限制为 120）：其他任何名称和任何无效值都会被忽略并记入日志。由于 Worker 运行在独立的容器中，调度器会根据自身设置填充该字段。该端点所需的认证与其他 `/jobs` 端点相同。没有管理员角色的用户需要在 `*` 上拥有 `job_run` 权限。
  - `GET /jobs/queue`：Celery Worker 队列当前状态；未配置代理返回 `503`。
- **Web 缓存**
  - `GET /web-cache/status`、`GET /web-cache/metrics`：按服务查询反向代理缓存状态和指标。
  - `POST /web-cache/purge`：清除单个 URL 或服务的全部缓存。
- **系统**
  - `GET /system/readonly`：数据库是否处于只读/故障转移状态。收不到回答的调用方（API 正在重启、返回 `5xx`）会把该状态视为未知，而不是只读：scheduler 在启动时等待回答，Web UI 和 Autoconf 在回答到来之前拒绝写入。
  - `POST /system/checked-changes`：确认变更跟踪标记已处理。
- **用户**（Web UI 帐户，不是 API 调用方）
  - `GET/POST /users`、`GET/PATCH /users/{username}`：帐户管理。除非提供 `roles`，`POST /users` 会创建 `reader`。在路径中，`{username}` 里的 `~` 写作 `~0`，`/` 写作 `~1`，然后再进行百分号编码。对于 `.`、`..` 和 `webauthn-credentials` 这几个名称，每个 `.` 还要写作 `~2`，每个 `-` 写作 `~3`。
  - `GET/DELETE /users/{username}/sessions`、`POST /users/{username}/login`：会话列出、撤销和登录。
  - `POST /users/{username}/recovery-codes/refresh|use`：TOTP 恢复代码。
  - `POST /users/{username}/totp/use`：一次性消费 TOTP 计数器，防止相同代码在另一个 UI Worker 重放。拒绝表示重放防御生效，不是故障；调用方通过 `200` 响应中的 `consumed: false` 区分。
  - `GET/POST /users/{username}/webauthn-credentials`、`GET /users/webauthn-credentials/{id}`、`PATCH/DELETE /users/{username}/webauthn-credentials/{id}`：通行密钥/WebAuthn 凭据。
  - `GET/PATCH /users/{username}/preferences/{key}`、`POST /users/{username}/access`、`GET /users/{username}/permissions`：用户 KV 偏好和 ACL 查询。
- **模板**
  - `GET /templates`、`GET /templates/{id}`：列出/读取可复用服务模板。
  - `POST /templates`、`PATCH /templates/{id}`、`DELETE /templates/{id}`：创建、更新和删除模板。
  - `GET /templates/{id}/export`：将任意模板（包括插件拥有的模板）导出为 `bunkerweb-template/1` 包——即 `POST /templates/import` 所需的请求体。归属关系不属于该包的一部分：导入结果始终归属 UI。
  - `POST /templates/import`：从 `bunkerweb-template/1` 包创建模板；`replace=true` 会覆盖同 id 的现有 UI 模板（不加此参数则返回 `409`）。插件拥有或以其他方式受管理的模板永远不会以这种方式被替换，即使带 `replace=true` 也一样。
- **资源组**
  - `GET /resource_groups`、`GET /resource_groups/{id}`、`GET /resource_groups/{id}/references`：列出/读取有类型的资源列表别名，并在删除前查看引用。
  - `POST /resource_groups`、`PATCH /resource_groups/{id}`、`DELETE /resource_groups/{id}`、`POST /resource_groups/{id}/clone`：管理资源组。
- **元数据**
  - `GET /metadata`、`PATCH /metadata`：PRO 许可证状态和调度器全局标记，不能覆盖证书/凭据加密密钥环。
- **证书**
  - `GET /certificates`、`GET /certificates/sources`、`GET /certificates/{id}`、`GET /certificates/{id}/download`：集中证书清单及插件声明的来源。
  - `PATCH /certificates/{id}`、`POST /certificates/{id}/revoke`、`DELETE /certificates/{id}`：管理证书生命周期。
  - `POST /certificates/{id}/attachments`、`DELETE /certificates/{id}/attachments/{service}`：向服务附加或移除证书。
- **重定向 / 上游池**（可复用、可附加资源）
  - `GET/POST /redirects`、`GET/PATCH/DELETE /redirects/{id}`、`POST/DELETE /redirects/{id}/attachments[/{service}]`：可附加到多个服务的 HTTP 重定向规则。
  - `GET/POST /upstreams`、`GET/PATCH/DELETE /upstreams/{id}`、`POST/DELETE /upstreams/{id}/attachments[/{service}]`：附加到反向代理路径或整个 stream 服务的 HTTP、gRPC、stream 上游池。
- **指标**
  - `GET /metrics/timings`：集群中按插件、阶段聚合的耗时（`METRICS_COLLECT_TIMINGS`）。
  - `GET /metrics/requests`、`GET /metrics/requests/timeseries`、`GET /metrics/requests/top-offenders`、`GET /metrics/requests/top-rules`：UI 报告仪表盘的持久报告数据，可按 `protocol` (`http`、`tcp`、`udp`) 等筛选。
  - `GET /metrics/threatmap`：个人威胁地图页面使用的近实时阻断流量数据。
- **证书来源**（插件提供）
  - `GET /bunkernet/effectiveness`、`GET /bunkernet/stats`：BunkerNet 社区威胁情报效果和使用统计。
  - `POST /customcert/certificates/upload`：将操作员提供的证书加入清单。
  - `POST /letsencrypt/certificates`、`POST /letsencrypt/certificates/renew-due`、`GET /letsencrypt/certificates/orphans`：签发、批量续期到期证书、列出孤立证书。
  - `POST /selfsigned/certificates`、`POST /selfsigned/certificates/renew-due`、`POST /selfsigned/certificates/{certificate_id}/renew`：签发、批量续期或按 ID 续期自签名证书。
- **工作流**（插件提供，挂载到 `/workflows`）
  - `GET /workflows`、`POST /workflows`、`GET/PATCH/DELETE /workflows/{id}`、`POST /workflows/{id}/clone`：安全工作流条件规则链。
  - `GET/PUT /workflows/{id}/definition`：读取或替换已编译规则定义。
  - `POST /workflows/validate`、`POST /workflows/{id}/test`：验证定义，或保存前针对样例请求试运行。
  - `POST /workflows/{id}/attachments`、`DELETE /workflows/{id}/attachments/{service}`：向服务附加或移除工作流。

## 解除 CrowdSec 封禁 {#unbanning-a-crowdsec-ban}

由 BunkerWeb 根据 CrowdSec 决策创建的封禁（原因为 `crowdsec`，在 `GET /bans` 中显示为 `kind: "crowdsec_lease"`），如果只移除封禁本身，会在下一次请求时重新出现，因为其背后的 CrowdSec 决策仍然有效。因此，解除封禁时在审核后还会一并删除这些决策。BunkerWeb 会在运行中的实例（启用 Redis 时还包括 Redis）上查找此类封禁：请求本身不会说明该封禁是否属于此类。

`POST /bans/unban` 和 `DELETE /bans` 接受一个对象或对象列表。`ip`（字符串，必填）和 `service`（字符串，可选）保持不变。三个可选字段用于控制 CrowdSec 的情形：

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `remove_crowdsec_decisions` | 布尔值，默认 `false` | 在为该 IP 提供服务的每个 CrowdSec 连接上，删除该 IP 的 CrowdSec 封禁决策。 |
| `confirmed` | 布尔值，默认 `false` | 调用方已审核将要删除的决策。 |
| `decision_keys` | 字符串数组 | 预览中每条决策的 `key`，与 `409` 响应返回的一致。只有它们仍与当前有效的决策匹配时，才会执行解除封禁。 |

**409 Conflict。** 针对 CrowdSec 封禁的请求如果没有同时带上这三个字段，或者其 `decision_keys` 已与当前有效的决策不匹配，则不会更改任何内容，并返回 `409`：

```json
{"status": "error", "message": "…", "preview": {"lease": {"ip": "203.0.113.7", "ban_scope": "global", "service": null, "exp": 25},
  "leases": [{"lease_id": "…", "source": "bw-1", "exp": 25}],
  "decisions": [{"key": "<connection>:<id>", "connection_id": "…", "id": 7, "scope": "Ip", "value": "203.0.113.7", "type": "ban", "origin": "crowdsec", "scenario": "crowdsecurity/ssh-bf", "remediation": "ban"}],
  "warnings": {"list_origin": false, "range": false}, "unavailable": [], "connections": ["…"]},
 "previews": [{"ip": "…", "ban_scope": "…", "service": null, "preview": {}}]}
```

请带上 `remove_crowdsec_decisions: true`、`confirmed: true` 以及设置为预览中各键的 `decision_keys`，再次发送请求。当某条决策来自社区或列表来源时（列表刷新时它会重新出现），会设置 `warnings.list_origin`；当某条决策覆盖一个网络时，会设置 `warnings.range`。包含多个条目时，只要其中任何一个需要确认，就返回 `409`，且不会更改任何内容。

**权限。** 除了 `ban_delete`，调用方还需要在预览中列出的**每一个** CrowdSec 连接上拥有 `crowdsec_delete`（或使用 `*` 覆盖全部）；否则返回 `403`，且不返回预览。因此，仅凭 `ban_delete` 无法解除 CrowdSec 封禁。

**结果。** 全部成功时返回 `200`，内容为 `{"status": "success", "results": [{"kind": "crowdsec_lease", "ip": …, "status": "success", "deleted": […], "already_absent": […], "refreshed": […], "lease_removed": ["bw-1"], …}]}`。返回 `502` 时带有相同的 `results`，且 `status` 为 `"partial"`（某一步失败：先删除决策，然后从每个实例移除该封禁，最后撤销其数据库记录）或 `"changed"`（请求执行期间，该封禁被续期或被显式封禁替换：未移除任何内容，请重试）。只会移除 CrowdSec 封禁：同一 IP 上任何范围的显式封禁都保持不变。每次调用都会连同调用方一起写入 API 日志。

**相关变更。** 当决策已不存在时，`DELETE /crowdsec/{connection}/decisions/{id}` 返回 `200`，并带有 `"already_absent": true` 和 `"removed": false`（此前返回 `409`）。`/crowdsec/{connection}/decisions` 列出的决策带有 `remediation`（`ban`、`captcha`，或在 bouncer 忽略该决策时缺省）。

## 向实例广播 {#broadcasts-to-the-instances}

以下路由会向每个已注册的实例发送请求。当某个实例未能送达时，响应会额外包含 `unreachable`（主机名）和 `message`。请求失败，或实例保存的 API 端口不可用时，即视为未送达。

| 路由 | 有实例未送达时的响应 |
| --- | --- |
| `GET /instances/ping`, `GET /bans/instances` | `502`。响应仍是按主机名组织的映射，未送达的主机显示 `{"status": "error", "msg": "Instance not reached"}`。 |
| `POST /instances/reload`, `POST /instances/stop`, `POST /bans` (`/bans/ban`), `POST /bans/unban`, `DELETE /bans` | `502`，`status: "error"`。 |
| `GET /web-cache/status`, `GET /web-cache/metrics`, `GET /metrics/timings` | 部分实例有响应时为 `207`，全部无响应时为 `503`。 |
| `POST /web-cache/purge` | 部分实例成功时为 `207`，全部失败时为 `503`。未送达的主机计为 `skipped`。 |

实例列表为空时，任何实例都未送达：前两行返回 `502`，其余返回 `503`。封禁或解封会先写入数据库再发送，之后由封禁同步任务应用到未收到的实例。

当所有未完成重载的实例都只是忙碌时，`POST /instances/reload` 和 `POST /instances/{hostname}/reload` 返回 `409`（而不是 `502`），消息为 `Not reloaded on <hosts>: a configuration push is running, try again`（或 `a configuration swap is in progress`）。配置本身没有问题：重新发送请求即可。

## 运行行为

- 错误响应统一为 `{"status": "error", "message": "..."}`，并使用合适的 HTTP 状态码。
- 写操作持久化到共享数据库；实例通过调度器同步或重载后获取更改。
- `API_ROOT_PATH` 必须与反向代理路径一致，确保 `/docs` 与链接正常。
- 如不存在任何认证路径（无 Biscuit 密钥、无管理员、无 `API_TOKEN`），启动会失败；错误记录到 `/var/tmp/bunkerweb/api.error`。

包含 NUL 字节的请求返回 `400`；超出数据库可存储长度或大小的值返回 `422`。
