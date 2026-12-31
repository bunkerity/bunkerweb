# 升级

!!! warning "重建 Web UI 容器时若无持久化 `/data`，2FA 将丢失"
    先 `docker compose down` 再 `up` 会替换 `bw-ui` 容器的文件系统，而用于解密所有已存储 TOTP 密钥的密钥正保存在那里。若未在 `/data` 上挂载卷，管理员绑定会被丢弃，所有用户都必须重新绑定。升级**之前**请确认您的 `bw-ui` 服务已挂载该卷——参见[重建容器后 2FA 会丢失](web-ui.md)。

## 从 1.6.X 升级

!!! info "哪些 1.6 数据库可以升级"

    由 1.6.16、其任一候选版本（1.6.16~rc1 至 1.6.16~rc4）、1.6.17~rc1、1.6.17~rc2、1.6.17、1.6.18~rc1 至 1.6.18~rc5、1.6.18、1.6.19~rc1、1.6.19~rc2、1.6.19、1.6.20 或 1.6.21~rc1 写入的数据库，可以像其他 1.6 数据库一样升级到 1.7：迁移链包含上述每一个修订版本，迁移会在首次启动时运行。可升级的最新稳定版本为 1.6.20。

### 重大变更 {#breaking-changes}

!!! warning "`REDIS_SSL_VERIFY` 现在默认改为 `yes`"

    启用 `REDIS_SSL` 时，Redis/Valkey 客户端此前会接受**任意**证书：`REDIS_SSL_VERIFY` 文档中记载的默认值是 `yes`，但实际出厂默认值是 `no`，因此 TLS 协商时从未真正验证服务器。代码现已与文档一致。

    只有当以下条件**全部**满足时才会受到影响：`REDIS_SSL: "yes"`、Redis 或 Valkey 服务器提供的是自签名或其他不受信任的证书，并且你从未显式设置过 `REDIS_SSL_VERIFY`。在这种情况下，升级后连接会失败。

    要么信任服务器的 CA，要么显式恢复之前的行为：

    ```yaml
    REDIS_SSL_VERIFY: "no"
    ```

!!! warning "`LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` 现在按文档工作"

    1.6 对此设置的处理方向相反；如果运营者设置 `no` 以启用公共后缀列表检查，则必须设置为 `yes`（默认值）。在默认值 `yes` 下，检查现在会真正运行，因此不会再请求名称本身就是公共后缀的证书。

!!! warning "job broker 现在与 WAF 数据存储是独立实例"

    BunkerWeb 将 Redis/Valkey 用于两项互不相关的任务，二者所需配置相互矛盾：

    | 角色 | 设置 | 原因 |
    |------|---------|-----|
    | **Job broker** (`CELERY_BROKER_URL`) | `maxmemory-policy noeviction` | 它持有阻止两个 worker 同时推送配置的正确性租约（correctness lease）。这些键*带有* TTL，因此任何 `volatile-*` 策略都可能在租约生效期间将其淘汰。 |
    | **WAF 数据存储** (`USE_REDIS` / `REDIS_*`) | `maxmemory-policy volatile-lru`（推荐） | 设置内存上限并允许淘汰：丢失临时计数器比拒绝写入的代价更低。这不是强制要求；不设上限的 Redis 不会淘汰键，也可以使用。但数据存储通常这样配置，而任务代理不能如此。 |

    `maxmemory-policy` 是按服务器而非按数据库设置的，因此一个实例无法同时满足两种角色——把两种角色指向同一服务器上不同的数据库编号并不能将它们分开。多容器堆栈运行专用 `bw-jobs-broker`；AIO 镜像在回环端口 `6380` 上管理独立任务代理，Linux 安装器则可配置端口从 `6380` 起选择的 `bunkerweb-broker` 服务。

    **如果你使用安装器升级，这一切都会自动处理。** 它会配置 broker，将 `CELERY_BROKER_URL` 写入 `/etc/bunkerweb/variables.env`，并且不会改动未修改过的发行版自带 Redis（由于未设置 `maxmemory`，它从不淘汰任何数据，因此此前从未出过问题）。

    **如果你使用普通的 `apt`/`dnf` 升级，并且手动设置了 Redis 密码**，那么你会受到影响，后台任务已经在静默失败。worker 和 API 默认使用未认证的 `redis://127.0.0.1:6379/0`，因此设置了密码保护的服务器会返回 `NOAUTH`：`POST /jobs/dispatch` 返回 502，worker 保持 `active` 状态但不消费任何任务。在该状态下不会有证书续期、封禁列表刷新，也不会有备份。可通过以下命令检查：

    ```bash
    journalctl -u bunkerweb-worker | grep -i 'NOAUTH\|AuthenticationError'
    ```

    容器和 Linux 的进一步诊断见[后台任务始终不运行](troubleshooting.md#background-jobs)。

    **修复认证前，先确认这是专用且不会淘汰键的任务代理。** 如果端口 `6379` 运行的是会淘汰键的 WAF 数据存储，请通过 [Linux 安装器](integrations.md#easy-installation-script) 配置独立任务代理，或自行配置使用 `maxmemory-policy noeviction` 的代理，并使用其实际地址和端口。下方的 `6379` 示例仅适用于专门执行任务的发行版 Redis；给会淘汰键的数据存储添加密码，并不能使它成为安全的任务代理。

    然后在 `/etc/bunkerweb/variables.env` 中为任务代理配置自己的凭据——一次写入即可覆盖两个组件，因为 Worker 和 API 都会先读取该文件，再读取各自的文件：

    ```bash
    CELERY_BROKER_URL=redis://:<password>@127.0.0.1:6379/0
    ```

    ```bash
    systemctl restart bunkerweb-worker bunkerweb-api
    ```

    TLS 通过 `rediss://` scheme 提供支持。**请显式设置 `ssl_cert_reqs`**——裸 `rediss://` URL 会在不验证服务器证书的情况下协商 TLS：

    ```bash
    CELERY_BROKER_URL=rediss://:<password>@broker.example.com:6379/0?ssl_cert_reqs=required
    ```

!!! warning "部分安装未启用 Celery worker"

    `bunkerweb-worker` 和 `bunkerweb-worker-heavy` 分别在 `default` 和 `heavy` 队列上执行 scheduler 派发的每一个 job——参见[Worker 队列隔离](concepts.md#worker-queue-isolation)。在安装器推迟服务启动的安装场景中——`--redis`、外部数据库、CrowdSec、自定义 DNS 解析器，以及每种 `--manager` 安装——它们从未被启用，因此整个 stack 健康启动却完全不运行任何后台任务。安装器现在会在这些路径上把两个单元都和 scheduler 一起启用，升级后凡是涉及其配置的改动都需要重启这两个单元。升级后请验证：

    ```bash
    systemctl is-enabled bunkerweb-worker bunkerweb-worker-heavy
    systemctl is-active bunkerweb-worker bunkerweb-worker-heavy
    ```

    如果其中一个缺失或处于空闲状态，请参见[后台任务从不运行](troubleshooting.md#background-jobs)。

!!! warning "Docker、autoconf 和 Kubernetes 堆栈需要三个新组件"

    1.6 堆栈包含 `bunkerweb` 和 `bw-scheduler`。1.7 还需要 **API**、**Worker** 和**任务代理**：Compose 堆栈中的 `bw-api`、`bw-worker`、`bw-jobs-broker`，或 Kubernetes 中的 `bunkerweb-api`、`bunkerweb-worker`、`bunkerweb-jobs-broker`。Worker 执行以前由调度器进程直接运行的所有任务，任务代理传递派发消息。每个 BunkerWeb 组件都获得 `API_URL`、`API_TOKEN` 和 `CELERY_BROKER_URL`，`bunkerweb` 实例还需要挂载到 `/data` 的 `bw-instance-data` 卷。

    仅修改镜像标签会留下一个显示健康却**完全不运行后台任务**的堆栈：没有证书续期、封禁列表刷新或备份（[诊断方法](troubleshooting.md#background-jobs)）。请使用对应集成的 1.7 参考堆栈重新部署：[Docker](integrations.md#docker)、[Docker autoconf](integrations.md#docker-autoconf)、[Kubernetes](integrations.md#kubernetes) 或 [Swarm](integrations.md#swarm)。各数据库引擎的参考文件位于仓库的 [`misc/integrations`](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations)。

    **All-In-One 镜像不受此影响**：它在单个容器内管理 API、Worker 和专用内嵌 Redis 任务代理。保留 `/data` 并替换容器即可完成升级，无需新增组件。

!!! danger "含空白、`;`、`{` 或 `}` 的 location 值现在会被拒绝，并回退到 `/`"

    `REVERSE_PROXY_URL`、`GRPC_URL` 和 `REDIRECT_FROM` 在 1.6.14 及之前接受任意值；1.6.15 及更高版本已经拒绝同样的值。这些设置会拒绝可能让值逃出所生成 `location` 块的字符。开头的 `~ `、`~* `、`^~ ` 或 `= ` 仍可用作 NGINX location 修饰符，但其后的这一个空格是整个值中唯一允许的空白字符，尾部空格也不允许；`;`、`{`、`}` 一律不允许。

    被拒绝的值不会让渲染失败。BunkerWeb 记录警告 (`Ignoring variable REVERSE_PROXY_URL_1 : ...`)，设置保留默认值；三者的默认值都是 `/`，因此规则会移到站点根路径，而不是您配置的路径。常见情况是带量词的正则 location，如 `^/v[0-9]{1,3}/`。

    升级前，在 Compose 文件、`variables.env`、容器标签、Kubernetes 注解等设置来源中检查：

    ```bash
    grep -rInE '(REVERSE_PROXY_URL|GRPC_URL|REDIRECT_FROM)[A-Z_0-9]*[:=].*[;{}]' .
    ```

    此命令查找含 `;`、`{`、`}` 的值。含空格的值也会被拒绝，除非空格仅用于分隔开头的 `~`、`~*`、`^~`、`=` 与路径；这些值请人工检查。

    此命令只检查文件。通过 Web UI 或 API 设置的值保存在数据库中，在渲染配置或保存无关设置时不会重新验证，因此升级后继续有效且**不会提示**。后续操作有三种不同表现：

    - **JSON 设置载荷会整体验证。** `POST`/`PATCH /services` 和 `PATCH /global_settings` 检查发送的每个键，无论是否修改；读取后原样回写旧值也会返回 `400` 并指出键名。这些路由使用不带服务前缀的键：`REVERSE_PROXY_URL_1`，不是 `www.example.com_REVERSE_PROXY_URL_1`。`MULTISITE=no` 时三项设置是全局设置，适用 `PATCH /global_settings`。
    - **保存完整配置时，会与数据库比较并跳过未变化的键**：包括 Web UI 服务和全局设置页、autoconf、调度器环境同步、`PUT /global_settings/config`。打开服务页再保存不会发现原有无效值。来自标签或 `variables.env` 的值不同：autoconf 和 Configurator 每次完整读取各自来源，非法值会被丢弃并记录日志，然后回退到默认值，因此上面的文件检查很重要。
    - **UI 实际检查某字段时**（因为您修改了它），不会拒绝整次保存。它将此字段恢复到数据库原值，显示 `Variable <key> is not valid.`，保存其余设置，现在会用与之匹配的橙色提示说明被拒绝的值的数量，来报告保存结果本身，而不是无条件显示成功提示。

    这些行为都不会主动帮您找出旧值。请人工核查 UI 管理服务中的 `REVERSE_PROXY_URL`、`GRPC_URL` 和 `REDIRECT_FROM`。

!!! warning "`GET /bans` 现在从数据库返回结果"

    1.7 将封禁存储在数据库中，重启后仍然保留；控制平面的 `GET /bans` 返回此持久列表。以前返回的各实例当前共享内存中的实际封禁已原样移到 `GET /bans/instances`。1.6 自动化继续调用 `GET /bans` 不会报错，但结果含义已经变化，请明确调整调用端点。

!!! info "`HTTP_PORT` 和 `HTTPS_PORT` 现在可按服务设置"

    两者的上下文从 `global` 改为 `multisite`，因此现在接受 `www.example.com_HTTPS_PORT=9443`，而 1.6 会以 “context of ... isn't multisite” 拒绝。现有配置的渲染不变：全局值仍是每个服务的默认值。服务现在可以声明自己的列表，该列表会**替换**此服务继承的全局列表，而不是追加。

!!! warning "Swarm：`NAMESPACES` 现在也会过滤自定义配置"

    在 1.7 之前，`NAMESPACES` 会过滤 Swarm 控制器的事件路径及其服务发现，但**不会**过滤其配置发现：
    无论属于哪个命名空间，daemon 上的每个 autoconf 都会收集全局的 `docker config` 对象。1.7 现在也
    将该过滤器应用于配置，这本来就是 Docker 集成一直以来的做法。如果您设置了 `NAMESPACES`，而您的
    配置对象没有携带 `bunkerweb.NAMESPACE` 标签，那么升级后这些配置**将不再被应用，且不会报错**——
    携带 allow/deny 块的自定义片段会直接从生成的配置中消失。

    请为每个您希望被应用的配置对象打上标签。Swarm 的配置是不可变的——`docker config` 没有 `update`
    动作——因此每个配置都必须以新名称重新创建，并通过 `docker service update
    --config-rm/--config-add` 重新指向。升级前可用以下命令找出受影响的对象：

    ```bash
    docker config ls -q | xargs -r docker config inspect --format '{{.Spec.Name}} {{.Spec.Labels}}'
    ```

!!! info "Docker Swarm 在 1.7 中重新获得支持"

    Swarm 集成在 1.6 中被标记为已弃用，在 1.7 中重新获得支持。为 1.6 发布的堆栈在 1.7 上**无法**启动：
    它既没有 `bw-api` 也没有 `bw-worker`，导致 `bw-autoconf` 永远等待一个从未启动的 API，也没有任何
    后台任务运行。请从 [1.7 参考堆栈](integrations.md#swarm) 重新部署，而不是编辑旧的堆栈，并注意它
    携带的三项新要求：为拥有卷的服务打上 `bw-state=true` 节点标签、`bunkerweb` 服务使用
    `mode: global`，以及使用 `mode: host` 发布端口。

!!! warning "每个 API 调用上的 HTTP Basic 凭据现在都计入 `API_RATE_LIMIT_AUTH`"

    携带 HTTP Basic 凭据的请求现在会在每个路由上计入 `API_RATE_LIMIT_AUTH`（默认 `10r/m`），每个客户端共用一个额度，并叠加在路由限制之上。每次调用都发送 Basic 凭据的脚本会被限制为 `10r/m` 而不是 `100r/m`，并开始收到 `429`。

    请提高 `API_RATE_LIMIT_AUTH`，或先调用一次 `POST /auth`，之后的调用把返回的 Biscuit token 作为 `Bearer` token 发送。使用管理员 `API_TOKEN` 的请求不受限制，因此 Web UI、Scheduler 和 Worker 不受影响。参见[速率限制](api.md#rate-limiting)。

!!! warning "未勾选“记住我”的登录会随浏览器关闭而结束"

    “记住我”未勾选（且 `ALWAYS_REMEMBER` 为 `no`）的登录，其 Web UI 会话 Cookie 不再带有过期日期：浏览器关闭时会丢弃它，用户需要重新登录。服务器端的有效期（`SESSION_LIFETIME_HOURS`、`SESSION_ABSOLUTE_HOURS`）不变。升级前存储的会话和 PRO SSO 登录保留其 Cookie。TOTP 验证码或安全密钥被接受后，会话 ID 也会被更新。

!!! warning "已解决的 antibot 挑战会再次被要求，白名单判定会被重建"

    已解决的 antibot 挑战现在绑定到签发它的服务、提供者以及验证器设置（JavaScript 难度，或提供者的凭据和 URL）。升级前解决的会话不带其中任何一项，因此每位访客都要再解决一次挑战。更改其中任一设置后，或访客把该会话出示给另一个服务时，也会出现同样的情况。

    白名单和 antibot 的忽略缓存现在分别以服务名称、检查类型和值作为键。升级前缓存的判定不会被复用：每个客户端都会再次与列表匹配。

!!! warning "国家查询失败时，`WHITELIST_COUNTRY` 会拒绝请求"

    设置了 `WHITELIST_COUNTRY` 时，无法解析国家的请求（GeoIP 数据库不可读、地址未知）现在会被拒绝，而不是通过允许列表，且该结果不会被缓存。只使用 `BLACKLIST_COUNTRY` 的服务不变。在依赖允许列表之前，请检查 GeoIP 数据库能否加载（参见 [GeoIP](features.md#geoip) 插件）。

!!! warning "ModSecurity 升级到 v3.0.19，并在 access 阶段检查请求"

    BunkerWeb 附带 ModSecurity v3.0.19 和连接器 ModSecurity-nginx v1.0.6，两者均为上游的安全版本。连接器现在在 access 阶段（位于 Lua 插件之后）而不是 rewrite 阶段检查请求。在依赖自定义规则或 location 之前，请先检查这些变化：

    - rewrite 阶段中直接作出响应的 `return` 不会被检查。NGINX 在 access 阶段之前拒绝的请求，在 NGINX 为其提供 `error_page` 时会被检查。
    - 内部重定向（`try_files`、`index`、`X-Accel-Redirect`）会在新的事务中，使用其目标 location 的规则重新检查。两个 location 都继承的规则会运行两次，因此持久集合中的计数器会更新两次，审计日志会得到两条记录。
    - BunkerWeb 提供的静态文件和缓存响应会忽略 `Range` 和 `If-Range`，并去掉 `Accept-Ranges`：客户端得到完整响应（200 而不是 206）。未缓存的代理请求仍会把 `Range` 转发给后端。如果某个路径需要字节范围，请参见 [Range 请求](features.md#modsecurity)。
    - 带有格式错误或重复的部分头的 multipart 上传会被拒绝并返回 400（`REQBODY_ERROR`，规则 200002），这类请求体的任何部分都不会进入 `ARGS`、`ARGS_POST` 或 `FILES`。
    - 在自定义规则中，正则排除（`!ARGS:/re/`）只移除它所指集合的目标，并且即使设置了 `SecRequestBodyAccess Off`，阶段 2 的规则也会运行：此前关闭了请求体访问的服务会第一次看到 CRS 异常评分拦截（规则 949110）。

    这两个版本还改变了哪些请求可以通过，以及客户端收到什么：

    - 以下请求以 400 拒绝（报告中的原因为 `modsecurity-body`；检测模式下仅记录并放行）：
        - 带有 `DOCTYPE` 内部子集、版本不是 `1.0`，或使用与 ASCII 不兼容的编码（Shift_JIS、Big5、GBK、UTF-7）的 XML。
        - `multipart/form-data` 请求体：未加引号的 boundary 含有 `=`、`:` 或 `/` 等字符（JavaMail 的 `----=_Part_...` 形式；加引号时此前已被拒绝）、某个部分本身也是 multipart（例如 `.mht` 文件）、某部分的行内出现 boundary、文件名后带 `;`、字段名中含反斜杠，或引号内的字段名中含 `filename=`（规则 `9800205`）。
        - 参数名合计超过 64 KiB 且超过请求体 8 倍的 JSON，以及包含大量长字段名的 multipart 表单：字段名现在计入 `MODSECURITY_REQ_BODY_NO_FILES_LIMIT`。
    - 指向不含 `modsecurity off;` 的命名 location（`@name`）的自定义 `error_page`，在 ModSecurity 拒绝时会被 NGINX 自带页面替换。如果该 location 自己提供页面，请在其中添加 `modsecurity off;`。不要在把请求转给后端（`proxy_pass`）的 location 中添加：被拒绝的请求会到达该后端。没有 `modsecurity off;` 的 `post_action` location 不再收到被拒绝的请求。用 `ERRORS` 设置的页面不受影响。
    - 部分请求的评分比以前高（不带 `;` 的 HTML 实体、`multiMatch` 规则）。
    - 自定义规则：`SERVER_NAME` 为小写且不带结尾的点；`REQUEST_URI` 和 `REQUEST_FILENAME` 去掉绝对形式目标中的协议和主机；`FULL_REQUEST` 以请求行开头；`FILES_TMPNAMES` 按表单字段名索引。某些运算符、`SecArgumentSeparator` 和集合选择器写法的加载结果有变化，或无法再加载。
    - 外部 `@inspectFile` 检查程序若给不出结论（无法启动、输出无法读取或没有任何输出），现在视为匹配：`deny` 规则会拦截该请求。
    - 启用 `SecParseXmlIntoArgs` 时，XML 属性现在成为参数；使用外部 DTD 命名实体（例如 XHTML 中的 `&nbsp;`）的请求体以 400 拒绝。
    - 同一个块内的多条 `modsecurity_rules` 和 `modsecurity_rules_file` 指令中，后面的 `SecRuleEngine`、`SecDefaultAction` 或限制现在生效。ModSecurity 3.0.17 和 3.0.18 保留第一条 `SecRuleEngine` 和限制。请检查您自己的指令：
        - 在 `server-http` 类型的自定义配置中，您的指令先于 BunkerWeb 的规则被读取。在那里写的 `SecRuleEngine` 或 `SecRequestBodyLimit` 不再优先于 BunkerWeb 设置的值：`modsecurity_rules 'SecRuleEngine Off';` 不再关闭检查，因此此前在那里放行的请求现在可能被拦截。请求体限制请使用 `MODSECURITY_SEC_REQUEST_BODY_LIMIT` 设置。也可以把这两条指令中的任意一条放进 `modsec` 类型的自定义配置。
        - 启用全局 CRS 时，在 `http` 类型的自定义配置中，您的指令在 BunkerWeb 的规则之后被读取。其中的 `modsecurity_rules 'SecRuleEngine Off';` 此前被忽略。现在它会关闭默认服务器上的检查：此前在那里被拦截的请求会放行。

!!! warning "OWASP CRS 4.32.0 更改了方法列表和 HTTP 版本列表"

    OWASP CRS 4.32.0 要求 `tx.allowed_methods` 和 `tx.allowed_http_versions` 的每一项都放在竖线之间（`|GET| |POST|`）。BunkerWeb 根据 `ALLOWED_METHODS` 写入方法列表，因此只影响您自己的 `modsec-crs` 和 `crs-plugins-before` 自定义配置。以空格分隔的列表仍会被读取，因此您无需改写自己的列表。在各组件版本不一致期间，请求仍会按照升级前 BunkerWeb 生成的配置接受检查。如果您使用自定义 ModSecurity 配置，请同时升级调度器和实例。CRS 版本 3 保留旧格式。

    - `ALLOWED_METHODS` 现在优先于您自己设置的 `tx.allowed_methods`，启用 `USE_MODSECURITY_GLOBAL_CRS=yes` 时也一样，与按服务配置时的行为一致。只针对某个路径修改列表的规则也不例外。请删除您的设置，改用 `ALLOWED_METHODS`。BunkerWeb 的规则现在是 `9800400`，因此现有的 `SecRuleRemoveById 900200` 对它不再起作用。
    - 如果您曾为修复误报而排除规则 `942190`，请同时排除 `942570`：它的部分检查已移到该规则。
    - 新增拦截：以 `.lock` 结尾的 URL（规则 `920440`）、值恰好为 `useragent` 的 User-Agent（`913100`）、包含 PHP 消息 `Session object destruction failed` 的响应（`953100`）、含 Unicode 行终止符的路径（`921290`），以及 `phpinfo()` 输出的页面（`953130`）。如需提供 `.lock` 文件，请添加以下 `modsec-crs` 自定义配置（`yarn.lock` 和 `composer.lock` 此前已被规则 `930130` 拒绝，此配置不会移除该规则）：

        ```apache
        SecRule REQUEST_BASENAME "@streq flake.lock" "id:1000,phase:1,pass,t:none,nolog,ctl:ruleRemoveById=920440"
        ```

!!! info "使用 Redis 会话的 PRO SAML"

    升级期间正在进行的登录会失败一次，需要重新发起。

!!! warning "双向 TLS：由 Worker 读取客户端 CA 证书包和 CRL"

    现在由 Worker 读取 `MTLS_CA_CERTIFICATE` 和 `MTLS_CRL`。它会验证这些文件并分发到每个实例。具体变化取决于您从哪个版本升级：

    | 升级前版本         | 原先读取文件的组件    | 对您而言的新变化                 |
    | ------------------ | --------------------- | -------------------------------- |
    | 1.6.19 或 1.6.20   | Scheduler             | 含有私钥的文件会被拒绝。         |
    | 1.6.14 至 1.6.18   | Scheduler             | 同上，另有下列新默认值。         |
    | 1.6.13 或更早      | 每个 BunkerWeb 实例   | 同上，另有下列新默认值。         |

    升级前，请将这些文件挂载到 Worker 中，或通过 `MTLS_CA_CERTIFICATE_DATA` 和 `MTLS_CRL_DATA` 传入其内容。当路径和数据同时设置时，由 `MTLS_CA_CERTIFICATE_PRIORITY` 和 `MTLS_CRL_PRIORITY` 决定（默认 `file`）。使用 all-in-one 镜像和 Linux 软件包时，请确认 `nginx` 用户可以读取这些文件。

    在有效的证书包分发完成之前，设置了 `MTLS_VERIFY_CLIENT=on` 的服务会拒绝所有客户端。`client-cert` 任务的日志会指出它无法读取的文件。含有私钥的证书包或 CRL 会被拒绝：这些文件中只应保留证书和 CRL。

    新默认值：

    - 对 mTLS 保护的服务或路径发起的明文 HTTP 请求会被重定向到 HTTPS（`MTLS_HTTP_POLICY=redirect`）。如果前面的代理终止 TLS 并转发明文 HTTP，该重定向会形成循环：请在该服务上设置 `MTLS_HTTP_POLICY=allow`。此后 BunkerWeb 会在没有客户端证书的情况下处理这些请求，因此必须由代理校验证书。`MTLS_URL` 路径在明文 HTTP 下仍被拒绝。
    - `mtls` 在 `whitelist` 之前运行：在 mTLS 要求证书的地方，白名单客户端也需要证书。如果您自行设置了 `PLUGINS_ORDER_ACCESS`，请将 `mtls` 紧接着放在 `ssl` 之后。
    - 缺少或无效的客户端证书不再计入 Bad Behavior 封禁（`MTLS_COUNT_BAD_BEHAVIOR=no`）。

!!! warning "默认访问日志记录已通过的登录名，而不是客户端发送的名称"

    默认 `LOG_FORMAT` 原先输出 `$remote_user`，现在输出 `$bw_log_user`。日志行的字段保持不变。该值是 BunkerWeb 登录插件（auth basic、PRO 登录插件）接受的用户名，否则为 `-`。登录失败、未启用认证的服务，以及由您的应用、自定义 `auth_basic` 或外部 `auth_request` 完成的认证现在都显示 `-`。PRO 登录的用户名现在会进入您的访问日志、syslog 目标和 SIEM 管道。自定义 `LOG_FORMAT` 不受影响：如果需要客户端发送的原始文本，请在其中保留 `$remote_user`。从 1.6.19 和 1.6.20 升级不会看到任何变化。

!!! info "1.7 系列的其他行为变化"

    - 当 `USE_LIMIT_REQ_GLOBAL=yes` 时，`USE_LIMIT_REQ=no` 也会生效：全局默认 URL 规则不再限制已关闭它的服务。仍然适用的只有 `USE_LIMIT_REQ_GLOBAL` 的总量上限。
    - `COOKIE_AUTO_SECURE_FLAG` 会给仅在名称、值、`Path` 或 `Domain` 中提到 "secure" 的 Cookie 添加 `Secure`，并且不再重复添加大写的 `SECURE` 属性。
    - `LETS_ENCRYPT_PASSTHROUGH` 只豁免不带查询字符串的、精确的 `/.well-known/acme-challenge/<token>` 请求。带查询字符串的请求会经过常规的访问检查。
    - 在读取令牌之后配置发生变化的保存会返回 `409` 且不保存任何内容。API 的 services 路由（`POST`、`PATCH`、`DELETE`、`convert`）自行读取令牌，并先最多尝试三次（即重试两次）；`PUT /global_settings/config` 仅在客户端发送 `config_token` 时才会检查，因此不发送该令牌的客户端不受保护。Web UI 的服务表单、批量转换和批量删除在保存请求开始时读取令牌，因此在另一次保存之前打开的页面不会因此被拒绝。请重复调用或重新保存。参见 [API](api.md#api-surface-capability-map)。
    - 与另一个服务共享设置前缀的服务 ID（`app` 和 `app_api`）在创建时、重命名服务时（`PATCH /services/{id}` 或 Web UI）以及配置保存将其加入时（`PUT /global_settings/config`）都会被拒绝。Autoconf 只记录该冲突。已经冲突的一对仍可继续保存。
    - 在 Web UI 中上传的插件现在按管理员登录分别保存。留在旧的共享上传文件夹中的归档不会被拾取：请重新上传。打开 `/plugins` 不再清空待处理的上传。
    - 强制的 Let's Encrypt 续订会在新证书安装完成之前继续提供当前证书。
    - 在 all-in-one 镜像中，当 `CROWDSEC_APPSEC_URL` 为空或不是 `http://127.0.0.1…` 或 `http://localhost…` 时，CrowdSec 会在不带 AppSec 的情况下启动。打包的采集配置会被搁置为 `/etc/crowdsec/acquis.d/appsec.yaml.bw-disabled`，并在再次设置本地 URL 时恢复。
    - 升级后本地缓存会冷启动一次：lua-resty-mlcache 2.8.0 以不同的方式命名其共享内存键，因此旧版本存储的条目不会被找到，并会按需重建。
    - 选择了挑战提供商（reCAPTCHA、hCaptcha、Turnstile、mCaptcha 或 Cap.js）但缺少其密钥的服务无法保存：API 会拒绝保存，Web UI 会显示其消息。antibot 设置没有变化的服务仍可保存，到达不完整提供商的请求会被拒绝。
    - `IGNORE_FAIL_SENDING_CONFIG=yes` 在 `push-configs` 中重新生效，但遗漏了某个实例的运行不再把更改标记为已应用：该实例恢复后，下一次推送会送达它，只有送达每个实例的运行才会结束该更改。已收到推送却拒绝重载的实例仍会使该次运行失败。
    - `CROWDSEC_USAGE_METRICS` 默认为 `yes`：每个带有 Local API 的服务每 15 分钟向 CrowdSec API 发送一次使用指标。设为 `no` 则不发送任何内容。
    - `limit` 计数器以及 `blacklist`、`greylist` 和 `country` 的判定缓存使用新的键：升级后计数器从零开始，每个客户端会再次与列表进行匹配。
    - 启动时，scheduler 在保存配置之前最多等待 60 秒，让 API 说明数据库是否只读。若始终没有回答，它会带着错误退出，因此重启策略会再次启动它，而不是跳过保存。
    - `POST /jobs/dispatch` 需要在 `*` 上拥有 `job_run` 权限。没有管理员角色且没有该授权的 API 用户会收到 `403`。
    - 在 SQLite、MariaDB 和 MySQL 上，日期现在以 UTC 存储。在全部四种数据库引擎上，API 返回的日期字符串都带有 UTC 偏移量：为 `+00:00`；但如果 API 以其他 `TZ` 运行，实例、任务历史、缓存文件、服务、用户和注册码的日期会以它自己的时区返回（在巴黎为 `+01:00`），表示的是同一时刻。升级前由 `TZ` 不是 UTC 的组件记录的日期仍保留该时差偏移：创建日期、任务历史、会话和待处理的注册码会一直带有偏移，而会被重新写入的字段（最后在线时间、最后更新时间）在下次写入后即正确。如果所有组件原本都以 UTC 运行，则没有任何日期发生偏移；PostgreSQL 此前存储的时间本来就是正确的，无论数据库服务器处于哪个时区，现在读取结果依然正确。在 1.6 之前创建的 PostgreSQL 数据库保留了少量不带时区的时间戳（PRO 到期时间和最近一次检查时间，以及内部变更标记）。它们使用数据库服务器的时区，因此请不要为这样的数据库修改服务器的 `timezone` 设置；其中在夏令时结束时重复的那一小时内写入的时间，读出时可能晚一个小时。
    - 发送到所有实例的 API 调用（ping、reload、stop、ban、unban）在实例列表为空或某个实例被跳过时，现在返回错误，而以前返回成功。请检查在注册任何实例之前就调用这些路由的脚本。参见 [API](api.md#broadcasts-to-the-instances)。

!!! info "`BISCUIT_PUBLIC_KEY` 和 `BISCUIT_PRIVATE_KEY` 在 Web UI 中同样具有权威性"

    与 API 一样，环境中的 `BISCUIT_PUBLIC_KEY` 和 `BISCUIT_PRIVATE_KEY` 密钥对会替换 Web UI 存储的密钥文件。要么两个都设置，要么都不设置：只设置其一，或两个密钥不匹配，Web UI 会停止运行并在其日志中记录错误。两者都未设置时，继续使用现有的密钥文件。要轮换密钥，请在 API 和 Web UI 上设置新的密钥对并重启两者。之后，用旧密钥签名的每个 token 都会被拒绝。

    被拒绝的 `TOTP_ENCRYPTION_KEYS` 值（没有 43 个字符的密钥）现在会记录到 Web UI 日志中。当前密钥无法读取的双因素密钥不再阻止恢复码。

!!! warning "不再支持 Fedora 43，NGINX 升级到 1.30.9"

    BunkerWeb 1.7 不再为 Fedora 43 提供软件包：其软件仓库不提供 NGINX 1.30.8 或更高版本。升级前请先迁移到 Fedora 44。镜像和所有 Linux 软件包中的 NGINX 均为 1.30.9。在 Fedora 44 上，该软件包要求使用 Fedora 软件仓库中的 NGINX。因此，从更早的版本升级会替换 NGINX 并重启它。

    | BunkerWeb 版本 | NGINX  | Fedora 上的 NGINX |
    | -------------- | ------ | ----------------- |
    | 1.6.17         | 1.30.6 | 1.30.5            |
    | 1.6.18         | 1.30.7 | 1.30.6            |
    | 1.6.19         | 1.30.8 | 1.30.7            |
    | 1.6.20         | 1.30.9 | 1.30.8            |
    | 1.7.0          | 1.30.9 | 1.30.9            |

!!! warning "Linux 软件包：符号链接检查与移动的升级标记"

    服务脚本和软件包脚本不再跟随 `/etc/bunkerweb`、`/var/tmp/bunkerweb`、`/var/run/bunkerweb` 和 `/var/log/bunkerweb` 中的符号链接。运行时目录仍可以是链接，但该链接必须归 root 所有，并指向归 `nginx` 所有的目录：任何其他链接都会使服务脚本拒绝启动并指出该链接。`/var/tmp/bunkerweb/tmp.env` 现在为 `nginx:nginx`，权限模式为 `660`。

    升级期间，作为链接的环境文件或 `db.sqlite3` 会在快照中被跳过并给出警告。升级标记已从 `/var/tmp`（`/var/tmp/bunkerweb_upgrade`、`/var/tmp/bunkerweb_enable_scheduler`）移到仅 root 可访问的 `/var/backups/bunkerweb`，`/var/tmp` 中遗留的标记会被删除且不会被读取。

!!! info "新的 Linux 配置使用新的默认 `DNS_RESOLVERS`"

    当软件包脚本和安装程序首次写入配置时，`DNS_RESOLVERS` 现在是 `86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1`（DNS4EU 和 Cloudflare），而不是 `9.9.9.9 149.112.112.112 8.8.8.8 8.8.4.4`（Quad9 和 Google）。已有的 `variables.env` 保留其值。安装程序的提示可让您选择 DNS4EU、Quad9、Cloudflare、Google 或自定义列表。容器镜像的默认值 `127.0.0.11` 不变。

!!! info "安装程序的行为变化"

    - 原生升级会安装新软件包所需的 NGINX 版本，即使 NGINX 已被锁定（hold）或设置了 versionlock；它会在停止任何服务之前检查两个软件包都能下载，并拒绝比已安装版本更旧的版本。
    - 安装程序不再询问服务器 IP。请传入 `--server-ip`（IPv4 地址或主机名）来选择 URL 中打印的地址；它不会从环境变量中读取。
    - 在同一版本上重新运行时，Docker 安装会替换 Web UI 无法使用的 `TOTP_ENCRYPTION_KEYS`。启用双因素认证的用户需用恢复码登录一次，然后重新绑定。
    - Docker 堆栈中自带的 `bw-db` 增加了健康检查，`bw-scheduler` 会等待它。在较早生成的堆栈上首次重新运行时，会在其数据卷上重新创建 `bw-db`。
    - `.env.bak` 保留了之前的 `DATABASE_URI` 和密码：请保护它，或在升级后删除它。

### 升级后

以下变化不会阻止升级，也不需要额外操作才能完成升级，但会影响 1.7 的使用。

!!! warning "需要检查的行为变化"

    - **`LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES`**：请参阅上面的警告，了解 1.7 的行为和所需设置。
    - **`ALLOWED_METHODS`**：默认值自 1.6.14 起就是 `GET|POST|HEAD|QUERY`，而在 1.7 中默认服务器也会强制执行该设置：未知 `Host` 或通过 IP 发出的其他方法请求会收到 405。如果您从 1.6.13 或更早版本升级且需要旧的方法列表，请显式设置它。
    - **`KEEP_CONFIG_ON_RESTART`**：默认值从 `no` 改为 `yes`，因此重启时会保留现有配置，而不是每次生成临时配置。要保留 1.6 的重置行为，请设置为 `no`。
    - **`ANTIBOT_IGNORE_URI` 和 `COUNTRY_IGNORE_URI`**：1.6 会把模式同时与规范化路径和客户端原样发送的请求 URI 匹配。1.7 只与规范化路径（单独或拼接查询字符串）匹配。请检查针对原始形式编写的模式。
    - **自定义 ModSecurity 规则中的上传文件名**（从 1.6.15 或更早版本升级）：`MULTIPART_FILENAME` 的条目以表单字段名为键，因此按其他键选取文件的规则必须改为按字段名选取（例如 `MULTIPART_FILENAME:upload`）。
    - **stream 上游 TLS**：设置了 `REVERSE_PROXY_SSL_VERIFY: "yes"`，或设置了非空 `REVERSE_PROXY_SSL_PROTOCOLS`/`REVERSE_PROXY_SSL_CIPHERS` 的 stream 服务，现在即使没有客户端证书对，也会启用到后端的 TLS（`proxy_ssl on`）。此前这些设置可能被接受，但连接仍保持明文。请确认上游端口确实支持 TLS，或移除该设置以保留明文后端。
    - **gRPC 拥有自己的上游身份**：gRPC 不再读取 `REVERSE_PROXY_SSL_CLIENT_*` 进行双向 TLS；它有自己的 `GRPC_SSL_CLIENT_CERT` / `GRPC_SSL_CLIENT_KEY`（或其 `_DATA` 变体），由 `GRPC_SSL_CLIENT_CERT_PRIORITY` 选择。已保存的 1.6.15 `GRPC_SSL_CERT[_DATA/_PRIORITY]` 和 `GRPC_SSL_KEY[_DATA]` 值会自动迁移到这些名称（见下方的重命名说明）。
    - **自定义标头现在会替换生成的默认标头（#3936）**：与生成标头（Host、转发的客户端信息、转发的 mTLS 标头、gRPC 的 `TE`、反向代理的 `Upgrade`/`Connection`）同名的 `REVERSE_PROXY_HEADERS` 或 `GRPC_HEADERS` 条目，现在会不区分大小写地替换该标头，而不是重复添加；显式设为空值会抑制该标头。请检查那些原本只想补充、而非替换生成值的覆盖项。
    - **`underscores_in_headers` 现在只下发一次**：`REVERSE_PROXY_UNDERSCORES_IN_HEADERS` 和 `GRPC_UNDERSCORES_IN_HEADERS` 现在共享由 misc 插件渲染的同一条服务器级 `underscores_in_headers` 指令。只要有一个插件族请求启用，就会对整个服务生效；请检查是否有自定义配置也下发了同一指令。反向代理服务也不再强制关闭该指令，因此 `http` 级别的自定义配置 `underscores_in_headers on;` 现在同样会对它们生效。
    - **两组上游客户端证书设置均已重命名**：`REVERSE_PROXY_SSL_CERT[_DATA/_PRIORITY]` / `REVERSE_PROXY_SSL_KEY[_DATA]` 现更名为 `REVERSE_PROXY_SSL_CLIENT_CERT*` / `REVERSE_PROXY_SSL_CLIENT_KEY*`，而 `GRPC_SSL_CERT[_DATA/_PRIORITY]` / `GRPC_SSL_KEY[_DATA]` 现更名为 `GRPC_SSL_CLIENT_CERT*` / `GRPC_SSL_CLIENT_KEY*`。已保存的全局和服务级值会自动迁移；此重命名是**单向的**——受控降级没有反向映射，因此 `CLIENT_*` 的值会被级联删除。

      在其他位置设置的值——Compose 文件、`variables.env`、容器标签、Kubernetes 注解——**不会**被迁移：BunkerWeb 会带着警告忽略它们，上游随后将不再收到客户端证书。请在升级前重命名；可用下面的命令找出旧名称：

      ```bash
      grep -rInE '(REVERSE_PROXY|GRPC)_SSL_(CERT|KEY)(_DATA|_PRIORITY)?[:=]' .
      ```
    - **新增专用的 heavy worker 进程**：`WORKER_QUEUES` 现在默认值为 `default`；长任务改由新的 `WORKER_HEAVY_*` 设置控制的第二个进程运行。显式设置 `WORKER_QUEUES=default,heavy` 会保留此前的单进程布局——改为 `default` 以获得隔离效果，或设置 `WORKER_HEAVY_QUEUES=` 以有意保留单进程。更改这些设置后，请重启 worker 容器、All-In-One 容器，或 Linux 上的 `bunkerweb-worker` 和 `bunkerweb-worker-heavy` 两个单元。
    - **`EXTERNAL_PLUGIN_URLS` 现在会移除它所安装的内容**：通过该设置下载的插件带有新的 `download` 方法，移除某个 URL 会卸载它提供的插件及其已保存的设置，前提是其余所有 URL 都能下载。手动添加或在 Web 界面上传的插件不会被移除。升级前已安装的插件会在其 URL 首次被处理时重新标记；升级前已移除 URL 的插件不会被自动移除。
    - **模板保留您的 ModSecurity 值**：`low`、`medium` 和 `high` 模板不再替换您设置的 CRS 阈值或偏执级别。此前被模板掩盖的 `modsec` 配置中的值现在会生效，请检查。通过复制 `low`、`medium` 或 `high` 创建的模板仍保留其复制的规则并继续覆盖。若将模板的新规则复制到其他配置中，请修改其规则 ID。模板规则 `900110` 和 `900001` 已移除，新的规则 ID 为 `9803000` 至 `9803003`（`medium` 不再包含任何规则）：请更新引用旧 ID 的 `SecRuleRemoveById`。
    - **`MULTISITE=no` 时的模板**：`USE_TEMPLATE` 的自定义配置现在会生效。`low` 将 CRS 异常阈值提高到 6 和 5，`high` 将检测偏执级别提高到 2，`api` 添加其 CRS 排除项。
    - **在服务上指定的模板**：当全局设置与模板不同（例如 `MAX_CLIENT_SIZE` 或 `ALLOWED_METHODS`）时，拥有自己 `USE_TEMPLATE` 的服务现在在 NGINX 中也使用模板的值。升级前，该服务的 `variables.env` 中已是这些值。要保留全局值，请在该服务上设置它。使用全局 `USE_TEMPLATE` 时，对于没有自己模板的服务，全局设置的值现在优先于模板，无论您在何处设置：请在升级前检查这些值。
    - **未使用的模板文件**：1.6 可能会把服务已不再使用的模板文件保存为 `manual` 自定义配置；如果这类文件仍留在 `/etc/bunkerweb/configs` 中，升级时 1.7 仍会导入它。请手动删除这些文件和配置。
    - **`SECURITY_MODE=detect` 与基本认证**：检测模式不再解除基本认证。没有有效凭据的请求仍会收到 401。
    - **`SEND_FILES_MIN_TIMEOUT` 不再读取**：请删除它。Worker 使用固定的读取超时发送文件：配置、自定义配置和插件为 60 秒；缓存为每个服务 3 秒，至少 30 秒（完整推送为 60 秒），最多 120 秒。
    - **调度器上的 `IGNORE_REGEX_CHECK` 现在生效**：此前被设置正则拒绝的值现在会被接受。错误的值可能导致配置检查失败，此时保留最后一次可用的配置。
    - **CrowdSec**：在 stream 模式下，一旦某个 IP 或网段的所有决策都被删除，封禁就会解除。使用不同场景过滤器（`CROWDSEC_SCENARIOS_CONTAINING`、`CROWDSEC_SCENARIOS_NOT_CONTAINING`）的服务应各自使用独立的 `CROWDSEC_API_KEY`：共用密钥时，每次同步都会下载全部决策。
    - **设置了 `NAMESPACES` 的 Kubernetes**：控制器现在只列出和监视这些命名空间。如果其服务账户无法读取列表中的某个命名空间，控制器会变为不健康状态。`NAMESPACES` 之外的内容一律不读取。如果某个 Gateway 证书或 BunkerWeb Service（位于 `BUNKERWEB_NAMESPACE`）处于未列出的命名空间中，该证书将不再提供（其监听器显示 `RefNotPermitted`），并且不会发布任何地址。请在升级前将这些命名空间添加到 `NAMESPACES`，并在其中为服务账户授予 Role。

!!! info "多站点安装新增保留服务 `default-server`"

    `MULTISITE=yes` 时，处理不匹配任何已配置服务的请求（未知主机名、裸 IP 地址、无人提供服务的 `Host`）的配置块现在成为永久保留服务。它出现在 UI 服务列表和 `GET /services` 中，并标记为 `reserved: true`；不能删除、改名或设为草稿，也不占用 PRO 服务配额。您可以为其配置证书、TLS、响应头和错误页面。参见 [API 参考](api.md#api-surface-capability-map) 和 [Web UI](web-ui.md#the-default-server-entry)。

    `MULTISITE=no` 时不创建此行，默认服务器的渲染与 1.6 相同。

!!! info "实例注册可选"

    实例可兑换有时限的一次性代码，取得自己的控制平面凭据。未注册的实例继续使用全局 `API_TOKEN`，与 1.6 相同；注册后只接受自己的凭据，永不回退。原地降级会销毁存储的凭据。请在回滚前让实例恢复使用共享 `API_TOKEN`，或在回滚后重新注册。参见[实例注册](web-ui.md#instance-enrollment)。如果其他状态仍在而凭据文件丢失，已注册实例会拒绝启动，直到重新注册；详见[已注册实例拒绝启动](troubleshooting.md#lost-instance-credential)。

!!! info "`REDIS_KEEPALIVE_POOL` 默认值改为 64（1.6.14 及之前为 10）"

    `REDIS_KEEPALIVE_POOL` 按每个 NGINX worker 计算，稳态连接数约为
    `WORKER_PROCESSES x REDIS_KEEPALIVE_POOL x 实例数`；同一设置也限制了 API 限流器自身的 Redis 连接池上限。已显式设置该值的部署不受影响——升级大规模集群前，请确认 Redis/Valkey 的 `maxclients` 高于这个总数。

!!! info "1.7 新功能"

    - 三类访问列表均支持**复合 AND 规则**：`BLACKLIST_RULE_1`、`GREYLIST_RULE_1`、`WHITELIST_RULE_1` 等，只有每项条件都匹配才生效，如 `country:FR AND NOT ua:GoodBot`。
    - **独立 GeoIP 插件**：默认仍使用免费 DB-IP Lite 国家和 ASN 数据库，无需配置。新增 MaxMind 订阅 (`MAXMIND_LICENSE_KEY`、`MAXMIND_ACCOUNT_ID`)、城市库 (`GEOIP_CITY`) 和自定义 `.mmdb` 选项。参见 [GeoIP](features.md#geoip)。
    - **`BACKUP_ROTATION_STRATEGY`** 决定保留哪些备份，而非保留数量。默认 `hanoi` 通过减少近期恢复点来换取更早的恢复点；设为 `fifo` 可恢复 1.6 的选择方式。`BACKUP_ROTATION` 不变。
    - **每个服务支持多个模板**：`USE_TEMPLATE` 是按空格分隔的有序列表，后面的模板覆盖前面的设置。
    - **服务端翻译的 Web UI**，提供语言选择器。参见[翻译](web-ui.md#translations-i18n)。

<!-- 锚点固定为 #rolling-back-to-1614：本页、四个翻译版本以及已发布文档都链接到它。
     标题不再写死版本号，以便在下一次 N-1 变更后仍然适用。 -->
### 回退到某个 1.6 版本 {#rolling-back-to-1614}

回退并不是升级的逆过程。存在两条路径，BunkerWeb 会告诉您哪一条适用于您的安装，而不是让您自己猜测。

**从备份恢复**在任何情况下都可行，是官方支持的路径。它会将升级*之前*创建的备份还原到一个已清空的
数据库上，因此升级以来写入的一切都会丢失。每种数据库引擎的手动步骤请参见下方的[回滚](#rollback)。

原地降级在迁移之前会打印其安全备份的名称以及对应的 `bwcli plugin backup restore` 命令。如果命令在报告结果之前停止，请先执行该恢复，再启动任何组件。

当 MariaDB 或 MySQL 恢复失败时，命令会说明数据库是否已还原。如果没有，请在启动 BunkerWeb 之前执行它打印的 `bwcli plugin backup restore` 命令。

**原地降级**仅针对已验证为无损的版本/引擎组合提供，并且只在 **SQLite 和 PostgreSQL** 上可用。在
MariaDB 和 MySQL 上，1.7 的迁移无法反向重放——它会在中途中止，留下一个既不属于旧版本也不属于新版本的
schema——因此无论选择哪个目标，这些安装都必须从备份恢复。

已实测并提供三个回退目标：

| 目标 | 何时选用 |
| ---- | -------- |
| **1.6.16** | 最新的已实测目标，路径最短。 |
| **1.6.15** | 已实测并提供，适用于必须回到该版本的安装。 |
| **1.6.14** | 仍然经过实测并继续提供，适用于必须回到该版本的安装。比回退到 1.6.15 多四步迁移，其中一步在您于 1.6.15~rc3 或更新版本中创建过单项设置草稿时会**直接拒绝执行**：这些行在 1.6.14 中无法表示。降级命令会检测到这一点，并在更改任何内容之前拒绝执行。请在 RAW 编辑器中激活或删除这些草稿后重新运行，或者回退到会保留它们的 1.6.16 或 1.6.15。 |

早于 1.6.14 的版本，以及 1.6.17 及更高版本，没有实测组合，此时命令只能提示您从备份恢复。

按此顺序执行三条命令：

```bash
# 1. 此安装能否回退？只读操作：不创建任何数据库，也不写入任何内容。
bwcli plugin backup preflight 1.6.15

# 2. 让写入方保持静止。会停留在前台，直到您按下 Ctrl-C。
bwcli plugin backup quiesce 1.6.15

# 3. 在第二个 shell 中，趁步骤 2 仍在保持：
bwcli plugin backup downgrade 1.6.15            # 仅报告，不做任何更改
bwcli plugin backup downgrade 1.6.15 --execute  # 请求确认后再执行迁移
```

把三条命令中的 `1.6.15` 换成 `1.6.16` 或 `1.6.14` 即可以其他版本为目标；每一步的版本必须一致，因为步骤 2
的静默保持正是针对该目标建立的。

只有当步骤 2 针对同一版本的保持仍然有效、其自行重新运行的 preflight 结果干净，且兼容性清单将该组合
标记为已测试时，步骤 3 才会执行；否则会被拒绝。它会在迁移前立即创建自己的备份，并在出现任何问题时
将其还原。

开始之前，请停止或用防火墙阻止一切直接写入 API 的行为。保持状态会让 API 向集群*报告*自己为只读，
调度器、autoconf 和界面都依据这一状态行事；但它并不会阻止持有令牌的一方直接对 API 发起的写入。

!!! danger "原地降级会破坏什么"
    每一个集中存储的证书、每一个可附加资源（重定向、上游池、工作流、资源组）、所有请求指标和威胁地图、
    每一个已注册的通行密钥（passkey），以及每一个已存储的实例凭据——已注册的实例之后必须重新针对全局
    `API_TOKEN` 完成注册。按用户的界面偏好设置会保留下来，但会失去原本的含义：1.6.x 会将它们全部当作
    按表格的列布局来读取。封禁是唯一的轻度损失：`sync-bans` 任务会从各实例重新学习这些封禁，只会丢失
    其剩余时长。

    Preflight 会统计您的安装实际持有的内容，只要还存在任何不可替代的内容，就会拒绝执行原地降级——因此
    您得到的答案是关于您自己的数据，而不是关于该版本本身的抽象结论。

**数据库之外。** Job 缓存和 PRO 插件会在下一次运行时重新构建。自定义配置、`www` 内容、Let's
Encrypt 状态以及备份归档在两个版本之间保持不变。需要 1.7 版 API 的外部插件在 1.6.x 上无法使用，
必须移除或一并降级。

!!! warning "何时回退一律只能从备份恢复"

    无论使用哪种数据库引擎，只要存在以下任一项，预检都会回答*从备份恢复*，而不会提供原地降级，因为更早的版本无法读取它们：

    - 通过 `EXTERNAL_PLUGIN_URLS` 安装的插件，它们带有新的 `download` 方法；
    - 以分块方式存储的插件归档、插件页面或任务缓存：在 MySQL 和 MariaDB 上超过 `max_allowed_packet` 时；在所有引擎上，当其内容恰好以 BunkerWeb 用来标记分块值的字节开头时（这种情况很少见）。

    两种情况下都不会尝试转换。

### 步骤

=== "Docker"

    === "使用安装脚本轻松升级"

        创建 Docker 安装的同一个脚本也可以升级由它生成的堆栈。请在包含
        `docker-compose.yml` 和 `.env` 的目录中运行它（或使用 `--compose-dir`
        指定该目录）：

        ```bash
        LATEST_VERSION=$(curl -s https://api.github.com/repos/bunkerity/bunkerweb/releases/latest | grep -oP '"tag_name": "\K(.*)(?=")')

        # 下载脚本及其校验和
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh.sha256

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
                * 从 `.env` 中恢复密钥、主机端口、worker 列表和 Compose 项目名称，因此升级不会轮换数据库密码、使已保存的 2FA 密钥失效，也不会改动您已发布的端口。
                * 从容器中读取实际运行的版本，而不是信任镜像标签，因此浮动标签（`latest`、`testing`）和上一次中断的升级都能被正确识别。
            2. 升级决策
                * 已在运行相同版本：打印堆栈状态并退出。
                * 目标版本更旧：**拒绝执行**。安装脚本本身没有降级自动化功能，针对已迁移过数据库的旧版本包启动调度器会失败并陷入重启循环。请参见[回退到某个 1.6 版本](#rolling-back-to-1614)先恢复数据库，然后再用旧版本重新运行安装脚本。
                * 其他情况：请求确认（使用 `-y` 时直接继续）。
            3. 升级前备份
                * 在调度器容器内运行 `bwcli plugin backup save`，并将归档文件复制到主机。
                * 目标位置：`--backup-dir`，或生成的路径，例如 `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`。
                * 备份失败时中止升级，除非您传入 `--no-auto-backup`。
                * 对没有自身数据库的 `worker`、`ui` 和 `api` 堆栈会跳过此步骤。
            4. 文件更新
                * `.env` 会以新的镜像标签重写；您手动添加的任何条目都会被保留。
                * 仅当 `docker-compose.yml` 仍与脚本生成的内容一致时才会重新生成，因此本地修改得以保留。传入 `--overwrite-compose` 可强制重新生成。两种情况下都会保留一份 `.bak.<时间戳>` 副本。
            5. 应用与验证
                * 先执行 `docker compose pull`，再执行 `docker compose up -d`——只有镜像发生变化的容器会被重建，因此停机时间短于完整的 `down`/`up` 流程。
                * 如果拉取失败，则不会重建任何容器，`.env` 中会恢复为先前的标签，正在运行的堆栈保持不变。
                * 随后脚本会重新从容器读取版本，并检查调度器是否进入重启循环——数据库迁移失败正是以这种方式表现出来的。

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
                1. **更新 Docker Compose 文件**：从 1.6 升级不能只更新标签。还需添加 `bw-api`、`bw-worker`、`bw-jobs-broker` 服务，在组件上配置 `API_URL`、`API_TOKEN` 和 `CELERY_BROKER_URL`，并为 `bunkerweb` 添加 `bw-instance-data` 卷。参见上面的[重大变更](#breaking-changes)。请基于 [Docker](integrations.md#docker) 或 [Docker autoconf](integrations.md#docker-autoconf) 的 1.7 参考堆栈重建 `docker-compose.yml`，迁移自己的设置、卷和发布端口。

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

=== "All-In-One (AIO)"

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
                docker pull bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                ```

            5.  **用相同选项重新创建容器**，复用与之前相同的 `/data` 卷、端口和环境变量：
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                ```

        === "Docker Compose"

            6.  **更新 Docker Compose 文件**：更新 Docker Compose 文件以使用新版 All-In-One 镜像。
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:1.7.0-alpha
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
            也可以在 Web UI 的 *支持* 中检查版本。
        -   在 Web UI 中确认服务、设置和自定义配置保持完整，并且站点仍通过 HTTP/HTTPS 提供服务。

=== "Linux"

    === "使用安装脚本轻松升级"

        *   **快速开始**：

            要开始使用，请下载安装脚本及其校验和，然后在运行前验证脚本的完整性。

            ```bash
            LATEST_VERSION=$(curl -s https://api.github.com/repos/bunkerity/bunkerweb/releases/latest | grep -oP '"tag_name": "\K(.*)(?=")')

            # Download the script and its checksum
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh.sha256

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
                *   如果请求的版本与已安装的版本相同，则中止（除非您明确重新运行以获取状态）。
                *   如果版本不同，则标记为升级。
            3.  （可选）自动升级前备份
                *   如果 `bwcli` 和调度器可用且启用了自动备份，它会通过内置的备份插件创建一个备份。
                *   目的地：您使用 `--backup-dir` 提供的目录或生成的路径，如 `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`。
                *   您可以使用 `--no-auto-backup` 禁用此功能（然后手动备份就成了您的责任）。
            4.  服务静默
                *   停止 `bunkerweb`、`bunkerweb-ui` 和 `bunkerweb-scheduler` 以确保一致的升级（与手动过程建议相符）。
            5.  移除软件包锁定
                *   临时移除 `bunkerweb` 和 `nginx` 上的 `apt-mark hold` / `dnf versionlock`，以便可以安装目标版本。
            6.  执行升级
                *   安装新的 BunkerWeb 软件包版本。只有当目标 BunkerWeb 固定了不同的 NGINX 版本时才会重新安装 NGINX：1.6.13 和 1.6.14 固定 NGINX 1.30.4，1.6.15 和 1.6.16 固定 1.30.5，1.6.17 固定 1.30.6，1.6.18 固定 1.30.7，1.6.19 固定 1.30.8，而 1.7.0 要求 1.30.9。因此，从这些版本升级时会提升 NGINX 并重启它。
                *   重新应用锁定/版本锁定以冻结升级后的版本。
            7.  完成与状态
                *   显示核心服务的 systemd 状态和后续步骤。
                *   保留您的配置和数据库不变——只更新应用程序代码和受管理的文件。

            关键行为/说明：

            *   升级过程可能会向 `/etc/bunkerweb/variables.env` 添加 `API_TOKEN`、`API_URL` 和任务代理地址（`CELERY_BROKER_URL`）。在运行 Scheduler 及其 API 的主机上，仅在 `api.env` 中设置的令牌会被复制到该文件；如果 `api.env` 设置了自己的监听地址或端口且未启用 TLS，还会一并写入 `API_URL`。该脚本不会修改您的数据库内容。
            *   如果自动备份失败（或被禁用），您仍然可以使用下面的回滚部分进行手动恢复。
            *   升级模式绝不会降级 NGINX，也绝不会安装目标 BunkerWeb 所固定版本之外的版本——NGINX 版本不匹配时模块无法加载。
            *   用于故障排除的日志保留在 `/var/log/bunkerweb/` 中。

        *   **基于模式的行为**：

            - 升级期间将重复使用相同的安装类型逻辑：manager 模式保持设置向导禁用、将 API 绑定到 `0.0.0.0` 并仍然需要白名单 IP（无人值守运行时请通过 `--manager-ip` 传入），而 worker 模式继续强制要求提供 manager IP 列表。
            - Manager 升级可以选择启动或跳过 Web UI 服务。调度器通过 API 服务工作，因此在运行调度器的主机上它总是运行，除非使用 `--no-api` 改用另一台主机上的 API。
            - CrowdSec 选项仍仅适用于全栈升级，脚本会在修改软件包之前持续验证操作系统和 CPU 架构，对不受支持的组合仍需使用 `--force`。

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
            # 交互式升级到 1.7.0~alpha（会提示备份）
            sudo ./install-bunkerweb.sh --version 1.7.0~alpha

            # 使用自动备份到自定义目录的非交互式升级
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --backup-dir /var/backups/bw-2025-01 -y

            # 静默无人值守升级（抑制日志）– 依赖默认的自动备份
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha -y -q

            # 执行一次空运行（计划）而不应用更改
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --dry-run

            # 跳过自动备份进行升级（不推荐）
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --no-auto-backup -y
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
                    sudo systemctl stop bunkerweb-api
                    sudo systemctl stop bunkerweb-worker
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
                        sudo apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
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
                        sudo dnf install -y --allowerasing bunkerweb-1.7.0~alpha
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
                        sudo systemctl start bunkerweb-api
                        sudo systemctl start bunkerweb-worker
                        sudo systemctl start bunkerweb-scheduler
                        sudo systemctl start bunkerweb-ui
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

=== "All-In-One (AIO)"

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
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler bunkerweb-api bunkerweb-worker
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
        sudo systemctl start bunkerweb bunkerweb-api bunkerweb-worker bunkerweb-scheduler bunkerweb-ui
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
                        image: bunkerity/bunkerweb:1.7.0-alpha
                        ...
                    bw-scheduler:
                        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
                        ...
                    bw-autoconf:
                        image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
                        ...
                    bw-ui:
                        image: bunkerity/bunkerweb-ui:1.7.0-alpha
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
                sudo systemctl stop bunkerweb-api
                sudo systemctl stop bunkerweb-worker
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
                    sudo apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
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
                    sudo dnf install -y --allowerasing bunkerweb-1.7.0~alpha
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
                    sudo systemctl start bunkerweb-api
                    sudo systemctl start bunkerweb-worker
                    sudo systemctl start bunkerweb-scheduler
                    sudo systemctl start bunkerweb-ui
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
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler bunkerweb-api bunkerweb-worker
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
        sudo systemctl start bunkerweb bunkerweb-api bunkerweb-worker bunkerweb-scheduler bunkerweb-ui
        ```

    8.  **降级 BunkerWeb**。
        -   按照[Linux 集成页面](integrations.md#linux)中升级 BunkerWeb 的相同步骤，将 BunkerWeb 降级到以前的版本。

## 验证发布版本

带版本号的 1.7 发布提供无密钥的 GitHub 构建来源证明，涵盖 Docker Hub 和 GHCR 的镜像索引、packagecloud 的 Linux 软件包，以及 GitHub 发布附带的文档 PDF、安装脚本及其校验和。浮动 Docker 标签不保证具有发布来源证明。验证镜像前，请先登录对应的镜像仓库。

使用 GitHub CLI，将下载文件或镜像索引摘要与预期的源标签和提交进行核验。镜像的签名工作流为 push-docker.yml，软件包为 push-packagecloud.yml，GitHub 发布文件为 release.yml。请验证实际部署的摘要；仅凭文件名和校验和无法证明来源。

以下命令仅为示例：使用前请替换版本、摘要、文件名和源提交。

```bash
gh attestation verify 'oci://docker.io/bunkerity/bunkerweb@sha256:<index-digest>' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/push-docker.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'

gh attestation verify './bunkerweb_1.7.1_amd64.deb' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/push-packagecloud.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'

gh attestation verify './install-bunkerweb.sh' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'
```

对于 GHCR，仅将 OCI 仓库改为 `ghcr.io`；保留 `push-docker.yml`。RPM 文件使用相同的软件包签名工作流。PDF 和安装脚本校验和使用发布文件的签名工作流。
