# 升级

## 从 1.6.X 升级

### 双因素认证防重放保护

请同时升级所有 Web UI 副本：双因素验证码的防重放保护现在保存在共享数据库中，且仅覆盖运行此版本的副本。迁移期间，已显示的验证码可能在最多 33 秒内被拒绝；此后请使用新的验证码。请按照 [Web UI 故障排除](troubleshooting.md#web-ui) 中的说明，让每个 UI 副本都能访问现有的 TOTP 加密密钥。防重放计数器不会替代这些密钥。当数据库处于只读状态时，验证码在数据库恢复可写之前会在没有防重放保护的情况下被接受。

### 默认访问日志的用户字段

默认 `LOG_FORMAT` 现在在原来输出 `$remote_user` 的位置输出 `$bw_log_user`。日志行的字段保持不变，但取值会变化：登录插件（基本认证、PRO 登录插件）设置的名称现在会出现；`Authorization: Basic` 请求头中发送的名称如果包含字母、数字和 `. @ + _ % -` 以外的字符，或长度超过 256 个字符，则输出 `-`，而不再是原始文本。自定义的 `LOG_FORMAT` 不受影响。PRO 登录的名称现在会进入您的访问日志、syslog 和 SIEM 管道。参见[访问日志和错误日志](advanced.md#access-and-error-logs)。

### 可能导致升级到 1.6.21 失败的变更

- 每个携带 HTTP Basic 凭据的 API 请求都计入路由限额，同时也计入 `API_RATE_LIMIT_AUTH`（默认值为 `10r/m`）。后者按客户端计数，同一客户端对所有路由的请求共用一个限额。如果脚本每次调用都使用 Basic 认证，请提高 `API_RATE_LIMIT_AUTH`，或先调用一次 `POST /auth`，再将返回的 [Biscuit 令牌](api.md#authentication-and-authorization) 用作后续请求的 Bearer 令牌。
- 与 API 一样，Web UI 现在会在启动时用环境变量或 Docker secrets 提供的 `BISCUIT_PUBLIC_KEY` 和 `BISCUIT_PRIVATE_KEY` 密钥对替换已有的密钥文件。如果只设置了一个密钥、任一密钥格式错误，或公钥与私钥不匹配，Web UI 将无法启动。要继续使用现有的有效密钥文件，请勿设置这两个变量。
- **ModSecurity 3.0.19 和 ModSecurity-nginx 1.0.6**（上游安全版本）：带 `DOCTYPE` 内部子集、版本不是 `1.0` 或编码与 ASCII 不兼容的 XML，以及有歧义的 multipart 请求体（未加引号且含 `=`、`:` 或 `/` 的 boundary、`.mht` 文件之类的嵌套 multipart 部分、文件名后的 `;`）现在以 400 拒绝。指向不含 `modsecurity off;` 的命名 location 的自定义 `error_page`，在请求被拒绝时会被 NGINX 自带页面替换，除非该 location 用 `return` 或重定向作答。仅当该 location 自己提供页面时才在其中添加 `modsecurity off;`：如果使用 `proxy_pass`，被拒绝的请求会到达该后端。自定义规则看到的 `SERVER_NAME` 为小写，`FILES_TMPNAMES` 按字段名索引。升级后请测试文件上传和 XML 客户端。
    - 静态响应和缓存响应会忽略 `Range`（如需为某个路径排除，见 [ModSecurity](features.md#modsecurity)）。在自定义规则中，正则排除现在只作用于自身的集合，并且即使设置了 `SecRequestBodyAccess Off`，阶段 2 的规则也会运行。
    - 外部 `@inspectFile` 检查程序若给不出结论（无法启动、输出无法读取或没有任何输出），现在视为匹配：`deny` 规则会拦截该请求。
    - 启用 `SecParseXmlIntoArgs` 时，XML 属性现在成为参数；使用外部 DTD 命名实体（例如 XHTML 中的 `&nbsp;`）的请求体以 400 拒绝。
    - 同一个块内的多条 `modsecurity_rules` 和 `modsecurity_rules_file` 指令中，后面的 `SecRuleEngine`、`SecDefaultAction` 或限制现在生效。此前保留的是第一条 `SecRuleEngine` 和限制。请检查您自己的指令：
        - 在 `server-http` 类型的自定义配置中，您的指令先于 BunkerWeb 的规则被读取。其中的 `modsecurity_rules 'SecRuleEngine Off';` 不再关闭检查：此前在那里放行的请求现在可能被拦截。请改为把 `SecRuleEngine Off` 放进 `modsec` 类型的自定义配置。
        - 启用全局 CRS 时，在 `http` 类型的自定义配置中，您的指令在 BunkerWeb 的规则之后被读取。其中的 `modsecurity_rules 'SecRuleEngine Off';` 此前被忽略。现在它会关闭默认服务器上的检查：此前在那里被拦截的请求会放行。
- **OWASP CRS 4.32.0** 要求 `tx.allowed_methods` 和 `tx.allowed_http_versions` 的每一项都放在竖线之间（`|GET| |POST|`）。BunkerWeb 根据 `ALLOWED_METHODS` 写入方法列表，因此只影响您自己的 `modsec-crs` 和 `crs-plugins-before` 自定义配置。CRS 版本 3 保留旧格式。
    - 旧格式的 `tx.allowed_http_versions`（规则 `900230`）会让所有请求被规则 `920430` 拦截。请改写，例如 `setvar:'tx.allowed_http_versions=|HTTP/1.0| |HTTP/1.1| |HTTP/2| |HTTP/2.0| |HTTP/3| |HTTP/3.0|'`。
    - `ALLOWED_METHODS` 现在优先于您自己设置的 `tx.allowed_methods`，启用 `USE_MODSECURITY_GLOBAL_CRS=yes` 时也一样，与按服务配置时的行为一致。请删除您的设置，改用 `ALLOWED_METHODS`。BunkerWeb 的规则现在是 `9800400`，因此现有的 `SecRuleRemoveById 900200` 对它不再起作用。
    - 如果您曾为修复误报而排除规则 `942190`，请同时排除 `942570`：它的部分检查已移到该规则。
    - 新增拦截：以 `.lock` 结尾的 URL（规则 `920440`）、值恰好为 `useragent` 的 User-Agent（`913100`）、包含 PHP 消息 `Session object destruction failed` 的响应（`953100`）、含 Unicode 行终止符的路径（`921290`），以及 `phpinfo()` 输出的页面（`953130`）。如需提供 `.lock` 文件，请添加以下 `modsec-crs` 自定义配置（`yarn.lock` 和 `composer.lock` 此前已被规则 `930130` 拒绝，此配置不会移除该规则）：

        ```apache
        SecRule REQUEST_BASENAME "@streq flake.lock" "id:1000,phase:1,pass,t:none,nolog,ctl:ruleRemoveById=920440"
        ```

- **使用 Redis 会话的 PRO SAML：** 升级期间正在进行的登录会失败一次，需要重新发起。

### 可能导致升级到 1.6.19 失败的变更

从 1.6.18 或更早版本升级之前，请先检查以下几点：

- **API Biscuit 密钥：** `BISCUIT_PRIVATE_KEY` 和 `BISCUIT_PUBLIC_KEY` 现在会替换已存储的密钥文件。如果您设置的值与文件不同，升级前签发的令牌将失效。请参阅[认证与授权](api.md#authentication-and-authorization)。
- **API ACL 引导文件：** 值为 `false` 的条目现在会撤销该权限，`"admin": false` 会移除管理员标志。不是 JSON 布尔值的值会被忽略并给出警告，而 1.6.18 会把 `"admin": "false"` 读作 true：请检查您的文件和已存储的权限。请参阅[权限与 ACL](api.md#permissions-and-acl)。
- **mTLS 与纯 HTTP：** mTLS 应当保护的请求现在会被重定向到 HTTPS，而不是直接提供服务。设置 `MTLS_HTTP_POLICY=allow` 可恢复旧行为。请参阅 [Mutual TLS](features.md#mutual-tls)。
- **mTLS 与白名单：** 在 mTLS 要求客户端证书的情况下，白名单客户端现在也需要客户端证书。设置 `PLUGINS_ORDER_ACCESS=ssl whitelist mtls` 可恢复旧的顺序。此顺序只影响 Lua 的路径检查，不能免除 NGINX 在整个服务器范围内要求的客户端证书。请参阅 [Mutual TLS](features.md#mutual-tls)。
- **Web UI 与 Redis TLS：** Web UI 现在对其所有 Redis TLS 连接遵循 `REDIS_SSL_VERIFY`（默认 `no`）。若要继续验证证书，请在升级前设置 `REDIS_SSL_VERIFY=yes`，并确保 Web UI 信任签发该证书的 CA。请参阅 [Redis](features.md#redis)。

### 步骤

=== "Docker"

    === "使用安装脚本轻松升级"

        创建 Docker 安装的同一个脚本也可以升级由它生成的堆栈。请在包含
        `docker-compose.yml` 和 `.env` 的目录中运行它（或使用 `--compose-dir`
        指定该目录）：

        ```bash
        # 下载脚本及其校验和
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

        # 验证校验和
        sha256sum -c install-bunkerweb.sh.sha256

        # 如果校验成功，运行脚本
        chmod +x install-bunkerweb.sh
        sudo ./install-bunkerweb.sh --docker --compose-dir /path/to/your/stack
        ```

        !!! danger "安全提示"
            **运行安装脚本前，请务必验证其完整性。**

            下载校验和文件，并使用 `sha256sum` 等工具确认脚本未被更改或篡改。

            如果校验失败，**请勿执行该脚本**——它可能不安全。

        !!! warning "仅适用于本脚本创建的堆栈"
            升级流程通过 `.env` 文件中的 `generated by install-bunkerweb.sh`
            标头来识别堆栈。手写的 `docker-compose.yml`、All-In-One 容器，
            以及 Swarm/Kubernetes 部署都不会由脚本升级——请对这些情况使用
            **手动**选项卡。

        * **工作原理**：

            1. 检测
                * 从 `.env` 中读回安装类型（full、manager、worker、scheduler、ui、api），因此您无需重新声明拓扑结构。
                * 从 `.env` 中恢复密钥、主机端口、worker 列表和 Compose 项目名称，因此升级不会轮换数据库密码、使已保存的 2FA 密钥失效，也不会改动您已发布的端口。同一键重复出现时以最后一次赋值为准；可选的 `export` 前缀会被接受，而命令行中显式给出的值仍然优先。引号、变量插值、转义以及其他不受支持的 dotenv 语法会在重写文件之前被拒绝；对于这类文件请使用手动升级方式。
                * 保留堆栈安装时使用的数据库引擎（在 `--database` 选项出现之前创建的堆栈按 MariaDB 处理）。用 `--database` 请求其他引擎时，脚本会在更改任何内容之前停止，因为数据不会迁移。
                * 从容器中读取实际运行的版本，而不是信任镜像标签，因此浮动标签（[全部标签](integrations.md#docker-image-tags)：`latest`、`testing`、`1.6`，即最新的 1.6.x 版本，1.7 发布后仍保持在 1.6，或 `1.6-edge`，即最新的 1.6.x 候选版本或正式版本）和上一次中断的升级都能被正确识别。
            2. 升级决策
                * 已在运行相同版本：打印堆栈状态并退出。
                * 目标版本更旧：**拒绝执行**。BunkerWeb 没有降级迁移，调度器将无法启动并陷入重启循环。支持的回退方式请参见[回滚](#rollback)。
                * 其他情况：请求确认（使用 `-y` 时直接继续）。
            3. 升级前备份
                * 在调度器容器内运行 `bwcli plugin backup save`，并将归档文件复制到主机。
                * 目标位置：`--backup-dir`，或生成的路径，例如 `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`。
                * 备份失败时中止升级，除非您传入 `--no-auto-backup`。
                * 对没有自身数据库的 `worker`、`ui` 和 `api` 堆栈会跳过此步骤。
            4. 文件更新
                * `.env` 会以新的镜像标签重写；您手动添加的任何条目都会被保留。
                * 仅当 `docker-compose.yml` 仍与脚本生成的内容一致时才会重新生成，因此本地修改得以保留。传入 `--overwrite-compose` 可强制重新生成普通文件。以符号链接形式存在的 Compose 文件始终会被保留。两种情况下都会保留一份 `.bak.<时间戳>` 副本。
            5. 应用与验证
                * 先执行 `docker compose pull`，再执行 `docker compose up -d`——只有镜像发生变化的容器会被重建，因此停机时间短于完整的 `down`/`up` 流程。
                * 如果在重建之前的某一步失败，先前的 `.env` 和 `docker-compose.yml` 都会被恢复。重建一旦开始，脚本不会自动回退二进制文件，因为数据库模式可能已经改变。
                * 随后脚本会检查预期的镜像 ID、容器健康状态以及重启计数的变化。它要求至少间隔十秒的两次健康观测后才报告成功；被复用容器的历史重启本身不会导致升级失败。
                * 如果服务在等待超时内未被确认为健康，堆栈将保持运行，不做任何回退，脚本以状态码 2 退出，而不是报告升级失败；可用 `--docker-wait-timeout N` 为缓慢的首次启动留出更多时间。

        * **常用选项**：

            | 选项                    | 作用                                             |
            | ----------------------- | ------------------------------------------------ |
            | `--compose-dir PATH`    | 存放堆栈的目录（默认：当前目录）                 |
            | `-v, --version VERSION` | 目标版本；镜像标签由它推导得出                   |
            | `--image-tag TAG`       | 直接指定目标镜像标签，而不是推导                 |
            | `--backup-dir PATH`     | 升级前备份的存放位置                             |
            | `--no-auto-backup`      | 跳过自动备份（手动备份将由您负责）               |
            | `--overwrite-compose`   | 即使 `docker-compose.yml` 曾被本地修改也重新生成 |
            | `--force-type-change`   | 允许堆栈更改拓扑结构（具有破坏性）               |
            | `--no-pull`             | 重建堆栈前不拉取镜像                             |
            | `--docker-wait-timeout N` | 等待堆栈变为健康状态的秒数（默认：600）        |
            | `-y, --yes`             | 无人值守运行；不带该选项的管道调用会以错误退出   |

    === "手动"

        1.  **备份数据库**：

            -   在进行数据库升级之前，请确保对数据库的当前状态进行完整备份。
            -   使用适当的工具备份整个数据库，包括数据、模式和配置。

            ```bash
            docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory <scheduler_container> bwcli plugin backup save
            ```

            ```bash
            docker cp <scheduler_container>:/path/to/backup/directory /path/to/backup/directory
            ```

        2.  **升级 BunkerWeb**：
            -   将 BunkerWeb 升级到最新版本。
                1.  **更新 Docker Compose 文件**：更新 Docker Compose 文件以使用新版本的 BunkerWeb 镜像。
                    ```yaml
                    services:
                        bunkerweb:
                            image: bunkerity/bunkerweb:1.6.21-rc1
                            ...
                        bw-scheduler:
                            image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
                            ...
                        bw-autoconf:
                            image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
                            ...
                        bw-ui:
                            image: bunkerity/bunkerweb-ui:1.6.21-rc1
                            ...
                    ```

                2.  **重启容器**：重启容器以应用更改。
                    ```bash
                    docker compose down
                    docker compose up -d
                    ```

        3.  **检查日志**：检查调度器服务的日志以确保迁移成功。

            ```bash
            docker compose logs <scheduler_container>
            ```

        4.  **验证数据库**：通过检查新数据库容器中的数据和配置来验证数据库升级是否成功。

=== "All-in-one"

    [All-In-One 镜像](integrations.md#all-in-one-aio-image)默认在名为 `bunkerweb-aio` 的**单个容器**中打包 BunkerWeb、Scheduler、Web UI，并可选打包 API、Redis 和 CrowdSec。所有持久状态——SQLite 数据库、缓存、自定义配置、插件、备份以及 Redis/CrowdSec 数据——都位于 `/data` 卷中，因此升级就是在保留该卷的同时替换容器。

    1.  **前提条件**：

        -   记录当前运行的镜像标签以及 `/data` 卷（或 bind mount）的名称，以便升级后复用完全相同的卷。

        !!! warning "保留 `/data` 卷"
            **升级期间绝不要删除 `/data` 卷。** 它保存数据库、内置 Redis 和 CrowdSec 状态、自定义配置以及备份。替换容器是安全的；删除该卷则不安全。

        !!! tip "外部数据库后端"
            如果 AIO 使用外部数据库（`DATABASE_URI` 指向 MySQL/MariaDB/PostgreSQL），则不会使用 `/data` 下的 SQLite 文件——也请使用常规工具备份该外部数据库。

    2.  **备份数据库**：

        -   在进行数据库升级之前，请确保对数据库的当前状态进行完整备份。Scheduler 在 `bunkerweb-aio` 容器内运行，因此备份命令直接在该容器中执行。

        ```bash
        docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory bunkerweb-aio bwcli plugin backup save
        ```

        ```bash
        docker cp bunkerweb-aio:/path/to/backup/directory /path/to/backup/directory
        ```

    3.  **升级 BunkerWeb**：

        === "docker run"

            3.  **停止并删除当前容器**（保留 `/data` 卷）：
                ```bash
                docker stop bunkerweb-aio
                docker rm bunkerweb-aio
                ```

            4.  **拉取新镜像**：
                ```bash
                docker pull bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                ```

            5.  **用相同选项重新创建容器**，复用与之前相同的 `/data` 卷、端口和环境变量：
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                ```

        === "Docker Compose"

            6.  **更新 Docker Compose 文件**：更新 Docker Compose 文件以使用新版 All-In-One 镜像。
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                        ...
                ```

            7.  **重启容器**：重启容器以应用更改。`/data` 卷会自动重新挂载。
                ```bash
                docker compose down
                docker compose up -d
                ```

    4.  **检查日志**：检查容器日志，确保内置 Scheduler 执行的迁移成功。

        ```bash
        docker logs bunkerweb-aio
        ```

    5.  **验证升级**：
        -   确认容器正在运行且健康：
            ```bash
            docker ps --filter name=bunkerweb-aio
            ```
            启动检查通过后，`STATUS` 列应显示 `(healthy)`。
        -   确认运行版本：
            ```bash
            docker exec bunkerweb-aio cat /usr/share/bunkerweb/VERSION
            ```
            也可以在 Web UI 的 *Support* 中检查版本。
        -   在 Web UI 中确认服务、设置和自定义配置保持完整，并且站点仍通过 HTTP/HTTPS 提供服务。

=== "Linux"

    === "使用安装脚本轻松升级"

        *   **快速开始**：

            要开始使用，请下载安装脚本及其校验和，然后在运行前验证脚本的完整性。

            ```bash
            # Download the script and its checksum
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

            # Verify the checksum
            sha256sum -c install-bunkerweb.sh.sha256

            # 如果检查成功，则运行脚本
            chmod +x install-bunkerweb.sh
            sudo ./install-bunkerweb.sh
            ```

            !!! danger "安全提示"
                **在运行安装脚本之前，请务必验证其完整性。**

                下载校验和文件，并使用像 `sha256sum` 这样的工具来确认脚本没有被更改或篡改。

                如果校验和验证失败，**请不要执行该脚本**——它可能不安全。

        !!! tip "交互式升级界面"
            升级流程使用与全新安装相同的 TUI：通过 [gum](https://github.com/charmbracelet/gum) 提供的内联提示；若无法获取 gum，则回退到 `whiptail` 对话框，最终退化为纯文本提示。`gum` 二进制从官方 [GitHub 发布页](https://github.com/charmbracelet/gum/releases) 下载（SHA256 已固定，若已安装 cosign 则进行 cosign 校验），从临时目录运行，并在脚本退出时删除该目录 —— 不会安装任何系统包，也不会添加 apt/dnf 源。使用 `--no-tui`（或设置 `BW_INSTALL_TUI=no`）跳过所有 TUI 层级；使用 `--tui` 在无可用 TUI 时中止。对于完全无人值守的升级，请使用 `-y` / `--yes` 配合相应标志 —— 通过管道调用（`curl … | bash`）会以清晰的错误退出，而不会静默接受每个默认值。**离线（air-gapped）升级**：组合 `--no-tui --yes`，TUI 层不会发起任何网络调用。

        *   **工作原理**：

            用于全新安装的多功能安装脚本也可以执行原地升级。当它检测到现有安装和不同的目标版本时，它会切换到升级模式并应用以下工作流程：

            1.  检测与验证
                *   检测操作系统/版本并确认支持矩阵。
                *   从 `/usr/share/bunkerweb/VERSION` 读取当前安装的 BunkerWeb 版本。
            2.  升级场景决策
                *   如果请求的版本与已安装的版本相同，则退出且不做任何更改（交互式运行会提供显示状态的选项）。
                *   如果请求的版本比已安装的版本更旧，则在触及任何软件包、锁定或服务之前拒绝，因为数据库不会回滚。要回退，请按照下面回滚部分所述恢复备份。
                *   如果请求的版本更新，则标记为升级。
            3.  软件包检查
                *   读取目标软件包所需的 BunkerWeb 和 NGINX 版本。
                *   保存并移除 `bunkerweb` 和 `nginx` 上的 `apt-mark hold` / `dnf versionlock`，以便可以安装目标版本。
                *   对两个软件包执行仅下载检查，因此缺失或无法解析的软件包会在停止任何服务之前中止升级。
            4.  （可选）自动升级前备份
                *   如果 `bwcli` 和调度器可用且启用了自动备份，它会通过内置的备份插件创建一个备份。
                *   目的地：您使用 `--backup-dir` 提供的目录或生成的路径，如 `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`。
                *   您可以使用 `--no-auto-backup` 禁用此功能（然后手动备份就成了您的责任）。
                *   如果备份命令失败，脚本会在替换软件包之前停止。交互式运行可以选择在没有备份的情况下继续。如果找不到 `bwcli` 或无法创建备份目录，则会打印警告、跳过备份并继续升级。
            5.  服务静默
                *   停止 `bunkerweb`、`bunkerweb-api`、`bunkerweb-ui` 和 `bunkerweb-scheduler`（正在运行的那些）以确保一致的升级（与手动过程建议相符）。
            6.  执行升级
                *   安装新的 BunkerWeb 软件包以及它所需的 NGINX 版本，即使 NGINX 已被锁定或版本锁定。
                *   重新应用锁定/版本锁定以冻结升级后的版本。
                *   重启升级前正在运行的服务。
            7.  完成与状态
                *   显示核心服务的 systemd 状态和后续步骤。
                *   替换应用程序代码和受管理的文件。您的配置文件保持不变，调度器在启动时会将数据库架构迁移到新版本。

            关键行为/说明：

            *   该脚本不会编辑您的 `/etc/bunkerweb/variables.env`，但调度器在以新版本启动时会运行数据库迁移（`alembic upgrade head`），并且数据库架构永远不会回滚。
            *   回滚需要经过验证的升级前备份。如果自动备份被跳过、失败或被禁用，请在升级前创建并检查手动备份，然后使用下面的回滚部分从中恢复。
            *   如果软件包安装失败，脚本会重启它停止的服务，并在能够验证软件包状态时恢复您原有的锁定或版本锁定。否则保持原样，并打印恢复命令。
            *   用于故障排除的日志保留在 `/var/log/bunkerweb/` 中。

        *   **基于模式的行为**：

            - 升级会保留您的安装类型。它读取标记文件 `/usr/share/bunkerweb/INSTALL_TYPE`，在没有该文件的旧主机上则根据 systemd 单元推断类型。要显式选择安装类型，请使用`--full`、`--manager`、`--worker`、`--scheduler-only`、`--ui-only` 或 `--api-only`。如果选择的类型与检测到的类型不同，还必须传入 `--force-type-change`。
            - 安装程序先验证参数，再检测是否需要升级。例如，在非交互模式下显式指定 `--worker` 时，必须同时传入 `--manager-ip`。升级时会跳过全新安装的配置步骤，并重新启动升级前处于活动状态的服务。

            回滚摘要：

            *   使用生成的备份目录（或您的手动备份）+ 回滚部分中的步骤来恢复数据库，然后重新安装以前的镜像/软件包版本并重新锁定软件包。

        *   **命令行选项**：

            您可以使用与安装相同的标志来驱动无人值守升级。与升级最相关的选项：

            | 选项                    | 目的                                                                  |
            | ----------------------- | --------------------------------------------------------------------- |
            | `-v, --version <X.Y.Z>` | 要升级到的目标 BunkerWeb 版本。                                       |
            | `-y, --yes`             | 非交互式（假定升级确认并启用自动备份，除非使用 `--no-auto-backup`）。 |
            | `--tui`                 | 强制使用 TUI（gum 或 whiptail）。若两者都无法安装则中止。             |
            | `--no-tui`              | 跳过所有 TUI 层级并使用纯文本提示。等同于 `BW_INSTALL_TUI=no`。       |
            | `--backup-dir <PATH>`   | 自动升级前备份的目的地。如果不存在则创建。                            |
            | `--no-auto-backup`      | 跳过自动备份（不推荐）。您必须有手动备份。                            |
            | `-q, --quiet`           | 抑制输出（与日志记录/监控结合使用）。                                 |
            | `-f, --force`           | 在不受支持的操作系统版本上继续。                                      |
            | `--dry-run`             | 显示检测到的环境、预期的操作，然后退出而不做任何更改。                |

            示例：

            ```bash
            # 交互式升级到 1.6.21~rc1（会提示备份）
            sudo ./install-bunkerweb.sh --version 1.6.21~rc1

            # 使用自动备份到自定义目录的非交互式升级
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --backup-dir /var/backups/bw-2025-01 -y

            # 静默无人值守升级（抑制日志）– 依赖默认的自动备份
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 -y -q

            # 执行一次空运行（计划）而不应用更改
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --dry-run

            # 跳过自动备份进行升级（不推荐）
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --no-auto-backup -y
            ```

            !!! warning "跳过备份"
                使用 `--no-auto-backup` 而没有经过验证的手动备份，可能会在升级遇到问题时导致不可逆转的数据丢失。请始终保留至少一个最近的、经过测试的备份。

    === "手动"

        1.  **备份数据库**：

            -   在进行数据库升级之前，请确保对数据库的当前状态进行完整备份。
            -   使用适当的工具备份整个数据库，包括数据、模式和配置。

            ??? warning "给红帽企业 Linux (RHEL) 8.10 用户的信息"
                如果您正在使用 **RHEL 8.10** 并计划使用**外部数据库**，您需要安装 `mysql-community-client` 包以确保 `mysqldump` 命令可用。您可以通过执行以下命令来安装该包：

                === "MySQL/MariaDB"

                    1.  **安装 MySQL 仓库配置包**

                        ```bash
                        sudo dnf install https://dev.mysql.com/get/mysql80-community-release-el8-9.noarch.rpm
                        ```

                    2.  **启用 MySQL 仓库**

                        ```bash
                        sudo dnf config-manager --enable mysql80-community
                        ```

                    3.  **安装 MySQL 客户端**

                        ```bash
                        sudo dnf install mysql-community-client
                        ```

                === "PostgreSQL"

                    4.  **安装 PostgreSQL 仓库配置包**

                        ```bash
                        dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
                        ```

                    5.  **安装 PostgreSQL 客户端**

                        ```bash
                        dnf install postgresql<version>
                        ```

            ```bash
            BACKUP_DIRECTORY=/path/to/backup/directory bwcli plugin backup save
            ```

        1.  **升级 BunkerWeb**：
            -   将 BunkerWeb 升级到最新版本。

                1.  **停止服务**：
                    ```bash
                    sudo systemctl stop bunkerweb
                    sudo systemctl stop bunkerweb-ui
                    sudo systemctl stop bunkerweb-scheduler
                    ```

                2.  **更新 BunkerWeb**：

                    === "Debian/Ubuntu"

                        首先，如果您之前锁定了 BunkerWeb 软件包，请解锁它：

                        您可以使用 `apt-mark showhold` 打印锁定的软件包列表

                        ```shell
                        sudo apt-mark unhold bunkerweb nginx
                        ```

                        然后，您可以更新 BunkerWeb 软件包：

                        ```shell
                        sudo apt update && \
                        sudo apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
                        ```

                        为了防止在执行 `apt upgrade` 时升级 BunkerWeb 软件包，您可以使用以下命令：

                        ```shell
                        sudo apt-mark hold bunkerweb nginx
                        ```

                        更多详细信息请参阅[Linux 集成页面](integrations.md#__tabbed_1_1)。

                    === "Fedora/RedHat"

                        首先，如果您之前锁定了 BunkerWeb 软件包，请解锁它：

                        您可以使用 `dnf versionlock list` 打印锁定的软件包列表

                        ```shell
                        sudo dnf versionlock delete package bunkerweb && \
                        sudo dnf versionlock delete package nginx
                        ```

                        然后，您可以更新 BunkerWeb 软件包：

                        ```shell
                        sudo dnf makecache && \
                        sudo dnf install -y --allowerasing bunkerweb-1.6.21~rc1
                        ```

                        为了防止在执行 `dnf upgrade` 时升级 BunkerWeb 软件包，您可以使用以下命令：

                        ```shell
                        sudo dnf versionlock add bunkerweb && \
                        sudo dnf versionlock add nginx
                        ```

                        更多详细信息请参阅[Linux 集成页面](integrations.md#__tabbed_1_3)。

                3.  **启动服务**：
                        ```bash
                        sudo systemctl start bunkerweb
                        sudo systemctl start bunkerweb-ui
                        sudo systemctl start bunkerweb-scheduler
                        ```
                        或者重启系统：
                        ```bash
                        sudo reboot
                        ```


        3.  **检查日志**：检查调度器服务的日志以确保迁移成功。

            ```bash
            journalctl -u bunkerweb --no-pager
            ```

        4.  **验证数据库**：通过检查新数据库容器中的数据和配置来验证数据库升级是否成功。
### 回滚 {#rollback}

!!! failure "如果出现问题"

    如果您在升级过程中遇到任何问题，您可以通过恢复在[步骤 1](#__tabbed_1_1)中创建的备份来回滚到数据库的先前版本。

    获取支持和更多信息：

    -   [订购专业支持](https://panel.bunkerweb.io/?utm_source=doc&utm_campaign=self)
    -   [在 GitHub 上创建问题](https://github.com/bunkerity/bunkerweb/issues)
    -   [加入 BunkerWeb Discord 服务器](https://discord.bunkerity.com)

=== "Docker"

    1.  **如果备份是 zip 文件，请先解压**。

        首先解压备份 zip 文件：

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2.  **恢复备份**。

        === "SQLite"

            1.  **删除现有的数据库文件。**

                ```bash
                docker exec -u 0 -i <scheduler_container> rm -f /var/lib/bunkerweb/db.sqlite3
                ```

            2.  **恢复备份。**

                ```bash
                docker exec -i <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
                ```

            3.  **修复权限。**

                ```bash
                docker exec -u 0 -i <scheduler_container> chown root:nginx /var/lib/bunkerweb/db.sqlite3
                docker exec -u 0 -i <scheduler_container> chmod 770 /var/lib/bunkerweb/db.sqlite3
                ```

            4.  **停止堆栈。**

                ```bash
                docker compose down
                ```

        === "MySQL/MariaDB"

            1.  **恢复备份。**

                ```bash
                docker exec -e MYSQL_PWD=<your_password> -i <database_container> mysql -u <username> <database_name> < /path/to/backup/directory/backup.sql
                ```

            2.  **停止堆栈。**

                ```bash
                docker compose down
                ```

        === "PostgreSQL"

            1.  **删除现有的数据库。**

                ```bash
                docker exec -i <database_container> dropdb -U <username> --force <database_name>
                ```

            2.  **重新创建数据库。**

                ```bash
                docker exec -i <database_container> createdb -U <username> <database_name>
                ```

            3.  **恢复备份。**

                ```bash
                docker exec -i <database_container> psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

            4.  **停止堆栈。**

                ```bash
                docker compose down
                ```

    3.  **降级 BunkerWeb**。

        ```yaml
        services:
            bunkerweb:
                image: bunkerity/bunkerweb:<old_version>
                ...
            bw-scheduler:
                image: bunkerity/bunkerweb-scheduler:<old_version>
                ...
            bw-autoconf:
                image: bunkerity/bunkerweb-autoconf:<old_version>
                ...
            bw-ui:
                image: bunkerity/bunkerweb-ui:<old_version>
                ...
        ```

    4.  **启动容器**。

        ```bash
        docker compose up -d
        ```

=== "All-in-one"

    Scheduler 在 `bunkerweb-aio` 容器内运行，因此恢复命令直接在其中执行。整个过程中都会保留 `/data` 卷（数据库、配置、插件、备份）——只回滚容器镜像。

    !!! tip "外部数据库后端"
        如果 AIO 使用外部数据库（`DATABASE_URI` 指向 MySQL/MariaDB/PostgreSQL），则不会使用 `/data` 下的 SQLite 文件。请使用常规工具恢复该外部数据库，或使用 **Docker** 标签页中指向数据库主机的 MySQL/MariaDB/PostgreSQL 命令，然后跳过下面的 SQLite 步骤。

    1.  **如果备份是 zip 文件，请先解压**。

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2.  **恢复备份**（内置 SQLite）：

        1.  **删除现有数据库文件。**

            ```bash
            docker exec -u 0 -i bunkerweb-aio rm -f /var/lib/bunkerweb/db.sqlite3
            ```

        2.  **恢复备份。**

            ```bash
            docker exec -i bunkerweb-aio sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            ```

        3.  **修正权限。**

            ```bash
            docker exec -u 0 -i bunkerweb-aio chown root:nginx /var/lib/bunkerweb/db.sqlite3
            docker exec -u 0 -i bunkerweb-aio chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

    3.  **回滚镜像**，复用同一个 `/data` 卷：

        === "docker run"

            3.  **停止并删除当前容器**（保留 `/data` 卷）：
                ```bash
                docker stop bunkerweb-aio
                docker rm bunkerweb-aio
                ```

            4.  **拉取旧镜像**：
                ```bash
                docker pull bunkerity/bunkerweb-all-in-one:<old_version>
                ```

            5.  **用与之前相同的选项、端口和 `/data` 卷重新创建容器**：
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:<old_version>
                ```

        === "Docker Compose"

            6.  **更新 Docker Compose 文件**以使用旧版 All-In-One 镜像：
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:<old_version>
                        ...
                ```

            7.  **重启容器**。`/data` 卷会自动重新挂载：
                ```bash
                docker compose down
                docker compose up -d
                ```

=== "Linux"

    4.  **如果备份是 zip 文件，请先解压**。

        首先解压备份 zip 文件：

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    5.  **停止服务**。

        ```bash
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    6.  **恢复备份**。

        === "SQLite"

            ```bash
            sudo rm -f /var/lib/bunkerweb/db.sqlite3
            sudo sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            sudo chown root:nginx /var/lib/bunkerweb/db.sqlite3
            sudo chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

        === "MySQL/MariaDB"

            ```bash
            mysql -u <username> -p <database_name> < /path/to/backup/directory/backup.sql
            ```

        === "PostgreSQL"

            1.  **删除现有的数据库。**

                ```bash
                dropdb -U <username> --force <database_name>
                ```

            2.  **重新创建数据库。**

                ```bash
                createdb -U <username> <database_name>
                ```

            3.  **恢复备份。**

                ```bash
                psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

    7.  **启动服务**。

        ```bash
        sudo systemctl start bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    8.  **降级 BunkerWeb**。
        -   按照[Linux 集成页面](integrations.md#linux)中升级 BunkerWeb 的相同步骤，将 BunkerWeb 降级到以前的版本。

## 从 1.5.X 升级

### 有什么变化？

#### 调度器

与 1.5.X 版本不同，调度器服务**不再使用*docker 套接字代理*来获取 BunkerWeb 的实例**。相反，它使用了新的 `BUNKERWEB_INSTANCES` 环境变量。

!!! info "关于 `BUNKERWEB_INSTANCES` 环境变量"

    这个新变量是一个以空格分隔的 BunkerWeb 实例列表，格式如下：`http://bunkerweb:5000 bunkerweb1:5000 bunkerweb2:5000 ...`。然后调度器将使用此列表来获取实例的配置并将配置发送给它们。

    *   `http://` 前缀是可选的。
    *   端口是可选的，默认为 `API_HTTP_PORT` 环境变量的值。
    *   `BUNKERWEB_INSTANCES` 环境变量的默认值是 `127.0.0.1`。

换句话说，新系统是完全不可知和通用的：调度器负责管理一个 BunkerWeb 实例列表，并且不需要关心环境。

!!! tip "Autoconf/Kubernetes/Swarm 集成"

    如果您正在使用 `Autoconf`、`Kubernetes` 或 `Swarm` 集成，您可以将 `BUNKERWEB_INSTANCES` 环境变量设置为空字符串（这样它就不会尝试将配置发送到默认的 `127.0.0.1`）。

    **实例将由控制器自动获取**。您还可以向列表中添加自定义实例，这些实例可能不会被控制器选中。

自 `1.6` 版本起，调度器还拥有一个新的[内置健康检查系统](concepts.md)，它将检查实例的健康状况。如果一个实例变得不健康，调度器将停止向其发送配置。如果该实例恢复健康，调度器将再次开始向其发送配置。

#### BunkerWeb 容器

另一个重要的变化是，以前在 BunkerWeb 容器上声明的**设置**现在在调度器上声明。这意味着您必须将您的设置从 BunkerWeb 容器移动到调度器容器。

虽然设置现在在调度器容器上声明，但**您仍然需要在 BunkerWeb 容器上声明与 API 相关的强制性设置**，例如 `API_WHITELIST_IP` 设置，它用于将调度器的 IP 地址列入白名单，以便它可以将配置发送到实例。如果您使用 `API_TOKEN`，您还必须在 BunkerWeb 容器上设置它（并在调度器上镜像它）以允许经过身份验证的 API 调用。

!!! warning "BunkerWeb 的容器设置"

    您在 BunkerWeb 容器上声明的每个与 API 相关的设置**都必须在调度器容器上镜像**，以便它能继续工作，因为配置将被调度器生成的配置覆盖。

#### 默认值和新设置

我们尽力不更改默认值，但我们添加了许多其他设置。强烈建议阅读文档的[安全调整](advanced.md#security-tuning)和[设置](features.md)部分。

!!! warning "`MODSECURITY_CRS_PLUGIN_URLS` 已重命名为 `MODSECURITY_CRS_PLUGINS`"

    如果您设置了 `MODSECURITY_CRS_PLUGIN_URLS`，并在 1.6.18 之前于 PostgreSQL、MariaDB 或 MySQL 上升级到 1.6，则已存储的值会丢失。请检查 `MODSECURITY_CRS_PLUGINS`，如果为空，请重新设置。从 1.6.18 起，升级时会保留这些值。

#### 模板

我们添加了一个名为**模板**的新功能。模板提供了一种结构化和标准化的方法来定义设置和自定义配置，有关更多信息，请查看[概念/模板](concepts.md#templates)部分。

#### Autoconf 命名空间

我们向自动配置集成添加了**命名空间**功能。命名空间允许您对实例进行分组，并仅对它们应用设置。根据您的集成，查看以下部分以获取更多信息：

-   [Autoconf/namespaces](integrations.md#namespaces)
-   [Kubernetes/namespaces](integrations.md#namespaces_1)
-   [Swarm/namespaces](integrations.md#namespaces_2)

### 步骤

1.  **备份数据库**：
    -   在进行数据库升级之前，请确保对数据库的当前状态进行完整备份。
    -   使用适当的工具备份整个数据库，包括数据、模式和配置。

    === "1.5.7 及更高版本"

        === "Docker"

            ```bash
            docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory <scheduler_container> bwcli plugin backup save
            ```

            ```bash
            docker cp <scheduler_container>:/path/to/backup/directory /path/to/backup/directory
            ```

        === "Linux"

            ??? warning "给红帽企业 Linux (RHEL) 8.10 用户的信息"
                如果您正在使用 **RHEL 8.10** 并计划使用**外部数据库**，您需要安装 `mysql-community-client` 包以确保 `mysqldump` 命令可用。您可以通过执行以下命令来安装该包：

                === "MySQL/MariaDB"

                    1.  **安装 MySQL 仓库配置包**

                        ```bash
                        sudo dnf install https://dev.mysql.com/get/mysql80-community-release-el8-9.noarch.rpm
                        ```

                    2.  **启用 MySQL 仓库**

                        ```bash
                        sudo dnf config-manager --enable mysql80-community
                        ```

                    3.  **安装 MySQL 客户端**

                        ```bash
                        sudo dnf install mysql-community-client
                        ```

                === "PostgreSQL"

                    4.  **安装 PostgreSQL 仓库配置包**

                        ```bash
                        dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
                        ```

                    5.  **安装 PostgreSQL 客户端**

                        ```bash
                        dnf install postgresql<version>
                        ```

            ```bash
            BACKUP_DIRECTORY=/path/to/backup/directory bwcli plugin backup save
            ```

    === "1.5.6 及更早版本"

        === "SQLite"

            === "Docker"

                我们首先需要在容器中安装 `sqlite` 包。

                ```bash
                docker exec -u 0 -it <scheduler_container> apk add sqlite
                ```

                然后，备份数据库。

                ```bash
                docker exec -it <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 ".dump" > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                sqlite3 /var/lib/bunkerweb/db.sqlite3 ".dump" > /path/to/backup/directory/backup.sql
                ```

        === "MariaDB"

            === "Docker"

                ```bash
                docker exec -it -e MYSQL_PWD=<database_password> <database_container> mariadb-dump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                MYSQL_PWD=<database_password> mariadb-dump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

        === "MySQL"

            === "Docker"

                ```bash
                docker exec -it -e MYSQL_PWD=<database_password> <database_container> mysqldump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                MYSQL_PWD=<database_password> mysqldump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

        === "PostgreSQL"

            === "Docker"

                ```bash
                docker exec -it -e PGPASSWORD=<database_password> <database_container> pg_dump -U <username> -d <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                PGPASSWORD=<database_password> pg_dump -U <username> -d <database_name> > /path/to/backup/directory/backup.sql
                ```

2.  **升级 BunkerWeb**：
    -   将 BunkerWeb 升级到最新版本。

        === "Docker"

            1.  **更新 Docker Compose 文件**：更新 Docker Compose 文件以使用新版本的 BunkerWeb 镜像。
                ```yaml
                services:
                    bunkerweb:
                        image: bunkerity/bunkerweb:1.6.21-rc1
                        ...
                    bw-scheduler:
                        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
                        ...
                    bw-autoconf:
                        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
                        ...
                    bw-ui:
                        image: bunkerity/bunkerweb-ui:1.6.21-rc1
                        ...
                ```

            2.  **重启容器**：重启容器以应用更改。
                ```bash
                docker compose down
                docker compose up -d
                ```

        === "Linux"

            3.  **停止服务**：
                ```bash
                sudo systemctl stop bunkerweb
                sudo systemctl stop bunkerweb-ui
                sudo systemctl stop bunkerweb-scheduler
                ```

            4.  **更新 BunkerWeb**：

                === "Debian/Ubuntu"

                    首先，如果您之前锁定了 BunkerWeb 软件包，请解锁它：

                    您可以使用 `apt-mark showhold` 打印锁定的软件包列表

                    ```shell
                    sudo apt-mark unhold bunkerweb nginx
                    ```

                    然后，您可以更新 BunkerWeb 软件包：

                    ```shell
                    sudo apt update && \
                    sudo apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
                    ```

                    为了防止在执行 `apt upgrade` 时升级 BunkerWeb 软件包，您可以使用以下命令：

                    ```shell
                    sudo apt-mark hold bunkerweb nginx
                    ```

                    更多详细信息请参阅[Linux 集成页面](integrations.md#__tabbed_1_1)。

                === "Fedora/RedHat"

                    首先，如果您之前锁定了 BunkerWeb 软件包，请解锁它：

                    您可以使用 `dnf versionlock list` 打印锁定的软件包列表

                    ```shell
                    sudo dnf versionlock delete package bunkerweb && \
                    sudo dnf versionlock delete package nginx
                    ```

                    然后，您可以更新 BunkerWeb 软件包：

                    ```shell
                    sudo dnf makecache && \
                    sudo dnf install -y --allowerasing bunkerweb-1.6.21~rc1
                    ```

                    为了防止在执行 `dnf upgrade` 时升级 BunkerWeb 软件包，您可以使用以下命令：

                    ```shell
                    sudo dnf versionlock add bunkerweb && \
                    sudo dnf versionlock add nginx
                    ```

                    更多详细信息请参阅[Linux 集成页面](integrations.md#__tabbed_1_3)。

            5.  **启动服务**：
                    ```bash
                    sudo systemctl start bunkerweb
                    sudo systemctl start bunkerweb-ui
                    sudo systemctl start bunkerweb-scheduler
                    ```
                    或者重启系统：
                    ```bash
                    sudo reboot
                    ```


3.  **检查日志**：检查调度器服务的日志以确保迁移成功。

    === "Docker"

        ```bash
        docker compose logs <scheduler_container>
        ```

    === "Linux"

        ```bash
        journalctl -u bunkerweb --no-pager
        ```

4.  **验证数据库**：通过检查新数据库容器中的数据和配置来验证数据库升级是否成功。

### 回滚

!!! failure "如果出现问题"

    如果您在升级过程中遇到任何问题，您可以通过恢复在[步骤 1](#__tabbed_1_1)中创建的备份来回滚到数据库的先前版本。

    获取支持和更多信息：

    -   [订购专业支持](https://panel.bunkerweb.io/?utm_source=doc&utm_campaign=self)
    -   [在 GitHub 上创建问题](https://github.com/bunkerity/bunkerweb/issues)
    -   [加入 BunkerWeb Discord 服务器](https://discord.bunkerity.com)

=== "Docker"

    1.  **如果备份是 zip 文件，请先解压**。

        首先解压备份 zip 文件：

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2.  **恢复备份**。

        === "SQLite"

            1.  **删除现有的数据库文件。**

                ```bash
                docker exec -u 0 -i <scheduler_container> rm -f /var/lib/bunkerweb/db.sqlite3
                ```

            2.  **恢复备份。**

                ```bash
                docker exec -i <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
                ```

            3.  **修复权限。**

                ```bash
                docker exec -u 0 -i <scheduler_container> chown root:nginx /var/lib/bunkerweb/db.sqlite3
                docker exec -u 0 -i <scheduler_container> chmod 770 /var/lib/bunkerweb/db.sqlite3
                ```

            4.  **停止堆栈。**

                ```bash
                docker compose down
                ```

        === "MySQL/MariaDB"

            1.  **恢复备份。**

                ```bash
                docker exec -e MYSQL_PWD=<your_password> -i <database_container> mysql -u <username> <database_name> < /path/to/backup/directory/backup.sql
                ```

            2.  **停止堆栈。**

                ```bash
                docker compose down
                ```

        === "PostgreSQL"

            1.  **删除现有的数据库。**

                ```bash
                docker exec -i <database_container> dropdb -U <username> --force <database_name>
                ```

            2.  **重新创建数据库。**

                ```bash
                docker exec -i <database_container> createdb -U <username> <database_name>
                ```

            3.  **恢复备份。**

                ```bash
                docker exec -i <database_container> psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

            4.  **停止堆栈。**

                ```bash
                docker compose down
                ```

    3.  **降级 BunkerWeb**。

        ```yaml
        services:
            bunkerweb:
                image: bunkerity/bunkerweb:<old_version>
                ...
            bw-scheduler:
                image: bunkerity/bunkerweb-scheduler:<old_version>
                ...
            bw-autoconf:
                image: bunkerity/bunkerweb-autoconf:<old_version>
                ...
            bw-ui:
                image: bunkerity/bunkerweb-ui:<old_version>
                ...
        ```

    4.  **启动容器**。

        ```bash
        docker compose up -d
        ```

=== "Linux"

    4.  **如果备份是 zip 文件，请先解压**。

        首先解压备份 zip 文件：

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    5.  **停止服务**。

        ```bash
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    6.  **恢复备份**。

        === "SQLite"

            ```bash
            sudo rm -f /var/lib/bunkerweb/db.sqlite3
            sudo sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            sudo chown root:nginx /var/lib/bunkerweb/db.sqlite3
            sudo chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

        === "MySQL/MariaDB"

            ```bash
            mysql -u <username> -p <database_name> < /path/to/backup/directory/backup.sql
            ```

        === "PostgreSQL"

            1.  **删除现有的数据库。**

                ```bash
                dropdb -U <username> --force <database_name>
                ```

            2.  **重新创建数据库。**

                ```bash
                createdb -U <username> <database_name>
                ```

            3.  **恢复备份。**

                ```bash
                psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

    7.  **启动服务**。

        ```bash
        sudo systemctl start bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    8.  **降级 BunkerWeb**。
        -   按照[Linux 集成页面](integrations.md#linux)中升级 BunkerWeb 的相同步骤，将 BunkerWeb 降级到以前的版本。

## 验证发行版

在安装或升级之前，请先检查所下载的内容。发行版在三个层面上签名：

- Git 标签由发布负责人的 GPG 密钥签名，GitHub 无法验证的标签，发布工作流会拒绝构建；
- 容器镜像和 Linux 软件包带有已签名的构建来源证明（attestation），由发布工作流自身创建；
- GitHub Release 列出了每个软件包的 SHA-256 校验和。

证明采用无密钥方式：使用 [Sigstore](https://www.sigstore.dev/) 和 GitHub Actions 工作流的身份，因此任何地方都不存在私有签名密钥。验证方会检查该制品是否由 `bunkerity/bunkerweb` 的 `.github/workflows/release.yml` 针对该发布标签、基于被标记的提交构建。

!!! info "证明从 1.6.18 rc2 开始提供"
    更早的版本只有已签名的标签。以下命令需要 [GitHub CLI](https://cli.github.com/) 2.68 或更高版本，并已通过 `gh auth login` 登录。

这些命令共用两个变量。请将它们设置为要验证的版本：

```bash
VERSION=1.6.21~rc1
TAG="v${VERSION//\~/-}"
```

### 标签签名

发布负责人的公钥发布在他们的 GitHub 账户上。GPG 提示该密钥未经认证属于正常现象：请改为将其输出的指纹与下面的两个指纹进行比对。

```bash
curl -fsSL https://github.com/TheophileDiot.gpg | gpg --import
curl -fsSL https://github.com/fl0ppy-d1sk.gpg | gpg --import

git init -q bunkerweb-verify && cd bunkerweb-verify
git fetch --depth 1 https://github.com/bunkerity/bunkerweb.git tag "$TAG"
git verify-tag "$TAG"
```

输出必须包含 `Good signature`，以及创建该标签的发布负责人的主密钥指纹：Théophile Diot 为 `4821 439D 531B 030E 5DCC  F1F7 7C44 E4D7 7426 28F8`，Florian Pitance 为 `BBB2 5DF4 31F9 C568 D56C  748D D34B 4FF9 11F7 40D1`。

### 容器镜像

证明与镜像索引的摘要（digest）绑定，因此在 Docker Hub、GitHub Container Registry 和 GitLab 镜像站上完全一致。先输出您所拉取镜像的摘要，再进行验证：

```bash
docker buildx imagetools inspect "bunkerity/bunkerweb:${TAG#v}" --format '{{json .Manifest.Digest}}'

gh attestation verify "oci://docker.io/bunkerity/bunkerweb:${TAG#v}" \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref "refs/tags/$TAG"
```

`Verification succeeded!` 表示该摘要由发布工作流针对此标签签名。如果镜像没有证明，或由其他工作流或仓库签名，命令会失败。更换镜像名称即可检查 `bunkerweb-scheduler`、`bunkerweb-autoconf`、`bunkerweb-ui`、`bunkerweb-api` 或 `bunkerweb-all-in-one`；检查其他镜像仓库时请使用 `ghcr.io/bunkerity/...` 或 `registry.gitlab.com/bunkerity/bunkerweb/...`。使用 `oci://docker.io/bunkerity/bunkerweb@sha256:<digest>` 可精确验证您正在运行的镜像。

### Linux 软件包

软件包发布在 packagecloud 上。下载您要安装的 `.deb` 或 `.rpm` 文件并验证：

```bash
gh attestation verify ./bunkerweb_${VERSION}-1_amd64.deb \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref "refs/tags/$TAG"
```

Release 还在 `release-manifest.json` 中列出了每个软件包的 SHA-256 校验和。先用清单自带的校验和检查清单，再用清单检查软件包，并选择与您的发行版（`ubuntu`、`ubuntu-noble`、`ubuntu-jammy`、`debian-bookworm`、`debian-trixie`、`fedora-44`、`fedora-45`、`rhel-8`、`rhel-9` 或 `rhel-10`）和平台（`linux/amd64` 或 `linux/arm64`）对应的条目：

```bash
curl -fsSL -O "https://github.com/bunkerity/bunkerweb/releases/download/${TAG}/release-manifest.json" \
  -O "https://github.com/bunkerity/bunkerweb/releases/download/${TAG}/release-manifest.json.sha256"
sha256sum -c release-manifest.json.sha256

jq -r '.packages[] | select(.distro == "debian-bookworm" and .platform == "linux/amd64") | "\(.sha256)  \(.filename)"' release-manifest.json | sha256sum -c
```

请在包含该软件包的目录中运行最后一条命令。清单只列出校验和：证明才是确认软件包由谁构建的依据。

GitHub 发行版还附带 `bunkerweb-${TAG#v}.intoto.jsonl`，其中包含每个镜像和每个软件包的证明包。`gh attestation verify <文件> --bundle bunkerweb-${TAG#v}.intoto.jsonl --repo bunkerity/bunkerweb` 可依据该文件验证已下载的软件包，无需从 GitHub 获取其证明。
