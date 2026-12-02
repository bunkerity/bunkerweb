通用插件为 BunkerWeb 提供了核心配置框架，允许您定义控制 Web 服务如何受保护和交付的基本设置。这个基础插件管理着整个 BunkerWeb 生态系统的基本方面，如安全模式、服务器默认值、日志记录行为和关键操作参数。

**工作原理：**

1.  当 BunkerWeb 启动时，通用插件会加载并应用您的核心配置设置。
2.  安全模式可以全局设置或按站点设置，以确定应用
    的保护级别。
3.  默认服务器设置为任何未指定的多站点配置建立
    了回退值。
4.  日志记录参数控制记录哪些信息以及如何格式化。
5.  这些设置构成了所有其他 BunkerWeb 插件和功能运行的基础。

### 多站点模式 {#multisite-mode}

当 `MULTISITE` 设置为 `yes` 时，BunkerWeb 可以托管和保护多个网站，每个网站都有其独特的配置。此功能在以下场景中特别有用：

- 托管具有不同配置的多个域
- 运行具有不同安全要求的多个应用程序
- 对不同服务应用量身定制的安全策略

在多站点模式下，每个站点都由一个唯一的 `SERVER_NAME` 标识。要应用特定于站点的设置，请将主 `SERVER_NAME` 作为前缀添加到设置名称中。例如：

- `www.example.com_USE_ANTIBOT=captcha` 为 `www.example.com` 启用验证码。
- `myapp.example.com_USE_GZIP=yes` 为 `myapp.example.com` 启用 GZIP 压缩。

这种方法可确保在多站点环境中将设置应用于正确的站点。

### 多个设置 {#multiple-settings}

BunkerWeb 中的某些设置支持同一功能的多个配置。要定义多组设置，请在设置名称后附加一个数字后缀。例如：

- `REVERSE_PROXY_URL_1=/subdir` 和 `REVERSE_PROXY_HOST_1=http://myhost1` 配置第一个反向代理。
- `REVERSE_PROXY_URL_2=/anotherdir` 和 `REVERSE_PROXY_HOST_2=http://myhost2` 配置第二个反向代理。

这种模式允许您为需要不同用例的不同值的功能（如反向代理、端口或其他设置）管理多个配置。

### 插件执行顺序 {#plugin-order}

可以使用空格分隔的列表调整顺序：

- 全局阶段：`PLUGINS_ORDER_INIT`、`PLUGINS_ORDER_INIT_WORKER`、`PLUGINS_ORDER_INIT_WORKERS`、`PLUGINS_ORDER_SSL_CLIENT_HELLO`、`PLUGINS_ORDER_TIMER`。
- 按站点的阶段：`PLUGINS_ORDER_SET`、`PLUGINS_ORDER_ACCESS`、`PLUGINS_ORDER_SSL_CERTIFICATE`、`PLUGINS_ORDER_HEADER`、`PLUGINS_ORDER_LOG`、`PLUGINS_ORDER_PREREAD`、`PLUGINS_ORDER_LOG_STREAM`、`PLUGINS_ORDER_LOG_DEFAULT`。
- 语义：列出的插件在该阶段优先执行；其余插件仍按正常顺序执行。仅使用空格分隔插件 ID。

| 设置                             | 默认值                                                                                                                                                   | 上下文    | 多个 | 描述                                                 |
| -------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | ---- | ---------------------------------------------------- |
| `PLUGINS_ORDER_INIT`             | `sessions whitelist blacklist greylist bunkernet limit authbasic securitytxt robotstxt crowdsec dnsbl headers customcert letsencrypt selfsigned`         | global    | 否   | 在 `init` 阶段按所列顺序优先运行的插件。             |
| `PLUGINS_ORDER_INIT_WORKER`      | `redis bunkernet dnsbl`                                                                                                                                  | global    | 否   | 在 `init_worker` 阶段按所列顺序优先运行的插件。      |
| `PLUGINS_ORDER_SET`              | `sessions whitelist letsencrypt customcert selfsigned ui`                                                                                                | multisite | 否   | 在 `set` 阶段按所列顺序优先运行的插件。              |
| `PLUGINS_ORDER_ACCESS`           | `ssl mtls whitelist letsencrypt blacklist greylist country dnsbl bunkernet crowdsec reversescan limit authbasic misc cors securitytxt robotstxt antibot` | multisite | 否   | 在 `access` 阶段按所列顺序优先运行的插件。           |
| `PLUGINS_ORDER_SSL_CLIENT_HELLO` |                                                                                                                                                          | global    | 否   | 在 `ssl_client_hello` 阶段按所列顺序优先运行的插件。 |
| `PLUGINS_ORDER_SSL_CERTIFICATE`  | `customcert letsencrypt selfsigned`                                                                                                                      | multisite | 否   | 在 `ssl_certificate` 阶段按所列顺序优先运行的插件。  |
| `PLUGINS_ORDER_HEADER`           | `headers cors antibot misc`                                                                                                                              | multisite | 否   | 在 `header` 阶段按所列顺序优先运行的插件。           |
| `PLUGINS_ORDER_LOG`              | `badbehavior bunkernet errors metrics`                                                                                                                   | multisite | 否   | 在 `log` 阶段按所列顺序优先运行的插件。              |
| `PLUGINS_ORDER_PREREAD`          | `whitelist blacklist greylist country dnsbl reversescan`                                                                                                 | multisite | 否   | 在 `preread` 阶段按所列顺序优先运行的插件。          |
| `PLUGINS_ORDER_LOG_STREAM`       | `badbehavior bunkernet`                                                                                                                                  | multisite | 否   | 在 `log_stream` 阶段按所列顺序优先运行的插件。       |
| `PLUGINS_ORDER_LOG_DEFAULT`      | `badbehavior bunkernet misc metrics`                                                                                                                     | multisite | 否   | 在 `log_default` 阶段按所列顺序优先运行的插件。      |
| `PLUGINS_ORDER_TIMER`            | `metrics badbehavior sessions`                                                                                                                           | global    | 否   | 在 `timer` 阶段按所列顺序优先运行的插件。            |
| `PLUGINS_ORDER_INIT_WORKERS`     |                                                                                                                                                          | global    | 否   | 在 `init_workers` 阶段按所列顺序优先运行的插件。     |

### 安全模式 {#security-modes}

`SECURITY_MODE` 设置决定了 BunkerWeb 如何处理检测到的威胁。这个灵活的功能允许您根据具体需求在监控或主动阻止可疑活动之间进行选择：

- **`detect`**：记录潜在威胁而不阻止访问。此模式对于以安全、无干扰的方式识别和分析误报非常有用。
- **`block`**（默认）：主动阻止检测到的威胁，同时记录事件以防止未经授权的访问并保护您的应用程序。

切换到 `detect` 模式可以帮助您识别和解决潜在的误报，而不会干扰合法客户端。一旦这些问题得到解决，您就可以自信地切换回 `block` 模式以获得全面保护。

### 在 TLS 握手时丢弃封禁 {#bans-tls-drop}

被封禁的客户端通常会完成 TLS 握手，然后收到封禁页面（403）。`BANS_TLS_DROP_REASONS` 列出了一些封禁原因，对于这些原因，BunkerWeb 会在握手一开始就关闭连接，早于任何证书或密钥交换工作。客户端看到的是 TLS 错误，而不是页面。当被封禁的地址不断重连时，这样可以节省 CPU。

该值是以空格分隔的原因列表，可选 `crowdsec`、`bad_behavior`、`manual`、`ui` 和 `api`。默认值为空，即所有封禁都保留 403 页面。我们建议使用 `crowdsec`。

- 只有实际生效的封禁的原因才有意义。对于同时有 `manual` 封禁和 CrowdSec 封禁的 IP，只列出 `crowdsec` 不会丢弃任何连接，客户端会收到 403 页面。
- 当 `USE_REAL_IP` 为 `yes` 且来源基于请求头时，或当 `USE_PROXY_PROTOCOL` 为 `yes` 但 `USE_REAL_IP` 不是 `yes` 或 `REAL_IP_HEADER` 不是 `proxy_protocol` 时，会跳过丢弃并保留 403 页面，因为此时无法得知客户端地址。三项都已设置时，如果连接的对端在 `REAL_IP_FROM` 中，丢弃使用 PROXY 协议提供的地址，否则使用对端地址。被本地白名单放行的 IP 也会跳过。
- 启用 Redis 时，只有在被封禁 IP 的请求经过常规封禁检查之后，握手才会被丢弃，因此第一个请求仍会收到 403 页面。
- 当 `SECURITY_MODE` 为 `detect` 时，握手会继续，并记录一条警告。
- HTTP/3（QUIC）连接永远不会被丢弃，它们会收到 403 页面。
- 每次丢弃都会按原因计入指标。
- 此功能与 CrowdSec 封禁的状态存放在共享内存区域 `bans_meta` 中。该区域始终以 10 MiB 声明，但只有设置了 `BANS_TLS_DROP_REASONS` 或 `CROWDSEC_BAN_REFRESH` 后才会使用其内存。

### 配置设置

=== "核心设置"

    | 设置                  | 默认值            | 上下文    | 多个 | 描述                                                               |
    | --------------------- | ----------------- | --------- | ---- | ------------------------------------------------------------------ |
    | `SERVER_NAME`         | `www.example.com` | multisite | 否   | **主域名：** 此站点的主域名（或 IP 地址）。在多站点模式下为必需。  |
    | `BUNKERWEB_INSTANCES` | `127.0.0.1`       | global    | 否   | **BunkerWeb 实例：** 以空格分隔的 BunkerWeb 实例列表。             |
    | `MULTISITE`           | `no`              | global    | 否   | **多站点：** 设置为 `yes` 以启用托管具有不同配置的多个网站。       |
    | `SECURITY_MODE`       | `block`           | multisite | 否   | **安全级别：** 控制安全强制执行的级别。选项：`detect` 或 `block`。 |
    | `BANS_TLS_DROP_REASONS` | | multisite | 否 | **在 TLS 丢弃的封禁：** 其被封禁 IP 在 TLS 握手时被丢弃（而不是收到 403 页面）的封禁原因（`crowdsec`、`bad_behavior`、`manual`、`ui`、`api`，以空格分隔）。在基于请求头的真实 IP 下会跳过，在 PROXY 协议之后也会跳过，除非 `REAL_IP_HEADER` 为 `proxy_protocol`。从不应用于 HTTP/3。 |
    | `SERVER_TYPE`         | `http`            | multisite | 否   | **服务器类型：** 定义服务器是 `http` 还是 `stream` 类型。          |

=== "API 设置"

    | 设置               | 默认值        | 上下文 | 多个 | 描述                                                                                           |
    | ------------------ | ------------- | ------ | ---- | ---------------------------------------------------------------------------------------------- |
    | `USE_API`          | `yes`         | global | 否   | **激活 API：** 激活 API 以控制 BunkerWeb。                                                     |
    | `API_HTTP_PORT`    | `5000`        | global | 否   | **API 端口：** API 的监听端口号。                                                              |
    | `API_HTTPS_PORT`   | `5443`        | global | 否   | **API HTTPS 端口：** API 的监听端口号 (TLS)。                                                  |
    | `API_LISTEN_HTTP`  | `yes`         | global | 否   | **API 监听 HTTP：** 启用 API 的 HTTP 监听器。                                                  |
    | `API_LISTEN_HTTPS` | `no`          | global | 否   | **API 监听 HTTPS：** 启用 API 的 HTTPS (TLS) 监听器。                                          |
    | `API_LISTEN_IP`    | `0.0.0.0`     | global | 否   | **API 监听 IP：** API 的监听 IP 地址。                                                         |
    | `API_SERVER_NAME`  | `bwapi`       | global | 否   | **API 服务器名称：** API 的服务器名称（虚拟主机）。                                            |
    | `API_WHITELIST_IP` | `127.0.0.0/8` | global | 否   | **API 白名单 IP：** 允许联系 API 的 IP/网络列表。                                              |
    | `API_TOKEN`        |               | global | 否   | **API 访问令牌（可选）：** 如果设置，所有 API 请求都必须包含 `Authorization: Bearer <token>`。 |

    注意：出于引导原因，如果您启用 `API_TOKEN`，您必须在 BunkerWeb 实例和调度程序的**两个**环境中都设置它。当 `API_TOKEN` 存在于其环境中时，调度程序会自动包含 `Authorization` 标头。如果未设置，则不发送标头，BunkerWeb 将不强制执行令牌身份验证。您可以通过设置 `API_LISTEN_HTTPS=yes`（端口：`API_HTTPS_PORT`，默认 `5443`）通过 HTTPS 公开 API。

    使用 curl 的测试示例（替换令牌和主机）：

    ```bash
    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         http://<bunkerweb-host>:5000/ping

    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         --insecure \
         https://<bunkerweb-host>:5443/ping
    ```

=== "网络和端口设置"

    | 设置                     | 默认值       | 上下文    | 多个 | 描述                                                                          |
    | ------------------------ | ------------ | --------- | ---- | ----------------------------------------------------------------------------- |
    | `HTTP_PORT`              | `8080`       | global    | 是   | **HTTP 端口：** HTTP 流量的端口号。留空以禁用HTTP监听。                       |
    | `HTTPS_PORT`             | `8443`       | global    | 是   | **HTTPS 端口：** HTTPS 流量的端口号。留空以禁用HTTPS监听。                    |
    | `USE_IPV6`               | `no`         | global    | 否   | **IPv6 支持：** 启用 IPv6 连接。                                              |
    | `DNS_RESOLVERS`          | `127.0.0.11` | global    | 否   | **DNS 解析器：** 要使用的解析器的 DNS 地址。                                  |
    | `DNS_FAILURE_CACHE_TIME` | `60`         | global    | 否   | **DNS 失败缓存时间：** 失败的 DNS 查询在再次发送前被记住的秒数（1 至 3600）。 |
    | `CLIENT_BODY_TIMEOUT`    | `10s`        | multisite | 否   | **客户端请求体超时：** 读取客户端请求体的超时时间。                           |
    | `CLIENT_HEADER_TIMEOUT`  | `10s`        | multisite | 否   | **客户端请求头超时：** 读取客户端请求头的超时时间。                           |
    | `KEEPALIVE_TIMEOUT`      | `15s`        | global    | 否   | **Keepalive 超时：** 客户端 Keepalive 连接的超时时间。                        |
    | `SEND_TIMEOUT`           | `10s`        | global    | 否   | **发送超时：** 向客户端传输响应的超时时间。                                   |

    对于长连接 gRPC 流，请按服务设置 `CLIENT_HEADER_TIMEOUT` 和 `CLIENT_BODY_TIMEOUT`（例如 `netbird.example.com_CLIENT_HEADER_TIMEOUT=1d`）。全局 `CLIENT_HEADER_TIMEOUT` 应保持较短：它还限制默认服务器上的 TLS 握手时间，以及重新加载后未完成的握手使旧工作进程继续存活的时间。 当服务继承全局值时，`server-http` 自定义配置中已有的 `client_header_timeout` 或 `client_body_timeout` 指令仍可正常工作。为服务设置不同的超时值时，请删除对应的自定义指令，以免产生重复指令。

    失败的 DNS 查询（超时、SERVFAIL、REFUSED）会被记住 `DNS_FAILURE_CACHE_TIME` 秒，因此解析器故障时不再对每个请求发送反向 DNS 和 DNSBL 查询。被记住的失败绝不会被当作记录不存在。

=== "流服务器设置"

    | 设置                     | 默认值 | 上下文    | 多个 | 描述                                                           |
    | ------------------------ | ------ | --------- | ---- | -------------------------------------------------------------- |
    | `LISTEN_STREAM`          | `yes`  | multisite | 否   | **监听流：** 启用对非 SSL（直通）的监听。                      |
    | `LISTEN_STREAM_PORT`     | `1337` | multisite | 是   | **流端口：** 非 SSL（直通）的监听端口。留空以禁用非SSL流监听。 |
    | `LISTEN_STREAM_PORT_SSL` | `4242` | multisite | 是   | **流 SSL 端口：** SSL（直通）的监听端口。留空以禁用SSL流监听。 |
    | `USE_TCP`                | `yes`  | multisite | 否   | **TCP 监听：** 启用 TCP 监听（流）。                           |
    | `USE_UDP`                | `no`   | multisite | 否   | **UDP 监听：** 启用 UDP 监听（流）。                           |

=== "工作进程设置"

    | 设置                      | 默认值 | 上下文 | 多个 | 描述                                                                                                  |
    | ------------------------- | ------ | ------ | ---- | ----------------------------------------------------------------------------------------------------- |
    | `WORKER_PROCESSES`        | `auto` | global | 否   | **工作进程数：** 工作进程的数量。设置为 `auto` 以使用可用核心数。                                     |
    | `WORKER_CONNECTIONS`      | `1024` | global | 否   | **工作连接数：** 每个工作进程的最大连接数。                                                           |
    | `WORKER_RLIMIT_NOFILE`    | `2048` | global | 否   | **文件描述符限制：** 每个工作进程的最大打开文件数。                                                   |
    | `WORKER_SHUTDOWN_TIMEOUT` | `30s`  | global | 否   | **工作进程关闭超时：** 工作进程优雅关闭的超时时间。在重新加载期间，旧工作进程在此超时后将被强制终止。 |

=== "内存设置"

    | 设置                              | 默认值 | 上下文 | 多个 | 描述                                                                                                             |
    | --------------------------------- | ------ | ------ | ---- | ---------------------------------------------------------------------------------------------------------------- |
    | `WORKERLOCK_MEMORY_SIZE`          | `48k`  | global | 否   | **工作锁内存大小：** 用于初始化工作进程的 lua_shared_dict 大小（例如 `8192`, `48k`, `16m`）。                    |
    | `INTERNALSTORE_MEMORY_SIZE`       | `64m`  | global | 否   | 为内部存储预留的内存。                                                                                           |
    | `DATASTORE_MEMORY_SIZE`           | `64m`  | global | 否   | **数据存储内存大小：** 内部数据存储的大小（例如 `8192`, `64k`, `64m`）。                                         |
    | `DATASTORE_LRU_SIZE`              | `10k`  | global | 否   | **数据存储 LRU 大小：** 每个工作进程共享数据存储 LRU 的槽数。接受整数或 `k`/`m` 简写（例如 `1k`、`10k`、`1m`）。 |
    | `CACHESTORE_MEMORY_SIZE`          | `64m`  | global | 否   | **缓存存储内存大小：** 内部缓存存储的大小（例如 `8192`, `64k`, `64m`）。                                         |
    | `CACHESTORE_IPC_MEMORY_SIZE`      | `16m`  | global | 否   | **缓存存储 IPC 内存大小：** 内部缓存存储 (ipc) 的大小（例如 `8192`, `16k`, `16m`）。                             |
    | `CACHESTORE_MISS_MEMORY_SIZE`     | `16m`  | global | 否   | **缓存存储未命中内存大小：** 内部缓存存储（未命中）的大小（例如 `8192`, `16k`, `16m`）。                         |
    | `CACHESTORE_LOCKS_MEMORY_SIZE`    | `16m`  | global | 否   | **缓存存储锁内存大小：** 内部缓存存储（锁）的大小（例如 `8192`, `16k`, `16m`）。                                 |
    | `SESSIONS_REVOCATION_MEMORY_SIZE` | `16m`  | global | 否   | **会话吊销内存大小：** 存放已吊销 Cookie 会话标识符的存储大小（例如 `8192`, `16k`, `16m`）。                     |

=== "日志设置"

    | 设置               | 默认值                                                                                                                               | 上下文 | 多个 | 描述                                                                                                                        |
    | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------ | ------ | ---- | --------------------------------------------------------------------------------------------------------------------------- |
    | `LOG_FORMAT`       | `$host $remote_addr - $request_id $bw_log_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"` | global | 是   | **日志格式：** 用于访问日志的格式。                                                                                         |
    | `ACCESS_LOG`       | `/var/log/bunkerweb/access.log`                                                                                                      | global | 是   | **访问日志路径：** 文件路径、`syslog:server=地址[:端口][,参数=值]` 或共享缓冲 `memory:名称:大小`；设置为 `off` 可禁用日志。 |
    | `ERROR_LOG`        | `/var/log/bunkerweb/error.log`                                                                                                       | global | 是   | **错误日志路径：** 文件路径、`stderr`、`syslog:server=地址[:端口][,参数=值]` 或 `memory:大小`。                             |
    | `LOG_LEVEL`        | `notice`                                                                                                                             | global | 是   | **日志级别：** 错误日志的详细程度。选项：`debug`, `info`, `notice`, `warn`, `error`, `crit`, `alert`, `emerg`。             |
    | `TIMERS_LOG_LEVEL` | `debug`                                                                                                                              | global | 否   | **计时器日志级别：** 计时器的日志级别。选项：`debug`, `info`, `notice`, `warn`, `err`, `crit`, `alert`, `emerg`。           |

    !!! tip "日志记录最佳实践"
        - 对于生产环境，请使用 `notice`、`warn` 或 `error` 日志级别以最小化日志量。
        - 为了调试问题，请暂时将日志级别设置为 `debug` 以获取更详细的信息。

=== "集成设置"

    | 设置                     | 默认值 | 上下文    | 多个 | 描述                                                                     |
    | ------------------------ | ------ | --------- | ---- | ------------------------------------------------------------------------ |
    | `AUTOCONF_MODE`          | `no`   | global    | 否   | **自动配置模式：** 启用 Autoconf Docker 集成。                           |
    | `SWARM_MODE`             | `no`   | global    | 否   | **Swarm 模式：** 启用 Docker Swarm 集成。                                |
    | `KUBERNETES_MODE`        | `no`   | global    | 否   | **Kubernetes 模式：** 启用 Kubernetes 集成。                             |
    | `USE_TEMPLATE`           |        | multisite | 否   | **使用模板：** 要使用的配置模板，它将覆盖特定设置的默认值；在服务上设置的值会覆盖模板。              |

=== "Nginx 设置"

    | 设置                            | 默认值        | 上下文 | 多个 | 描述                                                                  |
    | ------------------------------- | ------------- | ------ | ---- | --------------------------------------------------------------------- |
    | `NGINX_PREFIX`                  | `/etc/nginx/` | global | 否   | **Nginx 前缀：** nginx 将搜索配置的位置。                             |
    | `SERVER_NAMES_HASH_BUCKET_SIZE` |               | global | 否   | **服务器名称哈希桶大小：** `server_names_hash_bucket_size` 指令的值。 |

### 示例配置

=== "基本生产设置"

    一个具有严格安全性的生产站点的标准配置：

    ```yaml
    SECURITY_MODE: "block"
    SERVER_NAME: "example.com"
    LOG_LEVEL: "notice"
    ```

=== "开发模式"

    一个带有额外日志记录的开发环境的配置：

    ```yaml
    SECURITY_MODE: "detect"
    SERVER_NAME: "dev.example.com"
    LOG_LEVEL: "debug"
    ```

=== "多站点配置"

    用于托管多个网站的配置：

    ```yaml
    MULTISITE: "yes"

    # 第一个站点
    site1.example.com_SERVER_NAME: "site1.example.com"
    site1.example.com_SECURITY_MODE: "block"

    # 第二个站点
    site2.example.com_SERVER_NAME: "site2.example.com"
    site2.example.com_SECURITY_MODE: "detect"
    ```

=== "流服务器配置"

    用于 TCP/UDP 服务器的配置：

    ```yaml
    SERVER_TYPE: "stream"
    SERVER_NAME: "stream.example.com"
    LISTEN_STREAM: "yes"
    LISTEN_STREAM_PORT: "1337"
    USE_TCP: "yes"
    USE_UDP: "no"
    ```

=== "禁用监听模式"

    您可以通过将端口设置留空来禁用特定的监听模式：

    ```yaml
    # 禁用 HTTP 监听（仅 HTTPS）
    HTTP_PORT: ""
    HTTPS_PORT: "8443"

    # 禁用 HTTPS 监听（仅 HTTP）
    HTTP_PORT: "8080"
    HTTPS_PORT: ""

    # Stream：禁用非 SSL 监听（仅 SSL）
    LISTEN_STREAM_PORT: ""
    LISTEN_STREAM_PORT_SSL: "4242"

    # Stream：禁用 SSL 监听（仅非 SSL）
    LISTEN_STREAM_PORT: "1337"
    LISTEN_STREAM_PORT_SSL: ""
    ```
