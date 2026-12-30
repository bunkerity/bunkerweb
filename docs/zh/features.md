# 功能

本节包含 BunkerWeb 支持的完整设置列表。若尚未熟悉 BunkerWeb，建议先阅读文档中的[概念](concepts.md)部分。请根据您的[集成](integrations.md)说明应用相应的设置。

## 全局设置


STREAM 支持 :warning:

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

- 全局阶段：`PLUGINS_ORDER_INIT`、`PLUGINS_ORDER_INIT_WORKER`、`PLUGINS_ORDER_SSL_CLIENT_HELLO`、`PLUGINS_ORDER_TIMER`。
- 按站点的阶段：`PLUGINS_ORDER_SET`、`PLUGINS_ORDER_ACCESS`、`PLUGINS_ORDER_SSL_CERTIFICATE`、`PLUGINS_ORDER_HEADER`、`PLUGINS_ORDER_LOG`、`PLUGINS_ORDER_PREREAD`、`PLUGINS_ORDER_LOG_STREAM`、`PLUGINS_ORDER_LOG_DEFAULT`。
- 语义：列出的插件在该阶段优先执行；其余插件仍按正常顺序执行。仅使用空格分隔插件 ID。

### 安全模式 {#security-modes}

`SECURITY_MODE` 设置决定了 BunkerWeb 如何处理检测到的威胁。这个灵活的功能允许您根据具体需求在监控或主动阻止可疑活动之间进行选择：

- **`detect`**：记录潜在威胁而不阻止访问。此模式对于以安全、无干扰的方式识别和分析误报非常有用。
- **`block`**（默认）：主动阻止检测到的威胁，同时记录事件以防止未经授权的访问并保护您的应用程序。

切换到 `detect` 模式可以帮助您识别和解决潜在的误报，而不会干扰合法客户端。一旦这些问题得到解决，您就可以自信地切换回 `block` 模式以获得全面保护。

### 在 TLS 握手阶段丢弃被封禁的连接 {#bans-tls-drop}

被封禁的客户端通常会完成 TLS 握手，然后收到封禁页面（403）。`BANS_TLS_DROP_REASONS` 列出了一些封禁原因，对于这些原因，BunkerWeb 会在握手一开始就关闭连接，早于任何证书或密钥交换工作。客户端看到的是 TLS 错误，而不是页面。当被封禁的地址不断重新连接时，这样可以节省 CPU。

该值是以空格分隔的原因列表，可取 `crowdsec`、`bad_behavior`、`manual`、`ui` 和 `api`。默认值为空，即所有封禁都保持返回 403 页面。我们建议设置为 `crowdsec`。

- 只有实际生效的那条封禁的原因才会计入。对于同时有 `manual` 封禁和 CrowdSec 封禁的 IP，显式封禁先于 CrowdSec 封禁被判定，因此只列出 `crowdsec` 时不会丢弃任何连接，客户端会收到 403 页面。
- 当 `USE_REAL_IP` 为 `yes` 且来源基于请求头时，或者当 `USE_PROXY_PROTOCOL` 为 `yes` 但 `USE_REAL_IP` 未设为 `yes` 且 `REAL_IP_HEADER` 未设为 `proxy_protocol` 时，会跳过丢弃并保留 403 页面，因为此时还不知道客户端地址。三者都设置后，当发起连接的对端位于 `REAL_IP_FROM` 中时，丢弃使用 PROXY 协议地址，否则使用对端地址。
- 被 IP 地址或网络白名单放行的 IP 不会被丢弃。其他类型的白名单（反向 DNS、ASN、User-Agent）此时无法求值，会被忽略。
- 启用 Redis 时，只有在实例持有该封禁的本地副本期间才会丢弃握手。实例会在收到该 IP 的请求后将 Redis 中的封禁缓存最多 30 秒，因此第一个请求仍会收到 403 页面，随后最多 30 秒内的握手会被丢弃。
- 当 `SECURITY_MODE` 设为 `detect` 时，握手继续进行，并记录一条警告。
- HTTP/3（QUIC）连接绝不会被丢弃，它们会收到 403 页面。

需要了解的限制：

- 默认服务器只读取全局的 `BANS_TLS_DROP_REASONS` 和全局封禁。
- TCP 和 UDP（stream）服务没有 TLS 握手钩子：该设置不适用于它们。
- 警告对每个 IP 和每个 worker 进程最多每分钟记录一次，而不是整个集群每分钟一次。

### 配置设置

=== "核心设置"

    | 设置                  | 默认值            | 上下文    | 多个 | 描述                                                               |
    | --------------------- | ----------------- | --------- | ---- | ------------------------------------------------------------------ |
    | `SERVER_NAME`         | `www.example.com` | multisite | 否   | **主域名：** 此站点的主域名（或 IP 地址）。在多站点模式下为必需。  |
    | `BUNKERWEB_INSTANCES` | `127.0.0.1`       | global    | 否   | **BunkerWeb 实例：** 以空格分隔的 BunkerWeb 实例列表。             |
    | `MULTISITE`           | `no`              | global    | 否   | **多站点：** 设置为 `yes` 以启用托管具有不同配置的多个网站。       |
    | `SECURITY_MODE`       | `block`           | multisite | 否   | **安全级别：** 控制安全强制执行的级别。选项：`detect` 或 `block`。 |
    | `BANS_TLS_DROP_REASONS` |  | multisite | 否 | **在 TLS 握手时丢弃封禁：** 封禁原因（`crowdsec`、`bad_behavior`、`manual`、`ui`、`api`，以空格分隔），其被封禁的 IP 会在 TLS 握手阶段被丢弃，而不是收到 403 页面。使用基于请求头的真实 IP 时会跳过；使用 PROXY 协议时也会跳过，除非真实 IP 使用 `proxy_protocol`。从不应用于 HTTP/3。 |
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

    当 `API_LISTEN_HTTPS=yes` 时，BunkerWeb 会在首次渲染配置前，于 `/var/lib/bunkerweb` 为每个实例创建持久的自签名证书。内部证书私钥仅保留在实例本地，不会经由 worker、数据库或 API 传输。若无法创建所需证书，启动将中止，而不会降级为明文。有效的证书与密钥对会在重启时复用；缺失、损坏或剩余有效期不足 30 天的证书对会被替换，指纹也会随之变化。固定证书指纹的客户端随后必须手动更新固定值。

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

    | 设置                    | 默认值       | 上下文       | 多个 | 描述                                                       |
    | ----------------------- | ------------ | --------- | ---- | ---------------------------------------------------------- |
    | `HTTP_PORT`             | `8080`       | multisite | 是   | **HTTP 端口：** HTTP 流量的端口号。留空以禁用HTTP监听。    |
    | `HTTPS_PORT`            | `8443`       | multisite | 是   | **HTTPS 端口：** HTTPS 流量的端口号。留空以禁用HTTPS监听。 |
    | `USE_IPV6`              | `no`         | global    | 否   | **IPv6 支持：** 启用 IPv6 连接。                           |
    | `DNS_RESOLVERS`         | `127.0.0.11` | global    | 否   | **DNS 解析器：** 要使用的解析器的 DNS 地址。               |
    | `DNS_FAILURE_CACHE_TIME` | `60` | global    | 否   | **DNS 失败缓存时间：** 失败的 DNS 查询在再次发送前被记住的秒数（1 到 3600）。 |
    | `CLIENT_BODY_TIMEOUT`   | `10s`        | multisite | 否   | **客户端请求体超时：** 读取客户端请求体的超时时间。        |
    | `CLIENT_HEADER_TIMEOUT` | `10s`        | multisite | 否   | **客户端请求头超时：** 读取客户端请求头的超时时间。        |
    | `KEEPALIVE_TIMEOUT`     | `15s`        | global    | 否   | **Keepalive 超时：** 客户端 Keepalive 连接的超时时间。     |
    | `SEND_TIMEOUT`          | `10s`        | global    | 否   | **发送超时：** 向客户端传输响应的超时时间。                |

    失败的 DNS 查询（超时、SERVFAIL、REFUSED）会被记住 `DNS_FAILURE_CACHE_TIME` 秒，因此解析器故障不再使每个请求都发送反向 DNS 和 DNSBL 查询。被记住的失败绝不会被视为记录不存在。

    对于长连接的 gRPC 流，请按服务设置 `CLIENT_HEADER_TIMEOUT` 和 `CLIENT_BODY_TIMEOUT`（例如 `netbird.example.com_CLIENT_HEADER_TIMEOUT=1d`）。请保持全局 `CLIENT_HEADER_TIMEOUT` 较短：它同时限制默认服务器上的 TLS 握手，以及未完成的握手在重载后可使旧 worker 存活的时间。当服务继承全局值时，`server-http` 自定义配置中已有的 `client_header_timeout` 或 `client_body_timeout` 指令仍然有效。为服务设置不同的超时时，请删除对应的自定义指令，以免出现重复指令。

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
    | `WORKER_SHUTDOWN_TIMEOUT` | `30s`  | global | 否   | **工作进程关闭超时：** 重新加载后，旧的工作进程有 `WORKER_SHUTDOWN_TIMEOUT` 的时间完成工作；届时仍打开的连接会被关闭，包括 WebSocket 会话。 |

=== "内存设置"

    | 设置                           | 默认值 | 上下文 | 多个 | 描述                                                             |
    | ------------------------------ | ------ | ------ | ---- | ---------------------------------------------------------------- |
    | `WORKERLOCK_MEMORY_SIZE`       | `48k`  | global | 否   | **工作锁内存大小：** 用于初始化工作进程的 lua_shared_dict 大小。 |
    | `DATASTORE_MEMORY_SIZE`        | `64m`  | global | 否   | **数据存储内存大小：** 内部数据存储的大小。                      |
    | `DATASTORE_LRU_SIZE`           | `10k`  | global | 否   | **数据存储 LRU 大小：** 每个工作进程共享数据存储 LRU 的槽数。接受整数或 `k`/`m` 简写（例如 `1k`、`10k`、`1m`）。 |
    | `CACHESTORE_MEMORY_SIZE`       | `64m`  | global | 否   | **缓存存储内存大小：** 内部缓存存储的大小。                      |
    | `CACHESTORE_IPC_MEMORY_SIZE`   | `16m`  | global | 否   | **缓存存储 IPC 内存大小：** 内部缓存存储 (ipc) 的大小。          |
    | `CACHESTORE_MISS_MEMORY_SIZE`  | `16m`  | global | 否   | **缓存存储未命中内存大小：** 内部缓存存储（未命中）的大小。      |
    | `CACHESTORE_LOCKS_MEMORY_SIZE` | `16m`  | global | 否   | **缓存存储锁内存大小：** 内部缓存存储（锁）的大小。              |
    | `SESSIONS_REVOCATION_MEMORY_SIZE` | `16m` | global | 否   | **会话吊销内存大小：** 存放已吊销 Cookie 会话标识符的存储大小。   |

=== "日志设置"

    | 设置               | 默认值                                                                                                                                     | 上下文 | 多个 | 描述                                                                                                                        |
    | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ | ------ | ---- | --------------------------------------------------------------------------------------------------------------------------- |
    | `LOG_FORMAT`       | `$host $remote_addr - $request_id $bw_log_user [$time_local] \"$request\" $status $body_bytes_sent \"$http_referer\" \"$http_user_agent\"` | global | 否   | **日志格式：** 用于访问日志的格式。                                                                                         |
    | `ACCESS_LOG`       | `/var/log/bunkerweb/access.log`                                                                                                            | global | 是   | **访问日志路径：** 文件路径、`syslog:server=地址[:端口][,参数=值]` 或共享缓冲 `memory:名称:大小`；设置为 `off` 可禁用日志。 |
    | `ERROR_LOG`        | `/var/log/bunkerweb/error.log`                                                                                                             | global | 是   | **错误日志路径：** 文件路径、`stderr`、`syslog:server=地址[:端口][,参数=值]` 或 `memory:大小`。                             |
    | `LOG_LEVEL`        | `notice`                                                                                                                                   | global | 是   | **日志级别：** 错误日志的详细程度。选项：`debug`, `info`, `notice`, `warn`, `error`, `crit`, `alert`, `emerg`。             |
    | `TIMERS_LOG_LEVEL` | `debug`                                                                                                                                    | global | 否   | **计时器日志级别：** 计时器的日志级别。选项：`debug`, `info`, `notice`, `warn`, `err`, `crit`, `alert`, `emerg`。           |

    !!! tip "日志记录最佳实践"
        - 对于生产环境，请使用 `notice`、`warn` 或 `error` 日志级别以最小化日志量。
        - 为了调试问题，请暂时将日志级别设置为 `debug` 以获取更详细的信息。

    !!! info "增强上下文变量"
        除 NGINX 原生变量外，`LOG_FORMAT` 还支持以下变量。它们**每个请求（或每个流会话）只解析一次**并与各插件共享，因此把它们加入日志格式不会带来额外查询开销。

        | 变量               | 取值                                                            |
        | ------------------ | --------------------------------------------------------------- |
        | `$bw_kind`         | `http` 或 `stream`                                              |
        | `$bw_protocol`     | `http`、`https`、`tcp` 或 `udp`                                 |
        | `$bw_ip_is_global` | `yes` 或 `no`                                                   |
        | `$bw_ip_version`   | `4` 或 `6`                                                      |
        | `$bw_country`      | ISO 3166-1 alpha-2 代码、`local`（私有 IP）或 `unknown`（未匹配） |
        | `$bw_city`         | 城市名称，或为空（需要 `GEOIP_CITY=yes`）                        |
        | `$bw_asn_number`   | AS 号，或为空                                                    |
        | `$bw_asn_org`      | AS 组织名，或为空                                                |

        使用这些变量的 JSON 访问日志示例：

        ```
        LOG_FORMAT={"request_id":"$request_id","ip":"$remote_addr","country":"$bw_country","asn":"$bw_asn_number","asn_org":"$bw_asn_org","method":"$request_method","uri":"$request_uri","status":$status}
        ```

        若某个 server 块未填充这些变量（默认服务器、内部 API），日志中记录 `-`。GeoIP 数据来自 [GeoIP](#geoip) 插件所管理的数据库：缺少其中任意一个时，`$bw_country` 为 `unknown`，`$bw_city` 为空，流量仍正常放行。

=== "集成设置"

    | 设置                     | 默认值 | 上下文    | 多个 | 描述                                                                     |
    | ------------------------ | ------ | --------- | ---- | ------------------------------------------------------------------------ |
    | `AUTOCONF_MODE`          | `no`   | global    | 否   | **自动配置模式：** 启用 Autoconf Docker 集成。                           |
    | `SWARM_MODE`             | `no`   | global    | 否   | **Swarm 模式：** 启用 Docker Swarm 集成。                                |
    | `KUBERNETES_MODE`        | `no`   | global    | 否   | **Kubernetes 模式：** 启用 Kubernetes 集成。                             |
    | `KEEP_CONFIG_ON_RESTART` | `yes`  | global    | 否   | **重启时保留配置：** 实例重启时保留当前配置，而不是回退到临时启动配置，直到 Scheduler 发送新的配置。等待期间实例会继续执行防护。设置为 `no` 可在每次重启时重新生成临时配置。 |
    | `USE_TEMPLATE`           |        | multisite | 否   | **使用模板：** 要使用的配置模板，它将覆盖特定设置的默认值。              |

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

## ACME <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


如需更详细的指南，请参阅[高级用法](advanced.md#acme)文档。

STREAM 支持 :white_check_mark:

Advanced ACME certificate management with custom CA support, certificate monitoring dashboard, expiry alerting, CT log monitoring, and enhanced OCSP stapling. Complements the built-in Let's Encrypt plugin.

| 参数                                | 默认值      | 上下文    | 可重复 | 描述                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| ----------------------------------- | ----------- | --------- | ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `USE_ACME`                          | `no`        | multisite | 否     | Enable ACME certificate management for this service using a custom ACME-compatible Certificate Authority.                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_PASSTHROUGH`                  | `no`        | multisite | 否     | Pass through ACME HTTP-01 challenge requests to the upstream server.                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_DIRECTORY_URL`                |             | multisite | 否     | ACME directory URL of the Certificate Authority (e.g. https://ca.example.com/acme/directory for Step CA, https://vault.example.com/v1/pki/acme/directory for Vault PKI).                                                                                                                                                                                                                                                                                                                         |
| `ACME_EMAIL`                        |             | multisite | 否     | Email address for ACME account registration and notifications.                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `ACME_EAB_KID`                      |             | multisite | 否     | External Account Binding Key ID (required by some CAs like Sectigo, Google Trust Services).                                                                                                                                                                                                                                                                                                                                                                                                      |
| `ACME_EAB_HMAC_KEY`                 |             | multisite | 否     | External Account Binding HMAC key (base64-encoded, required when EAB Key ID is set).                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_CA_CERT_PATH`                 |             | multisite | 否     | File path to the root CA certificate for private ACME servers (Step CA, Vault PKI). Required when the CA root is not in the system trust store.                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_CHALLENGE`                    | `http`      | multisite | 否     | ACME challenge type. HTTP-01 is simplest; DNS-01 is required for wildcard certificates; TLS-ALPN-01 works when port 80 is unavailable.                                                                                                                                                                                                                                                                                                                                                           |
| `ACME_DNS_PROVIDER`                 |             | multisite | 否     | DNS provider for DNS-01 challenges.                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `ACME_DNS_CREDENTIAL_ITEM`          |             | multisite | 是     | Configuration item for the DNS provider credentials (e.g. 'cloudflare_api_token 123456'). Values can be base64 encoded.                                                                                                                                                                                                                                                                                                                                                                          |
| `ACME_DNS_CREDENTIAL_DECODE_BASE64` | `yes`       | multisite | 是     | Automatically decode base64 encoded DNS provider credentials.                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `ACME_DNS_PROPAGATION`              | `default`   | multisite | 否     | Time to wait for DNS propagation in seconds for DNS challenges.                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_DNS_ALIAS`                    |             | multisite | 否     | Target zone for DNS-01 CNAME delegation. ACME PRO writes a per-cert domain alias JSON map and passes it to certbot with --dns-<provider>-domain-aliases-file, so DNS credentials only need to control the alias zone. Prerequisite: each cert domain must already have a CNAME `_acme-challenge.<domain>` -> `_acme-challenge.<target>` (and the target zone must resolve). Example: 'alias.acmeplay.org'. Silently ignored on older runtimes or with incompatible DNS providers (e.g. route53). |
| `ACME_KEY_TYPE`                     | `ecdsa`     | multisite | 否     | Key type for the certificate. ECDSA is smaller and faster; RSA has broader compatibility.                                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_KEY_SIZE`                     | `256`       | multisite | 否     | Key size in bits. For ECDSA: 256 or 384. For RSA: 2048 or 4096.                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_PREFERRED_CHAIN`              |             | multisite | 否     | Preferred certificate chain issuer CN. Selects the preferred chain when the CA provides multiple.                                                                                                                                                                                                                                                                                                                                                                                                |
| `ACME_RENEWAL_DAYS`                 | `30`        | multisite | 否     | Renew the certificate when it has fewer than this many days until expiry.                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_SSL_VERIFY`                   | `yes`       | multisite | 否     | Verify SSL certificates when communicating with the ACME server. Disable only for testing with self-signed CA certs.                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_WILDCARD`                     | `no`        | multisite | 否     | Request wildcard certificate (requires DNS-01 challenge). The base domain is the parent of each server name, so www.example.com yields example.com and *.example.com.                                                                                                                                                                                                                                                                                                                            |
| `ACME_DISABLE_PUBLIC_SUFFIXES`      | `yes`       | multisite | 否     | Refuse certificate requests for domains matching the Public Suffix List (recommended, default: yes).                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_MUST_STAPLE`                  | `no`        | multisite | 否     | Request the OCSP Must-Staple extension in the certificate.                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_MAX_RETRIES`                  | `3`         | multisite | 否     | Number of times to retry certificate generation on failure (0 disables retries).                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `USE_ACME_MONITORING`               | `yes`       | global    | 否     | Enable certificate expiry monitoring and status tracking for all managed certificates (including OSS Let's Encrypt certificates).                                                                                                                                                                                                                                                                                                                                                                |
| `ACME_ALERT_DAYS`                   | `30 14 7 1` | global    | 否     | Space-separated list of day thresholds that trigger expiry alerts.                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `USE_ACME_ALERT_WEBHOOK`            | `no`        | global    | 否     | Send certificate alerts via webhook.                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_ALERT_WEBHOOK_URLS`           |             | global    | 否     | Space-separated list of webhook URLs for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `USE_ACME_ALERT_EMAIL`              | `no`        | global    | 否     | Send certificate alerts via email.                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `ACME_ALERT_SMTP_EMAILS`            |             | global    | 否     | Space-separated list of email recipients for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `ACME_ALERT_SMTP_HOST`              |             | global    | 否     | SMTP host for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `ACME_ALERT_SMTP_PORT`              | `465`       | global    | 否     | SMTP port for certificate alert emails (SSL=465, TLS=587).                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_ALERT_SMTP_FROM_EMAIL`        |             | global    | 否     | Sender email address for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `ACME_ALERT_SMTP_FROM_USER`         |             | global    | 否     | SMTP authentication user for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `ACME_ALERT_SMTP_FROM_PASSWORD`     |             | global    | 否     | SMTP authentication password for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_ALERT_SMTP_SSL`               | `SSL`       | global    | 否     | Connection type for certificate alert SMTP.                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `USE_ACME_CT_MONITORING`            | `no`        | global    | 否     | Enable Certificate Transparency log monitoring. Queries crt.sh to detect unauthorized certificate issuance for your domains.                                                                                                                                                                                                                                                                                                                                                                     |
| `ACME_CT_MONITORED_DOMAINS`         |             | global    | 否     | Space-separated list of domains to monitor in CT logs. Leave empty to auto-detect from configured services.                                                                                                                                                                                                                                                                                                                                                                                      |
| `USE_ACME_OCSP_STAPLING`            | `no`        | multisite | 否     | Enable enhanced OCSP stapling with proactive response fetching and caching.                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `ACME_OCSP_CACHE_SIZE`              | `1m`        | global    | 否     | Size of the shared dictionary for OCSP response caching.                                                                                                                                                                                                                                                                                                                                                                                                                                         |

## Anti DDoS <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


如需更详细的指南，请参阅[高级用法](advanced.md#anti-ddos-pro)文档。

STREAM 支持 :x:

Provides enhanced protection against DDoS attacks by analyzing and filtering suspicious traffic.

| 参数                         | 默认值        | 上下文 | 可重复 | 描述                                                                    |
| ---------------------------- | ------------- | ------ | ------ | ----------------------------------------------------------------------- |
| `USE_ANTIDDOS`               | `no`          | global | 否     | Enable or disable anti DDoS protection to mitigate high traffic spikes. |
| `ANTIDDOS_METRICS_DICT_SIZE` | `10M`         | global | 否     | Size of in-memory storage for DDoS metrics (e.g., 10M, 500k).           |
| `ANTIDDOS_THRESHOLD`         | `100`         | global | 否     | Maximum suspicious requests allowed from a single IP before blocking.   |
| `ANTIDDOS_WINDOW_TIME`       | `10`          | global | 否     | Time window (seconds) to detect abnormal request patterns.              |
| `ANTIDDOS_STATUS_CODES`      | `429 403 444` | global | 否     | HTTP status codes treated as suspicious for DDoS analysis.              |
| `ANTIDDOS_DISTINCT_IP`       | `5`           | global | 否     | Minimum distinct IP count before enabling anti DDoS measures.           |

## Antibot

STREAM 支持 :x:

攻击者通常使用自动化工具（机器人）来尝试利用您的网站。为了防止这种情况，BunkerWeb 包含一个“Antibot”功能，它会挑战用户以证明他们是人类。如果用户成功完成挑战，他们将被授予访问您网站的权限。此功能默认禁用。

**工作原理：**

1.  当用户访问您的网站时，BunkerWeb 会检查他们是否已经通过了 antibot 挑战。
2.  如果没有，用户将被重定向到一个挑战页面。
3.  用户必须完成挑战（例如，解决一个 CAPTCHA，运行 JavaScript）。
4.  如果挑战成功，用户将被重定向回他们最初试图访问的页面，并可以正常浏览您的网站。

### 如何使用

请按照以下步骤启用和配置 Antibot 功能：

1.  **选择一个挑战类型：** 决定使用哪种类型的 antibot 挑战（例如，[captcha](#__tabbed_3_3)、[hcaptcha](#__tabbed_3_5)、[capjs](#__tabbed_3_8)、[javascript](#__tabbed_3_2)）。
2.  **启用该功能：** 在您的 BunkerWeb 配置中将 `USE_ANTIBOT` 设置为您选择的挑战类型。
3.  **配置设置：** 根据需要调整其他 `ANTIBOT_*` 设置。对于 reCAPTCHA、hCaptcha 和 Turnstile，请在相应的服务上创建账户并获取 API 密钥。对于 mCaptcha 和 Cap.js，您可以自行托管提供程序，或使用托管服务，然后配置所需的站点密钥和密钥。
4.  **重要提示：** 确保 `ANTIBOT_URI` 是您网站上一个未被使用的唯一 URL。

!!! important "关于 `ANTIBOT_URI` 设置"
    确保 `ANTIBOT_URI` 是您网站上一个未被使用的唯一 URL。

!!! info "已解决的挑战绑定到签发它的内容"
    已解决的挑战仅对签发它的服务、提供者和验证器设置有效：JavaScript 难度，或提供者的凭据和 URL。更改其中任何一项，或把会话出示给另一个服务，都会要求重新解决。升级前解决的会话不带其中任何一项，因此升级后每位访客都要再解决一次挑战。

!!! warning "集群环境中的会话配置"
    antibot 功能使用 cookie 来跟踪用户是否已完成挑战。如果您在集群环境中运行 BunkerWeb（多个 BunkerWeb 实例），您**必须**正确配置会话管理。这涉及在所有 BunkerWeb 实例中将 `SESSIONS_SECRET` 和 `SESSIONS_NAME` 设置设置为**相同的值**。如果您不这样做，用户可能会被反复提示完成 antibot 挑战。您可以在[此处](#sessions)找到有关会话配置的更多信息。

### 通用设置 {#通用设置}

以下设置在所有挑战机制中共享：

| 设置                   | 默认值       | 上下文    | 多个 | 描述                                                                                        |
| ---------------------- | ------------ | --------- | ---- | ------------------------------------------------------------------------------------------- |
| `ANTIBOT_URI`          | `/challenge` | multisite | 否   | **挑战 URL：** 用户将被重定向到以完成挑战的 URL。确保此 URL 未用于您网站上的任何其他内容。  |
| `ANTIBOT_TIME_RESOLVE` | `1m`         | multisite | 否   | **挑战时间限制：** 用户完成挑战的最长时间（以秒为单位）。此时间过后，将生成新的挑战。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `ANTIBOT_TIME_VALID`   | `1d`         | multisite | 否   | **挑战有效期：** 已完成的挑战的有效时间（以秒为单位）。此时间过后，用户将必须解决新的挑战。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `ANTIBOT_SUCCESS_URI`  |              | multisite | 否   | **成功后重定向 URL：** 用户成功解决挑战后重定向到的固定 URL，而不是他们最初请求的页面。留空则将用户返回其原始目标页面。 |

### 从挑战中排除流量

BunkerWeb 允许您指定某些用户、IP 或请求应完全绕过 antibot 挑战。这对于将受信任的服务、内部网络或应始终无需挑战即可访问的特定页面列入白名单非常有用：

| 设置                          | 默认值 | 上下文    | 多个 | 描述                                                                                                               |
| ----------------------------- | ------ | --------- | ---- | ------------------------------------------------------------------------------------------------------------------ |
| `ANTIBOT_IGNORE_URI`          |        | multisite | 否   | **排除的 URL：** 应绕过挑战的以空格分隔的 URI 正则表达式模式列表。模式会匹配规范化后的路径，既可单独匹配，也可匹配路径后接 `?` 和查询字符串的形式。 |
| `ANTIBOT_INCLUDE_URI`          |       | multisite | 否   | **包含的 URL：** 仅对匹配这些以空格分隔的 PCRE 模式的 URI 发起挑战。留空表示所有 URI。匹配规范化路径，或路径后接 `?` 和查询字符串。`ANTIBOT_IGNORE_URI` 优先。 |
| `ANTIBOT_IGNORE_IP`           |        | multisite | 否   | **排除的 IP：** 应绕过挑战的以空格分隔的 IP 地址或 CIDR 范围列表。                                                 |
| `ANTIBOT_IGNORE_RDNS`         |        | multisite | 否   | **排除的反向 DNS：** 应绕过挑战的以空格分隔的反向 DNS 后缀列表。                                                   |
| `ANTIBOT_RDNS_GLOBAL`         | `yes`  | multisite | 否   | **仅限全局 IP：** 如果设置为 `yes`，则仅对公共 IP 地址执行反向 DNS 检查。                                          |
| `ANTIBOT_IGNORE_ASN`          |        | multisite | 否   | **排除的 ASN：** 应绕过挑战的以空格分隔的 ASN 编号列表。                                                           |
| `ANTIBOT_IGNORE_USER_AGENT`   |        | multisite | 否   | **排除的用户代理：** 应绕过挑战的以空格分隔的用户代理正则表达式模式列表。                                          |
| `ANTIBOT_IGNORE_HEADER_NAME`  |        | multisite | 是   | **请求头名称：** 使请求绕过 antibot 挑战的请求头名称。成对编号：`_NAME_1` 与 `_VALUE_1` 配对。                     |
| `ANTIBOT_IGNORE_HEADER_VALUE` |        | multisite | 是   | **请求头值：** 请求头值必须匹配的 PCRE 正则表达式。留空则仅检查该请求头是否存在。                                  |
| `ANTIBOT_IGNORE_COUNTRY`      |        | multisite | 否   | **排除的国家：** 应绕过挑战的 ISO 3166-1 alpha-2 国家代码（用空格分隔）列表。                                      |
| `ANTIBOT_ONLY_COUNTRY`        |        | multisite | 否   | **仅挑战的国家：** 必须完成挑战的 ISO 3166-1 alpha-2 国家代码列表，其他国家将被跳过。                              |

!!! warning "请求头规则是共享密钥"
    任何客户端都能发送请求头，因此请求头规则是一种持有者令牌，而非网络层控制。请仅通过 HTTPS 提供，用 `^` 和 `$` 锚定正则（默认不锚定，`abc` 也会匹配 `xabcx`），并定期轮换其值。若 BunkerWeb 位于代理之后，该代理必须覆盖客户端自行发送的同名请求头。 这些规则仅适用于 HTTP：stream 服务不携带请求头，因此在那里不会有任何匹配。

!!! note "国家设置的行为"
      - 当同时设置 `ANTIBOT_IGNORE_COUNTRY` 和 `ANTIBOT_ONLY_COUNTRY` 时，忽略列表优先——同时出现在两个列表中的国家将绕过挑战。
      - 当设置了 `ANTIBOT_ONLY_COUNTRY` 且 IP 为私有或无法解析的地址时，由于无法确定国家代码，请求会绕过挑战。

!!! tip "在子域之间共享挑战状态"
    antibot 状态（包括 `turnstile`、`hcaptcha`、`recaptcha`、`mcaptcha`、`captcha`、`javascript` 和 `cookie`）会保存在 BunkerWeb 的[会话 Cookie](#sessions) 中。默认情况下，该 Cookie 仅作用于设置它的确切主机，因此用户如果在 `a.example.com` 上完成了挑战，在 `b.example.com` 上仍会再次被挑战。若要让同一可注册域名下的所有同级子域只需完成一次挑战，请为**每个相关服务器**将 [`SESSIONS_DOMAIN`](#sessions) 设置为父域名（例如 `example.com`）。`SESSIONS_DOMAIN` 是一项 multisite 设置，应按服务器分别配置，这样同一 BunkerWeb 实例上托管的无关租户就不会收到跨租户共享的 `Domain` 属性。

!!! warning "将忽略模式锚定在路径开头"
    `ANTIBOT_IGNORE_URI` 会被匹配两次：先匹配规范化后的路径，再匹配该路径与 `?` 及客户端发送的查询字符串拼接后的内容。因此，不在开头锚定的模式（如 `\.css$` 或 `/static/`）可能匹配到构造的查询内部（`/login?a=x.css`、`/login?next=/static/`）并绕过挑战。请以 `^` 开头，并用 `[^?]*` 避免其越过路径：`^/static/` 或 `^[^?]*\.css$`。

**示例：**

- `ANTIBOT_INCLUDE_URI=^/search(/|$) ^/login(/|$)`
  仅对 `/search`、`/login` 及其子路径发起挑战；列表为空时涵盖所有 URI。模式默认不锚定，因此单独使用 `^/search` 也会匹配 `/searchengine`。

- `ANTIBOT_IGNORE_URI: "^/api/ ^/webhook/ ^/assets/"`
  这将从 antibot 挑战中排除所有以 `/api/`、`/webhook/` 或 `/assets/` 开头的 URI。

- `ANTIBOT_IGNORE_URI: "^/index[.]php[?]a=b&c=d$"`
  这将从 antibot 挑战中排除精确的 `/index.php?a=b&c=d` 请求。

- `ANTIBOT_IGNORE_IP: "192.168.1.0/24 10.0.0.1"`
  这将从 antibot 挑战中排除内部网络 `192.168.1.0/24` 和特定 IP `10.0.0.1`。

- `ANTIBOT_IGNORE_RDNS: ".googlebot.com .bingbot.com"`
  这将从 antibot 挑战中排除来自反向 DNS 以 `googlebot.com` 或 `bingbot.com` 结尾的主机的请求。

!!! info "正向确认的反向 DNS (FCrDNS)"
    `ANTIBOT_IGNORE_RDNS` 后缀会经过正向确认：将匹配的 PTR 主机名重新解析回一个 IP，只有当它与客户端 IP 匹配时才会绕过挑战。无法通过正向确认的 PTR 会被视为可能的伪造，此时挑战仍将被执行。这可以防止控制自己 PTR 记录的攻击者将其设置为被忽略的后缀（例如 `.googlebot.com`）来绕过挑战。

- `ANTIBOT_IGNORE_ASN: "15169 8075"`
  这将从 antibot 挑战中排除来自 ASN 15169 (Google) 和 ASN 8075 (Microsoft) 的请求。

- `ANTIBOT_IGNORE_USER_AGENT: "^Mozilla.+Chrome.+Safari"`
  这将从 antibot 挑战中排除用户代理与指定正则表达式模式匹配的请求。

- `ANTIBOT_IGNORE_COUNTRY: "US CA"`
  这将使来自美国或加拿大的访问者绕过 antibot 挑战。

- `ANTIBOT_ONLY_COUNTRY: "CN RU"`
  这将仅要求来自中国或俄罗斯的访问者完成挑战。来自其他国家（或私有 IP 范围）的请求将被跳过。

### 支持的挑战机制

=== "Cookie"

    Cookie 挑战是一种轻量级的机制，它依赖于在用户的浏览器中设置一个 cookie。当用户访问网站时，服务器会向客户端发送一个 cookie。在后续的请求中，服务器会检查这个 cookie 是否存在，以验证用户是否是合法的。这种方法对于基本的机器人防护简单有效，无需额外的用户交互。

    **工作原理：**

    1.  服务器生成一个唯一的 cookie 并将其发送给客户端。
    2.  客户端必须在后续的请求中返回该 cookie。
    3.  如果 cookie 缺失或无效，用户将被重定向到挑战页面。

    **配置设置：**

    | 设置          | 默认值 | 上下文    | 多个 | 描述                                                    |
    | ------------- | ------ | --------- | ---- | ------------------------------------------------------- |
    | `USE_ANTIBOT` | `no`   | multisite | no   | **启用 Antibot：** 设置为 `cookie` 以启用 Cookie 挑战。 |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "JavaScript"

    JavaScript 挑战要求客户端使用 JavaScript 解决一个计算任务。这种机制确保客户端启用了 JavaScript 并且可以执行所需的代码，这通常超出了大多数机器人的能力。

    **工作原理：**

    1.  服务器向客户端发送一个 JavaScript 脚本。
    2.  该脚本执行一个计算任务（例如，哈希）并将结果提交回服务器。
    3.  服务器验证结果以确认客户端的合法性。

    **主要特点：**

    -   该挑战为每个客户端动态生成一个独特的任务。
    -   计算任务涉及具有特定条件的哈希（例如，找到具有某个前缀的哈希）。

    挑战的成本由 `ANTIBOT_JAVASCRIPT_DIFFICULTY` 设置，单位是前导零比特数（16 到 28，默认 16）；每多一比特，平均求解时间翻倍。如果你使用 PRO 自定义 JavaScript 挑战页面，请在把此设置提高到默认值以上之前重新生成它们，否则它们仍会证明旧的、更低的难度，从而被拒绝。

    **配置设置：**

    | 设置          | 默认值 | 上下文    | 多个 | 描述                                                            |
    | ------------- | ------ | --------- | ---- | --------------------------------------------------------------- |
    | `USE_ANTIBOT` | `no`   | multisite | no   | **启用 Antibot：** 设置为 `javascript` 以启用 JavaScript 挑战。 |
    | `ANTIBOT_JAVASCRIPT_DIFFICULTY`  | `16`   | multisite | no   | **JavaScript 难度：** 工作量证明难度，单位为前导零比特数（16 到 28）。 |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "Captcha"

    Captcha 挑战是一种自制的机制，它可以在您的 BunkerWeb 环境中完全托管生成基于图像的挑战。它测试用户识别和解释随机字符的能力，确保在不依赖外部服务的情况下有效阻止自动化机器人。

    **工作原理：**

    1.  服务器生成一个包含随机字符的 CAPTCHA 图像。
    2.  用户必须将图像中显示的字符输入文本字段。
    3.  服务器根据生成的 CAPTCHA 验证用户的输入。

    **主要特点：**

    -   完全自托管，无需第三方 API。
    -   动态生成的挑战确保每个用户会话的唯一性。
    -   使用可自定义的字符集生成 CAPTCHA。

    **支持的字符：**

    CAPTCHA 系统支持以下字符类型：

    -   **字母：** 所有小写 (a-z) 和大写 (A-Z) 字母
    -   **数字：** 2, 3, 4, 5, 6, 7, 8, 9（不包括 0 和 1 以避免混淆）
    -   **特殊字符：** ```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„```

    要获取支持的完整字符集，请参阅用于 CAPTCHA 的字体的[字体字符映射](https://www.dafont.com/moms-typewriter.charmap?back=theme)。

    **配置设置：**

    | 设置                       | 默认值                                                 | 上下文    | 多个 | 描述                                                                                                                                                                 |
    | -------------------------- | ------------------------------------------------------ | --------- | ---- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                                                   | multisite | no   | **启用 Antibot：** 设置为 `captcha` 以启用 Captcha 挑战。                                                                                                            |
    | `ANTIBOT_CAPTCHA_ALPHABET` | `abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ` | multisite | no   | **Captcha 字母表：** 用于生成 CAPTCHA 的字符字符串。支持的字符：所有字母 (a-z, A-Z)、数字 2-9（不包括 0 和 1）以及特殊字符：```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„``` |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "reCAPTCHA"

    启用后，reCAPTCHA 会在后台运行 (v3)，根据用户行为分配一个分数。低于配置阈值的分数将提示进一步验证或阻止请求。对于可见的挑战 (v2)，用户必须与 reCAPTCHA 小部件交互才能继续。

    现在有两种集成 reCAPTCHA 的方法：
    - 经典版本（站点/密钥，v2/v3 验证端点）
    - 使用 Google Cloud 的新版本（项目 ID + API 密钥）。经典版本仍然可用，可以通过 `ANTIBOT_RECAPTCHA_CLASSIC` 进行切换。

    对于经典版本，请从 [Google reCAPTCHA 管理控制台](https://www.google.com/recaptcha/admin)获取您的站点和密钥。
    对于新版本，请在您的 Google Cloud 项目中创建一个 reCAPTCHA 密钥，并使用项目 ID 和一个 API 密钥（请参阅 [Google Cloud reCAPTCHA 控制台](https://console.cloud.google.com/security/recaptcha)）。仍然需要一个站点密钥。

    **配置设置：**

    | 设置                           | 默认值 | 上下文    | 多个 | 描述                                                                     |
    | ------------------------------ | ------ | --------- | ---- | ------------------------------------------------------------------------ |
    | `USE_ANTIBOT`                  | `no`   | multisite | no   | 启用 antibot；设置为 `recaptcha` 以启用 reCAPTCHA。                      |
    | `ANTIBOT_RECAPTCHA_CLASSIC`    | `yes`  | multisite | no   | 使用经典 reCAPTCHA。设置为 `no` 以使用新的基于 Google Cloud 的版本。     |
    | `ANTIBOT_RECAPTCHA_SITEKEY`    |        | multisite | no   | reCAPTCHA 站点密钥。经典版和新版都需要。                                 |
    | `ANTIBOT_RECAPTCHA_SECRET`     |        | multisite | no   | reCAPTCHA 密钥。仅经典版需要。                                           |
    | `ANTIBOT_RECAPTCHA_PROJECT_ID` |        | multisite | no   | Google Cloud 项目 ID。仅新版需要。                                       |
    | `ANTIBOT_RECAPTCHA_API_KEY`    |        | multisite | no   | 用于调用 reCAPTCHA Enterprise API 的 Google Cloud API 密钥。仅新版需要。 |
    | `ANTIBOT_RECAPTCHA_JA3`        |        | multisite | no   | 可选的 JA3 TLS 指纹，包含在企业评估中。                                  |
    | `ANTIBOT_RECAPTCHA_JA4`        |        | multisite | no   | 可选的 JA4 TLS 指纹，包含在企业评估中。                                  |
    | `ANTIBOT_RECAPTCHA_SCORE`      | `0.7`  | multisite | no   | 通过所需的最低分数（适用于经典 v3 和新版本）。                           |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "hCaptcha"

    启用后，hCaptcha 提供了一个有效的 reCAPTCHA 替代方案，它通过验证用户交互而无需依赖评分机制。它用一个简单的交互式测试来挑战用户，以确认他们的合法性。

    要将 hCaptcha 与 BunkerWeb 集成，您必须从 hCaptcha 仪表板 [hCaptcha](https://www.hcaptcha.com) 获取必要的凭据。这些凭据包括一个站点密钥和一个密钥。

    **配置设置：**

    | 设置                       | 默认值 | 上下文    | 多个 | 描述                                                                 |
    | -------------------------- | ------ | --------- | ---- | -------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`   | multisite | no   | **启用 Antibot：** 设置为 `hcaptcha` 以启用 hCaptcha 挑战。          |
    | `ANTIBOT_HCAPTCHA_SITEKEY` |        | multisite | no   | **hCaptcha 站点密钥：** 您的 hCaptcha 站点密钥（从 hCaptcha 获取）。 |
    | `ANTIBOT_HCAPTCHA_SECRET`  |        | multisite | no   | **hCaptcha 密钥：** 您的 hCaptcha 密钥（从 hCaptcha 获取）。         |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "Turnstile"

    Turnstile 是一种现代、注重隐私的挑战机制，它利用 Cloudflare 的技术来检测和阻止自动化流量。它以一种无缝、后台的方式验证用户交互，为合法用户减少了摩擦，同时有效地阻止了机器人。

    要将 Turnstile 与 BunkerWeb 集成，请确保您从 [Cloudflare Turnstile](https://www.cloudflare.com/turnstile) 获取了必要的凭据。

    **配置设置：**

    | 设置                        | 默认值 | 上下文    | 多个 | 描述                                                                     |
    | --------------------------- | ------ | --------- | ---- | ------------------------------------------------------------------------ |
    | `USE_ANTIBOT`               | `no`   | multisite | no   | **启用 Antibot：** 设置为 `turnstile` 以启用 Turnstile 挑战。            |
    | `ANTIBOT_TURNSTILE_SITEKEY` |        | multisite | no   | **Turnstile 站点密钥：** 您的 Turnstile 站点密钥（从 Cloudflare 获取）。 |
    | `ANTIBOT_TURNSTILE_SECRET`  |        | multisite | no   | **Turnstile 密钥：** 您的 Turnstile 密钥（从 Cloudflare 获取）。         |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "mCaptcha"

    mCaptcha 是一种替代的 CAPTCHA 挑战机制，它通过呈现一个与其他 antibot 解决方案类似的交互式测试来验证用户的合法性。启用后，它会用 mCaptcha 提供的 CAPTCHA 来挑战用户，确保只有真正的用户才能绕过自动安全检查。

    mCaptcha 的设计考虑了隐私。它完全符合 GDPR，确保挑战过程中涉及的所有用户数据都遵守严格的数据保护标准。此外，mCaptcha 提供了自托管的灵活性，允许组织完全控制其数据和基础设施。这种自托管能力不仅增强了隐私，还优化了性能和定制，以适应特定的部署需求。

    要将 mCaptcha 与 BunkerWeb 集成，您必须从 [mCaptcha](https://mcaptcha.org/) 平台或您自己的提供商那里获取必要的凭据。这些凭据包括用于验证的站点密钥和密钥。

    **配置设置：**

    | 设置                       | 默认值                      | 上下文    | 多个 | 描述                                                                 |
    | -------------------------- | --------------------------- | --------- | ---- | -------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                        | multisite | no   | **启用 Antibot：** 设置为 `mcaptcha` 以启用 mCaptcha 挑战。          |
    | `ANTIBOT_MCAPTCHA_SITEKEY` |                             | multisite | no   | **mCaptcha 站点密钥：** 您的 mCaptcha 站点密钥（从 mCaptcha 获取）。 |
    | `ANTIBOT_MCAPTCHA_SECRET`  |                             | multisite | no   | **mCaptcha 密钥：** 您的 mCaptcha 密钥（从 mCaptcha 获取）。         |
    | `ANTIBOT_MCAPTCHA_URL`     | `https://demo.mcaptcha.org` | multisite | no   | **mCaptcha 域：** 用于 mCaptcha 挑战的域。                           |

    有关其他配置选项，请参阅[通用设置](#通用设置)。

=== "Cap.js"

    [Cap.js](https://capjs.js.org/) 是一种自托管、开源、注重隐私的工作量证明 CAPTCHA。它不把验证交给第三方服务，而是由您自己运行 Cap.js 服务器，BunkerWeb 会向该服务器验证令牌。

    前端 URL 是浏览器可访问并用于加载小组件的端点。如果 BunkerWeb 可以通过内部地址访问 Cap.js 服务器，请将后端 URL 设置为该内部端点；否则保持为空，BunkerWeb 会使用前端 URL 进行 `/siteverify`。

    **配置设置：**

    | 设置                         | 默认值 | 上下文    | 多个 | 描述                                                                                                     |
    | ---------------------------- | ------ | --------- | ---- | -------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                | `no`   | multisite | no   | **启用 Antibot：** 设置为 `capjs` 以启用 Cap.js 挑战。                                                   |
    | `ANTIBOT_CAPJS_FRONTEND_URL` |        | multisite | no   | **Cap.js 前端 URL：** 浏览器可访问的 Cap.js 服务器 URL，用于加载小组件。                                  |
    | `ANTIBOT_CAPJS_BACKEND_URL`  |        | multisite | no   | **Cap.js 后端 URL：** BunkerWeb 用于 `/siteverify` 的可选内部 URL；如果为空，则回退到前端 URL。           |
    | `ANTIBOT_CAPJS_SITEKEY`      |        | multisite | no   | **Cap.js 站点密钥：** Cap.js 挑战的站点密钥。                                                            |
    | `ANTIBOT_CAPJS_SECRET`       |        | multisite | no   | **Cap.js 密钥：** BunkerWeb 用于验证 Cap.js 令牌的密钥。                                                  |

    !!! note "运行要求"
        - 在生产环境中为 `ANTIBOT_CAPJS_FRONTEND_URL` 使用 HTTPS。浏览器 worker 需要在安全上下文中使用 `crypto.subtle`，HTTPS 也能防止小组件加载过程中的 MITM 篡改。
        - 在 Cap.js 站点密钥上配置 CORS，以允许受保护的来源。
        - 将 `ANTIBOT_CAPJS_FRONTEND_URL` 和 `ANTIBOT_CAPJS_BACKEND_URL` 都设置为仅 origin：scheme、host 和可选端口，不包含路径。
        - 请使用 Cap.js 小组件 **0.1.48 或更高版本**。BunkerWeb 下发严格的基于 nonce 的 CSP；较旧的小组件会破坏 instrumentation 挑战，因为隔离 `srcdoc` iframe 内注入的内联 `<script>` 不会传递 nonce。如果您自托管 `tiago2/cap`，请固定到较新的标签（如 `tiago2/cap:3.1.2` 或更高），或将 `WIDGET_VERSION` 设置为 `0.1.48` 或更高。
        - 在严格的 CSP 下自行托管 `hashwx.wasm` 需要 Cap.js 小组件 **0.1.58 或更高版本**。
        - Cap.js **instrumentation 挑战**（默认开启）通过 `eval` 执行服务器提供的 JavaScript，nonce 无法对其授权。BunkerWeb 在同源隔离 iframe 中运行小组件，由该 iframe 携带所需的 `'unsafe-eval'`，因此主挑战页面保持严格的、无 `eval` 的 CSP——无需任何配置。

    有关其他配置选项，请参阅[通用设置](#通用设置)。

### 「报告」页面中的挑战

Antibot 提供的每一个挑战页面都会记录为一条报告，并在「报告」页面的**原因**列中显示为 *Antibot challenge (captcha) served*，同时标明所用的提供方。BunkerWeb 会自行以 200 响应挑战，而不会把请求转发给您的应用，因此该报告依据其携带的原因而非其状态保留下来——否则「报告」筛选器只会保留拦截（4xx）、检测以及被拦截的 stream 会话。

Antibot 会对受保护服务的每一位未识别访客发起挑战，而不仅仅是可疑访客，因此每提供一次挑战就产生一条报告——其数量远高于黑名单命中或 CrowdSec 裁决。最先被填满的是 `METRICS_MAX_BLOCKED_REQUESTS`——每个 worker 的内存缓冲区，默认 `1k`（使用 Redis 时为 `METRICS_MAX_BLOCKED_REQUESTS_REDIS`，默认 `10k`）。一旦填满就会优先淘汰最旧的记录，也就是用真实的被拦截请求为挑战腾出空间，因此请先调高它。随后再按存储历史的需要调整 `METRICS_RETENTION_DAYS` 与 `METRICS_RETENTION_MAX_ROWS`，若完全不希望保存，可设置 `METRICS_PERSIST_TO_DB=no`。「报告」页面的分析标签页不受影响：已提供的挑战会出现在事件日志中，但绝不会计为一次拦截，因此不会出现在**主要攻击者**或威胁地图中。

### 示例配置

=== "Cookie 挑战"

    启用 Cookie 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "cookie"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "JavaScript 挑战"

    启用 JavaScript 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "javascript"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Captcha 挑战"

    启用 Captcha 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "captcha"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ANTIBOT_CAPTCHA_ALPHABET: "23456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ```

    注意：上面的示例使用了数字 2-9 和所有字母，这是 CAPTCHA 挑战最常用的字符。您可以根据需要自定义字母表以包含特殊字符。

=== "reCAPTCHA 经典版"

    经典 reCAPTCHA（站点/密钥）的示例配置：

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "yes"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "reCAPTCHA (新)"

    新的基于 Google Cloud 的 reCAPTCHA（项目 ID + API 密钥）的示例配置：

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "no"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_PROJECT_ID: "your-gcp-project-id"
    ANTIBOT_RECAPTCHA_API_KEY: "your-gcp-api-key"
    # 可选的指纹以改善企业评估
    # ANTIBOT_RECAPTCHA_JA3: "<ja3-fingerprint>"
    # ANTIBOT_RECAPTCHA_JA4: "<ja4-fingerprint>"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "hCaptcha 挑战"

    启用 hCaptcha 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "hcaptcha"
    ANTIBOT_HCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_HCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Turnstile 挑战"

    启用 Turnstile 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "turnstile"
    ANTIBOT_TURNSTILE_SITEKEY: "your-site-key"
    ANTIBOT_TURNSTILE_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "mCaptcha 挑战"

    启用 mCaptcha 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "mcaptcha"
    ANTIBOT_MCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_MCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_MCAPTCHA_URL: "https://demo.mcaptcha.org"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Cap.js 挑战"

    启用 Cap.js 挑战的示例配置：

    ```yaml
    USE_ANTIBOT: "capjs"
    ANTIBOT_CAPJS_FRONTEND_URL: "https://cap.example.com"
    ANTIBOT_CAPJS_BACKEND_URL: "http://cap-server:3000"
    ANTIBOT_CAPJS_SITEKEY: "your-site-key"
    ANTIBOT_CAPJS_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

## Auth basic

STREAM 支持 :x:

Auth Basic 插件提供 HTTP 基本认证来保护您的网站或特定资源。此功能通过要求用户在访问受保护内容之前输入用户名和密码来增加额外的安全层。这种类型的身份验证实现简单，并得到浏览器的广泛支持。

**工作原理：**

1.  当用户尝试访问您网站的受保护区域时，服务器会发送一个身份验证质询。
2.  浏览器会显示一个登录对话框，提示用户输入用户名和密码。
3.  用户输入他们的凭据，这些凭据将被发送到服务器。
4.  如果凭据有效，用户将被授予访问所请求内容的权限。
5.  如果凭据无效，将向用户提供一个错误消息，状态码为 401 Unauthorized。

### 如何使用

请按照以下步骤启用和配置 Auth Basic 身份验证：

1.  **启用该功能：** 在您的 BunkerWeb 配置中将 `USE_AUTH_BASIC` 设置为 `yes`。
2.  **选择保护范围：** 通过配置 `AUTH_BASIC_LOCATION` 设置，决定是保护整个网站还是仅保护特定 URL。
3.  **定义凭据：** 使用 `AUTH_BASIC_USER` 和 `AUTH_BASIC_PASSWORD` 设置至少设置一对用户名和密码。
4.  **自定义消息：** 可选地更改 `AUTH_BASIC_TEXT` 以在登录提示中显示自定义消息。

### 配置设置

| 设置                  | 默认值            | 上下文    | 多个 | 描述                                                                                                                                                            |
| --------------------- | ----------------- | --------- | ---- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_AUTH_BASIC`      | `no`              | multisite | 否   | **启用基本认证：** 设置为 `yes` 以启用基本身份验证。                                                                                                            |
| `AUTH_BASIC_LOCATION` | `sitewide`        | multisite | 否   | **保护范围：** 设置为 `sitewide` 以保护整个站点，或指定一个 URL 路径（例如 `/admin`）以仅保护特定区域。您还可以使用 Nginx 风格的修饰符 (`=`, `~`, `~*`, `^~`)。 |
| `AUTH_BASIC_USER`     | `changeme`        | multisite | 是   | **用户名：** 身份验证所需的用户名。您可以定义多个用户名/密码对。 用户名不能包含冒号或换行符。 |
| `AUTH_BASIC_PASSWORD` | `changeme`        | multisite | 是   | **密码：** 身份验证所需的密码。密码使用 scrypt 哈希以实现最大安全性。                                                                                           |
| `AUTH_BASIC_TEXT`     | `Restricted area` | multisite | 否   | **提示文本：** 显示给用户的身份验证提示中的消息。                                                                                                               |

!!! warning "安全注意事项"
    HTTP 基本认证以 Base64 编码（非加密）传输凭据。虽然在通过 HTTPS 使用时这是可以接受的，但在普通 HTTP 上不应被认为是安全的。使用基本身份验证时，请务必启用 SSL/TLS。

!!! tip "使用多个凭据"
    您可以为访问配置多个用户名/密码对。每个 `AUTH_BASIC_USER` 设置都应有一个对应的 `AUTH_BASIC_PASSWORD` 设置。一旦配置了其他凭据对，默认的 `changeme` / `changeme` 凭据对就会被忽略；将不带后缀的 `AUTH_BASIC_USER` 和 `AUTH_BASIC_PASSWORD` 设置为您自己的值即可保留它。

### 示例配置

=== "全站保护"

    要用一组凭据保护您的整个网站：

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "sitewide"
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "secure_password"
    AUTH_BASIC_TEXT: "Admin Access Only"
    ```

=== "保护特定区域"

    仅保护特定路径，例如管理面板：

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "/admin"
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "secure_password"
    AUTH_BASIC_TEXT: "Admin Access Only"
    ```

=== "多个用户"

    为多个用户设置不同的凭据：

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "sitewide"
    AUTH_BASIC_TEXT: "Staff Area"

    # 第一个用户
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "admin_password"

    # 第二个用户
    AUTH_BASIC_USER_2: "editor"
    AUTH_BASIC_PASSWORD_2: "editor_password"

    # 第三个用户
    AUTH_BASIC_USER_3: "viewer"
    AUTH_BASIC_PASSWORD_3: "viewer_password"
    ```

## Backup

STREAM 支持 :white_check_mark:

备份插件提供了一个自动备份解决方案来保护您的 BunkerWeb 数据。此功能通过根据您首选的时间表创建定期备份，确保您重要数据库的安全性和可用性。备份存储在指定位置，并且可以通过自动化流程和手动命令轻松管理。

**工作原理：**

1.  您的数据库会根据您设置的时间表（每日、每周或每月）自动备份。
2.  备份存储在您系统上的指定目录中。
3.  旧的备份会根据您的保留设置自动轮换。
4.  您可以随时手动创建备份、列出现有备份或从备份中恢复。
5.  在任何恢复操作之前，当前状态都会自动备份作为安全措施。

### 如何使用

请按照以下步骤配置和使用备份功能：

1.  **启用该功能：** 备份功能默认启用。如果需要，您可以使用 `USE_BACKUP` 设置来控制此功能。
2.  **配置备份计划：** 通过设置 `BACKUP_SCHEDULE` 参数选择备份的频率。
3.  **设置保留策略：** 使用 `BACKUP_ROTATION` 设置指定要保留的备份数量。保留哪些备份由 `BACKUP_ROTATION_STRATEGY` 决定，默认为 `hanoi`。
4.  **定义存储位置：** 使用 `BACKUP_DIRECTORY` 设置选择备份的存储位置。
5.  **使用 CLI 命令：** 需要时，使用 `bwcli plugin backup` 命令手动管理备份。

### 配置设置

| 设置               | 默认值                       | 上下文 | 多个 | 描述                                                                  |
| ------------------ | ---------------------------- | ------ | ---- | --------------------------------------------------------------------- |
| `USE_BACKUP`       | `yes`                        | 全局   | 否   | **启用备份：** 设置为 `yes` 以启用自动备份。                          |
| `BACKUP_SCHEDULE`  | `daily`                      | 全局   | 否   | **备份频率：** 执行备份的频率。选项：`daily`、`weekly` 或 `monthly`。 |
| `BACKUP_ROTATION`  | `7`                          | 全局   | 否   | **备份保留：** 要保留的备份文件数量。超出该数量的备份将被自动删除。 |
| `BACKUP_ROTATION_STRATEGY` | `hanoi`              | 全局   | 否   | **轮换策略：** 达到上限后如何挑选要删除的备份。`hanoi` 维持一条汉诺塔阶梯——越靠近当前越细密，越往前指数级变粗；`fifo` 保留最近的若干个。两者保留的文件数量相同。 |
| `BACKUP_DIRECTORY` | `/var/lib/bunkerweb/backups` | 全局   | 否   | **备份位置：** 备份文件将存储的目录。                                 |

### 命令行界面

备份插件提供了几个 CLI 命令来管理您的备份：

```bash
# 列出所有可用的备份
bwcli plugin backup list

# 创建一个手动备份
bwcli plugin backup save

# 在自定义位置创建一个备份
bwcli plugin backup save --directory /path/to/custom/location

# 从最近的备份恢复
bwcli plugin backup restore

# 从特定的备份文件恢复
bwcli plugin backup restore /path/to/backup/backup-sqlite-2023-08-15_12-34-56.zip
```

!!! tip "安全第一"
    在任何恢复操作之前，备份插件会自动在临时位置创建您当前数据库状态的备份。如果您需要还原恢复操作，这提供了一个额外的保障。该安全转储的路径会被记录到日志中。失败的恢复会让 SQLite 和 PostgreSQL 保持原样：SQLite 先把转储导入一个私有副本，只有导入成功才会替换数据库；PostgreSQL 在恢复事务内删除表，失败时会回滚。MariaDB 和 MySQL 无法回滚删除操作：数据库会先被清空，然后重放安全转储，而这次重放也可能失败，从而使数据库不完整。仅清理早于 `BACKUP_ROTATION` 的归档的备份任务运行，会刷新备份列表并保留上次备份的日期。

!!! warning "数据库兼容性"
    备份插件支持 SQLite、MySQL/MariaDB 和 PostgreSQL 数据库。目前不支持 Oracle 数据库的备份和恢复操作。

    备份只能恢复到它所来自的同一种数据库引擎——引擎名是文件名的一部分（`backup-mariadb-…`），恢复到其他引擎会在改动任何内容之前被拒绝。如果您在引擎之间做过迁移，两套备份都会留在该目录中：不带参数的 `restore` 会取任意引擎中最新的那个文件，因此请显式给出路径，才能恢复当前引擎的某个较旧备份。

    恢复操作在删除任何表之前，会检查文件名中的引擎标记（MariaDB 和 MySQL 视为不同引擎）、预期 SQL 文件是否存在，以及归档中每个文件的完整性。缺失、重命名或损坏的归档，以及不含引擎会执行的任何语句（只有注释）的 SQL 文件，会被拒绝，数据库保持不变。

### 受控降级

回退到较旧的 BunkerWeb 版本**并不是**升级的逆操作。某些 1.7 的表在 1.6.x 中无处安放，而在某些数据库引擎
上，迁移根本无法反向重放。三条命令让这个决定变得可验证，其中只有最后一条会真正修改内容：

```bash
# 1. 这套安装能否回退？只读：不改动结构、不改动数据、不创建数据库。
bwcli plugin backup preflight 1.6.14

# 2. 冻结写入。前台运行：一直保持，直到你按 Ctrl-C。
bwcli plugin backup quiesce 1.6.14

# 3. 在另一个终端中，趁第 2 步仍在保持时：先看报告，再执行。
bwcli plugin backup downgrade 1.6.14
bwcli plugin backup downgrade 1.6.14 --execute
```

某个版本组合能否就地降级，是从随版本发布的**兼容性清单**中读取的（`downgrade-manifest.json`，可用
`DOWNGRADE_MANIFEST` 覆盖）；绝不会从版本号推测。对于 1.7.0 回退到 1.6.14，清单根据在真实数据库上实测的
升级/降级运行记录了：

| 引擎 | 就地降级 | 原因 |
| ---- | -------- | ---- |
| SQLite | ✅ 已测试 | 结构完全恢复为 1.6.14 所声明的样子，基线数据一行不丢。 |
| PostgreSQL | ✅ 已测试 | 同上，另外会残留两个未使用的枚举类型，1.6.14 从不查看它们。 |
| MariaDB | ❌ 从备份恢复 | 迁移中途中止（错误 1553，外键所需的索引无法删除），留下一个混合结构。 |
| MySQL | ❌ 从备份恢复 | 同样中止于错误 1553，已在 MySQL 8 上实测确认。 |

全新安装的 1.7 不会打上任何 Alembic 版本戳——只有升级才会打戳——因此在这种安装上预检会报告 ⚠️
*No Alembic revision is stamped*。这是警告而非拒绝：就地降级需要版本戳才能知道哪些迁移已经执行过，
而从备份恢复不需要，该路径依然可用。

!!! danger "就地降级会销毁 1.7 独有的数据"
    所有集中存储的证书、所有可挂载资源（重定向、上游池、工作流、资源组）、全部请求指标与威胁地图、所有
    已注册的 passkey，以及所有已保存的实例凭据——之后已登记的实例必须重新注册。封禁是唯一的例外：
    `sync-bans` 任务会重新学习它们，只会丢失剩余时长。preflight 只清点它能清点的表——包括你自己创建的
    资源组，但不含 BunkerWeb 内置的那些——只要其中任何一张仍有内容就会拒绝。它数不了的部分，会在确认
    提示之前逐条读出：从幸存表上删除的列，以及因为从不为空而被排除的数据（请求指标、UI 偏好）。请读那份
    清单；对这些数据没有任何东西会替你拒绝。

    单项设置草稿（在 RAW 编辑器中保存为草稿的值）会被拒绝，而不是丢失：1.6.14 没有草稿标志，会直接应用
    它们，因此只要还有草稿，它的迁移就会拒绝，而预检会更早拒绝。回退前请先启用或删除这些草稿，或者以
    保留草稿的 1.6.15 为目标。

    另有两种情况只能“从备份恢复”，不能原地回退，因为任何更早的版本都无法读取它们：从 `EXTERNAL_PLUGIN_URLS`
    安装的插件（它们带有 `download` 方法，1.6.x 不认识这个值），以及分块存储的插件压缩包、插件页面或任务缓存
    （`bw_blob_chunks` 表：在 MySQL 和 MariaDB 上，内容超过单条语句所能承载的大小时；在所有引擎上，当内容恰好以 BunkerWeb 用来标记分块值的字节开头时，这种情况很少见）。只要其中任何一种存在，预检就会拒绝，且不提供转换。

!!! tip "任何失败都会留下一个可启动的状态"
    `downgrade --execute` 会拒绝执行，除非同一目标版本上已有冻结锁、它自己重新跑的 preflight 结果干净、
    并且清单将该组合标记为已测试。它重新跑的这次 preflight 读取的是主库——也就是它即将迁移的那个库——即使
    `DATABASE_URI_READONLY` 指向只读副本也一样；因此落后的副本无法替那些会被降级销毁的行作答。随后它会在
    迁移前立刻自建一份备份，一旦出错就将其恢复——因此失败的降级会把你带回起点，而不是留在一个迁移到一半的
    结构上。在极少数连回滚本身也无法完成的情况下，它会停下并
    报告 `manual_recovery_required`，同时给出备份文件名和用于手动收尾的确切
    `bwcli plugin backup restore` 命令。

### 示例配置

=== "每日备份，保留 7 个文件"

    默认配置：每日备份，保留 7 个文件，由汉诺塔阶梯分布。

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "7"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "每日备份，最近 7 天（FIFO）"

    此前的默认行为：保留最近的 7 个文件，更早的一概不留。

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "7"
    BACKUP_ROTATION_STRATEGY: "fifo"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "每周备份，延长保留期"

    用于频率较低但保留时间较长的备份的配置：

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "weekly"
    BACKUP_ROTATION: "12"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "每日备份，保留更深的历史"

    24 个文件按默认阶梯铺开，而不是只覆盖最近 24 天。最近的备份以完整粒度保留，较旧的按指数稀释，因此每当安装的运行时长翻一倍，最早的恢复点就会再往前移一段——很晚才发现的问题依然可以恢复：

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "24"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "每月备份到自定义位置"

    用于每月备份并存储在自定义位置的配置：

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "monthly"
    BACKUP_ROTATION: "24"
    BACKUP_DIRECTORY: "/mnt/backup-drive/bunkerweb-backups"
    ```

!!! info "保留哪些备份"
    `hanoi` 是默认值。两种策略删除的文件**数量**相同——`hanoi` 删除的备份绝不会比 `fifo` 更多——但删除的并不是同一批，而且差异不只出现在最旧的一端。阶梯是靠同时稀释近期窗口来换取深度的：在每日计划和默认 `BACKUP_ROTATION: "7"` 下，一个已经运行一段时间的归档会在大约最近 1、2、4、8、16 和 32 天的各个窗口中各保留一个备份——即年龄约为 0、1、2–3、4–7、8–15、16–31 和 32–63 天，确切年龄取决于当前这一天落在阶梯固定网格的什么位置——而 `fifo` 保留的是最近 7 天。**最近七天中会放弃三到四天**，换来那些更久远的恢复点。
    最新的备份总会保留；在每天一个备份且 `BACKUP_ROTATION` 至少为 2 时，最近两天也会保留。`BACKUP_ROTATION` 越大，这种取舍越温和——在 `"24"` 时大约最近三周仍然是连续的，这个跨度会随着归档变老而缓慢缩短。

    **同一天内的多个备份只算作一个恢复点，多出来的那些是轮换最先放弃的文件**——排在任何更旧的文件之前。文件预算用尽后，每天只有最新的那个备份能留下。因此，在有风险的变更之前手工做的备份，只安全到当天的下一个备份为止；而且它一旦成为当天最新的备份，就会挤掉当天计划内的备份，被删除的反而是后者。若使用 `fifo`，两个都会保留。

    升级本身不会删除磁盘上已有的任何文件——变化在下一次轮换时才生效。设置 `BACKUP_ROTATION_STRATEGY: "fifo"` 可恢复此前的行为。每一次删除都会连同被选中的原因一起记入日志。

!!! info "阶梯是如何构建的"
    阶梯以**周期**计数，一个周期就是一个 `BACKUP_SCHEDULE`：`daily` 为一天，`weekly` 为七天，`monthly` 为二十八天（四周，而非自然月）。同一个周期内的所有备份都算作同一个恢复点，由其中最新的那个代表。

    `BACKUP_ROTATION` 既是文件预算，也是阶梯的深度：它会构建 `BACKUP_ROTATION - 1` 个层级，第 `k` 层把时间轴切成宽度为 `2^k` 个周期的固定区块，并在其最近的两个非空区块中各保留最旧的那个备份，同时最新的备份始终被钉在最上面。每一层最多只比下面一层多花一个文件，因此整条阶梯都能装进预算——而它的跨度每上一层就翻一倍。它最深的区块宽 `2^(BACKUP_ROTATION - 2)` 个周期，所以在每日计划下，默认 `BACKUP_ROTATION: "7"` 时最早的恢复点位于**约 32 到 63 天**之前，`"12"` 时位于**约 1024 到 2047 天**之前——文件数量线性增长，深度指数增长。在相同预算下，`fifo` 向前绝不会超过 `BACKUP_ROTATION` 个周期。

    这些区块坐落在一张绝对网格上，而不是从今天往回度量的窗口上，正是这一点让删除变得安全：阶梯放弃的备份将来绝不会再被需要，因此深层不会随时间被掏空。这也意味着阶梯会**随着归档变老而逐步填满**——到达第 `k` 层需要 `2^k` 个周期，所以一个刚部署不久的安装会保留它拥有的全部备份，深层恢复点则随时间推移才出现。在此之前，没有花掉的预算都会用在最近的备份上，保持完整粒度。

!!! info "备份的日期是如何确定的"
    轮换读取每个归档文件名中的时间戳。文件名中没有可用时间戳的归档——手工拷进来的或被改过名的文件——则改用其修改时间来确定日期，两种策略下都是如此。

## Backup S3 <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM 支持 :white_check_mark:

Automatically backup your data to an S3 bucket

| 参数                          | 默认值  | 上下文 | 可重复 | 描述                                         |
| ----------------------------- | ------- | ------ | ------ | -------------------------------------------- |
| `USE_BACKUP_S3`               | `no`    | global | 否     | Enable or disable the S3 backup feature      |
| `BACKUP_S3_SCHEDULE`          | `daily` | global | 否     | The frequency of the backup                  |
| `BACKUP_S3_ROTATION`          | `7`     | global | 否     | The number of backups to keep                |
| `BACKUP_S3_ENDPOINT`          |         | global | 否     | The S3 endpoint                              |
| `BACKUP_S3_BUCKET`            |         | global | 否     | The S3 bucket                                |
| `BACKUP_S3_DIR`               |         | global | 否     | The S3 directory                             |
| `BACKUP_S3_REGION`            |         | global | 否     | The S3 region                                |
| `BACKUP_S3_ACCESS_KEY_ID`     |         | global | 否     | The S3 access key ID                         |
| `BACKUP_S3_ACCESS_KEY_SECRET` |         | global | 否     | The S3 access key secret                     |
| `BACKUP_S3_COMP_LEVEL`        | `6`     | global | 否     | The compression level of the backup zip file |

## Bad behavior

STREAM 支持 :white_check_mark:

不良行为插件通过自动检测并封禁在指定时间段内产生过多错误或“不良”HTTP 状态码的 IP 地址来保护您的网站。这有助于防御暴力破解攻击、网络爬虫、漏洞扫描器以及其他可能产生大量错误响应的恶意活动。

攻击者在探测或利用漏洞时，通常会产生“可疑”的 HTTP 状态码——这些代码是普通用户在给定时间范围内不太可能触发的。通过检测这种行为，BunkerWeb 可以自动封禁违规的 IP 地址，迫使攻击者使用新的 IP 地址才能继续尝试。

**工作原理：**

1.  该插件会监控您网站的 HTTP 响应。
2.  当访问者收到一个“不良”的 HTTP 状态码（例如 400、401、403、404 等）时，该 IP 地址的计数器会增加。
3.  如果一个 IP 地址在指定的时间段内超过了配置的不良状态码阈值，该 IP 将被自动封禁。
4.  根据您的配置，被封禁的 IP 可以在服务级别（仅针对特定站点）或全局级别（跨所有站点）被阻止。
5.  封禁会在配置的封禁持续时间后自动过期，或者如果配置为 `0` 则永久有效。

!!! success "主要优点"

      1. **自动保护：** 自动检测并阻止潜在的恶意客户端，无需人工干预。
      2. **可定制的规则：** 根据您的具体需求，微调构成“不良行为”的定义。
      3. **资源节约：** 防止恶意行为者通过重复的无效请求消耗服务器资源。
      4. **灵活的范围：** 选择封禁是仅适用于当前服务还是全局适用于所有服务。
      5. **封禁持续时间控制：** 设置临时封禁，在配置的持续时间后自动过期，或设置永久封禁，直到手动移除。

### 如何使用

请按照以下步骤配置和使用“不良行为”功能：

1.  **启用该功能：** “不良行为”功能默认启用。如果需要，您可以使用 `USE_BAD_BEHAVIOR` 设置来控制此功能。
2.  **配置状态码：** 使用 `BAD_BEHAVIOR_STATUS_CODES` 设置定义哪些 HTTP 状态码应被视为“不良”。
3.  **设置阈值：** 使用 `BAD_BEHAVIOR_THRESHOLD` 设置确定多少次“不良”响应会触发封禁。
4.  **配置时间段：** 使用 `BAD_BEHAVIOR_COUNT_TIME` 和 `BAD_BEHAVIOR_BAN_TIME` 设置指定计算不良响应的持续时间和封禁持续时间。
5.  **选择封禁范围：** 使用 `BAD_BEHAVIOR_BAN_SCOPE` 设置决定封禁是仅适用于当前服务还是全局适用于所有服务。当流量命中默认服务器（服务器名 `_`）时，封禁始终为全局，以便该 IP 在所有服务中被阻断。

!!! tip "流模式"
    在**流模式**下，只有 `444` 状态码被视为“不良”并会触发此行为。

### 配置设置

| 设置                        | 默认值                        | 上下文    | 多个 | 描述                                                                                                                               |
| --------------------------- | ----------------------------- | --------- | ---- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BAD_BEHAVIOR`          | `yes`                         | multisite | 否   | **启用不良行为检测：** 设置为 `yes` 以启用不良行为检测和封禁功能。                                                                 |
| `BAD_BEHAVIOR_STATUS_CODES` | `400 401 403 404 405 429 444` | multisite | 否   | **不良状态码：** 当返回给客户端时，将被计为“不良”行为的 HTTP 状态码列表。                                                          |
| `BAD_BEHAVIOR_THRESHOLD`    | `10`                          | multisite | 否   | **阈值：** 一个 IP 在计数周期内可以生成的“不良”状态码的数量，超过该数量将被封禁。                                                  |
| `BAD_BEHAVIOR_COUNT_TIME`   | `1m`                          | multisite | 否   | **计数周期：** 计算不良状态码以达到阈值的时间窗口（以秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。  |
| `BAD_BEHAVIOR_BAN_TIME`     | `1d`                          | multisite | 否   | **封禁持续时间：** 一个 IP 超过阈值后将被封禁的时间（以秒为单位）。默认为 24 小时（86400 秒）。设置为 `0` 表示永不解封的永久封禁。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `BAD_BEHAVIOR_BAN_SCOPE`    | `service`                     | global    | 否   | **封禁范围：** 决定封禁是仅适用于当前服务 (`service`) 还是所有服务 (`global`)。命中默认服务器（`_`）时，封禁始终为全局。          |
| `BAD_BEHAVIOR_REPORT_MAX_EVENTS` | `100` | multisite | 否 | 报告中作为封禁依据保留的最近事件数量上限，同时受 `BAD_BEHAVIOR_THRESHOLD` 限制。 范围：`1` 至 `10000`。 |
| `BAD_BEHAVIOR_REPORT_MAX_STRING_SIZE` | `512` | multisite | 否 | 报告依据中每个 URL 或方法的最大字节数，包含 `...` 标记。范围：`4` 至 `65536`。 |

封禁依据保留最新的匹配事件。这些限制仅影响已存储的依据，不改变封禁逻辑或 `MAX_LRU_HISTORY`。截断时不会拆分 UTF-8 字符。提高任一限制都会增加报告的存储占用。即使保留的事件较少，请求总数仍显示实际封禁计数器的值。

HTTP 子系统创建的封禁仅保存一份实时依据，报告按需加载详情。Stream 子系统创建的封禁仍在每份报告中内嵌有上限的依据。持久化报告保存有上限的快照；若保存前依据已丢失，详情会明确说明不可用。


!!! warning "误报"
    在设置阈值和计数时间时要小心。将这些值设置得太低可能会无意中封禁在浏览您网站时遇到错误的合法用户。

!!! tip "调整您的配置"
    从保守的设置开始（更高的阈值，更短的封禁时间），并根据您的具体需求和流量模式进行调整。监控您的日志以确保合法用户不会被错误地封禁。

### 示例配置

=== "默认配置"

    默认配置提供了一种适用于大多数网站的平衡方法：

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "86400"
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "严格配置"

    对于高安全性应用程序，您希望更积极地封禁潜在威胁：

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444 500 502 503"
    BAD_BEHAVIOR_THRESHOLD: "5"
    BAD_BEHAVIOR_COUNT_TIME: "120"
    BAD_BEHAVIOR_BAN_TIME: "604800"  # 7 天
    BAD_BEHAVIOR_BAN_SCOPE: "global" # 在所有服务中封禁
    ```

=== "宽松配置"

    对于具有高合法流量且您希望避免误报的网站：

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "401 403 429"  # 仅计算未经授权、禁止和速率受限的请求
    BAD_BEHAVIOR_THRESHOLD: "20"
    BAD_BEHAVIOR_COUNT_TIME: "30"
    BAD_BEHAVIOR_BAN_TIME: "3600"  # 1 小时
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "永久封禁配置"

    对于您希望检测到的攻击者被永久封禁，直到手动解封的情况：

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "0"  # 永久封禁（永不失效）
    BAD_BEHAVIOR_BAN_SCOPE: "global" # 在所有服务中封禁
    ```

## Blacklist

STREAM 支持 :warning:

黑名单插件通过根据各种客户端属性阻止访问来为您的网站提供强大的保护。此功能通过根据 IP 地址、网络、反向 DNS 条目、ASN、用户代理和特定的 URI 模式拒绝访问来防御已知的恶意实体、扫描器和可疑访问者。

**工作原理：**

1.  该插件会根据多个黑名单标准（IP 地址、网络、rDNS、ASN、用户代理或 URI 模式）检查传入的请求。
2.  黑名单可以直接在您的配置中指定，也可以从外部 URL 加载。
3.  如果访问者匹配任何黑名单规则（并且不匹配任何忽略规则），访问将被拒绝。
4.  黑名单会根据配置的 URL 定期自动更新。
5.  您可以根据您的特定安全需求自定义要检查和忽略的确切标准。

### 如何使用

请按照以下步骤配置和使用黑名单功能：

1.  **启用该功能：** 黑名单功能默认启用。如果需要，您可以使用 `USE_BLACKLIST` 设置来控制此功能。
2.  **配置阻止规则：** 定义应阻止的 IP、网络、rDNS 模式、ASN、用户代理或 URI。
3.  **设置忽略规则：** 指定应绕过黑名单检查的任何例外情况。
4.  **添加外部源：** 配置 URL 以自动下载和更新黑名单数据。
5.  **监控有效性：** 查看 [web UI](web-ui.md) 以查看有关被阻止请求的统计信息。

!!! info "流模式"
    当使用流模式时，只会执行 IP、rDNS 和 ASN 检查。

### 配置设置

**通用**

| 设置                        | 默认值                                                  | 上下文    | 多个 | 描述                                                          |
| --------------------------- | ------------------------------------------------------- | --------- | ---- | ------------------------------------------------------------- |
| `USE_BLACKLIST`             | `yes`                                                   | multisite | 否   | **启用黑名单：** 设置为 `yes` 以启用黑名单功能。              |
| `BLACKLIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | 否 | **URL 刷新间隔：** 再次下载前缓存必须达到的最短时间。接受不带单位的秒数或时间后缀（`ms`、`s`、`m`、`h`、`d`、`w`、`M`、`y`）。 |
| `BLACKLIST_COMMUNITY_LISTS` | `ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents` | multisite | 否   | **社区黑名单：** 选择预配置的社区维护的黑名单以包含在阻止中。 |

=== "社区黑名单"
    **这是做什么的：** 使您能够快速添加维护良好的、来自社区的黑名单，而无需手动配置 URL。

    `BLACKLIST_COMMUNITY_LISTS` 设置允许您从精选的黑名单源中进行选择。可用选项包括：

    | ID                                        | 描述                                                                                                                                                                        | 来源                                                                                                                                  |
    | ----------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
    | `ip:danmeuk-tor-exit`                     | Tor 出口节点 IP (dan.me.uk)                                                                                                                                                 | `https://www.dan.me.uk/torlist/?exit`                                                                                                 |
    | `ua:mitchellkrogza-bad-user-agents`       | Nginx 阻止不良机器人、垃圾邮件引荐来源、漏洞扫描器、用户代理、恶意软件、广告软件、勒索软件、恶意网站，具有反 DDOS、Wordpress 主题检测器阻止和针对重复违规者的 Fail2Ban Jail | `https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list`        |
    | `ip:laurent-minne-data-shield-aggressive` | Data-Shield IPv4 Blocklist (Community Standard) - Laurent M.                                                                                                                | `https://raw.githubusercontent.com/duggytuxy/Data-Shield_IPv4_Blocklist/refs/heads/main/prod_data-shield_ipv4_blocklist.txt`          |

    !!! info "Data-Shield Pro"
        [Data-Shield Pro](https://data-shield.eu/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) 是付费订阅，包含 Critical 配置：在 Standard 列表的基础上增加更多被阻止的来源，用于更严格的入站过滤，但误拦合法流量的风险更高。原 `ip:laurent-minne-data-shield-critical` 预设已停用，现在下载免费的 Community Standard 列表。

        Pro 源需要身份验证，而 BunkerWeb 没有单独的订阅源凭据设置。嵌入 URL 设置中的凭据（`http://user:pass@url`）会保存在该设置中，并显示在 Web 界面和日志里。因此请遵循[供应商指南](https://data-shield.eu/docs/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs)：不要把设备令牌放进 URL，而是在您自己的网络中使用中继，即一个向上游进行身份验证、并仅向您的 BunkerWeb 实例提供该文件的服务，然后将中继 URL 添加到 `BLACKLIST_IP_URLS`。HTTP Basic 选项以设备 ID 作为用户名、令牌作为密码，但这会把令牌保存在该设置中。订阅用户可在[订阅者门户](https://feeds.data-shield.eu/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs)中管理设备。

    **配置：** 指定多个列表，以空格分隔。例如：
    ```yaml
    BLACKLIST_COMMUNITY_LISTS: "ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents"
    ```

    !!! tip "社区与手动配置"
        社区黑名单提供了一种方便的方式来开始使用经过验证的黑名单源。您可以将它们与手动 URL 配置一起使用，以实现最大的灵活性。

=== "IP 地址"
    **这是做什么的：** 根据访问者的 IP 地址或网络阻止访问。

    | 设置                       | 默认值                                | 上下文    | 多个 | 描述                                                                    |
    | -------------------------- | ------------------------------------- | --------- | ---- | ----------------------------------------------------------------------- |
    | `BLACKLIST_IP`             |                                       | multisite | 否   | **IP 黑名单：** 要阻止的 IP 地址或网络（CIDR 表示法）列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_IP`      |                                       | multisite | 否   | **IP 忽略列表：** 应绕过 IP 黑名单检查的 IP 地址或网络列表。            |
    | `BLACKLIST_IP_URLS`        | `https://www.dan.me.uk/torlist/?exit` | multisite | 否   | **IP 黑名单 URL：** 包含要阻止的 IP 地址或网络的 URL 列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_IP_URLS` |                                       | multisite | 否   | **IP 忽略列表 URL：** 包含要忽略的 IP 地址或网络的 URL 列表。           |
    !!! info "列表格式"
        URL 列表可以包含每行一个条目（以 `#` 或 `;` 开头的行是注释，每行只读取第一个词）、CSV、JSON 文档或 JSON Lines。IP 列表中，逗号也用于分隔字段；JSON 列表会保留每个值为 IP 地址或网络的字符串。添加片段可筛选 JSON 列表的一部分：`#key` 保留 `key` 下的值，`#key=value` 保留 `key` 等于或包含 `value` 的对象，`&` 用于组合条件。例如：`https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`。URL 带有片段时只保留片段选中的内容；如果列表不是 JSON 格式，则不会保留任何内容。


    默认的 `BLACKLIST_IP_URLS` 设置包含一个提供**已知 Tor 出口节点列表**的 URL。这是恶意流量的常见来源，对于许多网站来说是一个很好的起点。

=== "反向 DNS"
    **这是做什么的：** 根据访问者的反向域名阻止访问。这对于根据其组织域名阻止已知的扫描器和爬虫非常有用。

    | 设置                         | 默认值                  | 上下文    | 多个 | 描述                                                                     |
    | ---------------------------- | ----------------------- | --------- | ---- | ------------------------------------------------------------------------ |
    | `BLACKLIST_RDNS`             | `.shodan.io .censys.io` | multisite | 否   | **rDNS 黑名单：** 要阻止的反向 DNS 后缀列表，以空格分隔。                |
    | `BLACKLIST_RDNS_GLOBAL`      | `yes`                   | multisite | 否   | **仅限 rDNS 全局：** 当设置为 `yes` 时，仅对全局 IP 地址执行 rDNS 检查。 |
    | `BLACKLIST_IGNORE_RDNS`      |                         | multisite | 否   | **rDNS 忽略列表：** 应绕过 rDNS 黑名单检查的反向 DNS 后缀列表。          |
    | `BLACKLIST_RDNS_URLS`        |                         | multisite | 否   | **rDNS 黑名单 URL：** 包含要阻止的反向 DNS 后缀的 URL 列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_RDNS_URLS` |                         | multisite | 否   | **rDNS 忽略列表 URL：** 包含要忽略的反向 DNS 后缀的 URL 列表。           |

    默认的 `BLACKLIST_RDNS` 设置包括常见的扫描器域名，如 **Shodan** 和 **Censys**。这些通常被安全研究人员和扫描器用来识别易受攻击的网站。

    !!! info "正向确认反向 DNS (FCrDNS)"
        `BLACKLIST_IGNORE_RDNS` 后缀会经过正向确认：匹配的 PTR 主机名会被解析回一个 IP，只有当它与客户端 IP 匹配时，该绕过才会生效。无法通过正向确认的 PTR 会被视为可能的伪造，因此不会授予绕过。这可以防止控制自己 PTR 记录的攻击者将其设置为被忽略的后缀（例如 `.googlebot.com`）来跳过 rDNS 黑名单检查。

=== "ASN"
    **这是做什么的：** 阻止来自特定网络提供商的访问者。ASN 就像互联网的邮政编码——它们标识一个 IP 属于哪个提供商或组织。

    | 设置                        | 默认值 | 上下文    | 多个 | 描述                                                            |
    | --------------------------- | ------ | --------- | ---- | --------------------------------------------------------------- |
    | `BLACKLIST_ASN`             |        | multisite | 否   | **ASN 黑名单：** 要阻止的自治系统号列表，以空格分隔。           |
    | `BLACKLIST_IGNORE_ASN`      |        | multisite | 否   | **ASN 忽略列表：** 应绕过 ASN 黑名单检查的 ASN 列表。           |
    | `BLACKLIST_ASN_URLS`        |        | multisite | 否   | **ASN 黑名单 URL：** 包含要阻止的 ASN 的 URL 列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_ASN_URLS` |        | multisite | 否   | **ASN 忽略列表 URL：** 包含要忽略的 ASN 的 URL 列表。           |

=== "用户代理"
    **这是做什么的：** 根据访问者声称使用的浏览器或工具来阻止访问。这对于诚实地表明自己身份的机器人（例如“ScannerBot”或“WebHarvestTool”）是有效的。

    | 设置                               | 默认值                                                                                                                         | 上下文    | 多个 | 描述                                                                           |
    | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | --------- | ---- | ------------------------------------------------------------------------------ |
    | `BLACKLIST_USER_AGENT`             |                                                                                                                                | multisite | 否   | **用户代理黑名单：** 要阻止的用户代理模式（PCRE 正则表达式）列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_USER_AGENT`      |                                                                                                                                | multisite | 否   | **用户代理忽略列表：** 应绕过用户代理黑名单检查的用户代理模式列表。            |
    | `BLACKLIST_USER_AGENT_URLS`        | `https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list` | multisite | 否   | **用户代理黑名单 URL：** 包含要阻止的用户代理模式的 URL 列表。                 |
    | `BLACKLIST_IGNORE_USER_AGENT_URLS` |                                                                                                                                | multisite | 否   | **用户代理忽略列表 URL：** 包含要忽略的用户代理模式的 URL 列表。               |

    默认的 `BLACKLIST_USER_AGENT_URLS` 设置包含一个提供**已知恶意用户代理列表**的 URL。这些通常被恶意机器人和扫描器用来识别易受攻击的网站。

=== "URI"
    **这是做什么的：** 阻止对您网站上特定 URL 的请求。这对于阻止尝试访问管理页面、登录表单或其他可能成为攻击目标的敏感区域非常有用。

    | 设置                        | 默认值 | 上下文    | 多个 | 描述                                                                    |
    | --------------------------- | ------ | --------- | ---- | ----------------------------------------------------------------------- |
    | `BLACKLIST_URI`             |        | multisite | 否   | **URI 黑名单：** 要阻止的 URI 模式（PCRE 正则表达式）列表，以空格分隔。 |
    | `BLACKLIST_IGNORE_URI`      |        | multisite | 否   | **URI 忽略列表：** 应绕过 URI 黑名单检查的 URI 模式列表。               |
    | `BLACKLIST_URI_URLS`        |        | multisite | 否   | **URI 黑名单 URL：** 包含要阻止的 URI 模式的 URL 列表，以空格分隔。     |
    | `BLACKLIST_IGNORE_URI_URLS` |        | multisite | 否   | **URI 忽略列表 URL：** 包含要忽略的 URI 模式的 URL 列表。               |

=== "复合规则（AND）"
    **作用：** 同时满足多项条件。上面的平面列表使用 OR，任意一项匹配即可拒绝访客。规则使用 AND，只有所有条件都匹配才生效。这样可以阻止特定行为，而不封锁整个网络。

    | 设置 | 默认值 | 上下文 | 多个 | 描述 |
    | ---- | ------ | ------ | ---- | ---- |
    | `BLACKLIST_RULE` | | multisite | yes | **黑名单规则：** 条件以 ` AND ` 连接，必须全部匹配。 |

    条件使用字面量 ` AND ` 分隔：大写，左右各一个空格。语法为：

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` 是 `ua` 的别名。`<value>` 可以是 `@office` 等资源组标记，按条件类型解析。规则使用数字后缀，例如 `BLACKLIST_RULE_1`、`BLACKLIST_RULE_2`。

    ```yaml
    USE_BLACKLIST: "yes"
    # a scraper, but only when it hits the expensive endpoint
    BLACKLIST_RULE_1: "ua:^ScrapyBot AND uri:^/search"
    # a hosting provider's ASN, except its own monitoring range
    BLACKLIST_RULE_2: "asn:64500 AND NOT ip:198.51.100.0/24"
    ```

    !!! warning "规则之间是 OR，单条规则内部是 AND"
        多条规则彼此之间，以及规则与平面列表之间都是 **OR**：匹配 `BLACKLIST_IP` 或任意一条规则即可拒绝。单条规则内的条件是 **AND**，必须全部匹配。把两个条件写成两条规则是 OR；把它们放进同一规则才是 AND。

    !!! info "限制"
        * 请求无法提供所需信息时，条件为 **unknown**；含未知条件的规则永不匹配，`NOT` 也不能改变这一点。stream 模式中 `ua:` 和 `uri:` 始终未知；没有 `User-Agent` 头时 `ua:` 也未知。GeoIP 数据库缺失或解析错误同样未知；私网客户端 IP 则不是未知：它确定没有 ASN，国家为 `local`，因此 `NOT asn:…` 可以合法匹配。
        * 含 `ua:` 或 `uri:` 的规则在 stream 服务中无法匹配。由于同一配置也可能服务 HTTP，不会拒绝该规则，但加载配置时会记录带规则名的警告。
        * 只含 `NOT` 的规则有效，但会匹配几乎所有请求；也会通过相同日志渠道警告。
        * 不支持转义语法。由于 ` AND ` 是分隔符，`ua:` 或 `uri:` 正则表达式不能包含任何大小写形式的 " and "；保存时会拒绝这样的规则。
        * `rdns:` 与平面 `BLACKLIST_RDNS` 一样，仅匹配 PTR 记录，不做正向确认。伪造 PTR 以进入拒绝列表不构成攻击；强制正向解析反而会让没有 A 记录的客户端绕过规则。灰名单和白名单则会正向确认。

    !!! info "忽略列表也作用于规则，但按类型限定"
        `BLACKLIST_IGNORE_*` 与平面列表使用相同的按类型豁免范围。`BLACKLIST_IGNORE_IP` 只有在规则含 `ip:` 条件时才豁免该规则；规则未检查的类型不会影响结果。

        例如 `BLACKLIST_RULE_1: "ip:203.0.113.0/24 AND country:CN"` 配合 `BLACKLIST_IGNORE_URI: "^/static"`，如果任意忽略项都能豁免规则，客户端只需请求 `/static` 就能绕过整个规则，因此不能这样处理。

        对应关系为 `ip:` ↔ `BLACKLIST_IGNORE_IP`、`rdns:` ↔ `BLACKLIST_IGNORE_RDNS`、`asn:` ↔ `BLACKLIST_IGNORE_ASN`、`ua:` ↔ `BLACKLIST_IGNORE_USER_AGENT`、`uri:` ↔ `BLACKLIST_IGNORE_URI`。`country:` 没有忽略列表，所以仅含国家条件的规则不能被豁免；需要例外时添加 `ip:` 或 `asn:` 条件。

=== "请求头"
    **功能说明：** 根据指定请求头拦截请求，或反过来豁免请求；按名称匹配，并可选地用 PCRE 正则匹配其值。忽略规则优先于任何黑名单命中，包括缓存的判定结果。

    | 设置                            | 默认值 | 上下文    | 多选 | 描述                                                                                    |
    | ------------------------------- | ------ | --------- | ---- | --------------------------------------------------------------------------------------- |
    | `BLACKLIST_HEADER_NAME`         |        | multisite | 是   | **请求头名称：** 使请求加入黑名单的请求头名称。成对编号：`_NAME_1` 与 `_VALUE_1` 配对。 |
    | `BLACKLIST_HEADER_VALUE`        |        | multisite | 是   | **请求头值：** 请求头值必须匹配的 PCRE 正则表达式。留空则仅检查该请求头是否存在。       |
    | `BLACKLIST_IGNORE_HEADER_NAME`  |        | multisite | 是   | **请求头名称：** 使请求绕过黑名单的请求头名称。成对编号：`_NAME_1` 与 `_VALUE_1` 配对。 |
    | `BLACKLIST_IGNORE_HEADER_VALUE` |        | multisite | 是   | **请求头值：** 请求头值必须匹配的 PCRE 正则表达式。留空则仅检查该请求头是否存在。       |

    !!! warning "请求头规则是共享密钥"
        任何客户端都能发送请求头，因此请求头规则是一种持有者令牌，而非网络层控制。请仅通过 HTTPS 提供，用 `^` 和 `$` 锚定正则（默认不锚定，`abc` 也会匹配 `xabcx`），并定期轮换其值。若 BunkerWeb 位于代理之后，该代理必须覆盖客户端自行发送的同名请求头。 这些规则仅适用于 HTTP：stream 服务不携带请求头，因此在那里不会有任何匹配。

!!! info "URL 格式支持"
    所有 `*_URLS` 设置都支持 HTTP/HTTPS URL 以及使用 `file:///` 前缀的本地文件路径。使用 `http://user:pass@url` 格式支持基本身份验证。

!!! tip "定期更新"
    任务每小时运行一次。`BLACKLIST_URLS_REFRESH_INTERVAL` 设置再次下载前 URL 缓存必须达到的最短时间（默认：`1h`）。对于每天最多允许下载一次的提供商，请使用 `24h`；设置为 `0` 则每次任务运行时都下载。缓存仍有效或下载失败时，会保留上次的有效条目。在此插件内，各服务共享 URL 缓存：最短的间隔可能触发下载，因此对于有下载频率限制的同一 URL，请在所有使用它的服务上设置相同的间隔。

### 示例配置

=== "基本的 IP 和用户代理保护"

    一个简单的配置，使用社区黑名单阻止已知的 Tor 出口节点和常见的恶意用户代理：

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_COMMUNITY_LISTS: "ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents"
    ```

    或者，您可以使用手动 URL 配置：

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_IP_URLS: "https://www.dan.me.uk/torlist/?exit"
    BLACKLIST_USER_AGENT_URLS: "https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list"
    ```

=== "带有自定义规则的高级保护"

    一个更全面的配置，带有自定义黑名单条目和例外情况：

    ```yaml
    USE_BLACKLIST: "yes"

    # 自定义黑名单条目
    BLACKLIST_IP: "192.168.1.100 203.0.113.0/24"
    BLACKLIST_RDNS: ".shodan.io .censys.io .scanner.com"
    BLACKLIST_ASN: "16509 14618"  # AWS 和 Amazon 的 ASN
    BLACKLIST_USER_AGENT: "(?:\b)SemrushBot(?:\b) (?:\b)AhrefsBot(?:\b)"
    BLACKLIST_URI: "^/wp-login\.php$ ^/administrator/"

    # 自定义忽略规则
    BLACKLIST_IGNORE_IP: "192.168.1.200 203.0.113.42"

    # 外部黑名单源
    BLACKLIST_IP_URLS: "https://www.dan.me.uk/torlist/?exit https://www.spamhaus.org/drop/drop.txt"
    BLACKLIST_USER_AGENT_URLS: "https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list"
    ```

=== "使用本地文件"

    使用本地文件作为黑名单的配置：

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_IP_URLS: "file:///path/to/ip-blacklist.txt"
    BLACKLIST_RDNS_URLS: "file:///path/to/rdns-blacklist.txt"
    BLACKLIST_ASN_URLS: "file:///path/to/asn-blacklist.txt"
    BLACKLIST_USER_AGENT_URLS: "file:///path/to/user-agent-blacklist.txt"
    BLACKLIST_URI_URLS: "file:///path/to/uri-blacklist.txt"
    ```

### 使用本地列表文件

Whitelist、Greylist 和 Blacklist 插件提供的 `*_URLS` 设置共用同一个下载器。当你引用 `file:///` URL 时：

- 路径会在 **scheduler** 容器内解析（Docker 部署通常为 `bunkerweb-scheduler`）。请将文件挂载到该容器，并确保 scheduler 用户拥有读取权限。
- 每个文件都是 UTF-8 编码的纯文本，每行一个条目。空行会被忽略，注释行必须以 `#` 或 `;` 开头。不支持 `//` 注释。
- 各类列表的条目要求：
  - **IP 列表** 接受 IPv4/IPv6 地址或 CIDR 网段（例如 `192.0.2.10` 或 `2001:db8::/48`）。
  - **rDNS 列表** 需要没有空格的后缀（例如 `.search.msn.com`），并会自动转换为小写。
  - **ASN 列表** 可以仅包含编号（`32934`），或带 `AS` 前缀的编号（`AS15169`）。
  - **User-Agent 列表** 视为 PCRE 模式，整行（包括空格）都会保留。请把注释放在独立行，避免被当成模式。
  - **URI 列表** 必须以 `/` 开头，可以使用 `^`、`$` 等 PCRE 标记。

符合格式的示例文件：

```text
# /etc/bunkerweb/lists/ip-blacklist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-blacklist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## Brotli

STREAM 支持 :x:

Brotli 插件使用 Brotli 算法实现对 HTTP 响应的高效压缩。此功能通过在将 Web 内容发送到客户端浏览器之前对其进行压缩，帮助减少带宽使用并缩短页面加载时间。

与其他压缩方法（如 gzip）相比，Brotli 通常能实现更高的压缩率，从而减小文件大小，加快内容交付速度。

**工作原理：**

1.  当客户端从您的网站请求内容时，BunkerWeb 会检查客户端是否支持 Brotli 压缩。
2.  如果支持，BunkerWeb 会在您配置的压缩级别下使用 Brotli 算法对响应进行压缩。
3.  压缩后的内容会连同指示 Brotli 压缩的适当标头一起发送给客户端。
4.  客户端的浏览器在向用户呈现内容之前会对其进行解压缩。
5.  带宽使用量和页面加载时间都得到了减少，从而改善了整体用户体验。

### 如何使用

请按照以下步骤配置和使用 Brotli 压缩功能：

1.  **启用该功能：** Brotli 功能默认禁用。通过将 `USE_BROTLI` 设置为 `yes` 来启用它。
2.  **配置 MIME 类型：** 使用 `BROTLI_TYPES` 设置指定应压缩的内容类型。
3.  **设置最小大小：** 使用 `BROTLI_MIN_LENGTH` 定义压缩的最小响应大小，以避免压缩过小的文件。
4.  **选择压缩级别：** 使用 `BROTLI_COMP_LEVEL` 选择您偏好的速度与压缩率之间的平衡。
5.  **让 BunkerWeb 处理其余部分：** 配置完成后，压缩会自动对符合条件的响应进行。

### 配置设置

| 设置                | 默认值                                                                                                                                                                                                                                                                                                                                                                                                                           | 上下文    | 多个 | 描述                                                                               |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | ---- | ---------------------------------------------------------------------------------- |
| `USE_BROTLI`        | `no`                                                                                                                                                                                                                                                                                                                                                                                                                             | multisite | 否   | **启用 Brotli：** 设置为 `yes` 以启用 Brotli 压缩。                                |
| `BROTLI_TYPES`      | `application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml` | multisite | 否   | **MIME 类型：** 将使用 Brotli 压缩的内容类型列表。                                 |
| `BROTLI_MIN_LENGTH` | `1000`                                                                                                                                                                                                                                                                                                                                                                                                                           | multisite | 否   | **最小大小：** 应用 Brotli 压缩的最小响应大小（以字节为单位）。                    |
| `BROTLI_COMP_LEVEL` | `6`                                                                                                                                                                                                                                                                                                                                                                                                                              | multisite | 否   | **压缩级别：** 压缩级别从 0（不压缩）到 11（最大压缩）。较高的值会使用更多的 CPU。 |

!!! tip "优化压缩级别"
    默认的压缩级别 (6) 在压缩率和 CPU 使用率之间提供了良好的平衡。对于静态内容或服务器 CPU 资源充足的情况，可以考虑增加到 9-11 以获得最大压缩。对于动态内容或 CPU 资源有限的情况，您可能希望使用 4-5 以实现更快的压缩和合理的尺寸减小。

!!! info "浏览器支持"
    所有现代浏览器，包括 Chrome、Firefox、Edge、Safari 和 Opera，都支持 Brotli。旧版浏览器会自动接收未压缩的内容，以确保兼容性。

### 示例配置

=== "基本配置"

    一个使用默认设置启用 Brotli 的标准配置：

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/javascript application/json application/xml application/xhtml+xml text/css text/html text/javascript text/plain text/xml"
    BROTLI_MIN_LENGTH: "1000"
    BROTLI_COMP_LEVEL: "6"
    ```

=== "最大压缩"

    为实现最大压缩节省而优化的配置：

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml"
    BROTLI_MIN_LENGTH: "500"
    BROTLI_COMP_LEVEL: "11"
    ```

=== "平衡性能"

    在压缩率和 CPU 使用率之间取得平衡的配置：

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/javascript application/json text/css text/html text/javascript text/plain"
    BROTLI_MIN_LENGTH: "1000"
    BROTLI_COMP_LEVEL: "4"
    ```

## BunkerNet

STREAM 支持 :white_check_mark:

BunkerNet 插件通过 BunkerWeb 实例之间的集体威胁情报共享，创建了一个强大的恶意行为者防护网络。通过参与 BunkerNet，您的实例不仅受益于全球已知威胁数据库，同时也为其做出贡献，从而增强了整个 BunkerWeb 社区的安全性。

**工作原理：**

1.  您的 BunkerWeb 实例会自动向 BunkerNet API 注册，以获取一个唯一标识符。
2.  当您的实例检测并阻止了恶意 IP 地址或行为时，它会向 BunkerNet 报告该威胁。报告包含的字段见下文“报告包含的内容”。
3.  BunkerNet 聚合来自所有参与实例的威胁情报，并分发整合后的数据库。
4.  您的实例会定期从 BunkerNet 下载更新的已知威胁数据库。
5.  这种集体情报使您的实例能够主动阻止在其他 BunkerWeb 实例上表现出恶意行为的 IP 地址。

!!! success "主要优点"

      1. **集体防御：** 利用全球成千上万个其他 BunkerWeb 实例的安全发现。
      2. **主动防护：** 根据恶意行为者在别处的行为，在他们攻击您的网站之前就将其阻止。
      3. **社区贡献：** 通过分享关于攻击者的威胁数据，帮助保护其他 BunkerWeb 用户。
      4. **零配置：** 开箱即用，带有合理的默认值，只需最少的设置。
      5. **受控分享：** 报告包含一组固定的字段，`BUNKERNET_FILTER_HEADERS` 可将其请求头限制为一份简短的白名单（见下文）。

### 如何使用

请按照以下步骤配置和使用 BunkerNet 功能：

1.  **启用该功能：** BunkerNet 功能默认启用。如果需要，您可以使用 `USE_BUNKERNET` 设置来控制此功能。
2.  **初始注册：** 首次启动时，您的实例将自动向 BunkerNet API 注册并收到一个唯一标识符。
3.  **自动更新：** 您的实例将按常规计划自动下载最新的威胁数据库。
4.  **自动报告：** 当您的实例阻止了一个恶意 IP 地址时，它会自动将此数据贡献给社区。
5.  **监控保护：** 查看 [web UI](web-ui.md) 以查看由 BunkerNet 情报阻止的威胁统计信息。

### 配置设置

| 设置                       | 默认值                     | 上下文    | 多个 | 描述                                                                                                                                                                  |
| -------------------------- | -------------------------- | --------- | ---- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BUNKERNET`            | `yes`                      | multisite | 否   | **启用 BunkerNet：** 设置为 `yes` 以启用 BunkerNet 威胁情报共享。                                                                                                     |
| `BUNKERNET_FILTER_HEADERS` | `no`                       | multisite | 否   | **过滤上报的请求头：** 设置为 `yes` 时，只发送一份简短的请求头白名单，并清空 ModSecurity 在请求头和 Cookie 中命中的值。设置为 `no` 时，报告包含除 `Cookie`、`Authorization` 和 `Proxy-Authorization` 之外的所有请求头，以及命中的值（在这些请求头和 Cookie 中命中的除外）。 |
| `BUNKERNET_SERVER`         | `https://api.bunkerweb.io` | global    | 否   | **BunkerNet 服务器：** 用于共享威胁情报的 BunkerNet API 服务器地址。                                                                                                  |
| `USE_BUNKERNET_STATS` | `yes` | global | no | **BunkerNet 效果统计：** 将贡献、封禁列表大小、连接状态等统计持久化到数据库。 |
| `BUNKERNET_STATS_RETENTION_DAYS` | `30` | global | no | **统计保留期：** 已存 BunkerNet 效果统计的最长保留天数。 |

!!! tip "网络保护"
    当 BunkerNet 检测到某个 IP 地址在多个 BunkerWeb 实例中参与了恶意活动时，它会将该 IP 添加到集体黑名单中。这提供了一个主动的防御层，在威胁直接攻击您之前就保护您的网站。

!!! info "报告包含的内容"
    发送给 BunkerNet 的每份报告包含以下字段，仅此而已：

    - 每次请求发送的实例元数据：BunkerNet 实例 ID、BunkerWeb 版本、集成方式，以及操作系统名称、版本、版本 ID、代号、ID 和架构；
    - 客户端 IP 地址、阻止原因和日期；
    - HTTP 方法、**包含查询字符串的** URL，以及服务名称（`server_name`）；
    - 请求头及其值：收到的所有请求头（最多 `MAX_HEADERS` 个，不含 `Cookie`、`Authorization` 和 `Proxy-Authorization`），或在 `BUNKERNET_FILTER_HEADERS` 为 `yes` 时仅包含 `User-Agent`、`Accept`、`Accept-Encoding`、`Accept-Language`、`Content-Type` 和 `Content-Length`；
    - 与阻止原因相关的详细信息。根据阻止该客户端的插件不同，可能包含命中的 ModSecurity 规则 ID 和消息，以及触发这些规则的请求值（参数、请求体、请求头或 Cookie 的片段，每项截断为 512 字节；在 Cookie 以及 `Cookie`、`Authorization`、`Proxy-Authorization` 请求头中命中的值始终会被清空，`BUNKERNET_FILTER_HEADERS` 为 `yes` 时在其他请求头中命中的值也会被清空，只发送变量名）；对于 Bad Behavior，则是导致封禁的近期请求的方法和 URL。

    默认情况下（`BUNKERNET_FILTER_HEADERS` 为 `no`），报告包含收到的所有请求头（最多 `MAX_HEADERS` 个），但从不发送 `Cookie`、`Authorization` 和 `Proxy-Authorization`，以及 ModSecurity 命中的原始值（在 Cookie 和这些请求头中命中的除外）。将 `BUNKERNET_FILTER_HEADERS` 设置为 `yes`，则只发送上面列出的六个请求头，并清空在请求头和 Cookie 中命中的值。仍在队列中的报告在发送前也会以同样方式清理（凭据始终清除，白名单在 `yes` 时应用）。

    URL 以及命中的值均来自请求，因此包含客户端发送的任何内容。对于 URL 中带有敏感值的服务，请将 `USE_BUNKERNET` 设置为 `no`。

!!! info "效果统计"
    启用 `USE_BUNKERNET_STATS` 时，`bunkernet-stats` 每次运行都会把部署级贡献和健康指标（封禁列表大小、待发送报告、注册状态）保存到数据库，`bunkernet-cleanup-stats` 删除超过 `BUNKERNET_STATS_RETENTION_DAYS` 的行。设置为 `no` 时，两个任务完全跳过并记录原因。

### 示例配置

=== "默认配置（推荐）"

    默认配置使用官方 BunkerWeb API 服务器启用 BunkerNet：

    ```yaml
    USE_BUNKERNET: "yes"
    BUNKERNET_SERVER: "https://api.bunkerweb.io"
    ```

=== "禁用配置"

    如果您不想参与 BunkerNet 威胁情报网络：

    ```yaml
    USE_BUNKERNET: "no"
    ```

=== "自定义服务器配置"

    对于运行自己的 BunkerNet 服务器的组织（不常见）：

    ```yaml
    USE_BUNKERNET: "yes"
    BUNKERNET_SERVER: "https://bunkernet.example.com"
    ```

### CrowdSec 控制台集成

如果您还不熟悉 CrowdSec 控制台集成，[CrowdSec](https://www.crowdsec.net/?utm_campaign=bunkerweb&utm_source=doc) 利用众包情报来对抗网络威胁。可以把它想象成“网络安全界的 Waze”——当一台服务器受到攻击时，全球其他系统都会收到警报，并受到保护，免受同一攻击者的侵害。您可以在[这里](https://www.crowdsec.net/about?utm_campaign=bunkerweb&utm_source=blog)了解更多信息。

通过我们与 CrowdSec 的合作，您可以将您的 BunkerWeb 实例注册到您的 [CrowdSec 控制台](https://app.crowdsec.net/signup?utm_source=external-blog&utm_medium=cta&utm_campaign=bunker-web-integration)。这意味着由 BunkerWeb 阻止的攻击将与由 CrowdSec 安全引擎阻止的攻击一起显示在您的 CrowdSec 控制台中，为您提供统一的威胁视图。

重要的是，此集成无需安装 CrowdSec（尽管我们强烈建议您使用 [BunkerWeb 的 CrowdSec 插件](https://docs.bunkerweb.io/latest/features/#crowdsec)来进一步增强您的 Web 服务的安全性）。此外，您可以将您的 CrowdSec 安全引擎注册到同一个控制台帐户，以实现更大的协同作用。

**步骤 1：创建您的 CrowdSec 控制台帐户**

前往 [CrowdSec 控制台](https://app.crowdsec.net/signup?utm_source=external-blog&utm_medium=cta&utm_campaign=bunker-web-integration)注册，如果您还没有帐户的话。完成后，记下在“安全引擎”下点击“添加安全引擎”后找到的注册密钥：

<figure markdown>
  ![概述](assets/img/crowdity1.png){ align=center }
  <figcaption>获取您的 Crowdsec 控制台注册密钥</figcaption>
</figure>

**步骤 2：获取您的 BunkerNet ID**

如果您想将您的 BunkerWeb 实例注册到您的 CrowdSec 控制台中，激活 BunkerNet 功能（默认启用）是强制性的。通过将 `USE_BUNKERNET` 设置为 `yes` 来启用它。

对于 Docker，使用以下命令获取您的 BunkerNet ID：

```shell
docker exec my-bw-scheduler cat /var/cache/bunkerweb/bunkernet/instance.id
```

对于 Linux，使用：

```shell
cat /var/cache/bunkerweb/bunkernet/instance.id
```

**步骤 3：使用面板注册您的实例**

一旦您有了您的 BunkerNet ID 和 CrowdSec 控制台注册密钥，请在[面板上订购免费产品“BunkerNet / CrowdSec”](https://panel.bunkerweb.io/store/bunkernet?utm_campaign=self&utm_source=doc)。如果您还没有帐户，可能会提示您创建一个。

您现在可以选择“BunkerNet / CrowdSec”服务并填写表格，粘贴您的 BunkerNet ID 和 CrowdSec 控制台注册密钥：

<figure markdown>
  ![概述](assets/img/crowdity2.png){ align=center }
  <figcaption>将您的 BunkerWeb 实例注册到 CrowdSec 控制台</figcaption>
</figure>

**步骤 4：在控制台上接受新的安全引擎**

然后，返回您的 CrowdSec 控制台并接受新的安全引擎：

<figure markdown>
  ![概述](assets/img/crowdity3.png){ align=center }
  <figcaption>接受注册到 CrowdSec 控制台</figcaption>
</figure>

**恭喜，您的 BunkerWeb 实例现已注册到您的 CrowdSec 控制台！**

专业提示：查看警报时，点击“列”选项并勾选“上下文”复选框，以访问 BunkerWeb 特定的数据。

<figure markdown>
  ![概述](assets/img/crowdity4.png){ align=center }
  <figcaption>在上下文列中显示的 BunkerWeb 数据</figcaption>
</figure>

## Cache <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


如需更详细的指南，请参阅[高级用法](advanced.md#cache-pro)文档。

STREAM 支持 :x:

Provides caching functionality at the reverse proxy level.

| 参数                        | 默认值                            | 上下文    | 可重复 | 描述                                                                           |
| --------------------------- | --------------------------------- | --------- | ------ | ------------------------------------------------------------------------------ |
| `CACHE_PATH`                |                                   | global    | 是     | Path and parameters for a cache.                                               |
| `CACHE_ZONE`                |                                   | multisite | 否     | Name of cache zone to use (specified in a CACHE_PATH setting).                 |
| `CACHE_HEADER`              | `X-Cache`                         | multisite | 否     | Add header about cache status.                                                 |
| `CACHE_BACKGROUND_UPDATE`   | `no`                              | multisite | 否     | Enable or disable background update of the cache.                              |
| `CACHE_BYPASS`              |                                   | multisite | 否     | List of variables to determine if the cache should be bypassed or not.         |
| `CACHE_NO_CACHE`            | `$http_pragma$http_authorization` | multisite | 否     | Disable caching if variables are set.                                          |
| `CACHE_KEY`                 | `$scheme$proxy_host$request_uri`  | multisite | 否     | Key used to identify cached elements.                                          |
| `CACHE_CONVERT_HEAD_TO_GET` | `yes`                             | multisite | 否     | Convert HEAD requests to GET when caching.                                     |
| `CACHE_LOCK`                | `no`                              | multisite | 否     | Lock concurrent requests when populating the cache.                            |
| `CACHE_LOCK_AGE`            | `5s`                              | multisite | 否     | Pass request to upstream if cache is locked for that time (possible cache).    |
| `CACHE_LOCK_TIMEOUT`        | `5s`                              | multisite | 否     | Pass request to upstream if cache is locked for that time (no cache).          |
| `CACHE_METHODS`             | `GET HEAD`                        | multisite | 否     | Only cache response if corresponding method is present.                        |
| `CACHE_MIN_USES`            | `1`                               | multisite | 否     | Number of requests before we put the corresponding response in cache.          |
| `CACHE_REVALIDATE`          | `no`                              | multisite | 否     | Revalidate expired items using conditional requests to upstream.               |
| `CACHE_USE_STALE`           | `off`                             | multisite | 否     | Determines the use of staled cache response (proxy_cache_use_stale directive). |
| `CACHE_VALID`               | `10m`                             | multisite | 是     | Defines default caching with optional status code.                             |

## Client cache

STREAM 支持 :x:

客户端缓存插件通过控制浏览器如何缓存静态内容来优化网站性能。它通过指示浏览器在本地存储和重用静态资产（例如图像、CSS 和 JavaScript 文件），而不是在每次页面访问时都请求它们，从而减少了带宽使用量，降低了服务器负载，并缩短了页面加载时间。

**工作原理：**

1.  启用后，BunkerWeb 会向静态文件的响应中添加 Cache-Control 标头。
2.  这些标头会告诉浏览器应在本地缓存内容多长时间。
3.  对于具有指定扩展名的文件（例如图像、CSS、JavaScript），BunkerWeb 会应用配置的缓存策略。
4.  可选的 ETag 支持提供了一个额外的验证机制，以确定缓存的内容是否仍然是新鲜的。
5.  当访问者返回您的网站时，他们的浏览器可以使用本地缓存的文件，而不是再次下载它们，从而缩短了页面加载时间。

### 如何使用

请按照以下步骤配置和使用客户端缓存功能：

1.  **启用该功能：** 客户端缓存功能默认禁用；将 `USE_CLIENT_CACHE` 设置为 `yes` 以启用它。
2.  **配置扩展名：** 使用 `CLIENT_CACHE_EXTENSIONS` 设置指定应缓存的文件类型。
3.  **设置缓存控制指令：** 使用 `CLIENT_CACHE_CONTROL` 设置自定义客户端应如何缓存内容。
4.  **配置 ETag 支持：** 使用 `CLIENT_CACHE_ETAG` 设置决定是否启用 ETag 来验证缓存新鲜度。
5.  **让 BunkerWeb 处理其余部分：** 配置完成后，缓存标头会自动应用于符合条件的响应。

### 配置设置

| 设置                      | 默认值                                                                    | 上下文    | 多个 | 描述                                                                      |
| ------------------------- | ------------------------------------------------------------------------- | --------- | ---- | ------------------------------------------------------------------------- |
| `USE_CLIENT_CACHE`        | `no`                                                                      | multisite | 否   | **启用客户端缓存：** 设置为 `yes` 以启用静态文件的客户端缓存。            |
| `CLIENT_CACHE_EXTENSIONS` | `jpg\|jpeg\|png\|bmp\|ico\|svg\|tif\|css\|js\|otf\|ttf\|eot\|woff\|woff2` | 全局      | 否   | **可缓存的扩展名：** 应由客户端缓存的文件扩展名列表（以管道符分隔）。     |
| `CLIENT_CACHE_CONTROL`    | `public, max-age=15552000`                                                | multisite | 否   | **Cache-Control 标头：** 用于控制缓存行为的 Cache-Control HTTP 标头的值。 |
| `CLIENT_CACHE_ETAG`       | `yes`                                                                     | multisite | 否   | **启用 ETags：** 设置为 `yes` 以发送静态资源的 HTTP ETag 标头。           |

!!! tip "优化缓存设置"
    对于频繁更新的内容，请考虑使用较短的 max-age 值。对于很少更改的内容（如带版本的 JavaScript 库或徽标），请使用较长的缓存时间。默认值 15552000 秒（180 天）适用于大多数静态资产。

!!! info "浏览器行为"
    不同的浏览器对缓存的实现略有不同，但所有现代浏览器都遵循标准的 Cache-Control 指令。ETags 提供了一个额外的验证机制，可以帮助浏览器确定缓存的内容是否仍然有效。

### 示例配置

=== "基本配置"

    一个简单的配置，为常见的静态资产启用缓存：

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|gif|css|js|svg|woff|woff2"
    CLIENT_CACHE_CONTROL: "public, max-age=86400"  # 1 天
    CLIENT_CACHE_ETAG: "yes"
    ```

=== "积极缓存"

    为实现最大缓存而优化的配置，适用于静态内容更新不频繁的网站：

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|gif|css|js|otf|ttf|eot|woff|woff2|pdf|xml|txt"
    CLIENT_CACHE_CONTROL: "public, max-age=31536000, immutable"  # 1 年
    CLIENT_CACHE_ETAG: "yes"
    ```

=== "混合内容策略"

    对于同时包含频繁更新和不频繁更新内容的网站，请考虑在您的应用程序中使用文件版本控制，并采用如下配置：

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|gif|css|js|otf|ttf|eot|woff|woff2"
    CLIENT_CACHE_CONTROL: "public, max-age=604800"  # 1 周
    CLIENT_CACHE_ETAG: "yes"
    ```

## CORS

STREAM 支持 :x:

CORS 插件为您的网站启用跨源资源共享，允许从不同域受控地访问您的资源。此功能通过明确定义允许哪些源、方法和标头，帮助您安全地与受信任的第三方网站共享您的内容，同时维护安全性。

**工作原理：**

1.  当浏览器向您的网站发出跨源请求时，它首先会发送一个带有 `OPTIONS` 方法的预检请求。
2.  BunkerWeb 会根据您的配置检查请求的源是否被允许。
3.  如果允许，BunkerWeb 会响应适当的 CORS 标头，这些标头定义了请求站点可以执行的操作。
4.  对于不允许的源，请求可以被完全拒绝，也可以不带 CORS 标头地提供服务。
5.  可以配置其他跨源策略，例如 [COEP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Embedder-Policy)、[COOP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Opener-Policy) 和 [CORP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Resource-Policy)，以进一步增强安全性。

### 如何使用

请按照以下步骤配置和使用 CORS 功能：

1.  **启用该功能：** CORS 功能默认禁用。将 `USE_CORS` 设置为 `yes` 以启用它。
2.  **配置允许的源：** 使用 `CORS_ALLOW_ORIGIN` 设置指定哪些域可以访问您的资源。
3.  **设置允许的方法：** 使用 `CORS_ALLOW_METHODS` 定义允许用于跨源请求的 HTTP 方法。
4.  **配置允许的标头：** 使用 `CORS_ALLOW_HEADERS` 指定可以在请求中使用的标头。
5.  **控制凭据：** 使用 `CORS_ALLOW_CREDENTIALS` 决定跨源请求是否可以包含凭据。

### 配置设置

| 设置                           | 默认值                                                                               | 上下文    | 多个 | 描述                                                                                             |
| ------------------------------ | ------------------------------------------------------------------------------------ | --------- | ---- | ------------------------------------------------------------------------------------------------ |
| `USE_CORS`                     | `no`                                                                                 | multisite | 否   | **启用 CORS：** 设置为 `yes` 以启用跨源资源共享。                                                |
| `CORS_ALLOW_ORIGIN`            | `self`                                                                               | multisite | 否   | **允许的来源：** 表示允许来源的 PCRE 正则表达式；使用 `*` 表示任何来源，或 `self` 表示仅限同源。 |
| `CORS_ALLOW_METHODS`           | `GET, POST, OPTIONS`                                                                 | multisite | 否   | **允许的方法：** 可在跨源请求中使用的 HTTP 方法。                                                |
| `CORS_ALLOW_HEADERS`           | `DNT,User-Agent,X-Requested-With,If-Modified-Since,Cache-Control,Content-Type,Range` | multisite | 否   | **允许的标头：** 可在跨源请求中使用的 HTTP 标头。                                                |
| `CORS_ALLOW_CREDENTIALS`       | `no`                                                                                 | multisite | 否   | **允许凭据：** 设置为 `yes` 以允许在 CORS 请求中使用凭据（cookie、HTTP 身份验证）。该标头仅在预检和实际响应中发送给允许的来源，且当 `CORS_ALLOW_ORIGIN` 为 `*` 时从不发送。              |
| `CORS_EXPOSE_HEADERS`          | `Content-Length,Content-Range`                                                       | multisite | 否   | **公开的标头：** 浏览器允许从跨源响应中访问的 HTTP 标头。                                        |
| `CROSS_ORIGIN_OPENER_POLICY`   | `same-origin`                                                                        | multisite | 否   | **跨源打开器策略：** 控制浏览上下文之间的通信。                                                  |
| `CROSS_ORIGIN_EMBEDDER_POLICY` | `require-corp`                                                                       | multisite | 否   | **跨源嵌入器策略：** 控制文档是否可以加载来自其他来源的资源。                                    |
| `CROSS_ORIGIN_RESOURCE_POLICY` | `same-site`                                                                          | multisite | 否   | **跨源资源策略：** 控制哪些网站可以嵌入您的资源。                                                |
| `CORS_MAX_AGE`                 | `1d`                                                                                 | multisite | 否   | **预检缓存持续时间：** 浏览器应缓存预检响应的时间（以秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `CORS_DENY_REQUEST`            | `yes`                                                                                | multisite | 否   | **拒绝未经授权的来源：** 当为 `yes` 时，来自未经授权来源的请求将被拒绝并返回错误代码。           |

!!! tip "优化预检请求"
    `CORS_MAX_AGE` 设置决定了浏览器缓存预检请求结果的时间。将其设置为一个较高的值（例如默认的 86400 秒/24 小时）可以减少预检请求的数量，从而提高频繁访问资源的性能。

!!! warning "安全注意事项"
    在将 `CORS_ALLOW_ORIGIN` 设置为 `*`（所有来源）或将 `CORS_ALLOW_CREDENTIALS` 设置为 `yes` 时要小心，因为如果管理不当，这些配置可能会引入安全风险。通常更安全的做法是明确列出受信任的来源，并限制允许的方法和标头。

### 示例配置

以下是 `CORS_ALLOW_ORIGIN` 设置的可能值及其行为的示例：

- **`*`**：允许来自所有来源的请求。
- **`self`**：自动允许来自与配置的 server_name 相同的来源的请求。
- **`^https://www\.example\.com$`**：仅允许来自 `https://www.example.com` 的请求。
- **`^https://.+\.example\.com$`**：允许来自以 `.example.com` 结尾的任何子域的请求。
- **`^https://(www\.example1\.com|www\.example2\.com)$`**：允许来自 `https://www.example1.com` 或 `https://www.example2.com` 的请求。
- **`^https?://www\.example\.com$`**：允许来自 `https://www.example.com` 和 `http://www.example.com` 的请求。

在正则模式下，请使用 `^` 和 `$` 锚定模式以匹配完整来源；仅当请求的 `Origin` 匹配时，响应才会在 `Access-Control-Allow-Origin` 中返回它，不匹配的来源不会收到 `Access-Control-Allow-Origin` 标头。使用 `self` 时，`Origin` 必须与服务自身的来源完全一致，不会被当作正则模式处理。

=== "基本配置"

    一个简单的配置，允许来自同一域的跨源请求：

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "self"
    CORS_ALLOW_METHODS: "GET, POST, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_DENY_REQUEST: "yes"
    ```

=== "公共 API 配置"

    需要从任何来源访问的公共 API 的配置：

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "*"
    CORS_ALLOW_METHODS: "GET, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, X-API-Key"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "3600"
    CORS_DENY_REQUEST: "no"
    ```

=== "多个受信任的域"

    使用单个 PCRE 正则表达式模式允许多个特定域的配置：

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://(app|api|dashboard)\\.example\\.com$"
    CORS_ALLOW_METHODS: "GET, POST, PUT, DELETE, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization, X-Requested-With"
    CORS_ALLOW_CREDENTIALS: "yes"
    CORS_EXPOSE_HEADERS: "Content-Length, Content-Range, X-RateLimit-Remaining"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

=== "子域通配符"

    使用 PCRE 正则表达式模式允许主域的所有子域的配置：

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://.*\\.example\\.com$"
    CORS_ALLOW_METHODS: "GET, POST, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

=== "多个域模式"

    使用交替允许多个域模式的请求的配置：

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://(.*\\.example\\.com|.*\\.trusted-partner\\.org|api\\.third-party\\.net)$"
    CORS_ALLOW_METHODS: "GET, POST, PUT, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization, X-Custom-Header"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

## Country

STREAM 支持 :white_check_mark:

国家/地区插件为您的网站启用地理封锁功能，允许您根据访问者的地理位置限制访问。此功能可帮助您遵守区域法规、防止通常与高风险地区相关的欺诈活动，并根据地理边界实施内容限制。

**工作原理：**

1.  当访问者访问您的网站时，BunkerWeb 会根据他们的 IP 地址确定他们的国家/地区。
2.  您的配置指定了白名单（允许的国家/地区）或黑名单（被阻止的国家/地区）。
3.  如果您设置了白名单，只有来自该列表中国家/地区的访问者才会被授予访问权限。
4.  如果您设置了黑名单，来自该列表中国家/地区的访问者将被拒绝访问。
5.  结果会被缓存，以提高来自同一 IP 地址的重复访问者的性能。

### 如何使用

请按照以下步骤配置和使用国家/地区功能：

1.  **定义您的策略：** 决定您是想使用白名单方法（仅允许特定国家/地区）还是黑名单方法（阻止特定国家/地区）。
2.  **配置国家/地区或分组：** 将 ISO 3166-1 alpha-2 国家/地区代码（例如 US、GB、FR）和/或受支持的分组 token（例如 `@EU`、`@SCHENGEN`）添加到 `WHITELIST_COUNTRY` 或 `BLACKLIST_COUNTRY` 设置中。
3.  **应用设置：** 配置完成后，基于国家/地区的限制将适用于您网站的所有访问者。
4.  **监控有效性：** 查看 [web UI](web-ui.md) 以查看按国家/地区阻止的请求统计信息。

### 配置设置

| 设置                          | 默认值 | 上下文    | 多个 | 描述                                                                                                                              |
| ----------------------------- | ------ | --------- | ---- | --------------------------------------------------------------------------------------------------------------------------------- |
| `WHITELIST_COUNTRY`           |        | multisite | 否   | **国家/地区白名单：** 以空格分隔的国家/地区代码和/或分组 token 列表。只允许这些国家/地区。                                        |
| `BLACKLIST_COUNTRY`           |        | multisite | 否   | **国家/地区黑名单：** 以空格分隔的国家/地区代码和/或分组 token 列表。这些国家/地区将被阻止。                                      |
| `COUNTRY_IGNORE_URI`          |        | multisite | 否   | **忽略的 URI：** 以空格分隔的 PCRE 正则表达式列表，匹配的 URI 将跳过国家/地区检查。规则会匹配规范化后的路径，既可单独匹配，也可匹配路径后接 `?` 和查询字符串的形式。 |
| `COUNTRY_IGNORE_HEADER_NAME`  |        | multisite | 是   | **请求头名称：** 使请求绕过国家检查的请求头名称。成对编号：`_NAME_1` 与 `_VALUE_1` 配对。                                         |
| `COUNTRY_IGNORE_HEADER_VALUE` |        | multisite | 是   | **请求头值：** 请求头值必须匹配的 PCRE 正则表达式。留空则仅检查该请求头是否存在。                                                 |

!!! warning "将忽略模式锚定在路径开头"
    `COUNTRY_IGNORE_URI` 会被匹配两次：先匹配规范化后的路径，再匹配该路径与 `?` 及客户端发送的查询字符串拼接后的内容。因此，不在开头锚定的模式（如 `\.css$` 或 `/static/`）可能匹配到构造的查询内部（`/login?a=x.css`、`/login?next=/static/`）并绕过国家/地区检查。请以 `^` 开头，并用 `[^?]*` 避免其越过路径：`^/static/` 或 `^[^?]*\.css$`。

!!! warning "请求头规则是共享密钥"
    任何客户端都能发送请求头，因此请求头规则是一种持有者令牌，而非网络层控制。请仅通过 HTTPS 提供，用 `^` 和 `$` 锚定正则（默认不锚定，`abc` 也会匹配 `xabcx`），并定期轮换其值。若 BunkerWeb 位于代理之后，该代理必须覆盖客户端自行发送的同名请求头。 这些规则仅适用于 HTTP：stream 服务不携带请求头，因此在那里不会有任何匹配。

### 支持的国家/地区分组

您可以使用以 `@` 开头的分组 token。它们会在服务端展开为对应的成员国家/地区：

- `@EU`：欧盟成员国。
- `@SCHENGEN`：申根区国家。
- `@EEA`：欧洲经济区（`@EU` + 冰岛、列支敦士登、挪威）。
- `@BENELUX`：比利时、荷兰、卢森堡。
- `@DACH`：德语核心地区（德国、奥地利、瑞士）。
- `@NORDICS`：北欧国家（丹麦、芬兰、冰岛、挪威、瑞典）。
- `@USMCA`：USMCA 区域（美国、加拿大、墨西哥）。
- `@FIVE_EYES`：五眼情报联盟国家。
- `@ASEAN`：东南亚国家联盟（ASEAN）成员国。
- `@GCC`：海湾合作委员会成员国。
- `@G7`：七国集团（G7）国家。
- `@LATAM`：本插件使用的拉丁美洲国家集合。

!!! tip "白名单与黑名单"
    选择最适合您需求的方法：

    - 当您想将访问限制在少数几个国家/地区时，请使用白名单。
    - 当您想阻止来自特定问题地区的访问，同时允许其他所有地区时，请使用黑名单。

!!! warning "优先规则"
    如果同时配置了白名单和黑名单，则白名单优先。这意味着系统首先检查一个国家/地区是否在白名单中；如果不在，无论黑名单配置如何，访问都将被拒绝。

!!! warning "查询失败时，白名单会拒绝请求"
    设置了 `WHITELIST_COUNTRY` 时，无法解析国家/地区的请求（GeoIP 数据库不可读、地址不在数据库中）会被拒绝，因为白名单只接纳所列出的国家/地区。该拒绝不会被缓存，因此下一个请求会再次查询该地址。只使用 `BLACKLIST_COUNTRY` 的服务会放行这样的请求。

!!! info "国家/地区检测"
    来源国家/地区来自 [GeoIP](#geoip) 插件所管理的数据库。默认使用每日更新的免费 [DB-IP Lite](https://db-ip.com/db/download/ip-to-country-lite) 数据库；你可以改用 MaxMind 或自己的数据库，无需改动本插件。

### 示例配置

=== "仅白名单"

    仅允许来自美国、加拿大和英国的访问：

    ```yaml
    WHITELIST_COUNTRY: "US CA GB"
    ```

=== "仅黑名单"

    阻止来自特定国家/地区的访问，同时允许所有其他国家/地区：

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP"
    ```

=== "仅限欧盟访问"

    仅允许来自欧盟成员国的访问：

    ```yaml
    WHITELIST_COUNTRY: "@EU"
    ```

=== "分组 + 显式国家/地区"

    ```yaml
    WHITELIST_COUNTRY: "@SCHENGEN GB"
    ```

=== "高风险国家/地区被阻止"

    阻止来自通常与某些网络威胁相关的国家/地区的访问：

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP IR SY"
    ```

## CrowdSec

STREAM 支持 :x:

<figure markdown>
  ![概述](assets/img/crowdsec.svg){ align=center, width="600" }
</figure>

CrowdSec 插件将 BunkerWeb 与 CrowdSec 安全引擎集成，为抵御各种网络威胁提供额外的保护层。此插件充当 [CrowdSec](https://crowdsec.net/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) 拦截器，根据 CrowdSec API 的决策拒绝请求。

CrowdSec 是一种现代的开源安全引擎，它基于行为分析和社区的集体情报来检测和阻止恶意 IP 地址。您还可以配置[场景](https://docs.crowdsec.net/docs/concepts?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios)来根据可疑行为自动封禁 IP 地址，从而受益于一个众包的黑名单。

**工作原理：**

1.  CrowdSec 引擎会分析日志并检测您基础设施上的可疑活动。
2.  当检测到恶意活动时，CrowdSec 会创建一个决策来阻止违规的 IP 地址。
3.  BunkerWeb 作为拦截器，会向 CrowdSec 本地 API 查询有关传入请求的决策。
4.  如果客户端的 IP 地址有活动的阻止决策，BunkerWeb 会拒绝其访问受保护的服务。
5.  可选地，应用程序安全组件可以执行深度请求检查以增强安全性。

!!! success "主要优点"

      1. **社区驱动的安全：** 受益于整个 CrowdSec 用户社区共享的威胁情报。
      2. **行为分析：** 基于行为模式而不是签名来检测复杂的攻击。
      3. **轻量级集成：** 对您的 BunkerWeb 实例的性能影响最小。
      4. **多层次保护：** 结合边界防御（IP 阻止）和应用程序安全，实现深度保护。

### 前置条件

- CrowdSec 本地 API，BunkerWeb 可以访问（通常为运行在同一主机或同一 Docker 网络中的代理）。
- 访问 BunkerWeb 访问日志（默认路径 `/var/log/bunkerweb/access.log`），以便 CrowdSec 代理分析请求。
- 在 CrowdSec 主机上可使用 `cscli`，用于注册 BunkerWeb 的 bouncer 密钥。

### 集成流程

1. 准备 CrowdSec 代理，使其能够摄取 BunkerWeb 日志。
2. 配置 BunkerWeb，以便查询 CrowdSec 本地 API。
3. 通过 `/crowdsec/ping` API 或管理界面中的 CrowdSec 卡片验证连接。

以下各节将依次说明这些步骤。

### IP 调查与决策移除

在 Web 界面中打开 **附加页面 → CrowdSec**，查看各个已配置的连接、受影响的服务、本地 API 连通性和决策同步状态。CrowdSec 插件状态卡片以及报告和封禁页面中的 **调查 IP** 操作都会打开同一页面。调查链接会预先填入 IP 地址。当多个服务或实例使用 CrowdSec 时，请选择相应连接。

调查结果汇总当前 CrowdSec 决策、可用的 CrowdSec 告警、保留的 BunkerWeb 报告和 BunkerWeb 本地封禁。当前决策与报告中捕获的证据分开展示。新的 CrowdSec 报告会保留可用的决策 ID、来源、场景、目标、处置措施和到期时间，即使相关决策已到期或被移除。AppSec 拒绝与 AppSec 故障策略导致的拒绝使用不同的来源标识。历史证据遵循现有的报告保留设置；旧报告和已从缓存中逐出的可选元数据可能没有额外详情。告警查看功能仅展示有限的事件元数据，不暴露原始请求正文、Cookie 或认证标头。

本地报告和服务专属封禁仅限于所选连接的服务范围；BunkerWeb 全局封禁也会包含在结果中。如果无法再从实例已加载的配置中确定该范围，调查将停止，以免返回其他服务的证据。当本地 API 不可用但连接配置仍已加载时，保留的报告依然可以访问。

**CrowdSec 允许列表** 部分展示引擎的原生允许列表、条目、备注、到期时间，以及列表由本地还是 CrowdSec Console 管理。IP 调查会检查引擎当前的允许列表状态，并显示匹配原因。读取和检查允许列表需要下文所述的管理凭据。界面会区分检查不可用和 IP 不在允许列表中这两种情况。允许列表例外适用于整个 CrowdSec 引擎，不会移除 BunkerWeb 本地封禁。CrowdSec 1.8.0 通过 LAPI 提供读取和检查操作；修改原生允许列表则需要在其主机上使用 `cscli`，或通过独立的 Console 管理权限完成。

现有的 `CROWDSEC_API_KEY` 是 **bouncer 密钥**，支持读取决策，但不能移除决策或查看告警。要启用这些操作，请在相应的 CrowdSec 引擎上注册专用机器，并配置以下两个可选的多站点设置：

- `CROWDSEC_MANAGEMENT_LOGIN`：专用机器的登录名。
- `CROWDSEC_MANAGEMENT_PASSWORD`：该机器的密码。

按照 CrowdSec 的[本地 API 认证流程](https://doc.crowdsec.net/docs/local_api/authentication/)注册机器，并妥善保管凭据。任一设置为空时，管理功能均不可用。内置引擎和外部引擎使用相同配置：请求经由所选 BunkerWeb 实例发送，因此内置本地 API 可以继续仅监听 localhost。管理操作的 HTTPS 请求使用 BunkerWeb 的 TLS 信任配置验证服务器证书，与 AppSec 的验证设置相互独立；只有 `CROWDSEC_API_SSL_VERIFY=no` 会关闭该验证。

**移除 CrowdSec 决策** 与解除 BunkerWeb 封禁是不同的操作。在 Web 界面中移除决策需要具有写入权限的管理员、已配置的管理凭据，并确认所选决策；API 不能处于只读模式。移除针对地址范围的决策会影响整个范围。在共享引擎上移除决策也会影响使用该决策的其他 bouncer。移除前会再次核对所选 ID、范围、目标和处置措施；其他决策和本地封禁会被保留。

成功响应会确认决策已从本地 API 移除，并显示仍然匹配的决策。Bouncer 会在配置的流刷新或 live 模式缓存到期后获取变化；界面会将传播状态标记为待完成，而不会声称所有客户端都已获准访问。其他决策、本地封禁、新检测结果或 AppSec 规则仍可能阻止请求。移除结果会记录到日志中，同时包含已认证的操作者及所选连接和决策。

公共 API 提供相同的操作：

- `GET /crowdsec`：连接、同步状态和各实例的错误。
- `GET /crowdsec/{connection_id}/decisions`：按 `ip`、`origin` 或 `scenario` 筛选；使用 `offset` 和 `limit` 分页（上限为 200）。
- `GET /crowdsec/{connection_id}/ips/{ip}`：调查结果，最多包含 200 条决策、50 条告警和 50 份报告，并显示总数或上限，以及明确标记为不可用的部分。
- `GET /crowdsec/{connection_id}/alerts/{alert_id}`：已过滤敏感数据的告警详情。
- `GET /crowdsec/{connection_id}/allowlists`：原生允许列表，使用 `offset` 和 `limit` 分页；每个列表最多返回 200 个条目，同时显示完整的条目总数。
- `GET /crowdsec/{connection_id}/allowlists/check?ip={ip}`：当前是否匹配原生允许列表，以及匹配原因。
- `DELETE /crowdsec/{connection_id}/decisions/{decision_id}`：在 JSON 请求体中包含所选的 `scope`、`value` 和 `decision_type`。

请原样使用返回的连接 ID。它包含实例身份，因此不同实例上相同的 localhost URL 仍会被区分。API 管理员可以使用这些操作。委派的 API 用户需要在现有 `bans` 资源下获得独立的 `crowdsec_read` 或 `crowdsec_delete` 权限，权限范围为返回的连接 ID 或 `*`。使用 `GET /crowdsec` 列出连接需要将权限授予 `*`。普通的 `ban_delete` 权限不允许移除 CrowdSec 决策。无需进行数据库迁移。

运行时按目标保留各条独立决策，因此移除一条决策不会抹去同一 IP 或范围上的其他封禁。可选的报告元数据使用独立的 24 MiB (`CROWDSEC_METADATA_CACHE_SIZE=24m`) 缓存，不会逐出用于执行封禁的条目。流刷新使用 `/var/run/bunkerweb` 中的非阻塞进程锁，锁会一直保持到更新发布完成，并在 worker 退出时自动释放。

流模式最多保留两个快照槽位，仅在完整快照存储成功后切换。配置未变的 nginx 重载会保留当前快照并请求增量更新。快照缺失、决策配置改变、上次启动未完成，或距离上次成功同步超过 300 秒与 `CROWDSEC_UPDATE_FREQUENCY` 的 30 倍两者中的较大值时，会强制获取完整快照。每个缓存前缀每分钟最多记录一次同步错误，恢复后记录一次通知。决策缓存已满时，请增大 `CROWDSEC_CACHE_SIZE` 以容纳两个快照并重载 BunkerWeb。重载时调整决策内存区大小会创建空缓存并触发完整同步；仅调整元数据内存区大小会清空可选元数据。

从早期版本原地升级时，旧版本的有效记录保留原始 TTL，因此即使新的关闭超时更短，正在退出的旧工作进程仍可继续执行这些决策。分配快照前会清理过时的代际记录。除两个快照槽位外，还应为这些旧记录预留缓存空间；分配失败时保留原有防护，并报告同步错误。请按以下数据确定决策缓存大小，这些数据使用合成的互不相同的 IPv4 目标和一小时 TTL 测得：稳定状态（两个快照槽位）下约为每条决策 1.1 KiB，升级期间旧记录仍有效时约为每条决策 1.4 KiB，二者均已向上取整以留有余量。例如，100,000 条决策在稳定状态下约需 `120m`，升级期间约需 `150m`。按这些数据，默认值 `100m` 在稳定状态下可容纳约 90,000 条决策，升级期间约 70,000 条。IPv6 或网段等其他目标类型可能占用更多，因此请按列表规模设置 `CROWDSEC_CACHE_SIZE`，最好在升级前完成。

流请求被中断或失败后，下次轮询会强制获取完整快照。距离上次成功完整同步超过 3600 秒时，也会执行一次完整校准。初始化期间，本地 API 的直接查询结果按有效凭据和策略使用独立缓存。查询失败后，仅该策略暂停查询 `CROWDSEC_UPDATE_FREQUENCY`；故障期间未知 IP 会被放行。已知的封禁和验证码决策仍执行至各自到期。初始化查询结果和恢复的决策都不会覆盖更新的已发布快照。

流模式将每个完整快照和有变更的增量保存至 `/var/lib/bunkerweb/crowdsec-state-*.json`，记录各决策的绝对到期时间，并在 `crowdsec-binding-*.json` 中保存服务关联。这些文件不受调度器缓存推送影响，可在缓存区调整大小、策略变更（包括 API URL 或密钥轮换）、nginx 重载，以及保留文件系统的同一容器重启后继续使用。新快照发布前，继续使用旧的已发布快照或恢复的检查点执行决策。初始化时恢复检查点。工作进程共享检查点版本；版本过期的工作进程会先通过定时器重新读取文件，再用于故障期间的回退。文件写入也仅在定时器中进行。若检查点无法读取或已损坏（包括工作进程启动时或更新被中断之后），回退检查会拒绝请求，直到其重新可读或成功同步将其重写。变更立即保存，但写入期间发生崩溃（包括断电）可能导致检查点丢失。属于其他配置的检查点会被忽略；两种情况都会记录限频错误。使用全新文件系统重新创建容器时，初始决策为空；若 LAPI 不可用，未知 IP 仍会被放行。

### CrowdSec 封禁

默认情况下，BunkerWeb 会针对每个请求询问 CrowdSec。将 `CROWDSEC_BAN_REFRESH` 设置为一个时长（例如 `5m`），即可把 CrowdSec 的拦截转换为 **CrowdSec 封禁**：一种短期的 BunkerWeb 封禁，称为租约（lease），只要 CrowdSec 决策持续有效，它就会被续期。该 IP 之后的请求会在封禁检查处被拦下，先于其他插件，也先于对 CrowdSec 的查询。该封禁会显示在“封禁”页面，带有 **CrowdSec 租约**徽章和**调查**操作。默认值 `0` 保持原有行为，不创建任何封禁。

租约是一种普通的 BunkerWeb 封禁：其原因为 `crowdsec`，与其他封禁存放在同一张数据库表中，API 将其报告为 `kind: "crowdsec_lease"`。没有需要单独规划容量的存储，也没有架构变更。拦截请求的实例会创建租约，每分钟运行一次的 `sync-bans` 任务会将其学习到数据库中。租约在重启后不会被恢复到实例上：下一个被拦截的请求会重新创建它。

- **何时创建租约：** 仅当 BunkerWeb 自身因本地 API 的 `ban` 决策拦截了请求时才会创建，要求 `SECURITY_MODE` 为 `block`，且决策尚未过期。AppSec 拒绝、失败策略以及验证码或质询等其他处置，都不会创建租约。
- **持续多久：** 取 `CROWDSEC_BAN_REFRESH` 与最长的有效封禁决策的剩余时间中较短者，最少一秒。租约结束后，下一个请求会再次向 CrowdSec 检查，如果仍有决策适用，则创建新的租约。
- **显式封禁优先：** 租约绝不会替换由手动、Web UI、API、Bad behavior 或其他插件添加的有效封禁，并且这些类型的封禁会先于同一 IP 的租约被报告。
- **时效性：** 当决策直接在 CrowdSec 中被移除（通过 `cscli`、在 Console 中、通过列表刷新或通过 allowlist）时，该 IP 最迟在以下各项之和之后被放行：`CROWDSEC_BAN_REFRESH`、CrowdSec 缓存延迟（stream 模式为 `CROWDSEC_UPDATE_FREQUENCY`，live 模式为 `CROWDSEC_CACHE_EXPIRATION`），以及启用 Redis 时其他实例上本地副本最多 30 秒。在 stream 模式下，只要最近一次成功同步早于 `CROWDSEC_UPDATE_FREQUENCY` 的两倍，就不会创建新的租约。
- **排除的位置：** 服务上的任何 `CROWDSEC_EXCLUDE_LOCATION` 都会关闭该服务的 CrowdSec 封禁，因为封禁同样会拦截被排除的路径。CrowdSec 仍会在那里检查每个请求。当插件排除其自身的质询位置时，同样如此。
- **范围：** 在多站点模式下，租约仅适用于请求被拦截的那个服务；在单站点模式下，租约全局适用。默认服务器从不询问 CrowdSec，因此从不创建租约。
- **TLS 握手：** 在 `BANS_TLS_DROP_REASONS` 中列出 `crowdsec`，即可在 TLS 握手开始时关闭持有租约的 IP 的连接，而不是返回 403 页面（参见[在 TLS 握手阶段丢弃被封禁的连接](#bans-tls-drop)）。

**解除封禁与 CrowdSec。** 移除 CrowdSec 封禁时也会移除其背后的 CrowdSec 决策，否则该 IP 会在下一次检查时再次被封禁。Web UI、API 和 `bwcli unban` 遵循相同的流程：

- 它需要为每个包含所选决策的连接提供管理凭据（`CROWDSEC_MANAGEMENT_LOGIN` 和 `CROWDSEC_MANAGEMENT_PASSWORD`）。使用 API 时，除了 `ban_delete`，还需要在每个相关连接上拥有 `crowdsec_delete` 权限。
- 在移除任何 CrowdSec 决策之前，您必须确认决策列表（IP 或网段、类型、来源和场景）。`bwcli unban` 为此提供 `-confirm`：不带它时，该命令只打印列表，不会更改任何内容，无论是 CrowdSec 还是 BunkerWeb。该命令只能在能够访问数据库的主机上运行，通常是调度器主机。其他位置请使用 Web UI 或 API。
- 如果发现该拦截的连接已宕机或已消失，则拒绝解除封禁。租约会在 `CROWDSEC_BAN_REFRESH` 内自行过期。
- 首先删除决策。然后 BunkerWeb 请求每个为该 IP 提供服务的连接刷新它，从每个实例和 Redis 中移除租约，最后撤销数据库记录。如果某个决策无法移除，其余所选决策仍会被删除，但会跳过后续步骤并保留租约。结果会报告为部分完成，并列出已删除和失败的决策。在失败的决策被移除之前，该 IP 仍处于被拦截状态。重试是安全的：已经不存在的决策视为已移除。
- 如果在移除租约期间某个实例宕机，结果会报告为部分完成，但数据库记录会被撤销，并且在该实例恢复时，会通过租约标识符在该实例上重放这次移除。
- 如果在解除封禁期间租约被续期，或被显式封禁替换，则不会移除任何内容，结果会报告为已更改。请重试。
- 来自中央 API 或列表的决策（来源为 `CAPI` 和 `lists`）可能会在下次刷新时回来。如需永久例外，请创建 CrowdSec allowlist。
- 移除网段决策会影响整个网段。已为该网段内其他 IP 创建的租约会保留到其时长结束，最长为 `CROWDSEC_BAN_REFRESH`。
- 只会移除租约。同一 IP 上任何范围的显式封禁都是单独的一行：它会保留，并需单独解除。

**可接受的限制。**

- 租约是根据请求被拦截时的决策状态构建的，因此在同一秒内被移除的决策仍可能产生租约。它最长持续 `CROWDSEC_BAN_REFRESH`，且绝不会超过当时该决策剩余的时间。
- 当租约的标识数据（实例、连接、服务范围）存储后超过 1024 个字符时，不会创建租约，请求像以前一样被拒绝。随租约保存的详细信息仅限于前十条决策和 4096 个存储字符；会先丢弃可选的详细信息，绝不会丢弃标识数据。
- 没有 Redis 时，每个实例各自创建并保留自己的租约。“封禁”页面只显示一次由多个实例执行的租约，解除封禁会将其从每个实例中移除。
- “封禁”页面的统计磁贴统计存储在数据库中的封禁。存在时间不足一分钟的租约会先从实例显示在表格中，之后才会被计入统计。

### 第&nbsp;1&nbsp;步 – 准备 CrowdSec 摄取 BunkerWeb 日志

=== "Docker"
    **采集文件**

    您需要运行一个 CrowdSec 实例，并将其配置为解析 BunkerWeb 日志。请在采集文件中将 `type` 参数设置为专用的 `bunkerweb` 值（假设 BunkerWeb 日志按原样存储，没有附加数据）：

    ```yaml
    filenames:
      - /var/log/bunkerweb.log
    labels:
      type: bunkerweb
    ```

    如果在 CrowdSec 容器内仍然看不到该集合，请运行 `docker exec -it <crowdsec-container> cscli hub update`，然后重启该容器（`docker restart <crowdsec-container>`），以加载新的资源。请将 `<crowdsec-container>` 替换为 CrowdSec 容器的实际名称。

    **应用程序安全组件（*可选*）**

    CrowdSec 还提供了一个[应用程序安全组件](https://docs.crowdsec.net/docs/appsec/intro?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs)，可用于保护您的应用程序免受攻击。如果您想使用它，必须为 AppSec 组件创建另一个采集文件：

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
      type: appsec
    listen_addr: 0.0.0.0:7422
    source: appsec
    ```

    `appsec_configs`（复数）是一个列表并且是追加式的，因此额外的 AppSec 配置会扩展 `appsec-default` 而不是替换它。单数形式的 `appsec_config` 只接受一个名称，且不能与复数键同时使用——如果打算启用机器人检测，请使用复数形式。

    **Syslog**

    对于基于容器的集成，我们建议将 BunkerWeb 容器的日志重定向到 syslog 服务，以便 CrowdSec 可以轻松访问它们。这是一个 syslog-ng 的示例配置，它会将来自 BunkerWeb 的原始日志存储到本地的 `/var/log/bunkerweb.log` 文件中：

    ```syslog
    @version: 4.10

    source s_net {
        udp(
            ip("0.0.0.0")
        );
    };

    template t_imp {
        template("$MSG\n");
        template_escape(no);
    };

    destination d_file {
        file("/var/log/bunkerweb.log" template(t_imp) logrotate(enable(yes), size(100MB), rotations(7)));
    };

    log {
        source(s_net);
        destination(d_file);
    };
    ```

    **Docker Compose**

    这是您可以使用的 docker-compose 样板（不要忘记更新 bouncer 密钥）：

    ```yaml
    x-bw-env: &bw-env
      # 我们使用一个锚点来避免在两个服务中重复相同的设置
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # 确保设置正确的 IP 范围，以便调度器可以将配置发送到实例
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      API_URL: "http://bw-api:8888"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # 记得为数据库设置一个更强的密码

    services:
      bunkerweb:
        # 这是将用于在调度器中识别实例的名称
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # 用于 QUIC / HTTP3 支持
        environment:
          <<: *bw-env # 我们使用锚点来避免为所有服务重复相同的设置
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services
        logging:
          driver: syslog # 将日志发送到 syslog
          options:
            syslog-address: "udp://10.20.30.254:514" # syslog 服务的 IP 地址

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # 确保设置正确的实例名称
          SERVER_NAME: ""
          MULTISITE: "yes"
          USE_CROWDSEC: "yes"
          CROWDSEC_API: "http://crowdsec:8080" # 这是同一网络中 CrowdSec 容器 API 的地址
          CROWDSEC_APPSEC_URL: "http://crowdsec:7422" # 如果您不想使用 AppSec 组件，请注释掉此行
          CROWDSEC_API_KEY: "s3cr3tb0unc3rk3y" # 记得为 bouncer 设置一个更强的密钥
        volumes:
          - bw-storage:/data # 用于持久化缓存和备份等其他数据
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        environment:
          <<: *bw-env
        restart: "unless-stopped"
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
        # 我们设置了最大允许的数据包大小以避免大查询的问题
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # 记得为数据库设置一个更强的密码
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      crowdsec:
        image: crowdsecurity/crowdsec:v1.8.0 # 使用最新版本，但为了更好的稳定性和安全性，请始终固定版本
        volumes:
          - cs-data:/var/lib/crowdsec/data # 持久化 CrowdSec 数据
          - bw-logs:/var/log:ro # BunkerWeb 的日志，供 CrowdSec 解析
          - ./acquis.yaml:/etc/crowdsec/acquis.yaml # BunkerWeb 日志的采集文件
          - ./appsec.yaml:/etc/crowdsec/acquis.d/appsec.yaml # 如果您不想使用 AppSec 组件，请注释掉此行
        environment:
          BOUNCER_KEY_bunkerweb: "s3cr3tb0unc3rk3y" # 记得为 bouncer 设置一个更强的密钥
          COLLECTIONS: "bunkerity/bunkerweb crowdsecurity/appsec-virtual-patching crowdsecurity/appsec-generic-rules"
          #   COLLECTIONS: "bunkerity/bunkerweb" # 如果您不想使用 AppSec 组件，请改用此行
        networks:
          - bw-universe

      syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # 绑定到低端口
          - NET_BROADCAST  # 发送广播
          - NET_RAW  # 使用原始套接字
          - DAC_READ_SEARCH  # 绕过权限读取文件
          - DAC_OVERRIDE  # 覆盖文件权限
          - CHOWN  # 更改所有权
          - SYSLOG  # 写入系统日志
        volumes:
          - bw-logs:/var/log/bunkerweb # 用于存储日志的卷
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # syslog-ng 配置文件
        networks:
            bw-universe:
              ipv4_address: 10.20.30.254

    volumes:
      bw-data:
      bw-worker-storage:
      bw-jobs-broker-data:
      bw-storage:
      bw-logs:
      cs-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # 确保设置正确的 IP 范围，以便调度器可以将配置发送到实例
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Linux"

    您需要安装 CrowdSec 并将其配置为解析 BunkerWeb 日志。请按照[官方文档](https://doc.crowdsec.net/docs/getting_started/install_crowdsec?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios)进行操作。

    要使 CrowdSec 能够解析 BunkerWeb 日志，请将以下行添加到位于 `/etc/crowdsec/acquis.yaml` 的采集文件中：

    ```yaml
    filenames:
      - /var/log/bunkerweb/access.log
      - /var/log/bunkerweb/error.log
      - /var/log/bunkerweb/modsec_audit.log
    labels:
        type: bunkerweb
    ```

    更新 CrowdSec hub 并安装 BunkerWeb 集合：

    ```shell
    sudo cscli hub update
    sudo cscli collections install bunkerity/bunkerweb
    ```

    现在，使用 `cscli` 工具将您的自定义 bouncer 添加到 CrowdSec API：

    ```shell
    sudo cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6
    ```

    !!! warning "API 密钥"
        请保留 `cscli` 命令生成的密钥；稍后您将需要它。

    然后重启 CrowdSec 服务：

    ```shell
    sudo systemctl restart crowdsec
    ```

    **应用程序安全组件（*可选*）**

    如果您想使用 AppSec 组件，您必须为其创建一个位于 `/etc/crowdsec/acquis.d/appsec.yaml` 的另一个采集文件：

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
        type: appsec
    listen_addr: 127.0.0.1:7422
    source: appsec
    ```

    您还需要安装 AppSec 组件的集合：

    ```shell
    sudo cscli collections install crowdsecurity/appsec-virtual-patching
    sudo cscli collections install crowdsecurity/appsec-generic-rules
    ```

    最后，重启 CrowdSec 服务：

    ```shell
    sudo systemctl restart crowdsec
    ```

    **设置**

    通过将以下设置添加到您的 BunkerWeb 配置文件来配置插件：

    ```env
    USE_CROWDSEC=yes
    CROWDSEC_API=http://127.0.0.1:8080
    CROWDSEC_API_KEY=<The key provided by cscli>
    # 如果您不想使用 AppSec 组件，请注释掉
    CROWDSEC_APPSEC_URL=http://127.0.0.1:7422
    ```

    最后，重新加载 BunkerWeb 服务：

    ```shell
    sudo systemctl reload bunkerweb
    ```

=== "All-in-one"

    BunkerWeb All-In-One (AIO) Docker 镜像完全集成了 CrowdSec。当使用内部 CrowdSec 代理时，您无需为 BunkerWeb 日志设置单独的 CrowdSec 实例或手动配置文件。

    请参阅[一体化 (AIO) 镜像集成文档](integrations.md#crowdsec-integration)。

### 第&nbsp;2&nbsp;步 – 配置 BunkerWeb 参数

应用以下环境变量（或通过调度器设置的值），让 BunkerWeb 实例能够与 CrowdSec 本地 API 通信。至少需要设置 `USE_CROWDSEC`、`CROWDSEC_API` 和 `CROWDSEC_API_KEY`，并使用通过 `cscli bouncers add` 生成的有效密钥。

连接设置为 `multisite`：无前缀的值适用于所有服务，带服务器名前缀的值仅覆盖该服务。`CROWDSEC_CACHE_SIZE` 和 `CROWDSEC_METADATA_CACHE_SIZE` 为 `global`，请勿添加服务器名前缀。

| 设置                        | 默认值                 | 上下文    | 多个 | 描述                                                                                                  |
| --------------------------- | ---------------------- | --------- | ---- | ----------------------------------------------------------------------------------------------------- |
| `USE_CROWDSEC`              | `no`                   | multisite | 否   | **启用 CrowdSec：** 设置为 `yes` 以启用 CrowdSec 拦截器。                                             |
| `CROWDSEC_API`              | `http://crowdsec:8080` | multisite    | 否   | **CrowdSec API URL：** CrowdSec 本地 API 服务的地址。                                                 |
| `CROWDSEC_API_KEY`          |                        | multisite    | 否   | **CrowdSec API 密钥：** 用于向 CrowdSec API 进行身份验证的 API 密钥，使用 `cscli bouncers add` 获取。 |
| `CROWDSEC_API_SSL_VERIFY`           |                        | multisite | 否   | **CrowdSec API SSL 验证：** 当 `CROWDSEC_API` 为 `https` URL 时，验证 CrowdSec 本地 API 的 TLS 证书（`yes` 或 `no`）。留空则遵循 `CROWDSEC_APPSEC_SSL_VERIFY`。管理请求（`CROWDSEC_MANAGEMENT_LOGIN`）始终验证该证书，除非此项设为 `no`。证书必须由 BunkerWeb 信任的 CA 签发。                                                                                     |
| `CROWDSEC_API_TLS_AUTH`             | `no`                   | multisite | 否   | **TLS 客户端认证：** 使用 TLS 客户端证书（双向 TLS）而非 API 密钥向本地 API 认证。需要 `https` 的 `CROWDSEC_API` 以及下面的证书和密钥。AppSec 仍使用 API 密钥。                                                                                                                          |
| `CROWDSEC_API_TLS_CERT_PRIORITY`    | `file`                 | multisite | 否   | **客户端证书优先级：** 客户端证书和密钥的来源：`file`（路径）或 `data`（base64/PEM）。                                                                                                                                                                                                   |
| `CROWDSEC_API_TLS_CERT`             |                        | multisite | 否   | **客户端证书路径：** 提供给本地 API 的 PEM 客户端证书（优先级 `file`，scheduler 可读，由其缓存并分发）。                                                                                                                                                                                 |
| `CROWDSEC_API_TLS_CERT_DATA`        |                        | multisite | 否   | **客户端证书数据：** base64 或明文 PEM 格式的客户端证书（优先级 `data`）。                                                                                                                                                                                                               |
| `CROWDSEC_API_TLS_KEY`              |                        | multisite | 否   | **客户端密钥路径：** 与证书匹配的 PEM 私钥（优先级 `file`，scheduler 可读）。密钥不得加密。                                                                                                                                                                                              |
| `CROWDSEC_API_TLS_KEY_DATA`         |                        | multisite | 否   | **客户端密钥数据：** base64 或明文 PEM 格式的客户端私钥（优先级 `data`）。                                                                                                                                                                                                               |
| `CROWDSEC_MODE`             | `live`                 | multisite    | 否   | **操作模式：** `live`（为每个请求查询 API）或 `stream`（定期缓存所有决策）。                          |
| `CROWDSEC_ENABLE_INTERNAL`  | `no`                   | multisite    | 否   | **内部流量：** 设置为 `yes` 以根据 CrowdSec 决策检查内部流量。                                        |
| `CROWDSEC_REQUEST_TIMEOUT`  | `1s`                   | multisite | 否   | **请求超时：** 在实时模式下向 CrowdSec 本地 API 发出 HTTP 请求的超时时间（以毫秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。 |
| `CROWDSEC_STREAM_REQUEST_TIMEOUT`   | `15s`                  | multisite | 否   | **Stream 请求超时：** stream 模式下从本地 API 拉取决策的请求超时时间。支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。                                                                                                                                                  |
| `CROWDSEC_EXCLUDE_LOCATION` |                        | multisite    | 否   | **排除的位置：** 从 CrowdSec 检查中排除的位置（URI）列表，以逗号分隔。                                |
| `CROWDSEC_SCENARIOS_CONTAINING`     |                        | multisite | 否   | **包含的场景：** 仅执行场景包含以下任一逗号分隔子串的决策（例如 `http-,wordpress`）。由本地 API 完成匹配。留空则执行所有决策。                                                                                                                                                           |
| `CROWDSEC_SCENARIOS_NOT_CONTAINING` |                        | multisite | 否   | **不包含的场景：** 忽略场景包含以下任一逗号分隔子串的决策（例如 `ssh-bf`）。留空则不忽略任何决策。                                                                                                                                                                                       |
| `CROWDSEC_CACHE_SIZE`          | `100m`                 | global    | 否   | **决策缓存大小：** 所有服务共享的内存；流模式需要两个快照。使用正整数兆字节（`m`/`M`），最小 `1m`。调整大小会清空缓存区；已知决策从磁盘恢复并执行至完成校准。未知 IP 查询 LAPI，故障时放行未知 IP。                                                                                      |
| `CROWDSEC_METADATA_CACHE_SIZE` | `24m`                  | global    | 否   | **元数据缓存大小：** 所有服务的可选报告元数据使用的独立共享内存。使用正整数兆字节（`m`/`M`），最小值为 `1m`；重载时调整大小会清空此内存区。                                                                                                                                              |
| `CROWDSEC_CACHE_EXPIRATION` | `1s`                   | multisite | 否   | **缓存过期时间：** 在实时模式下，IP 决策的缓存过期时间（以秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `CROWDSEC_UPDATE_FREQUENCY` | `10s`                  | multisite | 否   | **更新频率：** 在流模式下，从 CrowdSec API 拉取新的/过期的决策的频率（以秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `CROWDSEC_BAN_REFRESH` | `0`                    | multisite | 否   | **CrowdSec 封禁续期：** 将 CrowdSec 的拦截转为短期 BunkerWeb 封禁，并在 CrowdSec 决策持续期间续期。该值是再次询问 CrowdSec 之前封禁最长持续的时间。0 表示禁用。设置了 `CROWDSEC_EXCLUDE_LOCATION` 的服务不会获得 CrowdSec 封禁。支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `CROWDSEC_USAGE_METRICS`            | `yes`                  | multisite | 否   | **使用指标：** 每 15 分钟向 CrowdSec API 发送使用指标（已检查和已拦截的请求、活动决策、bouncer 版本和操作系统），使其显示在 `cscli metrics` 中。设为 `no` 则不发送任何内容。                                                                                                             |

!!! info "`CROWDSEC_EXCLUDE_LOCATION` 的匹配方式"
    每个以逗号分隔的条目都会排除该 URI **及其下的所有内容**：`/health` 会跳过 `/health` 和 `/health/live`，但不会跳过 `/healthcheck`——路径其余部分之前始终需要一个分隔符。排除是彻底的：被排除的请求既不会到达 Local API，也不会到达 AppSec 组件，因此不要排除仍希望被检查的路径。尤其不要排除 `/crowdsec-internal`：机器人检测从该路径提供其质询资源，排除它会静默地禁用质询。

#### 应用程序安全组件设置

| 设置                              | 默认值        | 上下文 | 多个 | 描述                                                                              |
| --------------------------------- | ------------- | ------ | ---- | --------------------------------------------------------------------------------- |
| `CROWDSEC_APPSEC_URL`             |               | multisite | 否   | **AppSec URL：** CrowdSec 应用程序安全组件的 URL。留空以禁用 AppSec。             |
| `CROWDSEC_APPSEC_FAILURE_ACTION`  | `passthrough` | multisite | 否   | **失败操作：** 当 AppSec 返回错误时要采取的操作。可以是 `passthrough` 或 `deny`。 |
| `CROWDSEC_APPSEC_CONNECT_TIMEOUT` | `100ms`       | multisite | 否   | **连接超时：** 连接到 AppSec 组件的超时时间（以毫秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。 |
| `CROWDSEC_APPSEC_SEND_TIMEOUT`    | `100ms`       | multisite | 否   | **发送超时：** 向 AppSec 组件发送数据的超时时间（以毫秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。 |
| `CROWDSEC_APPSEC_PROCESS_TIMEOUT` | `500ms`       | multisite | 否   | **处理超时：** 在 AppSec 组件中处理请求的超时时间（以毫秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。 |
| `CROWDSEC_ALWAYS_SEND_TO_APPSEC`  | `no`          | multisite | 否   | **始终发送：** 设置为 `yes` 以始终将请求发送到 AppSec，即使存在 IP 级别的决策。   |
| `CROWDSEC_APPSEC_DROP_UNREADABLE_BODY` | `no`          | multisite | 否   | **丢弃无法读取的请求体：** 设置为 `yes` 时，拒绝请求体无法读取的请求（gRPC，或在 lua-nginx-module 0.10.26 上不带 `Content-Length` 的 HTTP/2+），而不是不带请求体发送给 AppSec。 |
| `CROWDSEC_APPSEC_SSL_VERIFY`      | `no`          | multisite | 否   | **SSL 验证：** 设置为 `yes` 以验证 AppSec 组件的 SSL 证书。                       |

!!! info "关于操作模式"
    - **实时模式**会为每个传入的请求查询 CrowdSec API，提供实时的保护，但会增加延迟。
    - **流模式**先下载初始快照，再轮询新增和删除的决策以更新本地缓存，从而减少延迟，但应用新决策会略有延迟。

#### 双向 TLS 与决策过滤

- **到本地 API 的 TLS：** `CROWDSEC_API_SSL_VERIFY` 会依据 BunkerWeb 信任的 CA 验证 `https` 的 `CROWDSEC_API` 的证书。默认留空，此时遵循 `CROWDSEC_APPSEC_SSL_VERIFY`（默认 `no`）。管理请求（`CROWDSEC_MANAGEMENT_LOGIN`）始终验证该证书，除非此项设为 `no`。设置为 `yes` 或 `no` 则仅对本地 API 生效；`no` 适用于使用自签名证书的本地 API。
- **客户端证书：** 设置 `CROWDSEC_API_TLS_AUTH=yes` 后，bouncer 向本地 API 出示客户端证书而不是 API 密钥。以 scheduler 可读的文件（`CROWDSEC_API_TLS_CERT`、`CROWDSEC_API_TLS_KEY`）或 base64/PEM 数据（`CROWDSEC_API_TLS_CERT_DATA`、`CROWDSEC_API_TLS_KEY_DATA`）提供证书及未加密的密钥；`CROWDSEC_API_TLS_CERT_PRIORITY` 选择使用哪一组。scheduler 会检查两者是否匹配，并为各实例缓存。若证书对缺失或无效，会记录错误，该服务对本地 API 的请求会像本地 API 不可达时一样失败，而 AppSec 仍会继续检查：绝不会回退到 API 密钥。修改任一 CrowdSec 设置会重新生成缓存副本。AppSec 组件仍使用 API 密钥。
- **场景过滤：** `CROWDSEC_SCENARIOS_CONTAINING` 和 `CROWDSEC_SCENARIOS_NOT_CONTAINING` 将 bouncer 拉取（stream 模式）或查询（live 模式）的决策限制为场景包含或不包含任一逗号分隔子串的决策。两者默认为空：执行所有决策。Local API 按密钥和地址只保留一个 stream 位置：共用密钥但过滤器不同的服务在每次同步时都会下载全部决策。请为每组过滤器分配独立的 `CROWDSEC_API_KEY`，以保持增量同步。

#### 按服务的端点

由于这些端点都是 `multisite` 的，同一实例上的不同服务可以使用不同的 CrowdSec 组件，或者只使用其中一部分。这两项功能是相互独立的：

- 当设置了 `CROWDSEC_API` 时，**决策查询**处于启用状态。将其设置为空字符串可让某个服务完全跳过 Local API。
- 当设置了 `CROWDSEC_APPSEC_URL` 时，**AppSec 检测**处于启用状态。将其设置为空字符串可让某个服务跳过深度请求检测。

如果某服务的 `USE_CROWDSEC` 为 `yes`，但两个 URL 都为空，则该服务不会做任何检查，并且实例会记录日志说明两个端点均未定义。

!!! warning "每个实例只有一个决策缓存"
    缓存的决策存放在整个实例共用的单一共享内存区域中，按其来源的 Local API 建立索引。指向同一个 `CROWDSEC_API` 的服务会复用彼此缓存的决策，这也是查询能保持低成本的原因。指向不同 Local API 的服务永远不会看到彼此的决策。该内存区域的大小是按实例设置的，因此拥有多个不同 Local API 且决策列表较大的集群会共用同一份预算。

!!! info "每个 Local API 各自的 bouncer 密钥"
    `CROWDSEC_API_KEY` 会像其他任何设置一样按服务解析。当各服务指向不同的 Local API 时，请为每个服务提供在其对应 CrowdSec 主机上通过 `cscli bouncers add` 注册的密钥，否则查询会因未通过身份验证而被拒绝。

### 机器人检测（CrowdSec 1.8+）

CrowdSec 1.8 为 AppSec 组件加入了机器人检测。AppSec 组件不再直接封禁可疑客户端，而是可以返回一个**质询**：一个自包含的页面，对浏览器进行指纹识别并要求其完成工作量证明，随后由 CrowdSec 端对结果评分。BunkerWeb 会原样提供该页面——状态码、响应头、Cookie 均与 CrowdSec 生成的完全一致，且仍位于原始 URI 上——并且绝不会把该请求转发给您的应用。未通过的客户端仍由 BunkerWeb 自己的封禁页面拒绝，因此封禁体验没有任何变化。

机器人检测**默认未启用**：只要引擎发出质询，bouncer 就会转发它；但只有在您安装该集合并加载其配置之后，引擎才会发出质询。

**在独立的 CrowdSec 引擎上启用**

```shell
cscli collections install crowdsecurity/appsec-bot-challenge
```

然后把它安装的配置与 `appsec-default` 一起加入 AppSec 采集文件：

```yaml
appsec_configs:
  - crowdsecurity/appsec-default
  - crowdsecurity/appsec-bot-*
labels:
  type: appsec
listen_addr: 0.0.0.0:7422
source: appsec
```

重启 CrowdSec，然后用 `cscli alerts list --kind bot-detection` 确认拒绝记录。

三个现成的捆绑包决定拒绝阈值：`crowdsecurity/appsec-bot-challenge` 在评分达到 75 时拒绝，`crowdsecurity/appsec-bot-challenge-strict` 为 45，`crowdsecurity/appsec-bot-challenge-permissive` 为 100。请只安装您需要的那个——它们是可选项，而不是叠加层。

**在 All-In-One 镜像上启用**

在容器上设置 `CROWDSEC_EXTRA_COLLECTIONS` 并重启；入口脚本会安装该集合，并替您把它的配置加入 AppSec 采集文件：

```shell
docker run -d --name bunkerweb-aio \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_APPSEC_URL=http://127.0.0.1:7422 \
  -e CROWDSEC_EXTRA_COLLECTIONS="crowdsecurity/appsec-bot-challenge" \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

首次启用机器人检测时，入口脚本还会为挑战运行时生成稳定的 `master_secret`，并保存到 `/var/lib/bunkerweb`（与一体化镜像的其他持久状态使用同一卷）。否则 CrowdSec 每次重启都会生成新密钥，使所有未完成的挑战 Cookie 失效。请为 `/data` 挂载持久卷，让此密钥及实例身份在重建后保留。

!!! warning "被质询的客户端需要 JavaScript 和 Cookie"
    质询页面会运行脚本并把结果保存在 Cookie 中。任何两者皆无的正常客户端——API 调用方、监控探针、订阅源阅读器、大多数命令行工具——都无法完成质询，并会被反复质询。请**在 CrowdSec 一侧**排除或放行它们（该捆绑包自带针对搜索引擎、监控、订阅源、静态文件和 API 路径的排除配置），而不要使用 `CROWDSEC_EXCLUDE_LOCATION`——它会关闭该路径上的所有 CrowdSec 检查，而不仅仅是质询。

!!! warning "CrowdSec 主机需要可执行内存映射"
    质询由一个 WebAssembly 运行时在服务端进行混淆，而 CrowdSec 只以编译器模式运行它——没有解释器回退。因此**运行 CrowdSec 的主机**在 amd64 上需要 SSE4.1（arm64 无此要求），并且内核必须允许把可写映射转为可执行。在启用 W^X 加固的主机上，或在严格的 seccomp、SELinux 策略下，CrowdSec 会在启动时记录 `failed to create wasm runtime in compiler mode` 或 `the kernel likely denied an executable memory mapping`，机器人检测将保持关闭。这是对引擎所在主机的要求，而不是对访问者浏览器的要求。

!!! tip "保留质询页面的 Content-Security-Policy"
    CrowdSec 始终会为质询页面附加一个 Content-Security-Policy，页面运行时需要它。BunkerWeb 会保留它，因为 `Content-Security-Policy` 在 `KEEP_UPSTREAM_HEADERS` 的默认值中。有两个设置会绕过该列表并破坏质询：用 `CUSTOM_HEADER` 自行设置 `Content-Security-Policy`，以及把它列入 `REMOVE_HEADERS`。若使用其中任何一个，实例会在启动时记录一条指明该设置的警告。

**在「报告」页面读取 CrowdSec 的裁决**

每一次 CrowdSec 处置都会记录为一条报告，报告现在会说明裁决内容，而不再只写 `crowdsec`。**报告**页面会把它显示为一句话 —— *CrowdSec AppSec: bot-detection challenge*、*CrowdSec LAPI: request blocked (scenario: crowdsecurity/http-probing)* —— 报告详情则在下方保留原始字段：`source`（`appsec` 或 `lapi`）、`action`（`ban`、`captcha` 或 `challenge`）、`http_status`（处置所*声明*的状态码，未必就是实际下发的：LAPI 封禁不带该字段，而 AppSec 封禁声明 403，BunkerWeb 却以 `DENY_HTTP_STATUS` 应答），以及决策来自本地 API 时的 `scenario`、`origin` 和 `duration`。

已下发的质询返回的是 200 而不是拦截状态码，而报告过滤器保留的是 4xx、`detect` 和 stream 行 —— 只看状态码的话，该质询会被丢弃。现在过滤器改为按**原因**保留 CrowdSec 的处置，无论以什么状态结束，因此质询会被显示。在 `SECURITY_MODE=detect` 下不会下发任何内容，裁决会说明*本应*执行的处置，否则它是不可见的 —— bouncer 自身的告警行只在产生响应的分支上触发。

!!! info "只有新鲜决策才带场景"
    本地 API 的决策只在实时查询时携带场景。处置一旦进入缓存，缓存只保存处置本身，因此同一客户端的后续请求只会报告动作而没有场景。AppSec 裁决从不携带场景：它根本不来自某个决策。

### 验证码处置（由 BunkerWeb 的 antibot 渲染）

CrowdSec 的 `captcha` 决策意思是*证明你是人类*，而不是*走开*。BunkerWeb 用**自己的 antibot 挑战**来回应它，而不是 CrowdSec 的验证码页面：站点提供的所有挑战外观统一，无需管理第二套验证码密钥，而且 CrowdSec 不提供的方式 —— `javascript`、`cookie`、`mcaptcha`、`capjs` —— 也可用于 CrowdSec 决策。

| 参数                        | 默认值    | 上下文    | 多个 | 描述                                                                                            |
| --------------------------- | --------- | --------- | ---- | ------------------------------------------------------------------------------------------------- |
| `CROWDSEC_CAPTCHA_PROVIDER` | `captcha` | multisite | 否   | **验证码挑战：** 当 CrowdSec 要求验证码时显示哪种 antibot 挑战。设为 `no` 可忽略验证码决策。      |

它接受与 `USE_ANTIBOT` 相同的取值：`cookie`、`javascript`、`captcha`、`recaptcha`、`hcaptcha`、`turnstile`、`mcaptcha`、`capjs`。第三方方式从 antibot 自身的 `ANTIBOT_*` 设置中读取密钥，无需重复配置。

!!! warning "服务上必须启用 antibot"
    只有 `USE_ANTIBOT` 设为 `no` 以外的值（或存在 workflow 挑战规则）的服务才有挑战页面。在没有它的服务上，`captcha` 决策会被**封禁**而不是挑战，实例会记录一行同时点名这两个设置的日志。`USE_ANTIBOT: "cookie"` 是最省事的开启方式：普通访客一个来回即可通过，而被 CrowdSec 标记的客户端会看到 `CROWDSEC_CAPTCHA_PROVIDER` 指定的挑战。

!!! warning "升级后行为会改变"
    此前 BunkerWeb 只对 `ban` 决策作出反应，因此本地 API 的 `captcha` 决策从未被拉取，也毫无效果。现在它会被拉取、缓存并生效，渲染上述挑战。若要保留原有行为，请设置 `CROWDSEC_CAPTCHA_PROVIDER: "no"`：验证码决策将与以前完全一样被忽略。请注意，放宽后的过滤器是 `BOUNCING_ON_TYPE=all`，而不是 `ban`+`captcha` 的组合 —— bouncer 只接受一个值 —— 因此您的 CrowdSec 配置文件发出的**任何其他**类型的决策现在也会生效，并且由于 bouncer 无法识别，会按封禁处理。而且，**只有共享同一个 CrowdSec 本地 API 的每个服务都设置它**，退出选项才能完全恢复原有行为：决策缓存按本地 API 分区，而不是按服务分区（`cache_partition.lua`），因此保持默认值的同级服务会缓存该验证码决策，而选择退出的服务读回它并据此封禁。

!!! tip "`cookie` 在这里证明不了什么"
    `cookie` 方式会自行解开，不会向访客提出任何要求。作为 `USE_ANTIBOT` 的取值它便宜又合理，但作为 `CROWDSEC_CAPTCHA_PROVIDER`，它要付出两次重定向，并对一个意为*证明你是人类*的决策授予整个会话有效的通行证。请优先选择 `captcha`、`javascript` 或 `capjs`。

!!! info "CrowdSec 永远不会知道验证码已被解开"
    挑战是对 BunkerWeb 解开的，而不是对引擎，因此 `cscli metrics` 不会统计验证码，`CAPTCHA_EXPIRATION` 不适用，同一本地 API 上的其他 bouncer 仍会挑战同一客户端。保存答案的是访客的 BunkerWeb 会话：一旦解开，该浏览器在其会话有效期内不会再被挑战 —— 即使期间同一地址出现了**新的**验证码决策也是如此。任何没有该会话的客户端（另一个浏览器、另一台设备、清空过的 Cookie 存储）都会被正常挑战。

### 将裁决交给安全工作流

CrowdSec 的裁决可以由你自己的**安全工作流**来回应，而不是由 CrowdSec 自己的处置动作决定：带有*CrowdSec 裁决*条件的规则可以按你的方式对被标记的请求发起挑战、重定向或拦截。

| 设置                          | 默认值 | 上下文    | 多个 | 描述                                                                     |
| ----------------------------- | ------ | --------- | ---- | ------------------------------------------------------------------------ |
| `CROWDSEC_DEFER_TO_WORKFLOWS` | `no`   | multisite | 否   | **让安全工作流决定：** 把裁决交给附加到该服务的工作流，而不是在此处直接应用。 |

该条件读取两个事实：裁决的**来源**（`appsec` 或 `lapi`）以及 CrowdSec 要求的**处置**（`ban` 或 `captcha`；`challenge` 由 CrowdSec 在工作流运行之前自行响应，因此不提供该取值）。CrowdSec 未曾判断过的请求会让该条件处于未决状态，因此永远不会匹配；CrowdSec 判断过且没有异议的请求则使其为假。

!!! warning "默认不会放开任何东西"
    使用默认值 `no` 时，CrowdSec 仍像以前一样自行应用裁决。设为 `yes` 时，只要没有工作流规则匹配，裁决就会被原样应用；若该服务根本没有附加任何工作流，实例会记录一行同时指出这两个设置的日志。

!!! info "裁决等待期间仍有三种响应来自 BunkerWeb"
    CORS 预检（`204`）、`/robots.txt` 和 `/security.txt` 由 BunkerWeb 在工作流之前生成，因此被标记的客户端仍可能收到这三种响应。它们都不会到达你的应用，而所有会到达应用的请求都会先经过工作流阶梯。

### 示例配置

=== "基本配置"

    这是一个当 CrowdSec 在同一台主机上运行时的一个简单配置：

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "live"
    ```

=== "带有 AppSec 的高级配置"

    一个更全面的配置，包括应用程序安全组件：

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "stream"
    CROWDSEC_UPDATE_FREQUENCY: "30"
    CROWDSEC_EXCLUDE_LOCATION: "/health,/metrics"

    # AppSec 配置
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_APPSEC_FAILURE_ACTION: "deny"
    CROWDSEC_ALWAYS_SEND_TO_APPSEC: "yes"
    CROWDSEC_APPSEC_SSL_VERIFY: "yes"
    ```

=== "按服务配置"

    每个公开服务都启用 AppSec，只有部分服务启用决策查询，还有一个服务完全不检查。无前缀的值是整个集群共用的基线，每个服务只覆盖与基线不同的部分：

    ```yaml
    MULTISITE: "yes"
    SERVER_NAME: "app1.example.com app2.example.com intranet.example.com"

    # 每个服务的基线
    USE_CROWDSEC: "yes"
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_API: "" # 除非某服务自行要求，否则不进行决策查询
    CROWDSEC_API_KEY: ""

    # app1 在 AppSec 之外额外启用 Local API 决策查询
    app1.example.com_CROWDSEC_API: "http://crowdsec:8080"
    app1.example.com_CROWDSEC_API_KEY: "your-api-key-here"

    # app2 只保留 AppSec，沿用空的 CROWDSEC_API 基线

    # intranet 完全不检查
    intranet.example.com_USE_CROWDSEC: "no"
    ```

    某个服务也可以完全指向另一个 CrowdSec 主机，并使用它自己的 bouncer 密钥：

    ```yaml
    app2.example.com_CROWDSEC_API: "http://crowdsec-dmz:8080"
    app2.example.com_CROWDSEC_API_KEY: "dmz-bouncer-key"
    app2.example.com_CROWDSEC_APPSEC_URL: "http://crowdsec-dmz:7422"
    ```

### 第&nbsp;3&nbsp;步 – 验证集成

- 在调度器日志中查找 `CrowdSec configuration successfully generated` 和 `CrowdSec bouncer denied request` 条目，以确认插件处于活动状态。
- 在 CrowdSec 端监控 `cscli metrics show` 或 CrowdSec Console，确保 BunkerWeb 的决策按预期显示。
- 在 BunkerWeb UI 中打开 CrowdSec 插件页面查看集成状态。

## Custom Pages <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


如需更详细的指南，请参阅[高级用法](advanced.md#custom-pages-pro)文档。

STREAM 支持 :x:

Tweak BunkerWeb error/antibot/default/maintenance pages with custom HTML.

| 参数                             | 默认值 | 上下文    | 可重复 | 描述                                                                                                               |
| -------------------------------- | ------ | --------- | ------ | ------------------------------------------------------------------------------------------------------------------ |
| `CUSTOM_MAINTENANCE_PAGE`        |        | multisite | 否     | Full path of the custom Maintenance plugin page (must be readable by the scheduler) (Can be a lua template).       |
| `CUSTOM_ERROR_PAGE`              |        | multisite | 否     | Full path of the custom error page (must be readable by the scheduler) (Can be a lua template).                    |
| `CUSTOM_DEFAULT_SERVER_PAGE`     |        | global    | 否     | Full path of the custom default server page (must be readable by the scheduler) (Can be a lua template).           |
| `CUSTOM_ANTIBOT_CAPTCHA_PAGE`    |        | multisite | 否     | Full path of the custom antibot captcha page (must be readable by the scheduler) (Can be a lua template).          |
| `CUSTOM_ANTIBOT_JAVASCRIPT_PAGE` |        | multisite | 否     | Full path of the custom antibot javascript check page (must be readable by the scheduler) (Can be a lua template). |
| `CUSTOM_ANTIBOT_RECAPTCHA_PAGE`  |        | multisite | 否     | Full path of the custom antibot recaptcha page (must be readable by the scheduler) (Can be a lua template).        |
| `CUSTOM_ANTIBOT_HCAPTCHA_PAGE`   |        | multisite | 否     | Full path of the custom antibot hcaptcha page (must be readable by the scheduler) (Can be a lua template).         |
| `CUSTOM_ANTIBOT_TURNSTILE_PAGE`  |        | multisite | 否     | Full path of the custom antibot turnstile page (must be readable by the scheduler) (Can be a lua template).        |
| `CUSTOM_ANTIBOT_MCAPTCHA_PAGE`   |        | multisite | 否     | Full path of the custom antibot mcaptcha page (must be readable by the scheduler) (Can be a lua template).         |
| `CUSTOM_ANTIBOT_CAPJS_PAGE`      |        | multisite | 否     | Full path of the custom antibot Cap.js page (must be readable by the scheduler) (Can be a lua template).           |

## Custom SSL certificate

STREAM 支持 :white_check_mark:

自定义 SSL 证书插件允许您在 BunkerWeb 中使用您自己的 SSL/TLS 证书，而不是自动生成的证书。如果您拥有来自受信任的证书颁发机构 (CA) 的现有证书、需要使用具有特定配置的证书，或者希望在整个基础设施中保持一致的证书管理，此功能特别有用。

**工作原理：**

1.  您通过指定文件路径或以 base64 编码或纯文本 PEM 格式提供数据的方式，向 BunkerWeb 提供您的证书和私钥文件。
2.  BunkerWeb 会验证您的证书和密钥，以确保它们的格式正确且可用。
3.  建立安全连接时，BunkerWeb 会提供您的自定义证书，而不是自动生成的证书。
4.  BunkerWeb 会自动监控您的证书的有效性，并在其即将到期时显示警告。
5.  您可以完全控制证书管理，允许您使用来自您偏好的任何颁发机构的证书。

!!! info "自动证书监控"
    当您通过将 `USE_CUSTOM_SSL` 设置为 `yes` 来启用自定义 SSL/TLS 时，BunkerWeb 会自动监控 `CUSTOM_SSL_CERT` 中指定的自定义证书。它会每天检查更改，并将任何修改发送到你的实例，实例会[在不重新加载 NGINX 的情况下应用](concepts.md#applying-a-change)，确保始终使用最新的证书。

### 如何使用

请按照以下步骤配置和使用自定义 SSL 证书功能：

1.  **启用该功能：** 将 `USE_CUSTOM_SSL` 设置为 `yes` 以启用自定义证书支持。
2.  **选择一种方法：** 决定是通过文件路径还是以 base64 编码/纯文本数据提供证书，并使用 `CUSTOM_SSL_CERT_PRIORITY` 设置优先级。
3.  **提供证书文件：** 如果使用文件路径，请指定您的证书和私钥文件的位置。
4.  **或者提供证书数据：** 如果使用数据，请以 base64 编码的字符串或纯文本 PEM 格式提供您的证书和密钥。
5.  **让 BunkerWeb 处理其余部分：** 配置完成后，BunkerWeb 会自动将您的自定义证书用于所有 HTTPS 连接。

!!! tip "流模式配置"
    对于流模式，您必须配置 `LISTEN_STREAM_PORT_SSL` 设置以指定 SSL/TLS 监听端口。此步骤对于在流模式下正常运行至关重要。

### 配置设置

| 设置                       | 默认值 | 上下文    | 多个 | 描述                                                                                        |
| -------------------------- | ------ | --------- | ---- | ------------------------------------------------------------------------------------------- |
| `USE_CUSTOM_SSL`           | `no`   | multisite | 否   | **启用自定义 SSL：** 设置为 `yes` 以使用您自己的证书而不是自动生成的证书。                  |
| `CUSTOM_SSL_CERT_PRIORITY` | `file` | multisite | 否   | **证书优先级：** 选择优先使用文件路径中的证书还是 base64 数据中的证书（`file` 或 `data`）。 |
| `CUSTOM_SSL_CERT`          |        | multisite | 否   | **证书路径：** 您的 SSL 证书或证书捆绑包文件的完整路径。                                    |
| `CUSTOM_SSL_KEY`           |        | multisite | 否   | **私钥路径：** 您的 SSL 私钥文件的完整路径。                                                |
| `CUSTOM_SSL_CERT_DATA`     |        | multisite | 否   | **证书数据：** 以 base64 格式编码或以纯文本 PEM 格式表示的您的证书。                        |
| `CUSTOM_SSL_KEY_DATA`      |        | multisite | 否   | **私钥数据：** 以 base64 格式编码或以纯文本 PEM 格式表示的您的私钥。                        |

### 默认服务器证书

**默认服务器**是响应不匹配任何已配置服务的请求的 block：未知的 SNI、连接到裸 IP 地址、没有服务处理的 `Host`。它唯一能展示的证书曾是 BunkerWeb 启动时生成的内部自签名证书——这就是为什么浏览器访问实例上一个未知主机名时会看到名称不匹配的警告。

这四个全局设置替代了它。留空则保留内部证书。它的其他设置——TLS、响应头、错误页面——在保留的 `default-server` 服务上编辑，参见[配置 Default Server](#miscellaneous)。

| 设置                            | 默认值 | 上下文 | 多个 | 描述                                                                                                                       |
| ------------------------------ | ------- | ------- | -------- | --------------------------------------------------------------------------------------------------------------------------------- |
| `DEFAULT_SERVER_SSL_CERT`      |         | global  | 否       | **默认服务器证书路径：** 用于响应不匹配任何已配置服务的请求所使用的证书或证书链的完整路径。仅在存在默认服务器 block 的地方生效：多站点模式（`MULTISITE=yes`），或单站点下的 `DISABLE_DEFAULT_SERVER=yes`。 |
| `DEFAULT_SERVER_SSL_KEY`       |         | global  | 否       | **默认服务器密钥路径：** 对应私钥的完整路径。                                                              |
| `DEFAULT_SERVER_SSL_CERT_DATA` |         | global  | 否       | **默认服务器证书数据：** 与上面相同的证书，以 base64 或纯文本 PEM 格式提供。仅在路径设置为空时使用。仅在存在默认服务器 block 的地方生效：多站点模式（`MULTISITE=yes`），或单站点下的 `DISABLE_DEFAULT_SERVER=yes`。 |
| `DEFAULT_SERVER_SSL_KEY_DATA`  |         | global  | 否       | **默认服务器密钥数据：** 与上面相同的私钥，以 base64 或纯文本 PEM 格式提供。仅在路径设置为空时使用。          |

该覆盖设置是**最后**才被查询的，且只在默认服务器内部生效：任何自己解析出证书的服务——通过证书清单、`USE_CUSTOM_SSL`、Let's Encrypt 或自签名提供方——始终保留自己的证书。

!!! warning "覆盖了你某个服务的证书会被拒绝"
    默认服务器会响应*任意*主机名。如果它的证书同时覆盖了 `www.example.com`，客户端就可以用未知 SNI 打开连接，拿到该证书，然后在同一连接上复用 `Host: www.example.com`——这样一来，该服务从未授权的证书就可以被用于它（HTTP/2 连接合并）。因此 `custom-cert` job 会拒绝任何 SAN 或 Common Name 覆盖了已配置服务主机名（包括通配符）的证书，并记录被拒绝所针对的主机名。请使用不覆盖任何已配置服务主机名的证书，或改用 `USE_CUSTOM_SSL` 将其绑定到具体服务上。

!!! info "被拒绝不会撤回已经在提供的证书"
    无效的证书材料、不匹配的证书/密钥对、以及覆盖了服务主机名的证书都会让 job 明确失败，并保留此前已提供的证书，而不是让默认服务器变得没有证书。同理，证书即将过期时也只会发出警告。清空这两个设置即可移除覆盖，恢复使用内部证书。

!!! tip "启用严格 SNI 时该设置失效"
    当 `DISABLE_DEFAULT_SERVER_STRICT_SNI` 设置为 `yes` 时，未知 SNI 会在 TLS 握手阶段就被关闭，此时还未选择任何证书——因此这个覆盖设置永远不会被用到。如果你希望未知主机名也能收到你自己的证书，请保持该设置关闭。

!!! warning "安全注意事项"
    使用自定义证书时，请确保您的私钥得到妥善保护并具有适当的权限。文件必须可由 BunkerWeb 调度器读取。

!!! tip "证书格式"
    BunkerWeb 需要 PEM 格式的证书。如果您的证书是其他格式，您可能需要先进行转换。

!!! info "证书链"
    如果您的证书包含一个链（中间证书），您应该按正确的顺序提供完整的证书链，首先是您的证书，然后是任何中间证书。

### 示例配置

=== "使用文件路径"

    一个使用磁盘上的证书和密钥文件的配置：

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "file"
    CUSTOM_SSL_CERT: "/path/to/your/certificate.pem"
    CUSTOM_SSL_KEY: "/path/to/your/private-key.pem"
    ```

=== "使用 Base64 数据"

    一个使用 base64 编码的证书和密钥数据的配置：

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "data"
    CUSTOM_SSL_CERT_DATA: "LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSUR...base64 encoded certificate...Cg=="
    CUSTOM_SSL_KEY_DATA: "LS0tLS1CRUdJTiBQUklWQVRFIEtFWS0tLS0tCk1JSEV...base64 encoded key...Cg=="
    ```

=== "使用纯文本 PEM 数据"

    一个使用 PEM 格式的纯文本证书和密钥数据的配置：

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "data"
    CUSTOM_SSL_CERT_DATA: |
      -----BEGIN CERTIFICATE-----
      MIIDdzCCAl+gAwIBAgIUJH...certificate content...AAAA
      -----END CERTIFICATE-----
    CUSTOM_SSL_KEY_DATA: |
      -----BEGIN PRIVATE KEY-----
      MIIEvQIBADAN...key content...AAAA
      -----END PRIVATE KEY-----
    ```

=== "回退配置"

    一个优先使用文件，但如果文件不可用则回退到 base64 数据的配置：

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "file"
    CUSTOM_SSL_CERT: "/path/to/your/certificate.pem"
    CUSTOM_SSL_KEY: "/path/to/your/private-key.pem"
    CUSTOM_SSL_CERT_DATA: "LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSUR...base64 encoded certificate...Cg=="
    CUSTOM_SSL_KEY_DATA: "LS0tLS1CRUdJTiBQUklWQVRFIEtFWS0tLS0tCk1JSEV...base64 encoded key...Cg=="
    ```

## Database

STREAM 支持 :white_check_mark:

数据库插件通过启用配置数据、日志和其他基本信息的集中存储和管理，为 BunkerWeb 提供了强大的数据库集成。

这个核心组件支持多种数据库引擎，包括 SQLite、PostgreSQL、MySQL/MariaDB 和 Oracle，让您可以选择最适合您的环境和需求的数据库解决方案。

**工作原理：**

1.  BunkerWeb 使用 SQLAlchemy 格式提供的 URI 连接到您配置的数据库。
2.  关键配置数据、运行时信息和作业日志都安全地存储在数据库中。
3.  自动维护流程通过管理数据增长和清理多余记录来优化您的数据库。
4.  对于高可用性场景，您可以配置一个只读数据库 URI，它既可以作为故障转移，也可以作为分流读取操作的方法。
5.  数据库操作会根据您指定的日志级别进行记录，为数据库交互提供适当的可见性。

### 如何使用

请按照以下步骤配置和使用数据库功能：

1.  **选择一个数据库引擎：** 根据您的需求，从 SQLite（默认）、PostgreSQL、MySQL/MariaDB 或 Oracle 中选择。
2.  **配置数据库 URI：** 使用 SQLAlchemy 格式设置 `DATABASE_URI` 以连接到您的主数据库。
3.  **可选的只读数据库：** 对于高可用性设置，配置一个 `DATABASE_URI_READONLY` 作为后备或用于读取操作。

### 配置设置

| 设置                            | 默认值                                    | 上下文 | 多个 | 描述                                                                                       |
| ------------------------------- | ----------------------------------------- | ------ | ---- | ------------------------------------------------------------------------------------------ |
| `DATABASE_URI`                    | `sqlite:////var/lib/bunkerweb/db.sqlite3` | global | 否   | **数据库 URI：** SQLAlchemy 格式的主数据库连接字符串。                                                                                          |
| `DATABASE_URI_READONLY`           |                                           | global | 否   | **只读数据库 URI：** 用于只读操作或在主数据库宕机时作为故障转移的可选数据库。                                                                   |
| `DATABASE_LOG_LEVEL`              | `warning`                                 | global | 否   | **日志级别：** 数据库日志的详细程度。选项：`debug`、`info`、`warn`、`warning` 或 `error`。                                                      |
| `DATABASE_MAX_JOBS_RUNS`          | `10000`                                   | global | 否   | **最大作业运行次数：** 在自动清理之前，数据库中保留的作业执行记录的最大数量。                                                                   |
| `DATABASE_MAX_SESSION_AGE_DAYS` | `14d`                                     | global | 否   | **会话保留：** UI 用户会话在自动清理前允许存在的最大天数。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为天。 |
| `DATABASE_POOL_SIZE`              | `40`                                      | global | 否   | **连接池大小：** 数据库连接池中保持的连接数。                                                                                                   |
| `DATABASE_POOL_MAX_OVERFLOW`      | `20`                                      | global | 否   | **连接池最大溢出：** 超出连接池大小可创建的最大额外连接数。设为 `-1` 表示无限制。                                                               |
| `DATABASE_POOL_TIMEOUT`         | `5s`                                      | global | 否   | **连接池超时：** 从连接池获取连接前等待的最大秒数。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `DATABASE_POOL_RECYCLE`         | `30m`                                     | global | 否   | **连接池回收：** 连接自动回收的时间间隔（秒）。设为 `-1` 禁用。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `DATABASE_POOL_PRE_PING`          | `yes`                                     | global | 否   | **连接池预检测：** 每次从连接池取出连接时是否测试其活性。                                                                                       |
| `DATABASE_POOL_RESET_ON_RETURN`   |                                           | global | 否   | **归还时重置：** 连接归还连接池时的重置方式。留空为自动（MySQL/MariaDB 用 `none`，其他用 `rollback`）。选项：`rollback`、`commit`、`none`。       |
| `DATABASE_RETRY_TIMEOUT`        | `1m`                                      | global | 否   | **重试超时：** 启动时等待数据库可用的最大秒数。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `DATABASE_CONNECT_TIMEOUT` | `10s` | global | 否   | **连接超时：** 打开到 MySQL、MariaDB 或 PostgreSQL 服务器的连接时的最长等待时间。 必须大于 `0`：驱动程序不能没有该超时，`0` 会发出警告并回退到默认值。 `DATABASE_URI` 查询字符串中设置的超时优先。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `DATABASE_READ_TIMEOUT` | `5m` | global | 否   | **读取超时：** 等待 MySQL 或 MariaDB 服务器响应或接收数据的最长时间，超时后调用失败，避免对端消失导致永久阻塞。 PostgreSQL 改用 TCP keepalive。 `0` 表示禁用。 `DATABASE_URI` 查询字符串中设置的超时优先。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `DATABASE_REQUEST_RETRY_ATTEMPTS` | `2`                                       | global | 否   | **请求重试次数：** 操作中遇到瞬态数据库错误时的重试次数。                                                                                       |
| `DATABASE_REQUEST_RETRY_DELAY`  | `250ms`                                   | global | 否   | **请求重试延迟：** 瞬态数据库错误重试之间的延迟秒数。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |

!!! tip "数据库选择"
    - **SQLite**（默认）：由于其简单和基于文件的特性，非常适合单节点部署或测试环境。
    - **PostgreSQL**：由于其健壮性和并发支持，推荐用于具有多个 BunkerWeb 实例的生产环境。
    - **MySQL/MariaDB**：是 PostgreSQL 的一个很好的替代品，具有类似的生产级功能。
    - **Oracle**：适用于 Oracle 已经是标准数据库平台的企业环境。

!!! info "SQLAlchemy URI 格式"
    数据库 URI 遵循 SQLAlchemy 格式：

    -   SQLite: `sqlite:////path/to/database.sqlite3`
    -   PostgreSQL: `postgresql://username:password@hostname:port/database`
    -   MySQL/MariaDB: `mysql://username:password@hostname:port/database` 或 `mariadb://username:password@hostname:port/database`
    -   Oracle: `oracle://username:password@hostname:port/database`

!!! warning "数据库维护"
    该插件会自动运行每日维护作业：

    - **清理多余的作业运行记录：** 根据 `DATABASE_MAX_JOBS_RUNS` 限制清除超出的历史。
    - **清理过期的 UI 会话：** 删除超过 `DATABASE_MAX_SESSION_AGE_DAYS` 的 UI 用户会话。

    这些作业可以防止数据库无限增长，同时保留有价值的运行历史。

!!! info "Worker 与数据库中断"
    每个 Worker 进程在接收作业之前，都会以可写方式连接主数据库。当该数据库无法访问或拒绝写入时，正在启动的进程会持续重试，作业保留在队列中，直到数据库恢复响应。`DATABASE_RETRY_TIMEOUT` 不限制此等待时间，正在启动的进程也不会使用 `DATABASE_URI_READONLY`。中断开始时已连接的进程仍可能接收一个作业，该作业可能会被跳过，直到下一次计划运行。

    数据库用户必须具有创建和删除表的权限。没有这些权限时，正在启动的 Worker 进程会将数据库视为只读，不接收任何作业。授予权限后，Worker 无需重启即可处理排队的作业。

## DNSBL

STREAM 支持 :white_check_mark:

DNSBL（域名系统黑名单）插件通过对照外部 DNSBL 服务器检查客户端 IP 地址，为您的网站提供针对已知恶意 IP 地址的保护。此功能通过利用社区维护的有问题的 IP 地址列表，帮助保护您的网站免受垃圾邮件、僵尸网络和各种类型的网络威胁。

**工作原理：**

1.  当客户端连接到您的网站时，BunkerWeb 会使用 DNS 协议查询您选择的 DNSBL 服务器。
2.  通过向每个 DNSBL 服务器发送带有客户端 IP 地址的反向 DNS 查询来执行检查。
3.  如果任何 DNSBL 服务器确认客户端的 IP 地址被列为恶意，BunkerWeb 将自动封禁该客户端，防止潜在威胁到达您的应用程序。
4.  结果会被缓存，以提高来自同一 IP 地址的重复访问者的性能。
5.  使用异步查询高效地执行查找，以最大限度地减少对页面加载时间的影响。

### 如何使用

请按照以下步骤配置和使用 DNSBL 功能：

1.  **启用该功能：** DNSBL 功能默认禁用。将 `USE_DNSBL` 设置为 `yes` 以启用它。
2.  **配置 DNSBL 服务器：** 将您要使用的 DNSBL 服务的域名添加到 `DNSBL_LIST` 设置中。
3.  **应用设置：** 配置完成后，BunkerWeb 将自动对照指定的 DNSBL 服务器检查传入的连接。
4.  **监控有效性：** 查看 [web UI](web-ui.md) 以查看因 DNSBL 检查而被阻止的请求的统计信息。

### 配置设置

**通用**

| 设置         | 默认值                                              | 上下文    | 多个 | 描述                                                      |
| ------------ | --------------------------------------------------- | --------- | ---- | --------------------------------------------------------- |
| `USE_DNSBL`  | `no`                                                | multisite | 否   | 启用 DNSBL：设置为 `yes` 以启用对传入连接的 DNSBL 检查。  |
| `DNSBL_LIST` | `bl.blocklist.de sbl.spamhaus.org xbl.spamhaus.org` | multisite | 否   | DNSBL 服务器：要检查的 DNSBL 服务器域名列表，以空格分隔。 |

**忽略列表**

| 设置                        | 默认值 | 上下文    | 多个 | 描述                                                                                         |
| --------------------------- | ------ | --------- | ---- | -------------------------------------------------------------------------------------------- |
| `DNSBL_IGNORE_IP`           | ``     | multisite | 是   | 以空格分隔的 IP/CIDR，用于跳过 DNSBL 检查（白名单）。                                        |
| `DNSBL_IGNORE_HEADER_NAME`  |        | multisite | 是   | **请求头名称：** 使请求绕过 DNSBL 检查的请求头名称。成对编号：`_NAME_1` 与 `_VALUE_1` 配对。 |
| `DNSBL_IGNORE_HEADER_VALUE` |        | multisite | 是   | **请求头值：** 请求头值必须匹配的 PCRE 正则表达式。留空则仅检查该请求头是否存在。            |
| `DNSBL_IGNORE_IP_URLS`      | ``     | multisite | 是   | 以空格分隔的 URL，提供要跳过的 IP/CIDR。支持 `http(s)://` 和 `file://` 方案。                |

!!! warning "请求头规则是共享密钥"
    任何客户端都能发送请求头，因此请求头规则是一种持有者令牌，而非网络层控制。请仅通过 HTTPS 提供，用 `^` 和 `$` 锚定正则（默认不锚定，`abc` 也会匹配 `xabcx`），并定期轮换其值。若 BunkerWeb 位于代理之后，该代理必须覆盖客户端自行发送的同名请求头。 这些规则仅适用于 HTTP：stream 服务不携带请求头，因此在那里不会有任何匹配。

!!! tip "选择 DNSBL 服务器"
    选择信誉良好的 DNSBL 提供商以最大限度地减少误报。默认列表包括适合大多数网站的成熟服务：

    -   **bl.blocklist.de：** 列出被检测到攻击其他服务器的 IP。
    -   **sbl.spamhaus.org：** 专注于垃圾邮件源和其他恶意活动。
    -   **xbl.spamhaus.org：** 针对受感染的系统，例如被入侵的机器或开放代理。

!!! info "DNSBL 的工作原理"
    DNSBL 服务器通过响应特殊格式的 DNS 查询来工作。当 BunkerWeb 检查一个 IP 地址时，它会反转该 IP 并附加 DNSBL 域名。如果生成的 DNS 查询返回“成功”响应，则该 IP 被视为已列入黑名单。

!!! warning "性能考虑"
    虽然 BunkerWeb 优化了 DNSBL 查找的性能，但添加大量 DNSBL 服务器可能会影响响应时间。从几个信誉良好的 DNSBL 服务器开始，并在添加更多服务器之前监控性能。

### 示例配置

=== "基本配置"

    一个使用默认 DNSBL 服务器的简单配置：

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "bl.blocklist.de sbl.spamhaus.org xbl.spamhaus.org"
    ```

=== "最小配置"

    一个专注于最可靠的 DNSBL 服务的最小配置：

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    ```

    此配置仅使用：

    -   **zen.spamhaus.org**：Spamhaus 的组合列表通常被认为是独立的解决方案，因为它覆盖范围广，准确性高。它在一个查询中结合了 SBL、XBL 和 PBL 列表，使其高效而全面。

=== "排除受信任的 IP"

    您可以使用静态值和/或远程文件从 DNSBL 检查中排除特定的客户端：

    -   `DNSBL_IGNORE_IP`：添加以空格分隔的 IP 和 CIDR 范围。示例：`192.0.2.10 203.0.113.0/24 2001:db8::/32`。
    -   `DNSBL_IGNORE_IP_URLS`：提供 URL，其内容每行列出一个 IP/CIDR。以 `#` 或 `;` 开头的注释将被忽略。重复的条目将被去重。

    当传入的客户端 IP 匹配忽略列表时，BunkerWeb 会跳过 DNSBL 查找并将结果缓存为“ok”，以便后续请求更快。

=== "使用远程 URL"

    `dnsbl-download` 作业每小时下载并缓存忽略的 IP：

    -   协议：`https://`、`http://` 和本地 `file://` 路径。
    -   带校验和的每个 URL 缓存可防止冗余下载（1 小时宽限期）。
    -   每个服务的合并文件：`/var/cache/bunkerweb/dnsbl/<service>/IGNORE_IP.list`。
    -   在启动时加载并与 `DNSBL_IGNORE_IP` 合并。

    结合静态和 URL 源的示例：

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    DNSBL_IGNORE_IP: "10.0.0.0/8 192.168.0.0/16 2001:db8::/32"
    DNSBL_IGNORE_IP_URLS: "https://example.com/allow-cidrs.txt file:///etc/bunkerweb/dnsbl/ignore.txt"
    ```

=== "使用本地文件"

    使用 `file://` URL 从本地文件加载忽略的 IP：

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    DNSBL_IGNORE_IP_URLS: "file:///etc/bunkerweb/dnsbl/ignore.txt file:///opt/data/allow-cidrs.txt"
    ```

## Easy Resolve <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/45vX0WJqjxo' title='Easy Resolve' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

如需更详细的指南，请参阅[高级用法](advanced.md#easy-resolve-pro)文档。

STREAM 支持 :x:

Provides a simpler way to fix false positives in reports.

## Errors

STREAM 支持 :x:

错误插件为您的网站提供了可定制的错误处理，让您可以配置 HTTP 错误响应如何向用户显示。此功能通过呈现用户友好、带有品牌标识的错误页面，在错误场景中增强了用户体验，而不是显示默认的服务器错误页面，后者对访问者来说可能显得技术性且令人困惑。

**工作原理：**

1.  当客户端遇到 HTTP 错误（例如，400、404 或 500）时，BunkerWeb 会拦截错误响应。
2.  BunkerWeb 会显示一个自定义的、专业设计的错误页面，而不是显示默认的错误页面。
3.  错误页面可以通过您的配置完全定制，允许您为特定的错误代码指定自定义页面。**自定义错误页面文件必须放置在由 `ROOT_FOLDER` 设置定义的目录中（请参阅杂项插件文档）。**
    - 默认情况下，`ROOT_FOLDER` 是 `/var/www/html/{server_name}`（其中 `{server_name}` 会被实际的服务器名称替换）。
    - 在多站点模式下，每个站点都可以有自己的 `ROOT_FOLDER`，因此自定义错误页面必须放置在每个站点的相应目录中。
4.  默认的错误页面提供了清晰的解释，帮助用户了解出了什么问题以及他们接下来可以做什么。

### 如何使用

请按照以下步骤配置和使用错误功能：

1.  **定义自定义错误页面：** 使用 `ERRORS` 设置指定哪些 HTTP 错误代码应使用自定义错误页面。自定义错误页面文件必须位于为该站点指定的 `ROOT_FOLDER` 设置的文件夹中。在多站点模式下，这意味着每个站点/服务器都可以有自己的自定义错误页面文件夹。
2.  **配置您的错误页面：** 对于每个错误代码，您可以使用默认的 BunkerWeb 错误页面或提供您自己的自定义 HTML 页面（放置在相应的 `ROOT_FOLDER` 中）。
3.  **设置拦截的错误代码：** 使用 `INTERCEPTED_ERROR_CODES` 设置选择哪些错误代码应始终由 BunkerWeb 处理。
4.  **让 BunkerWeb 处理其余部分：** 配置完成后，错误处理会自动对所有指定的错误代码进行。

### 配置设置

| 设置                      | 默认值                                            | 上下文    | 多个 | 描述                                                                                                     |
| ------------------------- | ------------------------------------------------- | --------- | ---- | -------------------------------------------------------------------------------------------------------- |
| `ERRORS`                  |                                                   | multisite | 否   | **自定义错误页面：** 使用 `ERROR_CODE=/path/to/file.html` 的格式将特定的错误代码映射到自定义 HTML 文件。 |
| `INTERCEPTED_ERROR_CODES` | `400 401 403 404 405 413 429 500 501 502 503 504` | multisite | 否   | **拦截的错误：** 当未指定自定义页面时，BunkerWeb 应使用其默认错误页面处理的 HTTP 错误代码列表。          |

!!! tip "错误页面设计"
    默认的 BunkerWeb 错误页面旨在提供信息、用户友好且外观专业。它们包括：

    -   清晰的错误描述
    -   关于可能导致错误原因的信息
    -   建议用户解决问题的操作
    -   帮助用户了解问题是出在客户端还是服务器端的视觉指示器

!!! info "错误类型"
    错误代码按类型分类：

    -   **4xx 错误（客户端）：** 这些表示客户端请求存在问题，例如试图访问不存在的页面或缺少适当的身份验证。
    -   **5xx 错误（服务器端）：** 这些表示服务器无法满足有效请求，例如内部服务器错误或暂时不可用。

### 示例配置

=== "默认错误处理"

    让 BunkerWeb 使用其默认的错误页面处理常见的错误代码：

    ```yaml
    INTERCEPTED_ERROR_CODES: "400 401 403 404 405 413 429 500 501 502 503 504"
    ```

=== "自定义错误页面"

    为特定的错误代码使用自定义错误页面：

    ```yaml
    ERRORS: "404=/custom/404.html 500=/custom/500.html"
    INTERCEPTED_ERROR_CODES: "400 401 403 404 405 413 429 500 501 502 503 504"
    ```

=== "选择性错误处理"

    仅使用 BunkerWeb 处理特定的错误代码：

    ```yaml
    INTERCEPTED_ERROR_CODES: "404 500"
    ```

### 保留上游 API 的错误响应体

默认情况下，BunkerWeb 会用自己的错误页面替换上游返回的 400 响应，这可能会破坏 JSON API 或 OIDC 客户端。要为某个服务放行上游错误，可以从该服务的列表中移除相应状态码，例如 `app.example.com_INTERCEPTED_ERROR_CODES=401 403 404 405 413 429 500 501 502 503 504`（保留您仍希望拦截的状态码），或者设置 `app.example.com_REVERSE_PROXY_INTERCEPT_ERRORS=no` 以放行所有上游错误。由 BunkerWeb 自身生成的错误（例如 WAF 拒绝）仍由 BunkerWeb 处理。

若只想在某个 location 中保留上游错误，请创建一个内容为 `proxy_intercept_errors off;` 的文件，并将其列入该 location 的 `REVERSE_PROXY_INCLUDES` 设置中（例如 `app.example.com_REVERSE_PROXY_INCLUDES=/opt/keep-errors.conf`，数字后缀与该 location 的 `REVERSE_PROXY_HOST` 相同）。该文件必须存在于 BunkerWeb 容器内。该服务的其他 location 仍会拦截错误。

## GeoIP

STREAM 支持 :white_check_mark:

GeoIP 插件负责管理 MaxMind 格式的数据库（`.mmdb`），BunkerWeb 使用这些数据库解析每个客户端 IP 的**国家/地区**、**ASN**以及可选的**城市**。这些查询结果会提供给 [Country](#country) 插件、黑名单和灰名单的 ASN 规则、[Web UI](web-ui.md) 中显示的报告，以及 `$bw_country`、`$bw_asn_number`、`$bw_asn_org` 和 `$bw_city` 日志变量。

默认情况下无需任何配置：国家/地区和 ASN 数据库来自免费的 [DB-IP Lite](https://db-ip.com/db/lite.php) 版本，并每日更新。只有在需要使用**其他提供商**（MaxMind 订阅或您自行提供的数据库）时，才需要配置此插件。

**工作原理：**

1. 三个每日任务分别更新国家/地区、ASN 和城市数据库。
2. 每个任务都按照简单的优先级选择来源：首先使用您自己的文件，其次是 MaxMind，最后是 DB-IP。
3. 下载的文件会被解压、打开并检查，以确认其类型与请求的数据库一致。
4. 如果它与缓存副本不同，系统会存储该文件并分发到每个 BunkerWeb 实例，各实例通过重新加载来使用它。
5. 查询失败绝不会阻止请求：国家/地区会变为 `unknown`，流量仍会正常处理。

### 来源优先级

没有用于选择“来源”的设置。优先级仅取决于您填写了哪些设置：

| 优先级 | 使用条件                                      | 来源                                                    |
| ------ | --------------------------------------------- | ------------------------------------------------------- |
| 1      | 已设置 `GEOIP_<KIND>_MMDB`                   | 您自己的文件或 URL                                      |
| 2      | 已设置 `MAXMIND_LICENSE_KEY`                  | MaxMind（免费的 GeoLite2 或您的 GeoIP2 订阅）           |
| 3      | 未设置任何内容                                | DB-IP Lite（默认）                                      |

设置 `MAXMIND_LICENSE_KEY` 会将**全部三个**数据库切换到 MaxMind。不支持为不同数据库混用提供商；如果需要让某个特定数据库来自其他来源，请使用 `GEOIP_<KIND>_MMDB`。

### 配置设置

| 设置                     | 默认值 | 上下文 | 多个 | 描述                                                                                                                                                                  |
| ------------------------ | ------ | ------ | ---- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `MAXMIND_LICENSE_KEY`    |        | global | 否   | **MaxMind 许可证密钥：** 设置后，国家/地区、ASN 和城市数据库将从 MaxMind 而不是 DB-IP 下载。                                                                           |
| `MAXMIND_ACCOUNT_ID`     |        | global | 否   | **MaxMind 账户 ID：** 可选但建议提供；如果未提供，系统将使用已弃用的仅密钥端点，而该端点会在 URL 中携带密钥。                                                          |
| `GEOIP_CITY`             | `no`   | global | 否   | **城市数据库：** 下载城市数据库。其体积远大于其他数据库（解压后为 125 MB），且不包含在镜像中。                                                                         |
| `GEOIP_COUNTRY_MMDB`     |        | global | 否   | **自定义国家/地区数据库：** worker 可读取的绝对路径或 `http(s)` URL。优先级高于 MaxMind 和 DB-IP。                                                                     |
| `GEOIP_ASN_MMDB`         |        | global | 否   | **自定义 ASN 数据库：** worker 可读取的绝对路径或 `http(s)` URL。优先级高于 MaxMind 和 DB-IP。                                                                         |
| `GEOIP_CITY_MMDB`        |        | global | 否   | **自定义城市数据库：** worker 可读取的绝对路径或 `http(s)` URL。优先级高于 MaxMind 和 DB-IP。                                                                          |

!!! warning "城市数据库体积很大"
    DB-IP City Lite 是一个 **59 MB 的下载文件，解压后达到 125 MB**；相比之下，国家/地区数据库为 7.8 MB，ASN 数据库为 9.2 MB。与后两者不同，它**不包含在镜像中**：首次成功下载前不会有任何数据可用，下载失败只会让 `$bw_city` 保持为空。

    由于任务缓存会存储在数据库中并分发到每个实例，启用它会带来实际影响：

    - 对于 MariaDB 和 MySQL，请将 `max_allowed_packet` 提高到 125 MB 以上，否则任务会失败（默认值为 64 MB）。发生这种情况时，任务会在日志中明确说明。
    - worker 在存储数据库时会将其保留在内存中，因此请相应提高 `WORKER_MAX_MEMORY_KB` 和 worker 容器的内存限制。
    - 每次配置更改都会将缓存重新分发到每个实例，因此请规划好带宽和磁盘空间。

    如果您拥有许可证密钥，MaxMind 的 `GeoLite2-City` 体积会明显更小。

!!! info "获取 MaxMind 许可证密钥"
    在 [maxmind.com](https://www.maxmind.com/en/geolite2/signup) 创建免费账户，然后生成许可证密钥，**并**记下您的账户 ID。两者都会显示在账户门户中。GeoLite2 每周更新两次，而 DB-IP Lite 每月更新一次。

    新创建的密钥可能需要一些时间才能激活；在此之前，下载会以 `401` 失败。

!!! warning "请提供账户 ID，而不只是密钥"
    账户 ID 仅出于向后兼容的原因而设为可选。不提供它会带来两个问题：

    - MaxMind 的仅密钥端点已被**弃用**，可能会被撤下。
    - 它会将您的许可证密钥放在 **URL 查询字符串中**，从而记录在路径上任何正向代理的访问日志中。提供账户 ID 后，凭据会改为通过 `Authorization` 请求头传输。

    无论采用哪种方式，BunkerWeb 都会从自己的日志中移除密钥，包括下载错误消息，但它无法从第三方日志中移除密钥。

!!! info "使用您自己的数据库"
    任何 MaxMind 格式的 `.mmdb` 都可以使用，包括商业版 GeoIP2 和内部数据库，只要它采用标准字段名（`country.iso_code`、`autonomous_system_number`、`autonomous_system_organization`、`city.names.en`）。

    本地路径必须可由 **worker** 读取，而不是由 BunkerWeb 实例读取：worker 只读取一次，然后进行分发。支持普通 `.mmdb`、`.mmdb.gz` 和 `.tar.gz` 文件。

    文件会在存储或发送到任何位置**之前**被打开并检查类型。因此，如果设置指向了错误类型的数据库，或指向了根本不是数据库的内容，系统会明确报错，而不是悄无声息地不返回任何结果。

    URL 应优先使用 `https`。地理位置会影响允许和阻止决策，因此在传输过程中被替换的数据库可能会让流量看似来自您允许的国家/地区。

### 配置示例

=== "默认（DB-IP）"

    无需配置。国家/地区和 ASN 数据库每天从 DB-IP Lite 更新：

    ```yaml
    # no settings needed
    ```

=== "MaxMind GeoLite2"

    将所有数据库切换到 MaxMind：

    ```yaml
    MAXMIND_ACCOUNT_ID: "123456"
    MAXMIND_LICENSE_KEY: "your-license-key"
    ```

=== "添加城市数据"

    在默认来源的基础上启用城市数据库：

    ```yaml
    GEOIP_CITY: "yes"
    ```

=== "自有数据库"

    使用挂载到 worker 中的商业数据库，并让其余数据库继续使用 DB-IP：

    ```yaml
    GEOIP_COUNTRY_MMDB: "/data/geoip/GeoIP2-Country.mmdb"
    ```

=== "内部镜像"

    从内部 HTTP 镜像获取所有数据库：

    ```yaml
    GEOIP_COUNTRY_MMDB: "https://mirror.example.com/geoip/country.mmdb"
    GEOIP_ASN_MMDB: "https://mirror.example.com/geoip/asn.mmdb"
    GEOIP_CITY: "yes"
    GEOIP_CITY_MMDB: "https://mirror.example.com/geoip/city.mmdb.gz"
    ```

### 许可证

- **DB-IP Lite** 数据库采用 [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/) 许可证发布，并要求注明 DB-IP.com。
- **GeoLite2** 数据库受 MaxMind 最终用户许可协议约束，创建密钥时即表示您接受该协议。BunkerWeb 绝不会重新分发这些数据库：它们使用您自己的凭据下载，因此镜像中不包含任何 MaxMind 数据库。

## Greylist

STREAM 支持 :warning:

Greylist 插件提供了一种灵活的安全方法，允许访问者访问，同时仍然保持必要的安全功能。

与传统的[黑名单](#blacklist)/[白名单](#whitelist)方法——完全阻止或允许访问——不同，灰名单通过授予某些访问者访问权限，同时仍然对他们进行安全检查，创造了一个中间地带。

**工作原理：**

1.  您定义了要被列入灰名单的访问者的标准（_IP 地址、网络、rDNS、ASN、用户代理或 URI 模式_）。
2.  当访问者匹配这些标准中的任何一个时，他们将被授予访问您网站的权限，而其他安全功能仍然有效。
3.  如果访问者不匹配任何灰名单标准，他们的访问将被拒绝。
4.  灰名单数据可以定期从外部来源自动更新。

### 如何使用

请按照以下步骤配置和使用灰名单功能：

1.  **启用该功能：** 灰名单功能默认禁用。将 `USE_GREYLIST` 设置为 `yes` 以启用它。
2.  **配置灰名单规则：** 定义哪些 IP、网络、rDNS 模式、ASN、用户代理或 URI 应被列入灰名单。
3.  **添加外部源：** 可选地，配置用于自动下载和更新灰名单数据的 URL。
4.  **监控访问：** 查看 [web UI](web-ui.md) 以查看哪些访问者被允许或拒绝。

!!! tip "访问控制行为"
    当使用 `USE_GREYLIST` 设置为 `yes` 启用灰名单功能时：

    1.  **灰名单中的访问者：** 允许访问，但仍会受到所有安全检查。
    2.  **非灰名单中的访问者：** 完全拒绝访问。

!!! info "流模式"
    当使用流模式时，只会执行 IP、rDNS 和 ASN 检查。

### 配置设置

**通用**

| 设置           | 默认值 | 上下文    | 多个 | 描述                                         |
| -------------- | ------ | --------- | ---- | -------------------------------------------- |
| `USE_GREYLIST` | `no`   | multisite | 否   | **启用灰名单：** 设置为 `yes` 以启用灰名单。 |
| `GREYLIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | 否 | **URL 刷新间隔：** 再次下载前缓存必须达到的最短时间。接受不带单位的秒数或时间后缀（`ms`、`s`、`m`、`h`、`d`、`w`、`M`、`y`）。 |

=== "IP 地址"
    **这是做什么的：** 根据访问者的 IP 地址或网络将访问者列入灰名单。这些访问者可以获得访问权限，但仍会受到安全检查。

    | 设置               | 默认值 | 上下文    | 多个 | 描述                                                                          |
    | ------------------ | ------ | --------- | ---- | ----------------------------------------------------------------------------- |
    | `GREYLIST_IP`      |        | multisite | 否   | **IP 灰名单：** 要列入灰名单的 IP 地址或网络（CIDR 表示法）列表，以空格分隔。 |
    | `GREYLIST_IP_URLS` |        | multisite | 否   | **IP 灰名单 URL：** 包含要列入灰名单的 IP 地址或网络的 URL 列表，以空格分隔。 |
    !!! info "列表格式"
        URL 列表可以包含每行一个条目（以 `#` 或 `;` 开头的行是注释，每行只读取第一个词）、CSV、JSON 文档或 JSON Lines。IP 列表中，逗号也用于分隔字段；JSON 列表会保留每个值为 IP 地址或网络的字符串。添加片段可筛选 JSON 列表的一部分：`#key` 保留 `key` 下的值，`#key=value` 保留 `key` 等于或包含 `value` 的对象，`&` 用于组合条件。例如：`https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`。URL 带有片段时只保留片段选中的内容；如果列表不是 JSON 格式，则不会保留任何内容。


=== "反向 DNS"
    **这是做什么的：** 根据访问者的域名（反向）将访问者列入灰名单。对于允许来自特定组织或网络的访问者有条件地访问非常有用。

    | 设置                   | 默认值 | 上下文    | 多个 | 描述                                                                           |
    | ---------------------- | ------ | --------- | ---- | ------------------------------------------------------------------------------ |
    | `GREYLIST_RDNS`        |        | multisite | 否   | **rDNS 灰名单：** 要列入灰名单的反向 DNS 后缀列表，以空格分隔。                |
    | `GREYLIST_RDNS_GLOBAL` | `yes`  | multisite | 否   | **仅限 rDNS 全局：** 当设置为 `yes` 时，仅对全局 IP 地址执行 rDNS 灰名单检查。 |
    | `GREYLIST_RDNS_URLS`   |        | multisite | 否   | **rDNS 灰名单 URL：** 包含要列入灰名单的反向 DNS 后缀的 URL 列表，以空格分隔。 |

    !!! info "正向确认的反向 DNS (FCrDNS)"
        `GREYLIST_RDNS` 后缀会经过正向确认：匹配的 PTR 主机名会被解析回一个 IP，只有当该 IP 与客户端 IP 匹配时，才会授予灰名单访问权限。无法通过正向确认的 PTR 会被视为可能的伪造，访问不会被授予。这可以防止控制自己 PTR 记录的攻击者将其设置为已列入灰名单的后缀来获得访问权限。

=== "ASN"
    **这是做什么的：** 使用自治系统号将来自特定网络提供商的访问者列入灰名单。ASN 标识一个 IP 属于哪个提供商或组织。

    | 设置                | 默认值 | 上下文    | 多个 | 描述                                                                  |
    | ------------------- | ------ | --------- | ---- | --------------------------------------------------------------------- |
    | `GREYLIST_ASN`      |        | multisite | 否   | **ASN 灰名单：** 要列入灰名单的自治系统号列表，以空格分隔。           |
    | `GREYLIST_ASN_URLS` |        | multisite | 否   | **ASN 灰名单 URL：** 包含要列入灰名单的 ASN 的 URL 列表，以空格分隔。 |

=== "用户代理"
    **这是做什么的：** 根据访问者声称使用的浏览器或工具将访问者列入灰名单。这允许对特定工具进行受控访问，同时保持安全检查。

    | 设置                       | 默认值 | 上下文    | 多个 | 描述                                                                                 |
    | -------------------------- | ------ | --------- | ---- | ------------------------------------------------------------------------------------ |
    | `GREYLIST_USER_AGENT`      |        | multisite | 否   | **用户代理灰名单：** 要列入灰名单的用户代理模式（PCRE 正则表达式）列表，以空格分隔。 |
    | `GREYLIST_USER_AGENT_URLS` |        | multisite | 否   | **用户代理灰名单 URL：** 包含要列入灰名单的用户代理模式的 URL 列表。                 |

=== "URI"
    **这是做什么的：** 将对您网站上特定 URL 的请求列入灰名单。这允许有条件地访问某些端点，同时保持安全检查。

    | 设置                | 默认值 | 上下文    | 多个 | 描述                                                                          |
    | ------------------- | ------ | --------- | ---- | ----------------------------------------------------------------------------- |
    | `GREYLIST_URI`      |        | multisite | 否   | **URI 灰名单：** 要列入灰名单的 URI 模式（PCRE 正则表达式）列表，以空格分隔。 |
    | `GREYLIST_URI_URLS` |        | multisite | 否   | **URI 灰名单 URL：** 包含要列入灰名单的 URI 模式的 URL 列表，以空格分隔。     |

=== "复合规则（AND）"
    **作用：** 同时满足多项条件。上面的平面列表使用 OR，任意一项匹配即可允许进入灰名单访客。规则使用 AND，只有所有条件都匹配才生效。

    | 设置 | 默认值 | 上下文 | 多个 | 描述 |
    | ---- | ------ | ------ | ---- | ---- |
    | `GREYLIST_RULE` | | multisite | yes | **灰名单规则：** 条件以 ` AND ` 连接，必须全部匹配。 |

    条件使用字面量 ` AND ` 分隔：大写，左右各一个空格。语法为：

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` 是 `ua` 的别名。`<value>` 可以是 `@office` 等资源组标记，按条件类型解析。规则使用数字后缀，例如 `GREYLIST_RULE_1`、`GREYLIST_RULE_2`。

    ```yaml
    USE_GREYLIST: "yes"
    # a partner's crawler, but only when it comes from the partner's own network
    GREYLIST_RULE_1: "ip:203.0.113.0/24 AND ua:^PartnerCrawler"
    # everything from one ASN, except its scanners
    GREYLIST_RULE_2: "asn:12345 AND NOT ua:(?:nmap|masscan)"
    # a country plus a path, using a resource group for the country list
    GREYLIST_RULE_3: "country:@internal-markets AND uri:^/api/v1/"
    ```

    !!! warning "规则之间是 OR，单条规则内部是 AND"
        多条规则彼此之间，以及规则与平面列表之间都是 **OR**：匹配 `GREYLIST_IP` 或任意一条规则即可允许进入灰名单。单条规则内的条件是 **AND**，必须全部匹配。把两个条件写成两条规则是 OR；把它们放进同一规则才是 AND。

    !!! info "限制"
        * 请求无法提供所需信息时，条件为 **unknown**；含未知条件的规则永不匹配，`NOT` 也不能改变这一点。stream 模式中 `ua:` 和 `uri:` 始终未知；没有 `User-Agent` 头时 `ua:` 也未知。GeoIP 数据库缺失或解析错误同样未知；私网客户端 IP 则不是未知：它确定没有 ASN，国家为 `local`，因此 `NOT asn:…` 可以合法匹配。
        * 含 `ua:` 或 `uri:` 的规则在 stream 服务中无法匹配。由于同一配置也可能服务 HTTP，不会拒绝该规则，但加载配置时会记录带规则名的警告。
        * 只含 `NOT` 的规则有效，但会匹配几乎所有请求；也会通过相同日志渠道警告。
        * 不支持转义语法。由于 ` AND ` 是分隔符，`ua:` 或 `uri:` 正则表达式不能包含任何大小写形式的 " and "；保存时会拒绝这样的规则。
        * `rdns:` 与平面 `GREYLIST_RDNS` 一样进行正向确认：把匹配的 PTR 主机名再次解析，只有结果包含客户端 IP 才为真。

=== "请求头"
    **功能说明：** 将携带指定请求头的请求列入灰名单，按名称匹配，并可选地用 PCRE 正则匹配其值。

    | 设置                    | 默认值 | 上下文    | 多选 | 描述                                                                                    |
    | ----------------------- | ------ | --------- | ---- | --------------------------------------------------------------------------------------- |
    | `GREYLIST_HEADER_NAME`  |        | multisite | 是   | **请求头名称：** 使请求加入灰名单的请求头名称。成对编号：`_NAME_1` 与 `_VALUE_1` 配对。 |
    | `GREYLIST_HEADER_VALUE` |        | multisite | 是   | **请求头值：** 请求头值必须匹配的 PCRE 正则表达式。留空则仅检查该请求头是否存在。       |

    !!! warning "请求头规则是共享密钥"
        任何客户端都能发送请求头，因此请求头规则是一种持有者令牌，而非网络层控制。请仅通过 HTTPS 提供，用 `^` 和 `$` 锚定正则（默认不锚定，`abc` 也会匹配 `xabcx`），并定期轮换其值。若 BunkerWeb 位于代理之后，该代理必须覆盖客户端自行发送的同名请求头。 这些规则仅适用于 HTTP：stream 服务不携带请求头，因此在那里不会有任何匹配。

!!! info "URL 格式支持"
    所有 `*_URLS` 设置都支持 HTTP/HTTPS URL 以及使用 `file:///` 前缀的本地文件路径。使用 `http://user:pass@url` 格式支持基本身份验证。

!!! tip "定期更新"
    任务每小时运行一次。`GREYLIST_URLS_REFRESH_INTERVAL` 设置再次下载前 URL 缓存必须达到的最短时间（默认：`1h`）。对于每天最多允许下载一次的提供商，请使用 `24h`；设置为 `0` 则每次任务运行时都下载。缓存仍有效或下载失败时，会保留上次的有效条目。在此插件内，各服务共享 URL 缓存：最短的间隔可能触发下载，因此对于有下载频率限制的同一 URL，请在所有使用它的服务上设置相同的间隔。

### 示例配置

=== "基本配置"

    一个简单的配置，将灰名单应用于公司的内部网络和爬虫：

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_IP: "192.168.1.0/24 10.0.0.0/8"
    GREYLIST_USER_AGENT: "(?:\b)CompanyCrawler(?:\b)"
    ```

=== "高级配置"

    一个更全面的配置，具有多个灰名单标准：

    ```yaml
    USE_GREYLIST: "yes"

    # 公司资产和批准的爬虫
    GREYLIST_IP: "192.168.1.0/24 203.0.113.0/24"
    GREYLIST_RDNS: ".company.com .partner-company.org"
    GREYLIST_ASN: "12345 67890"  # 公司和合作伙伴的 ASN
    GREYLIST_USER_AGENT: "(?:\b)GoodBot(?:\b) (?:\b)PartnerCrawler(?:\b)"
    GREYLIST_URI: "^/api/v1/"

    # 外部受信任的来源
    GREYLIST_IP_URLS: "https://example.com/trusted-networks.txt"
    GREYLIST_USER_AGENT_URLS: "https://example.com/trusted-crawlers.txt"
    ```

=== "使用本地文件"

    使用本地文件作为灰名单的配置：

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_IP_URLS: "file:///path/to/ip-greylist.txt"
    GREYLIST_RDNS_URLS: "file:///path/to/rdns-greylist.txt"
    GREYLIST_ASN_URLS: "file:///path/to/asn-greylist.txt"
    GREYLIST_USER_AGENT_URLS: "file:///path/to/user-agent-greylist.txt"
    GREYLIST_URI_URLS: "file:///path/to/uri-greylist.txt"
    ```

=== "选择性 API 访问"

    允许访问特定 API 端点的配置：

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_URI: "^/api/v1/public/ ^/api/v1/status"
    GREYLIST_IP: "203.0.113.0/24"  # 外部合作伙伴网络
    ```

### 使用本地列表文件

Whitelist、Greylist 和 Blacklist 插件提供的 `*_URLS` 设置共用同一个下载器。当你引用 `file:///` URL 时：

- 路径会在 **scheduler** 容器内解析（Docker 部署通常为 `bunkerweb-scheduler`）。请将文件挂载到该容器，并确保 scheduler 用户拥有读取权限。
- 每个文件都是 UTF-8 编码的纯文本，每行一个条目。空行会被忽略，注释行必须以 `#` 或 `;` 开头。不支持 `//` 注释。
- 各类列表的条目要求：
  - **IP 列表** 接受 IPv4/IPv6 地址或 CIDR 网段（例如 `192.0.2.10` 或 `2001:db8::/48`）。
  - **rDNS 列表** 需要没有空格的后缀（例如 `.search.msn.com`），并会自动转换为小写。
  - **ASN 列表** 可以仅包含编号（`32934`），或带 `AS` 前缀的编号（`AS15169`）。
  - **User-Agent 列表** 视为 PCRE 模式，整行（包括空格）都会保留。请把注释放在独立行，避免被当成模式。
  - **URI 列表** 必须以 `/` 开头，可以使用 `^`、`$` 等 PCRE 标记。

符合格式的示例文件：

```text
# /etc/bunkerweb/lists/ip-greylist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-greylist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## gRPC

STREAM 支持 :x:

gRPC 插件允许 BunkerWeb 通过 HTTP/2 使用 `grpc_pass` 代理 gRPC 服务。它适用于多站点场景，每个虚拟主机都可以在特定路径下暴露一个或多个 gRPC 后端。

!!! example "实验性功能"
    该功能尚未达到生产可用状态。欢迎测试并通过 GitHub 仓库中的 [issues](https://github.com/bunkerity/bunkerweb/issues) 向我们反馈任何 bug。

**工作原理：**

1. 客户端向 BunkerWeb 发送 HTTP/2 请求。
2. gRPC 插件匹配已配置的 `location`（`GRPC_URL`），并通过 `grpc_pass` 将请求转发到已配置的上游（`GRPC_HOST`）。
3. BunkerWeb 添加转发头，并应用超时/上游重试设置。
4. 上游 gRPC 服务器返回响应，BunkerWeb 再将响应回传给客户端。

### 使用方式

1. **启用功能：** 将 `USE_GRPC` 设置为 `yes`。
2. **配置上游：** 至少设置 `GRPC_HOST`（也可选配 `GRPC_HOST_2`、`GRPC_HOST_3` 等）。
3. **映射路径：** 为每个上游设置 `GRPC_URL`（多个条目时使用对应后缀）。
4. **调优行为：** 按需配置超时、重试、请求头以及 TLS SNI 选项。

!!! info "无需重新加载即可更改后端地址"
    仅更改 `GRPC_HOST` 中的地址或端口时，可以[无需重新加载 NGINX 即生效](concepts.md#applying-a-change)。包含 NGINX 变量或反斜杠的值不适用。已缓存的 DNS 应答在过期前仍然有效。在更改期间被 NGINX 内部重定向的请求可能会到达新后端。对协议、路径、上游池或 TLS 设置的更改如果改变了生成的配置，仍会重新加载。

!!! tip "可复用的 gRPC 后端池"
    一个 `GRPC_HOST` 只指向单个后端。若要在多个后端之间做负载均衡，或在多个服务之间共用同一批后端，请在 **Upstreams** 页面（或通过 `/upstreams` API）声明一个 **gRPC 上游池**，并按路径附加到某个服务上——BunkerWeb 会替您把 `grpc://<池名>` 写入对应的 `GRPC_HOST`。请注意，在同一个服务上 gRPC 与反向代理的 `location` 共享同一个路径命名空间：同一路径不能被占用两次，无论由哪个插件提供服务。参见反向代理文档中的*可复用的上游池*一节。

!!! tip "与 gRPC 后端的双向 TLS"
    gRPC 拥有独立于反向代理的自有上游身份。对于 TLS 上游，请使用 `grpcs://` 并按需配置 `GRPC_SSL_SNI` 与 `GRPC_SSL_SNI_NAME`。要校验上游证书，请设置 `GRPC_SSL_VERIFY=yes`，并通过 `GRPC_SSL_TRUSTED_CERTIFICATE` 或 `_DATA` 提供 PEM CA 包，由 `_PRIORITY`（`file` 或 `data`）选择来源。`GRPC_SSL_VERIFY_DEPTH` 默认为 `1`。系统不会自动选择 CA 包：若没有已缓存的 CA，生成的配置会禁用验证，并附带说明如何配置的注释。CRL 是可选的（`GRPC_SSL_CRL` 或 `_DATA`），仅在启用验证且存在已缓存 CA 时才会应用。`GRPC_SSL_PROTOCOLS` 和 `GRPC_SSL_CIPHERS` 留空时不改变 NGINX 默认值。

    要启用双向 TLS，请设置 `GRPC_SSL_CLIENT_CERT` 和 `GRPC_SSL_CLIENT_KEY`，或其 `_DATA` 变体；`GRPC_SSL_CLIENT_CERT_PRIORITY` 用于选择证书对使用文件路径还是数据。两者都必须有效且匹配——BunkerWeb 会检查上游客户端证书是否与其私钥匹配；临时的文件读取失败会保留已缓存的 TLS 材料并报告任务失败，而清空设置或提供无效材料则会移除受影响的缓存。该身份归属于 gRPC；反向代理和 stream 各自独立使用 `REVERSE_PROXY_SSL_CLIENT_*`。共享的 `trusted-cert` 任务会将 gRPC 的 CA、CRL 和客户端证书对缓存到 reverseproxy 缓存目录中，并在材料发生变化时触发配置重新生成。不存在单独的 gRPC 证书任务。TLS 设置适用于整个服务，包括已挂载的上游池；它们不是按 location 生效的设置。参见反向代理文档中的*与上游的双向 TLS*。

### 配置设置

| Setting                                 | 默认值 | 上下文    | 多值 | 描述                                                                                                                              |
| ---------------------------------------- | ------ | --------- | ---- | ------------------------------------------------------------------------------------------------------------------------------------ |
| `USE_GRPC`                              | `no`   | multisite | 否   | **启用 gRPC：** 设置为 `yes` 以启用 gRPC 代理。                                                                                   |
| `GRPC_HOST`                             |        | multisite | 是   | **gRPC 上游：** `grpc_pass` 使用的值（例如 `grpc://service:50051` 或 `grpcs://...`）。                                           |
| `GRPC_URL`                              | `/`    | multisite | 是   | **Location URL：** 将被代理到 gRPC 上游的路径。以 `^` 开头或以 `$` 结尾的值将被视为正则表达式 location。可选地以 `~`、`~*`、`=` 或 `^~` 加一个空格作为前缀，以显式设置 nginx location 修饰符；值的其余部分不允许包含空格、`;`、`{` 或 `}`。 |
| `GRPC_CUSTOM_HOST`                      |        | multisite | 否   | **自定义 Host 头：** 覆盖发送到上游的 `Host` 头。                                                                                 |
| `GRPC_HEADERS`                          |        | multisite | 是   | **上游请求头：** 分号分隔的 `grpc_set_header` 值；匹配的生成标头会被不区分大小写地替换。                                          |
| `GRPC_HIDE_HEADERS`                     |        | multisite | 是   | **隐藏响应头：** 空格分隔的 `grpc_hide_header` 值列表。                                                                           |
| `GRPC_HEADERS_CLIENT`                   |        | multisite | 是   | **客户端响应头：** 分号分隔的 `add_header` 值列表，发送给客户端。                                                                 |
| `GRPC_PASS_HEADERS`                     |        | multisite | 是   | **透传响应头：** 空格分隔的 `grpc_pass_header` 值列表，用于转发默认被隐藏的标头。                                                 |
| `GRPC_IGNORE_HEADERS`                   |        | multisite | 是   | **忽略的响应头：** 空格分隔的 `grpc_ignore_headers` 值列表，使 NGINX 不处理这些标头。                                             |
| `GRPC_UNDERSCORES_IN_HEADERS`           | `no`   | multisite | 否   | **标头中使用下划线：** 启用/禁用 `underscores_in_headers`。该指令在服务器范围内与反向代理和 misc 插件共享：只要某个服务为其中一个 location 启用，就会对整个服务生效。 |
| `GRPC_INTERCEPT_ERRORS`                 | `yes`  | multisite | 否   | **拦截错误：** 启用/禁用 `grpc_intercept_errors`。                                                                                |
| `GRPC_BUFFER_SIZE`                      |        | multisite | 是   | **缓冲区大小：** `grpc_buffer_size` 的值（用于读取上游响应的缓冲区）。                                                            |
| `GRPC_CONNECT_TIMEOUT`                  | `60s`  | multisite | 是   | **连接超时：** 与上游建立连接的超时时间。                                                                                         |
| `GRPC_READ_TIMEOUT`                     | `60s`  | multisite | 是   | **读取超时：** 从上游读取数据的超时时间。                                                                                         |
| `GRPC_SEND_TIMEOUT`                     | `60s`  | multisite | 是   | **发送超时：** 向上游发送数据的超时时间。                                                                                         |
| `GRPC_SOCKET_KEEPALIVE`                 | `off`  | multisite | 是   | **Socket Keepalive：** 启用/禁用与上游 socket 的 keepalive。                                                                      |
| `GRPC_SSL_SNI`                          | `no`   | multisite | 否   | **SSL SNI：** 启用/禁用 TLS 上游的 SNI。                                                                                          |
| `GRPC_SSL_SNI_NAME`                     |        | multisite | 否   | **SSL SNI 名称：** 当 `GRPC_SSL_SNI=yes` 时发送的 SNI 主机名。                                                                    |
| `GRPC_SSL_VERIFY`                       | `no`   | multisite | 否   | **SSL 验证：** 启用/禁用对 gRPC 上游证书的验证。                                                                                  |
| `GRPC_SSL_TRUSTED_CERTIFICATE_PRIORITY` | `file` | multisite | 否   | **受信任证书优先级：** CA 包的来源，`file` 或 `data`。                                                                            |
| `GRPC_SSL_TRUSTED_CERTIFICATE`          |        | multisite | 否   | **受信任证书路径：** 调度器可读的 PEM CA 包路径（优先级 `file`）。                                                                |
| `GRPC_SSL_TRUSTED_CERTIFICATE_DATA`     |        | multisite | 否   | **受信任证书数据：** 以 base64 或明文 PEM 形式提供的 CA 包（优先级 `data`）。                                                     |
| `GRPC_SSL_VERIFY_DEPTH`                 | `1`    | multisite | 否   | **SSL 验证深度：** 上游证书链中的验证深度。                                                                                       |
| `GRPC_SSL_CLIENT_CERT_PRIORITY`         | `file` | multisite | 否   | **客户端证书优先级：** 客户端证书与私钥的来源，`file` 或 `data`。                                                                 |
| `GRPC_SSL_CLIENT_CERT`                  |        | multisite | 否   | **客户端证书路径：** 用于双向 TLS 的、呈递给上游的 PEM 客户端证书（优先级 `file`）。                                              |
| `GRPC_SSL_CLIENT_CERT_DATA`             |        | multisite | 否   | **客户端证书数据：** 以 base64 或明文 PEM 形式提供的客户端证书（优先级 `data`）。                                                 |
| `GRPC_SSL_CLIENT_KEY`                   |        | multisite | 否   | **客户端私钥路径：** 与客户端证书匹配的 PEM 私钥（优先级 `file`）。不得加密。                                                     |
| `GRPC_SSL_CLIENT_KEY_DATA`              |        | multisite | 否   | **客户端私钥数据：** 以 base64 或明文 PEM 形式提供的客户端私钥（优先级 `data`）。                                                 |
| `GRPC_SSL_CRL`                          |        | multisite | 否   | **CRL 路径：** 验证上游时应用的 PEM 吊销列表；仅在 `GRPC_SSL_VERIFY=yes` 时应用。优先于 CRL 数据设置；路径已设置但文件缺失时视为错误，不会回退使用数据设置。 |
| `GRPC_SSL_CRL_DATA`                     |        | multisite | 否   | **CRL 数据：** 以 base64 或明文 PEM 形式提供的吊销列表。仅在 CRL 路径为空时使用。                                                 |
| `GRPC_SSL_PROTOCOLS`                    |        | multisite | 否   | **上游 SSL 协议：** 提供给上游的 TLS 版本。留空则保持 NGINX 默认值。                                                              |
| `GRPC_SSL_CIPHERS`                      |        | multisite | 否   | **上游 SSL 加密套件：** 提供给上游的加密套件字符串。留空则保持 NGINX 默认值。                                                     |
| `GRPC_NEXT_UPSTREAM`                    |        | multisite | 是   | **下一个上游条件：** `grpc_next_upstream` 的值。                                                                                  |
| `GRPC_NEXT_UPSTREAM_TIMEOUT`            |        | multisite | 是   | **下一个上游超时：** `grpc_next_upstream_timeout` 的值。                                                                          |
| `GRPC_NEXT_UPSTREAM_TRIES`              |        | multisite | 是   | **下一个上游重试次数：** `grpc_next_upstream_tries` 的值。                                                                        |
| `GRPC_AUTH_REQUEST`                     |        | multisite | 是   | **认证请求：** `auth_request` 的值，用于通过外部提供者进行认证。                                                                  |
| `GRPC_AUTH_REQUEST_SIGNIN_URL`          |        | multisite | 是   | **认证请求登录 URL：** 当认证请求返回 401 时的重定向目标。支持片段（`#`）。                                                       |
| `GRPC_AUTH_REQUEST_SET`                 |        | multisite | 是   | **认证请求 Set：** 分号分隔的 `auth_request_set` 值列表。                                                                         |
| `GRPC_INCLUDES`                         |        | multisite | 是   | **附加 include：** 在 gRPC `location` 块中追加的、以空格分隔的 include 文件列表。                                                 |
| `GRPC_MAX_CLIENT_SIZE`                  |        | multisite | 是   | **最大请求体大小：** 该 location 的 `client_max_body_size` 值（`0` 表示不限制）。留空时回退到服务级 `MAX_CLIENT_SIZE`。           |

`GRPC_HOST`、`GRPC_URL`、`GRPC_HEADERS`、`GRPC_HIDE_HEADERS`、`GRPC_HEADERS_CLIENT`、`GRPC_PASS_HEADERS`、`GRPC_IGNORE_HEADERS`、`GRPC_BUFFER_SIZE`、`GRPC_CONNECT_TIMEOUT`、`GRPC_READ_TIMEOUT`、`GRPC_SEND_TIMEOUT`、`GRPC_SOCKET_KEEPALIVE`、`GRPC_NEXT_UPSTREAM{,_TIMEOUT,_TRIES}`、`GRPC_AUTH_REQUEST{,_SIGNIN_URL,_SET}`、`GRPC_INCLUDES` 和 `GRPC_MAX_CLIENT_SIZE` 均支持数字后缀，用于多个上游/location（`GRPC_HOST_2`、`GRPC_URL_2` 等）。`GRPC_HEADERS_CLIENT` 遵循 NGINX 的 `add_header` 语义（需要时追加 `always`）。认证登录 URL 仍支持片段（`#`）。ModSecurity 在 gRPC location 中仍保持禁用。

!!! warning "gRPC Location 中的 ModSecurity"
    由于 ModSecurity 目前无法稳定支持 gRPC 流量模式，本插件生成的 gRPC `location` 块中会自动关闭 ModSecurity。

!!! warning "长连接流与核心超时"
    长连接或流式 RPC 可能需要更长的 `CLIENT_BODY_TIMEOUT` 和 `CLIENT_HEADER_TIMEOUT`。请在 General 插件设置中为 gRPC 服务设置它们；保持全局 `CLIENT_HEADER_TIMEOUT` 较短，以限制 TLS 握手以及重载后旧 worker 的存活时间。

!!! tip "多个 gRPC 后端"
    多路由场景请使用带后缀的配置项：
    - `GRPC_HOST`, `GRPC_URL`
    - `GRPC_HOST_2`, `GRPC_URL_2`
    - `GRPC_HOST_3`, `GRPC_URL_3`

### 配置示例

=== "基础 gRPC 代理"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpc://grpcbin:9000"
    GRPC_URL: "/"
    GRPC_CONNECT_TIMEOUT: "10s"
    GRPC_READ_TIMEOUT: "300s"
    GRPC_SEND_TIMEOUT: "300s"
    ```

=== "TLS 上游（grpcs + SNI）"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpcs://internal-grpc.example.net:443"
    GRPC_URL: "/"
    GRPC_SSL_SNI: "yes"
    GRPC_SSL_SNI_NAME: "internal-grpc.example.net"
    ```

=== "多路径 / 多后端"

    ```yaml
    USE_GRPC: "yes"

    GRPC_HOST: "grpc://user-service:50051"
    GRPC_URL: "/users.UserService/"

    GRPC_HOST_2: "grpc://billing-service:50052"
    GRPC_URL_2: "/billing.BillingService/"

    GRPC_HOST_3: "grpc://inventory-service:50053"
    GRPC_URL_3: "/inventory.InventoryService/"
    ```

=== "请求头与重试策略"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpc://grpcbin:9000"
    GRPC_URL: "/"
    GRPC_HEADERS: "x-request-source bunkerweb;x-env production"
    GRPC_NEXT_UPSTREAM: "error timeout http_502"
    GRPC_NEXT_UPSTREAM_TIMEOUT: "15s"
    GRPC_NEXT_UPSTREAM_TRIES: "3"
    ```

## Gzip

STREAM 支持 :x:

GZIP 插件通过使用 GZIP 算法压缩 HTTP 响应来增强网站性能。此功能通过在将 Web 内容发送到客户端浏览器之前对其进行压缩，减少了带宽使用并缩短了页面加载时间，从而实现了更快的交付和更好的用户体验。

### 工作原理

1.  当客户端从您的网站请求内容时，BunkerWeb 会检查客户端是否支持 GZIP 压缩。
2.  如果支持，BunkerWeb 会在您配置的压缩级别下使用 GZIP 算法对响应进行压缩。
3.  压缩后的内容会连同指示 GZIP 压缩的适当标头一起发送给客户端。
4.  客户端的浏览器在呈现内容之前会对其进行解压缩。
5.  带宽使用量和页面加载时间都得到了减少，从而增强了网站的整体性能和用户体验。

### 如何使用

请按照以下步骤配置和使用 GZIP 压缩功能：

1.  **启用该功能：** GZIP 功能默认禁用。通过将 `USE_GZIP` 设置为 `yes` 来启用它。
2.  **配置 MIME 类型：** 使用 `GZIP_TYPES` 设置指定应压缩的内容类型。
3.  **设置最小大小：** 使用 `GZIP_MIN_LENGTH` 设置定义压缩所需的最小响应大小，以避免压缩小文件。
4.  **选择一个压缩级别：** 使用 `GZIP_COMP_LEVEL` 设置在速度和压缩率之间选择您偏好的平衡。
5.  **配置代理请求：** 使用 `GZIP_PROXIED` 设置指定应压缩哪些代理请求。

### 配置设置

| 设置              | 默认值                                                                                                                                                                                                                                                                                                                                                                                                                           | 上下文    | 多个 | 描述                                                                                |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | ---- | ----------------------------------------------------------------------------------- |
| `USE_GZIP`        | `no`                                                                                                                                                                                                                                                                                                                                                                                                                             | multisite | 否   | **启用 GZIP：** 设置为 `yes` 以启用 GZIP 压缩。                                     |
| `GZIP_TYPES`      | `application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml` | multisite | 否   | **MIME 类型：** 将使用 GZIP 压缩的内容类型列表。                                    |
| `GZIP_MIN_LENGTH` | `1000`                                                                                                                                                                                                                                                                                                                                                                                                                           | multisite | 否   | **最小大小：** 应用 GZIP 压缩的最小响应大小（以字节为单位）。                       |
| `GZIP_COMP_LEVEL` | `5`                                                                                                                                                                                                                                                                                                                                                                                                                              | multisite | 否   | **压缩级别：** 压缩级别从 1（最小压缩）到 9（最大压缩）。较高的值会使用更多的 CPU。 |
| `GZIP_PROXIED`    | `no-cache no-store private expired auth`                                                                                                                                                                                                                                                                                                                                                                                         | multisite | 否   | **代理请求：** 根据响应标头指定应压缩哪些代理请求。                                 |

!!! tip "优化压缩级别"
    默认的压缩级别 (5) 在压缩率和 CPU 使用率之间提供了良好的平衡。对于静态内容或服务器 CPU 资源充足的情况，可以考虑增加到 7-9 以获得最大压缩。对于动态内容或 CPU 资源有限的情况，您可能希望使用 1-3 以实现更快的压缩和合理的尺寸减小。

!!! info "浏览器支持"
    所有现代浏览器都支持 GZIP，并且多年来一直是 HTTP 响应的标准压缩方法，确保了在设备和浏览器之间具有出色的兼容性。

!!! warning "压缩与 CPU 使用率"
    虽然 GZIP 压缩减少了带宽并缩短了加载时间，但更高的压缩级别会消耗更多的 CPU 资源。对于高流量的网站，请在压缩效率和服务器性能之间找到适当的平衡。

### 示例配置

=== "基本配置"

    一个使用默认设置启用 GZIP 的标准配置：

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json application/xml text/css text/html text/javascript text/plain text/xml"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "5"
    ```

=== "最大压缩"

    为实现最大压缩节省而优化的配置：

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml"
    GZIP_MIN_LENGTH: "500"
    GZIP_COMP_LEVEL: "9"
    GZIP_PROXIED: "any"
    ```

=== "平衡性能"

    在压缩率和 CPU 使用率之间取得平衡的配置：

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json text/css text/html text/javascript text/plain"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "3"
    GZIP_PROXIED: "no-cache no-store private expired"
    ```

=== "代理内容焦点"

    专注于正确处理代理内容压缩的配置：

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json text/css text/html text/javascript"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "4"
    GZIP_PROXIED: "any"
    ```

## Headers

STREAM 支持 :x:

请求头在 HTTP 安全中扮演着至关重要的角色。请求头插件提供了对标准和自定义 HTTP 请求头的强大管理功能——增强了安全性和功能性。它动态地应用安全措施，例如 [HSTS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Strict-Transport-Security)、[CSP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy)（包括报告模式）和自定义请求头注入，同时防止信息泄露。

**工作原理**

1.  当客户端从您的网站请求内容时，BunkerWeb 会处理响应头。
2.  安全头会根据您的配置进行应用。
3.  可以添加自定义头来为客户端提供额外的信息或功能。
4.  可能会泄露服务器信息的不需要的头会自动被移除。
5.  Cookie 会根据您的设置被修改以包含适当的安全标志。
6.  需要时，可以选择性地保留来自上游服务器的头。

### 如何使用

请按照以下步骤配置和使用请求头功能：

1.  **配置安全头：** 为常见的请求头设置值。
2.  **添加自定义头：** 使用 `CUSTOM_HEADER` 设置定义任何自定义请求头。
3.  **移除不需要的头：** 使用 `REMOVE_HEADERS` 确保可能会暴露服务器细节的请求头被剥离。
4.  **设置 Cookie 安全：** 通过配置 `COOKIE_FLAGS` 并将 `COOKIE_AUTO_SECURE_FLAG` 设置为 `yes` 来启用强大的 Cookie 安全，以便在 HTTPS 连接上自动添加 Secure 标志。
5.  **保留上游头：** 使用 `KEEP_UPSTREAM_HEADERS` 指定要保留的上游请求头。
6.  **利用条件性头应用：** 如果您希望在不中断的情况下测试策略，请通过 `CONTENT_SECURITY_POLICY_REPORT_ONLY` 启用 [CSP 仅报告](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy-Report-Only)模式。

### 配置指南

=== "安全头"

    **概述**

    安全头强制执行安全通信，限制资源加载，并防止诸如点击劫持和注入等攻击。正确配置的头为您的网站创建了一个强大的防御层。

    !!! success "安全头的好处"
        - **HSTS：** 确保所有连接都已加密，防止协议降级攻击。
        - **CSP：** 防止恶意脚本执行，降低 XSS 攻击的风险。
        - **X-Frame-Options：** 通过控制 iframe 嵌入来阻止点击劫持尝试。
        - **Referrer Policy：** 通过 referrer 头限制敏感信息的泄露。

    | 设置                                  | 默认值                                                                                              | 上下文    | 多个 | 描述                                                                              |
    | ------------------------------------- | --------------------------------------------------------------------------------------------------- | --------- | ---- | --------------------------------------------------------------------------------- |
    | `STRICT_TRANSPORT_SECURITY`           | `max-age=63072000; includeSubDomains; preload`                                                      | multisite | 否   | **HSTS：** 强制执行安全的 HTTPS 连接，降低中间人攻击的风险。                      |
    | `CONTENT_SECURITY_POLICY`             | `object-src 'none'; form-action 'self'; frame-ancestors 'self';`                                    | multisite | 否   | **CSP：** 将资源加载限制在受信任的来源，减轻跨站脚本和数据注入攻击。              |
    | `CONTENT_SECURITY_POLICY_REPORT_ONLY` | `no`                                                                                                | multisite | 否   | **CSP 报告模式：** 报告违规行为而不阻止内容，有助于在测试安全策略的同时捕获日志。 |
    | `X_FRAME_OPTIONS`                     | `SAMEORIGIN`                                                                                        | multisite | 否   | **X-Frame-Options：** 通过控制您的网站是否可以被框架化来防止点击劫持。            |
    | `X_CONTENT_TYPE_OPTIONS`              | `nosniff`                                                                                           | multisite | 否   | **X-Content-Type-Options：** 防止浏览器进行 MIME 嗅探，防止路过式下载攻击。       |
    | `X_DNS_PREFETCH_CONTROL`              | `off`                                                                                               | multisite | 否   | **X-DNS-Prefetch-Control：** 调节 DNS 预取以减少无意的网络请求并增强隐私。        |
    | `REFERRER_POLICY`                     | `strict-origin-when-cross-origin`                                                                   | multisite | 否   | **Referrer Policy：** 控制发送的引荐来源信息的数量，保护用户隐私。                |
    | `PERMISSIONS_POLICY`                  | `accelerometer=(), ambient-light-sensor=(), attribution-reporting=(), autoplay=(), bluetooth=(), ...` | multisite | 否   | **Permissions Policy：** 限制浏览器功能访问，减少潜在的攻击向量。                 |
    | `KEEP_UPSTREAM_HEADERS`               | `Content-Security-Policy Content-Security-Policy-Report-Only Permissions-Policy X-Frame-Options`                                        | multisite | 否   | **保留标头：** 保留选定的上游标头，在保持安全性的同时帮助旧版集成。               |

    !!! tip "最佳实践"
        -   定期审查和更新您的安全标头，以与不断发展的安全标准保持一致。
        -   使用像 [Mozilla Observatory](https://observatory.mozilla.org/) 这样的工具来验证您的标头配置。
        -   在强制执行 CSP 之前，在 `Report-Only` 模式下进行测试，以避免破坏功能。
        -   在 `Report-Only` 模式下，上游发送的 `Content-Security-Policy` 或 `Content-Security-Policy-Report-Only` 标头默认会被保留（`KEEP_UPSTREAM_HEADERS`）；从该设置中移除相应的标头名称，BunkerWeb 自身的策略才会生效。
        -   默认的 `PERMISSIONS_POLICY` 也会阻止客户端提示（`ch-*` 指令）；如果某个服务依赖 `Accept-CH`（例如基于客户端提示的响应式图片或通过 `Sec-CH-Prefers-Color-Scheme` 进行的深色模式检测），请覆盖 `PERMISSIONS_POLICY` 以重新允许所需的 `ch-*` 功能（例如 `ch-dpr=(self)`）。
        - 默认的 `PERMISSIONS_POLICY` 禁止 `unbounded-element`。

=== "Cookie 设置"

    **概述**

    正确的 cookie 设置通过防止劫持、固定和跨站脚本攻击来确保安全的用户会话。安全的 cookie 在 HTTPS 上维护会话完整性，并增强整体用户数据保护。

    !!! success "安全 Cookie 的好处"
        - **HttpOnly 标志：** 防止客户端脚本访问 cookie，减轻 XSS 风险。
        - **SameSite 标志：** 通过限制跨源 cookie 的使用来减少 CSRF 攻击。
        - **Secure 标志：** 确保 cookie 仅通过加密的 HTTPS 连接传输。

    | 设置                      | 默认值                    | 上下文    | 多个 | 描述                                                                                                      |
    | ------------------------- | ------------------------- | --------- | ---- | --------------------------------------------------------------------------------------------------------- |
    | `COOKIE_FLAGS`            | `* HttpOnly SameSite=Lax` | multisite | 是   | **Cookie 标志：** 自动添加安全标志，如 HttpOnly 和 SameSite，保护 cookie 免受客户端脚本访问和 CSRF 攻击。 |
    | `COOKIE_AUTO_SECURE_FLAG` | `yes`                     | multisite | 否   | **自动安全标志：** 通过自动附加 Secure 标志，确保 cookie 仅通过安全的 HTTPS 连接发送。仅在名称、值、`Path` 或 `Domain` 中提到 "secure" 的 cookie 仍会获得该标志；已带有 `Secure` 属性（无论字母大小写）的 cookie 不会再获得第二个。                    |

    !!! tip "最佳实践"
        -   对敏感 cookie 使用 `SameSite=Strict` 以防止跨源访问。
        -   仅在 cookie 必须在跨站场景中发送时（例如 SSO 回调或嵌入内容）使用 `SameSite=None`；浏览器要求同时设置 `Secure` 标志，因此请保持 `COOKIE_AUTO_SECURE_FLAG` 启用或显式添加 `Secure`。
        -   如果上游响应已设置了不同的 `SameSite` 值，BunkerWeb 会追加配置的值而不是替换它；浏览器以最后一个 `SameSite` 属性为准，因此 `COOKIE_FLAGS` 中的值生效。
        -   定期审计您的 cookie 设置，以确保符合安全和隐私法规。
        -   避免在生产环境中设置没有 Secure 标志的 cookie。

    !!! example "跨站 cookie 使用 SameSite=None"
        ```yaml
        COOKIE_FLAGS: "* HttpOnly SameSite=None"
        COOKIE_AUTO_SECURE_FLAG: "yes"
        ```

=== "自定义头"

    **概述**

    自定义标头允许您添加特定的 HTTP 标头以满足应用程序或性能要求。它们提供了灵活性，但必须仔细配置以避免暴露敏感的服务器详细信息。

    !!! success "自定义标头的好处"
        -   通过删除可能泄露服务器详细信息的不必要标头来增强安全性。
        -   添加特定于应用程序的标头以改进功能或调试。

    | 设置             | 默认值                                                                               | 上下文    | 多个 | 描述                                                                                                         |
    | ---------------- | ------------------------------------------------------------------------------------ | --------- | ---- | ------------------------------------------------------------------------------------------------------------ |
    | `CUSTOM_HEADER`  |                                                                                      | multisite | 是   | **自定义标头：** 提供了以 `HeaderName: HeaderValue` 格式添加用户定义的标头的方法，用于专门的安全或性能增强。 |
    | `REMOVE_HEADERS` | `Server Expect-CT X-Powered-By X-AspNet-Version X-AspNetMvc-Version Public-Key-Pins` | multisite | 否   | **删除标头：** 指定要删除的标头，降低暴露内部服务器详细信息和已知漏洞的几率。                                |

    !!! warning "安全注意事项"
        -   避免通过自定义标头暴露敏感信息。
        -   定期审查和更新自定义标头，以与您的应用程序的要求保持一致。

    !!! tip "最佳实践"
        -   使用 `REMOVE_HEADERS` 去除像 `Server` 和 `X-Powered-By` 这样的标头，以减少指纹识别风险。
        -   在将自定义标头部署到生产环境之前，在暂存环境中进行测试。

### 示例配置

=== "基本安全头"

    一个带有基本安全头的标准配置：

    ```yaml
    STRICT_TRANSPORT_SECURITY: "max-age=63072000; includeSubDomains; preload"
    CONTENT_SECURITY_POLICY: "default-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'self'"
    X_FRAME_OPTIONS: "SAMEORIGIN"
    X_CONTENT_TYPE_OPTIONS: "nosniff"
    REFERRER_POLICY: "strict-origin-when-cross-origin"
    REMOVE_HEADERS: "Server X-Powered-By X-AspNet-Version"
    ```

=== "增强的 Cookie 安全性"

    具有强大 cookie 安全设置的配置：

    ```yaml
    COOKIE_FLAGS: "* HttpOnly SameSite=Strict"
    COOKIE_FLAGS_2: "session_cookie Secure HttpOnly SameSite=Strict"
    COOKIE_FLAGS_3: "auth_cookie Secure HttpOnly SameSite=Strict"
    COOKIE_AUTO_SECURE_FLAG: "yes"
    ```

=== "API 的自定义头"

    一个带有自定义头的 API 服务配置：

    ```yaml
    CUSTOM_HEADER: "API-Version: 1.2.3"
    CUSTOM_HEADER_2: "Access-Control-Max-Age: 86400"
    CONTENT_SECURITY_POLICY: "default-src 'none'; frame-ancestors 'none'"
    REMOVE_HEADERS: "Server X-Powered-By X-AspNet-Version X-Runtime"
    ```

=== "内容安全策略 - 报告模式"

    用于在不破坏功能的情况下测试 CSP 的配置：

    ```yaml
    CONTENT_SECURITY_POLICY: "default-src 'self'; script-src 'self' https://trusted-cdn.example.com; img-src 'self' data: https://*.example.com; style-src 'self' 'unsafe-inline' https://trusted-cdn.example.com; connect-src 'self' https://api.example.com; object-src 'none'; frame-ancestors 'self'; form-action 'self'; base-uri 'self'; report-uri https://example.com/csp-reports"
    CONTENT_SECURITY_POLICY_REPORT_ONLY: "yes"
    ```

## HTML injection

STREAM 支持 :x:

HTML 注入插件允许您无缝地将自定义 HTML 代码添加到您网站页面的 `</body>` 或 `</head>` 结束标签之前。此功能对于添加分析脚本、跟踪像素、自定义 JavaScript、CSS 样式或其他第三方集成非常有用，而无需修改您网站的源代码。

**工作原理：**

1.  当您的网站提供页面服务时，BunkerWeb 会检查 HTML 响应。
2.  如果您配置了 body 注入，BunkerWeb 会在 `</body>` 结束标签之前插入您的自定义 HTML 代码。
3.  如果您配置了 head 注入，BunkerWeb 会在 `</head>` 结束标签之前插入您的自定义 HTML 代码。
4.  此插入操作会自动应用于您网站提供的所有 HTML 页面。
5.  这使您无需修改应用程序代码即可添加脚本、样式或其他元素。
6.  反机器人（antibot）挑战页面和 BunkerWeb 的错误页面不会被修改：这些页面由 BunkerWeb 生成，其内容安全策略（CSP）无论如何都会阻止注入的代码。

### 如何使用

请按照以下步骤配置和使用 HTML 注入功能：

1.  **准备您的自定义 HTML：** 决定要注入到页面中的 HTML 代码。
2.  **选择注入位置：** 确定您需要在 `<head>` 部分、`<body>` 部分还是两者都注入代码。
3.  **配置设置：** 将您的自定义 HTML 添加到适当的设置中 (`INJECT_HEAD` 和/或 `INJECT_BODY`)。
4.  **让 BunkerWeb 处理其余部分：** 配置完成后，HTML 将自动注入到所有提供的 HTML 页面中。

### 配置设置

| 设置          | 默认值 | 上下文    | 多选 | 描述                                                       |
| ------------- | ------ | --------- | ---- | ---------------------------------------------------------- |
| `INJECT_HEAD` |        | multisite | 否   | **头部 HTML 代码：** 在 `</head>` 标签前注入的 HTML 代码。 |
| `INJECT_BODY` |        | multisite | 否   | **主体 HTML 代码：** 在 `</body>` 标签前注入的 HTML 代码。 |

`INJECT_HEAD` 和 `INJECT_BODY` 的值按原样作为 HTML 插入：引号和反斜杠无需额外进行 NGINX 转义。如果您之前手动添加了 `\'` 作为临时解决方法，请删除其中的反斜杠。请保留配置格式（如 YAML）要求的转义；NGINX 的 `$variable` 变量展开行为保持不变。

!!! tip "最佳实践"
    - 出于性能考虑，请将 JavaScript 文件放在 body 的末尾，以防止渲染阻塞。
    - 将 CSS 和关键的 JavaScript 放在 head 部分，以避免出现无样式内容的闪烁。
    - 请谨慎处理可能破坏您网站功能的注入内容。

!!! info "常见用例"
    - 添加分析脚本（如 Google Analytics、Matomo）
    - 集成聊天小部件或客户支持工具
    - 为营销活动添加跟踪像素
    - 添加自定义 CSS 样式或 JavaScript 功能
    - 无需修改应用程序代码即可引入第三方库

### 配置示例

=== "谷歌分析"

    将谷歌分析跟踪添加到您的网站：

    ```yaml
    INJECT_HEAD: ""
    INJECT_BODY: "<script async src=\"https://www.googletagmanager.com/gtag/js?id=G-XXXXXXXXXX\"></script><script>window.dataLayer = window.dataLayer || [];function gtag(){dataLayer.push(arguments);}gtag('js', new Date());gtag('config', 'G-XXXXXXXXXX');</script>"
    ```

=== "自定义样式"

    向您的网站添加自定义 CSS 样式：

    ```yaml
    INJECT_HEAD: "<style>body { font-family: 'Arial', sans-serif; } .custom-element { color: blue; }</style>"
    INJECT_BODY: ""
    ```

=== "多个集成"

    同时添加自定义样式和 JavaScript：

    ```yaml
    INJECT_HEAD: "<style>body { font-family: 'Arial', sans-serif; } .notification-banner { background: #f8f9fa; padding: 10px; text-align: center; }</style>"
    INJECT_BODY: "<script src=\"https://cdn.example.com/js/widget.js\"></script><script>initializeWidget('your-api-key');</script>"
    ```

=== "Cookie 同意横幅"

    添加一个简单的 Cookie 同意横幅：

    ```yaml
    INJECT_HEAD: "<style>.cookie-banner { position: fixed; bottom: 0; left: 0; right: 0; background: #f1f1f1; padding: 20px; text-align: center; z-index: 1000; } .cookie-banner button { background: #4CAF50; border: none; color: white; padding: 10px 20px; cursor: pointer; }</style>"
    INJECT_BODY: "<div id=\"cookie-banner\" class=\"cookie-banner\">本网站使用 Cookie 以确保您获得最佳体验。 <button onclick=\"acceptCookies()\">接受</button></div><script>function acceptCookies() { document.getElementById('cookie-banner').style.display = 'none'; localStorage.setItem('cookies-accepted', 'true'); } if(localStorage.getItem('cookies-accepted') === 'true') { document.getElementById('cookie-banner').style.display = 'none'; }</script>"
    ```

## LDAP SSO <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


如需更详细的指南，请参阅[高级用法](advanced.md#ldap-sso-pro)文档。

STREAM 支持 :x:

LDAP-based single sign-on plugin with session-backed authentication.

| 参数                              | 默认值                                                                                                                  | 上下文    | 可重复 | 描述                                                                                                                                                                                                       |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | --------- | ------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_LDAP`                        | `no`                                                                                                                    | multisite | 否     | Enable or disable LDAP SSO authentication.                                                                                                                                                                 |
| `LDAP_HOST`                       |                                                                                                                         | multisite | 否     | LDAP server hostname or IP address.                                                                                                                                                                        |
| `LDAP_PORT`                       | `389`                                                                                                                   | multisite | 否     | LDAP server port (389 for LDAP/STARTTLS, 636 for LDAPS).                                                                                                                                                   |
| `LDAP_LDAPS`                      | `no`                                                                                                                    | multisite | 否     | Use LDAPS (TLS from connection start).                                                                                                                                                                     |
| `LDAP_STARTTLS`                   | `no`                                                                                                                    | multisite | 否     | Use STARTTLS upgrade on LDAP connection.                                                                                                                                                                   |
| `LDAP_SSL_VERIFY`                 | `yes`                                                                                                                   | multisite | 否     | Verify server TLS certificate.                                                                                                                                                                             |
| `LDAP_TIMEOUT`                    | `10000`                                                                                                                 | multisite | 否     | LDAP socket timeout in milliseconds.                                                                                                                                                                       |
| `LDAP_KEEPALIVE_TIMEOUT`          | `60000`                                                                                                                 | multisite | 否     | LDAP keepalive timeout in milliseconds.                                                                                                                                                                    |
| `LDAP_KEEPALIVE_POOL_SIZE`        | `10`                                                                                                                    | multisite | 否     | LDAP keepalive connection pool size.                                                                                                                                                                       |
| `LDAP_KEEPALIVE_POOL_NAME`        |                                                                                                                         | multisite | 否     | Optional custom LDAP keepalive pool name.                                                                                                                                                                  |
| `LDAP_BIND_DN`                    |                                                                                                                         | multisite | 否     | Optional service account DN used to perform LDAP user searches.                                                                                                                                            |
| `LDAP_BIND_PASSWORD`              |                                                                                                                         | multisite | 否     | Password for LDAP Bind DN service account.                                                                                                                                                                 |
| `LDAP_USER_SEARCH_BASE_DN`        |                                                                                                                         | multisite | 否     | Base DN for user discovery search (enables enterprise search mode when set).                                                                                                                               |
| `LDAP_USER_SEARCH_FILTER`         | `(&(objectClass=person)(\|(uid={username})(mail={username})(sAMAccountName={username})(userPrincipalName={username})))` | multisite | 否     | LDAP user search filter template. Use {username} placeholder.                                                                                                                                              |
| `LDAP_AUTHZ_FILTER`               |                                                                                                                         | multisite | 否     | Optional extra LDAP authorization filter (AND-ed with user search filter).                                                                                                                                 |
| `LDAP_USER_SEARCH_SCOPE`          | `subtree`                                                                                                               | multisite | 否     | LDAP search scope for user lookup.                                                                                                                                                                         |
| `LDAP_USER_SEARCH_DEREF_ALIASES`  | `always`                                                                                                                | multisite | 否     | LDAP alias dereferencing mode during user lookup.                                                                                                                                                          |
| `LDAP_USER_SEARCH_SIZE_LIMIT`     | `10`                                                                                                                    | multisite | 否     | Maximum number of LDAP entries returned by user search.                                                                                                                                                    |
| `LDAP_USER_SEARCH_TIME_LIMIT`     | `10`                                                                                                                    | multisite | 否     | Maximum LDAP user search time in seconds.                                                                                                                                                                  |
| `LDAP_USER_SEARCH_ATTRIBUTES`     | `dn`                                                                                                                    | multisite | 否     | Attributes requested during user search (space separated).                                                                                                                                                 |
| `LDAP_USER_SEARCH_DN_FIELD`       | `object_name`                                                                                                           | multisite | 否     | Preferred field name in search response to extract user DN (e.g. object_name, dn).                                                                                                                         |
| `LDAP_USER_SEARCH_REQUIRE_UNIQUE` | `yes`                                                                                                                   | multisite | 否     | Require exactly one search result before authenticating user.                                                                                                                                              |
| `LDAP_USER_DN_TEMPLATE`           | `uid={username},ou=people,dc=example,dc=com`                                                                            | multisite | 否     | User DN template used for direct bind fallback. Must include {username} when set.                                                                                                                          |
| `LDAP_USERNAME_REGEX`             | `^[A-Za-z0-9@._-]+$`                                                                                                    | multisite | 否     | PCRE regex used to validate submitted usernames.                                                                                                                                                           |
| `LDAP_LOGIN_PATH`                 | `/ldap/login`                                                                                                           | multisite | 否     | Login page path exposed by the LDAP plugin.                                                                                                                                                                |
| `LDAP_LOGOUT_PATH`                | `/ldap/logout`                                                                                                          | multisite | 否     | Logout path exposed by the LDAP plugin.                                                                                                                                                                    |
| `LDAP_SESSION_TTL`                | `3600`                                                                                                                  | multisite | 否     | LDAP session validity duration in seconds.                                                                                                                                                                 |
| `LDAP_REALM`                      | `LDAP SSO`                                                                                                              | multisite | 否     | Authentication realm displayed on LDAP login form.                                                                                                                                                         |
| `LDAP_USER_HEADER`                | `X-User`                                                                                                                | multisite | 否     | Header to pass authenticated username to upstream (empty to disable).                                                                                                                                      |
| `LDAP_EMAIL_HEADER`               | `X-Email`                                                                                                               | multisite | 否     | Header to pass the user email to upstream (empty to disable). Requires search mode and the email attribute returned by the directory.                                                                      |
| `LDAP_EMAIL_ATTRIBUTE`            | `mail`                                                                                                                  | multisite | 否     | LDAP attribute used for the email header (e.g. mail).                                                                                                                                                      |
| `LDAP_GROUPS_HEADER`              | `X-Groups`                                                                                                              | multisite | 否     | Header to pass the user groups to upstream (empty to disable). Requires search mode and the groups attribute returned by the directory.                                                                    |
| `LDAP_GROUPS_ATTRIBUTE`           | `memberOf`                                                                                                              | multisite | 否     | LDAP attribute used for the groups header (e.g. memberOf).                                                                                                                                                 |
| `LDAP_GROUPS_VALUE`               | `cn`                                                                                                                    | multisite | 否     | How to serialize group values: 'cn' forwards only the first RDN value (group name, recommended with a comma separator), 'dn' forwards full group DNs (use a non-comma separator since DNs contain commas). |
| `LDAP_GROUPS_SEPARATOR`           | `,`                                                                                                                     | multisite | 否     | Separator used to join multiple group values in the groups header.                                                                                                                                         |
| `LDAP_NAME_HEADER`                | `X-Name`                                                                                                                | multisite | 否     | Header to pass the user display name to upstream (empty to disable). Requires search mode and the display name attribute returned by the directory.                                                        |
| `LDAP_NAME_ATTRIBUTE`             | `displayName`                                                                                                           | multisite | 否     | LDAP attribute used for the display name header (e.g. displayName, cn).                                                                                                                                    |
| `LDAP_REDIRECT_AFTER_LOGIN`       | `/`                                                                                                                     | multisite | 否     | Fallback relative path after successful login when no redirect target is provided.                                                                                                                         |
| `LDAP_REDIRECT_AFTER_LOGOUT`      | `/`                                                                                                                     | multisite | 否     | Relative path to redirect users to after logout.                                                                                                                                                           |

## Let's Encrypt

STREAM 支持 :white_check_mark:

Let's Encrypt 插件通过自动化创建、续订和配置来自 Let's Encrypt 的免费证书，简化了 SSL/TLS 证书管理。此功能可为您的网站启用安全的 HTTPS 连接，无需手动管理证书的复杂性，从而降低成本和管理开销。

**工作原理：**

1.  启用后，BunkerWeb 会自动检测为您的网站配置的域名。
2.  BunkerWeb 从 Let's Encrypt 的证书颁发机构请求免费的 SSL/TLS 证书。
3.  通过 HTTP 验证（证明您控制网站）或 DNS 验证（证明您控制域名的 DNS）来验证域名所有权。
4.  证书会自动为您的域名安装和配置。
5.  BunkerWeb 会在证书到期前在后台处理续订事宜，确保 HTTPS 的持续可用性。
6.  整个过程完全自动化，初次设置后几乎无需干预。

!!! info "先决条件"
    要使用此功能，请确保为每个域名配置了正确的 DNS **A 记录**，指向 BunkerWeb 可访问的公共 IP 地址。没有正确的 DNS 配置，域名验证过程将失败。

### 如何使用

请按照以下步骤配置和使用 Let's Encrypt 功能：

1.  **启用该功能：** 将 `AUTO_LETS_ENCRYPT` 设置为 `yes` 以启用自动证书颁发和续订。
2.  **提供联系电子邮件（建议填写）：** 使用 `EMAIL_LETS_ENCRYPT` 设置输入您的电子邮件地址，以便 Let's Encrypt 在证书即将过期时提醒您。如果留空，BunkerWeb 会在没有地址的情况下注册（使用 Certbot 的 `--register-unsafely-without-email` 选项），但您将不会收到任何提醒或恢复邮件。
3.  **选择证书颁发机构：** 将 `LETS_ENCRYPT_SERVER` 设置为 `letsencrypt`（默认）或 `zerossl`。
4.  **提供 ZeroSSL 凭据（如需要）：** 使用 `zerossl` 时，请设置 `EMAIL_LETS_ENCRYPT` 或 `LETS_ENCRYPT_ZEROSSL_API_KEY`，以便 `zerossl-bot` 获取 EAB 凭据。
5.  **选择验证类型：** 使用 `LETS_ENCRYPT_CHALLENGE` 设置选择 `http` 或 `dns` 验证。
6.  **配置 DNS 提供商：** 如果使用 DNS 验证，请指定您的 DNS 提供商和凭据。
7.  **选择证书配置文件：** 使用 `LETS_ENCRYPT_PROFILE` 设置选择您偏好的证书配置文件（classic、tlsserver 或 shortlived）。
8.  **让 BunkerWeb 处理其余部分：** 配置完成后，证书将根据需要自动颁发、安装和续订。

!!! tip "证书配置文件"
    Let's Encrypt 为不同的用例提供了不同的证书配置文件：

    - **classic**：通用证书，有效期为 90 天，最多 100 个名称（默认）
    - **tlsserver**：针对 TLS 服务器身份验证进行了优化，有效期为 45 天，最多 25 个名称，有效负载更小
    - **shortlived**：增强安全性，有效期为 160 小时，最多 25 个名称，适用于自动化环境
    - **custom**：如果您的 ACME 服务器支持不同的配置文件，请使用 `LETS_ENCRYPT_CUSTOM_PROFILE` 进行设置。

!!! info "配置文件可用性"
    请注意，`tlsserver` 和 `shortlived` 配置文件目前可能并非在所有环境或所有 ACME 客户端中都可用。`classic` 配置文件具有最广泛的兼容性，推荐给大多数用户。如果所选的配置文件不可用，系统将自动回退到 `classic` 配置文件。

### 配置设置

| 设置                                        | 默认值        | 上下文    | 多选 | 描述                                                                                                                                                                                 |
| ------------------------------------------- | ------------- | --------- | ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `AUTO_LETS_ENCRYPT`                         | `no`          | multisite | 否   | **启用 Let's Encrypt：** 设置为 `yes` 以启用自动证书颁发和续订。                                                                                                                     |
| `LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` | `yes` | multisite | no | **禁用公共后缀：** 拒绝为匹配[公共后缀列表](https://publicsuffix.org/)的域请求证书（推荐）。仅在明确需要为裸公共后缀签发证书时关闭。 |
| `LETS_ENCRYPT_PASSTHROUGH`                  | `no`          | multisite | 否   | **传递 Let's Encrypt 请求：** 设置为 `yes` 以将 Let's Encrypt 请求传递给 Web 服务器。当 BunkerWeb 位于处理 SSL 的另一个反向代理前面时，此功能很有用。                                |
| `EMAIL_LETS_ENCRYPT`                        | `-`           | multisite | 否   | **联系电子邮件：** 用于 Let's Encrypt 到期提醒的电子邮件地址。只有在接受不接收任何警报或恢复邮件的情况下才可留空（此时 Certbot 会使用 `--register-unsafely-without-email` 注册）。   |
| `LETS_ENCRYPT_SERVER`                       | `letsencrypt` | multisite | 否   | **证书颁发机构：** 选择用于签发证书的 ACME 服务器。可选值：`letsencrypt` 或 `zerossl`。                                                                                              |
| `LETS_ENCRYPT_ZEROSSL_API_KEY`              |               | multisite | 否   | **ZeroSSL API 密钥：** 当 `LETS_ENCRYPT_SERVER=zerossl` 时由 `zerossl-bot` 使用的可选密钥。若为空，则使用 `EMAIL_LETS_ENCRYPT` 获取 EAB 凭据。                                       |
| `LETS_ENCRYPT_ZEROSSL_API_RETRY`            | `3`           | multisite | 否   | **ZeroSSL API 重试次数：** `zerossl-bot` 发起 ZeroSSL API 请求时的重试次数（`0` 表示禁用重试）。                                                                                     |
| `LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY`      | `2s`          | multisite | 否   | **ZeroSSL API 重试延迟：** `zerossl-bot` 中 ZeroSSL API 重试之间的延迟秒数。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。                                         |
| `LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT`  | `5s`          | multisite | 否   | **ZeroSSL API 连接超时：** `zerossl-bot` 中 ZeroSSL API 调用的连接超时时间（秒）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。                                   |
| `LETS_ENCRYPT_ZEROSSL_API_MAX_TIME`         | `20s`         | multisite | 否   | **ZeroSSL API 最大时长：** `zerossl-bot` 中每次 ZeroSSL API 调用允许的最大总时长（秒）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。                             |
| `LETS_ENCRYPT_CHALLENGE`                    | `http`        | multisite | 否   | **验证类型：** 用于验证域名所有权的方法。选项：`http` 或 `dns`。                                                                                                                     |
| `LETS_ENCRYPT_DNS_PROVIDER`                 |               | multisite | 否   | **DNS 提供商：** 使用 DNS 验证时，要使用的 DNS 提供商（例如 cloudflare、route53、digitalocean）。                                                                                    |
| `LETS_ENCRYPT_DNS_PROPAGATION`              | `default`     | multisite | 否   | **DNS 传播：** 等待 DNS 传播的时间（秒）。如果未提供值，则使用提供商的默认传播时间。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。                                 |
| `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM`          |               | multisite | 是   | **凭证项：** 用于 DNS 提供商身份验证的配置项（例如 `cloudflare_api_token 123456`）。请依次写入键、空白字符和值，并且不要为键加引号。值可以是原始文本、base64 编码或 JSON 对象。                                                      |
| `LETS_ENCRYPT_DNS_CREDENTIAL_DECODE_BASE64` | `yes`         | multisite | 否   | **自动解码 Base64 DNS 凭据：** 启用后自动解码 base64 编码的 DNS 提供商凭据（`rfc2136` 提供商除外）。如果凭据故意为 base64，请设置为 `no`。                                           |
| `USE_LETS_ENCRYPT_WILDCARD`                 | `no`          | multisite | 否   | **通配符证书：** 设置为 `yes` 时，为所有域名创建通配符证书。仅适用于 DNS 验证。                                                                                                      |
| `USE_LETS_ENCRYPT_STAGING`                  | `no`          | multisite | 否   | **使用测试环境：** 设置为 `yes` 时，使用 Let's Encrypt 的测试环境进行测试。测试环境的速率限制较高，但生成的证书不受浏览器信任。                                                      |
| `LETS_ENCRYPT_CLEAR_OLD_CERTS`              | `no`          | global    | 否   | **清除旧证书：** 设置为 `yes` 时，在续订期间删除不再需要的旧证书。                                                                                                                   |
| `LETS_ENCRYPT_CONCURRENT_REQUESTS`          | `no`          | global    | 否   | **并发请求：** 设置为 `yes` 时，certbot-new 将并发发起证书请求。请谨慎使用以避免速率限制。                                                                                           |
| `LETS_ENCRYPT_PROFILE`                      | `classic`     | multisite | 否   | **证书配置文件：** 选择要使用的证书配置文件。选项：`classic`（通用）、`tlsserver`（针对 TLS 服务器优化）或 `shortlived`（160 小时证书）。                                                |
| `LETS_ENCRYPT_CUSTOM_PROFILE`               |               | multisite | 否   | **自定义证书配置文件：** 如果您的 ACME 服务器支持非标准配置文件，请输入自定义证书配置文件。如果设置了此项，它将覆盖 `LETS_ENCRYPT_PROFILE`。                                         |
| `LETS_ENCRYPT_MAX_RETRIES`                  | `0`           | multisite | 否   | **最大重试次数：** 证书生成失败时重试的次数。设置为 `0` 以禁用重试。用于处理临时网络问题或 API 速率限制。                                                                            |
| `LETS_ENCRYPT_MAX_LOG_BACKUPS`              | `50`          | global    | 否   | **Certbot 日志备份上限：** Certbot 每个任务保留的轮转 `letsencrypt.log` 备份数量。Certbot 自带的默认值 `1000` 很容易迅速堆积；`50` 是一个更合理的上限。设置为 `0` 时仅保留当前日志。 |

!!! info "信息和行为"
    - `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM` 设置是一个多选设置，可用于为 DNS 提供商设置多个项目。这些项目将保存为缓存文件，Certbot 将从中读取凭据。
    - 如果未提供 `LETS_ENCRYPT_DNS_PROPAGATION` 设置，则使用提供商的默认传播时间。
    - 只要您从外部打开 `80/tcp` 端口，使用 `http` 验证的完全 Let's Encrypt 自动化就可以在流模式下工作。使用 `LISTEN_STREAM_PORT_SSL` 设置来选择您的侦听 SSL/TLS 端口。
    - 如果 `LETS_ENCRYPT_PASSTHROUGH` 设置为 `yes`，BunkerWeb 将不会自行处理 ACME 验证请求，而是将它们传递给后端 Web 服务器。这在 BunkerWeb 作为反向代理位于已配置为处理 Let's Encrypt 验证的另一台服务器前面的场景中很有用。只有不带查询字符串、对 `/.well-known/acme-challenge/` 下单个令牌的精确 `GET` 或 `HEAD` 请求才会被豁免：带查询字符串的请求会经过常规检查。该请求随后会被加入白名单，并且不经任何其他检查直接到达后端：该请求会跳过反机器人（antibot）、黑名单、请求速率限制、Basic Auth 和封禁检查（连接数限制仍然生效，由 NGINX 执行），这比本地提供的验证请求跳过的检查更多。只有在 `USE_WHITELIST` 为 `yes`（默认值）时，ModSecurity 才会同样被跳过，因为对白名单客户端关闭它的规则只在此时才会生成。更深的路径、其他方法以及不符合令牌格式的名称仍会接受常规检查。后端还会收到所请求的 `Host`，即使 `REVERSE_PROXY_CUSTOM_HOST` 设置为固定名称也是如此，因为验证是针对该名称进行的（使用 NGINX 变量的值仍然适用）。

!!! tip "HTTP 与 DNS 验证"
    **HTTP 验证** 更容易设置，并且适用于大多数网站：

    - 要求您的网站在端口 80 上可公开访问
    - 由 BunkerWeb 自动配置
    - 不能用于通配符证书

    **DNS 验证** 提供更大的灵活性，并且是通配符证书所必需的：

    - 即使您的网站无法公开访问也能正常工作
    - 需要 DNS 提供商的 API 凭据
    - 通配符证书（例如 *.example.com）所必需
    - 在端口 80 被阻止或不可用时很有用

!!! warning "通配符证书"
    通配符证书仅适用于 DNS 验证。如果要使用它们，必须将 `USE_LETS_ENCRYPT_WILDCARD` 设置为 `yes` 并正确配置您的 DNS 提供商凭据。

!!! warning "速率限制"
    Let's Encrypt 对证书颁发施加速率限制。在测试配置时，通过将 `USE_LETS_ENCRYPT_STAGING` 设置为 `yes` 来使用测试环境，以避免达到生产环境的速率限制。测试证书不受浏览器信任，但对于验证您的设置很有用。

### 支持的 DNS 提供商

Let's Encrypt 插件通过 [certbot-dns-multi](https://github.com/alexzorin/certbot-dns-multi) 执行 DNS-01 验证，该组件内嵌 [lego](https://go-acme.github.io/lego/dns/) 的 DNS 提供者，因此支持 lego 的全部 200 多家 DNS 提供商，不限于下表。将 `LETS_ENCRYPT_DNS_PROVIDER` 设为提供商代码，通过 `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM` 提供凭据。

凭据可使用下表中保留兼容的历史键名，或原生 lego 环境变量名（例如 Cloudflare 的 `CF_DNS_API_TOKEN`）。在 lego 变量名后添加 `_FILE` 可从文件读取值。完整提供商列表和各自接受的变量见 [lego DNS 提供商文档](https://go-acme.github.io/lego/dns/)。

| 提供商            | 描述             | 强制性设置                                                                                                   | 可选设置                                                                                                                                                                                                                                                     | 文档                                                                                         |
| ----------------- | ---------------- | ------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------- |
| `bunny`           | bunny.net        | `api_key`                                                                                                    |                                                                                                                                                                                                                                                              | [文档](https://github.com/mwt/certbot-dns-bunny/blob/main/README.rst)                        |
| `cloudns`         | ClouDNS          | `auth_id`、`sub_auth_id` 或 `sub_auth_user` 之一<br>以及 `auth_password`                                     |                                                                                                                                                                                                                                                              | [文档](https://github.com/certbot/certbot/blob/master/certbot-dns-cloudns/README.rst)        |
| `cloudflare`      | Cloudflare       | `api_token` 或 `email` 和 `api_key`                                                                          |                                                                                                                                                                                                                                                              | [文档](https://certbot-dns-cloudflare.readthedocs.io/en/stable/)                             |
| `desec`           | deSEC            | `token`                                                                                                      |                                                                                                                                                                                                                                                              | [文档](https://github.com/desec-io/certbot-dns-desec/blob/main/README.md)                    |
| `digitalocean`    | DigitalOcean     | `token`                                                                                                      |                                                                                                                                                                                                                                                              | [文档](https://certbot-dns-digitalocean.readthedocs.io/en/stable/)                           |
| `domainoffensive` | Domain-Offensive | `api_token`                                                                                                  |                                                                                                                                                                                                                                                              | [文档](https://github.com/domainoffensive/certbot-dns-domainoffensive/blob/master/README.md) |
| `domeneshop`      | Domeneshop       | `client_token`<br>`client_secret`                                                                            |                                                                                                                                                                                                                                                              | [文档](https://github.com/domeneshop/certbot-dns-domeneshop/blob/master/README.rst)          |
| `dnsimple`        | DNSimple         | `token`                                                                                                      |                                                                                                                                                                                                                                                              | [文档](https://certbot-dns-dnsimple.readthedocs.io/en/stable/)                               |
| `dnsmadeeasy`     | DNS Made Easy    | `api_key`<br>`secret_key`                                                                                    |                                                                                                                                                                                                                                                              | [文档](https://certbot-dns-dnsmadeeasy.readthedocs.io/en/stable/)                            |
| `duckdns`         | DuckDNS          | `duckdns_token`                                                                                              |                                                                                                                                                                                                                                                              | [文档](https://github.com/infinityofspace/certbot_dns_duckdns/blob/main/Readme.md)           |
| `dynu`            | Dynu             | `auth_token`                                                                                                 |                                                                                                                                                                                                                                                              | [文档](https://github.com/bikram990/certbot-dns-dynu/blob/main/README.md)                    |
| `gandi`           | Gandi            | `token`                                                                                                      | `sharing_id`                                                                                                                                                                                                                                                 | [文档](https://github.com/bunkerity/certbot-plugin-gandi)                                    |
| `gehirn`          | Gehirn DNS       | `api_token`<br>`api_secret`                                                                                  |                                                                                                                                                                                                                                                              | [文档](https://certbot-dns-gehirn.readthedocs.io/en/stable/)                                 |
| `godaddy`         | GoDaddy          | `key`<br>`secret`                                                                                            | `ttl` (默认: `600`)                                                                                                                                                                                                                                          | [文档](https://github.com/miigotu/certbot-dns-godaddy/blob/main/README.md)                   |
| `google`          | Google Cloud     | `project_id`<br>`private_key_id`<br>`private_key`<br>`client_email`<br>`client_id`<br>`client_x509_cert_url` | `type` (默认: `service_account`)<br>`auth_uri` (默认: `https://accounts.google.com/o/oauth2/auth`)<br>`token_uri` (默认: `https://accounts.google.com/o/oauth2/token`)<br>`auth_provider_x509_cert_url` (默认: `https://www.googleapis.com/oauth2/v1/certs`) | [文档](https://certbot-dns-google.readthedocs.io/en/stable/)                                 |
| `hetzner`         | Hetzner          | `api_token`                                                                                                  |                                                                                                                                                                                                                                                              | [文档](https://github.com/ctrlaltcoop/certbot-dns-hetzner/blob/main/README.md)               |
| `infomaniak`      | Infomaniak       | `token`                                                                                                      |                                                                                                                                                                                                                                                              | [文档](https://github.com/infomaniak/certbot-dns-infomaniak/blob/main/README.rst)            |
| `ionos`           | IONOS            | `prefix`<br>`secret`                                                                                         | `endpoint` (默认: `https://api.hosting.ionos.com`)                                                                                                                                                                                                           | [文档](https://github.com/helgeerbe/certbot-dns-ionos/blob/master/README.md)                 |
| `linode`          | Linode           | `key`                                                                                                        |                                                                                                                                                                                                                                                              | [文档](https://certbot-dns-linode.readthedocs.io/en/stable/)                                 |
| `luadns`          | LuaDNS           | `email`<br>`token`                                                                                           |                                                                                                                                                                                                                                                              | [文档](https://certbot-dns-luadns.readthedocs.io/en/stable/)                                 |
| `njalla`          | Njalla           | `token`                                                                                                      |                                                                                                                                                                                                                                                              | [文档](https://github.com/chaptergy/certbot-dns-njalla/blob/main/README.md)                  |
| `nsone`           | NS1              | `api_key`                                                                                                    |                                                                                                                                                                                                                                                              | [文档](https://certbot-dns-nsone.readthedocs.io/en/stable/)                                  |
| `ovh`             | OVH              | `application_key`<br>`application_secret`<br>`consumer_key`                                                  | `endpoint` (默认: `ovh-eu`)                                                                                                                                                                                                                                  | [文档](https://certbot-dns-ovh.readthedocs.io/en/stable/)                                    |
| `pdns`            | PowerDNS         | `endpoint`<br>`api_key`<br>`server_id` (default: `localhost`)<br>`disable_notify` (default: `false`)         |                                                                                                                                                                                                                                                              | [Documentation](https://github.com/kaechele/certbot-dns-pdns/blob/main/README.md)            |
| `porkbun`         | Porkbun          | `api_key`<br>`secret_api_key`                                                                                |                                                                                                                                                                                                                                                              | [文档](https://github.com/infinityofspace/certbot_dns_porkbun/blob/main/Readme.md)             |
| `rfc2136`         | RFC 2136         | `server`<br>`name`<br>`secret`                                                                               | `port` (默认: `53`)<br>`algorithm` (默认: `HMAC-SHA512`)<br>`sign_query` (默认: `false`)                                                                                                                                                                     | [文档](https://certbot-dns-rfc2136.readthedocs.io/en/stable/)                                |
| `route53`         | Amazon Route 53  | `access_key_id`<br>`secret_access_key`                                                                       |                                                                                                                                                                                                                                                              | [文档](https://certbot-dns-route53.readthedocs.io/en/stable/)                                |
| `sakuracloud`     | Sakura Cloud     | `api_token`<br>`api_secret`                                                                                  |                                                                                                                                                                                                                                                              | [文档](https://certbot-dns-sakuracloud.readthedocs.io/en/stable/)                            |
| `scaleway`        | Scaleway         | `application_token`                                                                                          |                                                                                                                                                                                                                                                              | [文档](https://github.com/vanonox/certbot-dns-scaleway/blob/main/README.rst)                 |
| `transip`         | TransIP          | `key_file`<br>`username`                                                                                     |                                                                                                                                                                                                                                                              | [文档](https://certbot-dns-transip.readthedocs.io/en/stable/)                                |

!!! info "其他提供商和 lego 凭据名称"
    上表列出 BunkerWeb 以往记录的提供商，旧凭据键仍有效。其他 lego 提供商也可使用：将其代码作为 `LETS_ENCRYPT_DNS_PROVIDER`，把 lego 环境变量名作为 `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM` 条目（见 [lego 文档](https://go-acme.github.io/lego/dns/)）。部分旧代码有映射，两种写法均接受：`google` → `gcloud`、`nsone` → `ns1`、`gandi` → `gandiv5`、`rfc2136` → `dnsupdate`、`domainoffensive` → `dode`。

### 配置示例

=== "基本 HTTP 验证"

    使用 HTTP 验证为单个域进行简单配置：

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "http"
    ```

=== "使用通配符的 Cloudflare DNS"

    使用 Cloudflare DNS 为通配符证书进行配置：

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "cloudflare"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "api_token YOUR_API_TOKEN"
    USE_LETS_ENCRYPT_WILDCARD: "yes"
    ```

=== "AWS Route53 配置"

    使用 Amazon Route53 进行 DNS 验证的配置：

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "route53"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "aws_access_key_id YOUR_ACCESS_KEY"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_2: "aws_secret_access_key YOUR_SECRET_KEY"
    ```

=== "使用测试环境和重试进行测试"

    使用测试环境和增强的重试设置进行测试的配置：

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "http"
    USE_LETS_ENCRYPT_STAGING: "yes"
    LETS_ENCRYPT_MAX_RETRIES: "5"
    ```

=== "具有自定义传播时间的 DigitalOcean"

    使用 DigitalOcean DNS 并设置更长传播等待时间的配置：

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "digitalocean"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "token YOUR_API_TOKEN"
    LETS_ENCRYPT_DNS_PROPAGATION: "120"
    ```

=== "Google Cloud DNS"

    使用 Google Cloud DNS 和服务帐户凭据的配置：

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "google"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "project_id your-project-id"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_2: "private_key_id your-private-key-id"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_3: "private_key your-private-key"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_4: "client_email your-service-account-email"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_5: "client_id your-client-id"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_6: "client_x509_cert_url your-cert-url"
    ```

### 公网 IPv4 证书

SERVER_NAME 中的公网 IPv4 地址需要 LETS_ENCRYPT_SERVER=letsencrypt、LETS_ENCRYPT_CHALLENGE=http 和 LETS_ENCRYPT_PROFILE=shortlived；不接受 IPv6 或非公网地址。

IP 标识符无需 DNS 记录。HTTP-01 要求端口 80 直接到达 BunkerWeb。请保持 DISABLE_DEFAULT_SERVER_STRICT_SNI=no，因为 IP 客户端通常不发送 SNI。无 SNI 时，仅当本地 IPv4 目标地址在 SERVER_NAME 中明确配置且包含于证书的 IP SAN 中，才选择该证书。不会回退到缓存中唯一的 IP 证书：在 NAT 后，本地地址必须匹配配置的公网地址。HTTP Host 无法选择证书。默认服务器自定义证书仍保持优先级。DNS 证书行为和账户存储权限保持不变。

在单站点模式（`MULTISITE=no`）下，`SERVER_NAME` 的其余条目是第一个条目的别名，并且都包含在同一张证书中。向已有证书的服务添加名称（主机名或 IP 地址）时，BunkerWeb 会扩展该证书，并在新名称验证失败时保留当前证书。移除或替换名称，或更改 DNS 凭据、配置文件（profile）、staging 标志或 ACME 服务器，会订购新证书。这样的强制续订会订购到一个临时目录，只有在新证书安装完成后才会替换当前证书，因此订购失败时服务仍使用其当前证书。续订任务还会报告续订后的证书保存到数据库失败（退出状态 `2`，如果有证书已被续订则为 `3`），而不是显示成功。

```env
SERVER_NAME=<PUBLIC_IPV4>
AUTO_LETS_ENCRYPT=yes
LETS_ENCRYPT_SERVER=letsencrypt
LETS_ENCRYPT_CHALLENGE=http
LETS_ENCRYPT_PROFILE=shortlived
DISABLE_DEFAULT_SERVER_STRICT_SNI=no
```

## Limit

STREAM 支持 :warning:

BunkerWeb 中的限制插件提供了强大的功能来对您的网站强制执行限制策略，确保公平使用并保护您的资源免受滥用、拒绝服务攻击和过度的资源消耗。这些策略包括：

- **每个 IP 地址的连接数** (流支持 :white_check_mark:)
- **在特定时间段内每个 IP 地址和 URL 的请求数** (流支持 :x:)
- **每个服务的聚合（全局）请求速率，合并所有客户端和 URL** (流支持 :x:)

### 工作原理

1.  **速率限制：** 跟踪来自每个客户端 IP 地址到特定 URL 的请求数。如果客户端超过配置的速率限制，后续请求将被暂时拒绝。
2.  **全局速率限制：** 跟踪对某个服务的总请求数，与客户端 IP 或 URL 无关，保护源/后端容量免受聚合流量峰值的影响。此限制独立于按 IP/URL 的速率限制，并且在其之前进行评估。
3.  **连接限制：** 监控并限制来自每个客户端 IP 地址的并发连接数。可以根据使用的协议（HTTP/1、HTTP/2、HTTP/3 或流）应用不同的连接限制。
4.  在所有情况下，超过定义限制的客户端都会收到一个 HTTP 状态码 **“429 - 请求过多”**，这有助于防止服务器过载。

### 使用步骤

1.  **启用请求速率限制：** 使用 `USE_LIMIT_REQ` 启用请求速率限制，并定义 URL 模式及其相应的速率限制。
2.  **启用全局速率限制：** 使用 `USE_LIMIT_REQ_GLOBAL` 限制某个服务的总聚合请求速率，与客户端 IP 或 URL 无关——适用于保护源容量比按客户端公平更重要的场景。
3.  **启用连接限制：** 使用 `USE_LIMIT_CONN` 启用连接限制，并为不同协议设置最大并发连接数。
4.  **应用精细控制：** 为不同的 URL 创建多个速率限制规则，以便在您的网站上提供不同级别的保护。
5.  **监控有效性：** 使用[Web UI](web-ui.md)查看有关受限请求和连接的统计信息。

### 配置设置

=== "请求速率限制"

    | 设置             | 默认值 | 上下文    | 多选 | 描述                                                                                                                 |
    | ---------------- | ------ | --------- | ---- | -------------------------------------------------------------------------------------------------------------------- |
    | `USE_LIMIT_REQ`  | `yes`  | multisite | 否   | **启用请求限制：** 设置为 `yes` 以启用请求速率限制功能。                                                             |
    | `LIMIT_REQ_URL`  | `/`    | multisite | 是   | **URL 模式：** 将应用速率限制的 URL 模式（PCRE 正则表达式）；使用 `/` 以应用于所有请求。                             |
    | `LIMIT_REQ_RATE` | `2r/s` | multisite | 是   | **速率限制：** 最大请求速率，格式为 `Nr/t`，其中 N 是请求数，t 是时间单位：s（秒）、m（分钟）、h（小时）或 d（天）。 |

    !!! tip "速率限制格式"
        速率限制格式指定为 `Nr/t`，其中：

        -   `N` 是允许的请求数
        -   `r` 是字面上的 'r'（代表 'requests'）
        -   `/` 是字面上的斜杠
        -   `t` 是时间单位：`s`（秒）、`m`（分钟）、`h`（小时）或 `d`（天）

        例如，`5r/m` 表示每个 IP 地址每分钟允许 5 个请求。

    !!! info "跨 worker 的计数精度"
        未使用 Redis 时，对于 `LIMIT_REQ_RATE` 和 `LIMIT_REQ_GLOBAL_RATE`，每个时间窗口不超过 100 个请求时，跨 worker 的计数是精确的：同时到达的请求无法突破限制。每个时间窗口超过 100 个请求时，同时到达的请求可能略微超出限制，因为在每个请求上串行化一长串请求历史的计数器会降低吞吐量。使用 Redis 时，计数始终精确。

=== "全局速率限制"

    | 设置                    | 默认值    | 上下文    | 多选 | 描述                                                                                       |
    | ----------------------- | --------- | --------- | ---- | ------------------------------------------------------------------------------------------ |
    | `USE_LIMIT_REQ_GLOBAL`  | `no`      | multisite | 否   | **启用全局速率限制：** 设置为 `yes` 以限制该服务的总聚合请求速率（所有客户端、所有 URL）。 |
    | `LIMIT_REQ_GLOBAL_RATE` | `1000r/s` | multisite | 否   | **全局速率限制：** 最大聚合请求速率，格式为 `Nr/t`，语法与 `LIMIT_REQ_RATE` 相同。         |

    !!! note "`USE_LIMIT_REQ=no` 会关闭 URL 规则"
        `USE_LIMIT_REQ=no` 会关闭服务的按 URL 规则，即使 `USE_LIMIT_REQ_GLOBAL=yes` 也是如此：全局默认 URL 规则不再适用于它。仍然限制该服务的只有 `USE_LIMIT_REQ_GLOBAL` 的总量上限。

    !!! tip "何时使用全局速率限制"
        按 IP/URL 的速率限制可防止单个恶意客户端的滥用。全局速率限制则保护源服务器本身：无论请求方是谁，都会限制流向某个服务的总吞吐量。当您的后端有已知的容量上限（例如数据库连接池，或响应缓慢的第三方 API）需要防范任何流量峰值（无论合法与否）时，请使用此功能。它会在按 IP/URL 的规则之前进行评估，因此是负载下的第一道防线。

=== "连接限制"

    | 设置                    | 默认值 | 上下文    | 多选 | 描述                                                                              |
    | ----------------------- | ------ | --------- | ---- | --------------------------------------------------------------------------------- |
    | `USE_LIMIT_CONN`        | `yes`  | multisite | 否   | **启用连接限制：** 设置为 `yes` 以启用连接限制功能。                              |
    | `LIMIT_CONN_MAX_HTTP1`  | `10`   | multisite | 否   | **HTTP/1.X 连接数：** 每个 IP 地址的最大并发 HTTP/1.X 连接数。范围：1 至 65535。  |
    | `LIMIT_CONN_MAX_HTTP2`  | `100`  | multisite | 否   | **HTTP/2 流数：** 每个 IP 地址的最大并发 HTTP/2 流数。范围：1 至 65535。          |
    | `LIMIT_CONN_MAX_HTTP3`  | `100`  | multisite | 否   | **HTTP/3 流数：** 每个 IP 地址的最大并发 HTTP/3 流数。范围：1 至 65535。          |
    | `LIMIT_CONN_MAX_STREAM` | `10`   | multisite | 否   | **流连接数：** 每个 IP 地址的最大并发流连接数。范围：1 至 65535。                 |

当 `SECURITY_MODE` 为 `detect` 时，连接限制会被评估并记录（`limiting connections, dry run`），但不会被强制执行。

!!! info "连接限制与请求限制"
    - **连接限制** 限制单个 IP 地址可以维持的并发连接数。
    - **请求速率限制** 限制一个 IP 地址在定义的时间段内可以发出的请求数。

    同时使用这两种方法可以全面防护各种类型的滥用。

!!! warning "设置适当的限制"
    设置过于严格的限制可能会影响合法用户，特别是对于 HTTP/2 和 HTTP/3，浏览器通常会使用多个流。默认值在大多数用例中是平衡的，但请考虑根据您的应用程序需求和用户行为进行调整。

### 配置示例

=== "基本保护"

    一个使用默认设置来保护您整个网站的简单配置：

    ```yaml
    USE_LIMIT_REQ: "yes"
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "2r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "10"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "10"
    ```

=== "保护特定端点"

    针对不同端点设置不同速率限制的配置：

    ```yaml
    USE_LIMIT_REQ: "yes"

    # 针对所有请求的默认规则
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "10r/s"

    # 对登录页面设置更严格的限制
    LIMIT_REQ_URL_2: "^/login"
    LIMIT_REQ_RATE_2: "1r/s"

    # 对 API 设置更严格的限制
    LIMIT_REQ_URL_3: "^/api/"
    LIMIT_REQ_RATE_3: "5r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "10"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "10"
    ```

=== "高流量网站配置"

    为高流量网站调整的配置，具有更宽松的限制：

    ```yaml
    USE_LIMIT_REQ: "yes"

    # 通用限制
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "30r/s"

    # 管理区域保护
    LIMIT_REQ_URL_2: "^/admin/"
    LIMIT_REQ_RATE_2: "5r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "50"
    LIMIT_CONN_MAX_HTTP2: "200"
    LIMIT_CONN_MAX_HTTP3: "200"
    LIMIT_CONN_MAX_STREAM: "30"
    ```

=== "API 服务器配置"

    为 API 服务器优化的配置，速率限制以每分钟请求数表示：

    ```yaml
    USE_LIMIT_REQ: "yes"

    # 公共 API 端点
    LIMIT_REQ_URL: "^/api/public/"
    LIMIT_REQ_RATE: "120r/m"

    # 私有 API 端点
    LIMIT_REQ_URL_2: "^/api/private/"
    LIMIT_REQ_RATE_2: "300r/m"

    # 认证端点
    LIMIT_REQ_URL_3: "^/api/auth"
    LIMIT_REQ_RATE_3: "10r/m"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "20"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "20"
    ```

## Load Balancer <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/cOVp0rAt5nw?si=iVhDio8o8S4F_uag' title='Load Balancer' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

如需更详细的指南，请参阅[高级用法](advanced.md#load-balancer-pro)文档。

STREAM 支持 :x:

Provides load balancing feature to group of upstreams with optional healthchecks.

| 参数                                      | 默认值        | 上下文 | 可重复 | 描述                                                               |
| ----------------------------------------- | ------------- | ------ | ------ | ------------------------------------------------------------------ |
| `LOADBALANCER_HEALTHCHECK_DICT_SIZE`      | `10m`         | global | 否     | Shared dict size (datastore for all healthchecks).                 |
| `LOADBALANCER_UPSTREAM_NAME`              |               | global | 是     | Name of the upstream (used in REVERSE_PROXY_HOST).                 |
| `LOADBALANCER_UPSTREAM_SERVERS`           |               | global | 是     | List of servers/IPs in the server group.                           |
| `LOADBALANCER_UPSTREAM_MODE`              | `round-robin` | global | 是     | Load balancing mode (round-robin or sticky).                       |
| `LOADBALANCER_UPSTREAM_STICKY_METHOD`     | `ip`          | global | 是     | Sticky session method (ip or cookie).                              |
| `LOADBALANCER_UPSTREAM_RESOLVE`           | `no`          | global | 是     | Dynamically resolve upstream hostnames.                            |
| `LOADBALANCER_UPSTREAM_KEEPALIVE`         |               | global | 是     | Number of keepalive connections to cache per worker.               |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIMEOUT` | `60s`         | global | 是     | Keepalive timeout for upstream connections.                        |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIME`    | `1h`          | global | 是     | Keepalive time for upstream connections.                           |
| `LOADBALANCER_HEALTHCHECK_URL`            | `/status`     | global | 是     | The healthcheck URL.                                               |
| `LOADBALANCER_HEALTHCHECK_INTERVAL`       | `2000`        | global | 是     | Healthcheck interval in milliseconds.                              |
| `LOADBALANCER_HEALTHCHECK_TIMEOUT`        | `1000`        | global | 是     | Healthcheck timeout in milliseconds.                               |
| `LOADBALANCER_HEALTHCHECK_FALL`           | `3`           | global | 是     | Number of failed healthchecks before marking the server as down.   |
| `LOADBALANCER_HEALTHCHECK_RISE`           | `1`           | global | 是     | Number of successful healthchecks before marking the server as up. |
| `LOADBALANCER_HEALTHCHECK_VALID_STATUSES` | `200`         | global | 是     | HTTP status considered valid in healthchecks.                      |
| `LOADBALANCER_HEALTHCHECK_CONCURRENCY`    | `10`          | global | 是     | Maximum number of concurrent healthchecks.                         |
| `LOADBALANCER_HEALTHCHECK_TYPE`           | `http`        | global | 是     | Type of healthcheck (http or https).                               |
| `LOADBALANCER_HEALTHCHECK_SSL_VERIFY`     | `yes`         | global | 是     | Verify SSL certificate in healthchecks.                            |
| `LOADBALANCER_HEALTHCHECK_HOST`           |               | global | 是     | Host header for healthchecks (useful for HTTPS).                   |

## Maintenance <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


如需更详细的指南，请参阅[高级用法](advanced.md#maintenance-pro)文档。

STREAM 支持 :x:

Serve a maintenance page instead of forwarding requests to the application.

| 参数              | 默认值 | 上下文    | 可重复 | 描述                                                                                                                                                                                                      |
| ----------------- | ------ | --------- | ------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MAINTENANCE` | `no`   | multisite | 否     | Replace reverse proxy responses with a maintenance page. Ignored on services with USE_UI=yes to preserve Web UI access. Let's Encrypt challenges remain accessible. Customize the page with Custom Pages. |

## Metrics

STREAM 支持 :warning:

指标插件为您的 BunkerWeb 实例提供全面的监控和数据收集功能。此功能使您能够跟踪各种性能指标、安全事件和系统统计信息，从而为您提供有关受保护网站和服务行为及健康状况的宝贵见解。

**工作原理：**

1.  BunkerWeb 在处理请求和响应期间收集关键指标。
2.  这些指标包括被阻止请求的计数器、性能测量以及各种与安全相关的统计信息。
3.  数据高效地存储在内存中，并具有可配置的限制以防止过多的资源使用。
4.  对于多实例设置，可以使用 Redis 来集中和聚合指标数据。
5.  收集到的指标可以通过 API 访问或在[Web UI](web-ui.md)中可视化。
6.  此信息可帮助您识别安全威胁、解决问题并优化您的配置。

### 技术实现

指标插件的工作方式如下：

- 在 NGINX 中使用共享字典，其中 `metrics_datastore` 用于 HTTP，`metrics_datastore_stream` 用于 TCP/UDP 流量
- 利用 LRU 缓存进行高效的内存存储
- 使用计时器在工作进程之间定期同步数据
- 存储有关被阻止请求的详细信息，包括客户端 IP 地址、国家/地区、时间戳、请求详情和阻止原因
- 通过通用的指标收集接口支持插件特定的指标
- 提供用于查询收集到的指标的 API 端点

Redis 中的插件计数器和历史记录按实例主机名、子系统和工作进程隔离。共享 Redis 的每个实例必须使用不同且稳定的主机名。如果无法确定主机名，这些指标将保留在本地。未改变的历史记录不会被重写；响应丢失后重试追加批次不会产生重复记录。

旧计数器仍可读取，不会被复制到每个实例中。当 `METRICS_REDIS_TTL` 大于零时，保留旧计数器现有的过期时间，并为永久旧计数器设置一次该 TTL；升级后的工作进程不会持续续期。设置为 `0` 时，旧计数器按要求永久保留。

### 如何使用

请按照以下步骤配置和使用指标功能：

1.  **启用该功能：** 指标收集默认启用。您可以使用 `USE_METRICS` 设置来控制此功能。
2.  **配置内存分配：** 使用 `METRICS_MEMORY_SIZE` 设置来设置用于指标存储的内存量。
3.  **设置存储限制：** 使用相应的设置定义每个工作进程和 Redis 中要存储的被阻止请求的数量。
4.  **访问数据：** 通过[Web UI](web-ui.md)或 API 端点查看收集到的指标。
5.  **分析信息：** 使用收集到的数据来识别模式、检测安全问题并优化您的配置。

### 收集的指标

指标插件收集以下信息：

1.  **被阻止的请求**：对于每个被阻止的请求，将存储以下数据：
    - 请求 ID 和时间戳
    - 客户端 IP 地址和国家/地区（如果可用）
    - HTTP 方法和 URL
    - HTTP 状态码
    - 用户代理
    - 阻止原因和安全模式
    - 服务器名称
    - 与阻止原因相关的其他数据

2.  **插件计数器**：跟踪活动和事件的各种插件特定计数器。

### API 访问

指标数据可以通过 BunkerWeb 的内部 API 端点访问：

- **端点**：`/metrics/{filter}`
- **方法**：GET
- **描述**：根据指定的过滤器检索指标数据
- **响应格式**：包含所请求指标的 JSON 对象

例如，`/metrics/requests` 返回有关被阻止请求的信息。

!!! info "API 访问配置"
    要通过 API 访问指标，您必须确保：

    1.  API 功能已通过 `USE_API: "yes"` 启用（默认启用）
    2.  您的客户端 IP 包含在 `API_WHITELIST_IP` 设置中（默认为 `127.0.0.0/8`）
    3.  您正在通过配置的端口访问 API（默认为 `5000`，通过 `API_HTTP_PORT` 设置）
    4.  您在 Host 标头中使用了正确的 `API_SERVER_NAME` 值（默认为 `bwapi`）
    5.  如果配置了 `API_TOKEN`，请在请求标头中包含 `Authorization: Bearer <token>`。

    典型请求：

    不带令牌（当未设置 `API_TOKEN` 时）：
    ```bash
    curl -H "Host: bwapi" \
         http://your-bunkerweb-instance:5000/metrics/requests
    ```

    带令牌（当设置了 `API_TOKEN` 时）：
    ```bash
    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         http://your-bunkerweb-instance:5000/metrics/requests
    ```

    如果您已将 `API_SERVER_NAME` 自定义为默认 `bwapi` 以外的值，请在 Host 标头中使用该值。

    对于安全的生产环境，请将 API 访问限制为受信任的 IP，并启用 `API_TOKEN`。

### 配置设置

| 设置                                 | 默认值   | 上下文    | 多选 | 描述                                                                                             |
| ------------------------------------ | -------- | --------- | ---- | ------------------------------------------------------------------------------------------------ |
| `USE_METRICS`                        | `yes`    | multisite | 否   | **启用指标：** 设置为 `yes` 以启用指标的收集和检索。                                             |
| `METRICS_MEMORY_SIZE`                | `16m`    | global    | 否   | **内存大小：** 指标内部存储的大小（例如，`8192`、`16m`、`32m`）。                                |
| `METRICS_MAX_BLOCKED_REQUESTS`       | `1k`     | global    | 否   | **最大被阻止请求数：** 每个工作进程要存储的最大被阻止请求数。支持 `k`/`m` 简写。                 |
| `METRICS_MAX_BLOCKED_REQUESTS_REDIS` | `10k`    | global    | 否   | **Redis 最大被阻止请求数：** 在 Redis 中要存储的最大被阻止请求数。支持 `k`/`m` 简写。            |
| `METRICS_REDIS_TTL` | `30d` | global | 否 | **指标 Redis TTL：** Redis 中指标键过期前的秒数（`0` 表示永不过期）；每次同步都会刷新，因此活跃数据永不过期，而被弃用的数据则可在 `volatile-lru` 策略下被淘汰，使 Redis 能从 `maxmemory` 中恢复。支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。 |
| `MAX_LRU_HISTORY`                    | `1k`     | global    | 否   | **最大 LRU 历史：** 每个工作进程的 LRU 槽位数量，以及每个键的事件历史数组上限（阻止轨迹、身份验证轨迹等）。支持 `k`/`m` 简写。 |
| `METRICS_SAVE_TO_REDIS`              | `yes`    | global    | 否   | **将指标保存到 Redis：** 设置为 `yes` 以将指标（计数器和表）保存到 Redis，以实现集群范围的聚合。 |
| `METRICS_COLLECT_TIMINGS` | `yes` | global | 否 | **采集插件耗时：** 按 (插件, 阶段) 以 count/sum/max 聚合的形式，测量每个插件在每个请求阶段所花的时间。它需要在每次插件调用前后强制刷新 NGINX 的时间，在完整插件链上约合每请求一微秒；设为 `no` 可完全去掉这项开销。整个请求的耗时始终会被采集。 |
| `METRICS_MEMORY_MAX_RETRIES` | `5` | global | 否 | **内存操作最大重试次数：** 内存操作的最大重试次数。 |
| `METRICS_PERSIST_TO_DB` | `yes` | global | 否 | **持久化报告：** 通过定期抓取各实例，把被拦截请求的报告持久化到数据库中——可长期保存且可查询。禁用后，报告只存在于内存和 Redis 存储中。 |
| `METRICS_RETENTION_DAYS` | `90` | global | 否 | **报告保留（天）：** 已持久化的被拦截请求报告在被保留任务删除之前的最大保存天数。 |
| `METRICS_RETENTION_MAX_ROWS` | `1000000` | global | 否 | **报告保留（行数）：** 要保留的已持久化报告的最大条数；超出部分由保留任务从最旧的行开始删除。 |
| `METRICS_BASELINE_SAMPLE_RATE` | `1` | global | 否 | **基线采样率：** 记录为流量基线的*未被拦截*请求所占的百分比，供异常检测学习"正常"是什么样子（`0` 表示关闭，`1` 表示每一百个请求采样一个）。采样依据请求 id 是确定性的，且从不存储客户端 IP。 |
| `METRICS_MAX_BASELINE_REQUESTS` | `1k` | global | 否 | **基线记录上限：** 每个 worker 在丢弃最旧记录之前所保留的采样基线记录的最大条数。该缓冲区与报告共享 `METRICS_MEMORY_SIZE`，但在空间不足时会被丢弃，而不会挤占报告。请降低采样率，而不是调高此值。 |
| `METRICS_BASELINE_RETENTION_DAYS` | `14` | global | 否 | **基线保留（天）：** 采样基线记录在被保留任务删除之前的最大保存天数。有意比报告的保留期更短：基线增长快得多，而模型是基于近期的正常行为训练的。 |
| `METRICS_BASELINE_RETENTION_MAX_ROWS` | `2000000` | global | 否 | **基线保留（行数）：** 要保留的采样基线记录的最大条数。与报告的上限分开设置，因为这两张表的增长速度差别很大。 |

!!! tip "调整内存分配大小"
    应根据您的流量和实例数量调整 `METRICS_MEMORY_SIZE` 设置。支持原始字节值以及 `k`/`m` 后缀。对于高流量网站，请考虑增加此值以确保所有指标都能被捕获而不会丢失数据。

!!! info "Redis 集成"
    当 BunkerWeb 配置为使用[Redis](#redis)时，指标插件将自动将被阻止的请求数据同步到 Redis 服务器。这提供了跨多个 BunkerWeb 实例的安全事件的集中视图。在 Redis `maxmemory` 压力下，新报告会按工作进程缓冲，并在内存释放后同步，因此在 Redis 已满期间不会丢失被阻止请求的报告。

!!! warning "性能注意事项"
    为 `METRICS_MAX_BLOCKED_REQUESTS` 或 `METRICS_MAX_BLOCKED_REQUESTS_REDIS` 设置非常高的值会增加内存使用量。请监控您的系统资源，并根据您的实际需求和可用资源调整这些值。

!!! note "工作进程特定存储"
    每个 NGINX 工作进程都在内存中维护自己的指标。通过 API 访问指标时，会自动聚合所有工作进程的数据以提供完整的视图。

### 配置示例

=== "基本配置"

    适用于大多数部署的默认配置：

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "16m"
    METRICS_MAX_BLOCKED_REQUESTS: "1k"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "10k"
    MAX_LRU_HISTORY: "1k"
    METRICS_SAVE_TO_REDIS: "yes"
    ```

=== "低资源环境"

    为资源有限的环境优化的配置：

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "8m"
    METRICS_MAX_BLOCKED_REQUESTS: "500"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "10000"
    MAX_LRU_HISTORY: "500"
    METRICS_SAVE_TO_REDIS: "no"
    ```

=== "高流量环境"

    需要跟踪更多安全事件的高流量网站的配置：

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "64m"
    METRICS_MAX_BLOCKED_REQUESTS: "5000"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "500000"
    MAX_LRU_HISTORY: "5k"
    METRICS_SAVE_TO_REDIS: "yes"
    ```

=== "禁用指标"

    禁用指标收集的配置：

    ```yaml
    USE_METRICS: "no"
    ```

## Migration <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


如需更详细的指南，请参阅[高级用法](advanced.md#migration-pro)文档。

STREAM 支持 :white_check_mark:

Migration of BunkerWeb configuration between instances made easy via the web UI

## Miscellaneous

STREAM 支持 :warning:

杂项插件提供了**必要的基准设置**，有助于维护您网站的安全性和功能性。这个核心组件提供了全面的控制，包括：

- **服务器行为** - 配置您的服务器如何响应各种请求
- **HTTP 设置** - 管理方法、请求大小和协议选项
- **文件管理** - 控制静态文件的提供并优化交付
- **协议支持** - 启用现代 HTTP 协议以获得更好的性能
- **系统配置** - 扩展功能并提高安全性

无论您是需要限制 HTTP 方法、管理请求大小、优化文件缓存，还是控制服务器如何响应各种请求，此插件都为您提供了**微调 Web 服务行为**的工具，同时优化了性能和安全性。

### 主要功能

| 功能类别           | 描述                                                                  |
| ------------------ | --------------------------------------------------------------------- |
| **HTTP 方法控制**  | 定义您的应用程序可接受哪些 HTTP 方法                                  |
| **默认服务器保护** | 防止通过主机名不匹配进行未经授权的访问，并强制使用 SNI 以确保安全连接 |
| **请求大小管理**   | 为客户端请求体和文件上传设置限制                                      |
| **静态文件服务**   | 配置和优化从自定义根文件夹交付静态内容                                |
| **文件缓存**       | 通过具有可自定义设置的高级文件描述符缓存机制提高性能                  |
| **协议支持**       | 配置现代 HTTP 协议选项 (HTTP2/HTTP3) 和 Alt-Svc 端口设置              |
| **匿名报告**       | 可选的使用统计报告，以帮助改进 BunkerWeb                              |
| **外部插件支持**   | 通过 URL 集成外部插件来扩展功能                                       |
| **HTTP 状态控制**  | 配置您的服务器在拒绝请求时的响应方式（包括终止连接）                  |

### 配置指南

=== "默认服务器安全"

    **默认服务器控制**

    在 HTTP 中，`Host` 标头指定目标服务器，但它可能缺失或未知，这通常是由于机器人扫描漏洞造成的。

    要阻止此类请求：

    -   将 `DISABLE_DEFAULT_SERVER` 设置为 `yes`，以使用 [NGINX 的 `444` 状态码](https://http.dev/444) 静默拒绝此类请求。
    -   为了更严格的安全性，启用 `DISABLE_DEFAULT_SERVER_STRICT_SNI` 以拒绝没有有效 SNI 的 SSL/TLS 连接。

    !!! success "安全优势"
        - 阻止 Host 标头操纵和虚拟主机扫描
        - 减轻 HTTP 请求走私风险
        - 移除默认服务器作为攻击媒介

    | 设置                                | 默认值 | 上下文 | 多选 | 描述                                                                                   |
    | ----------------------------------- | ------ | ------ | ---- | -------------------------------------------------------------------------------------- |
    | `DISABLE_DEFAULT_SERVER`            | `no`   | global | no   | **默认服务器：** 设置为 `yes` 以在没有主机名与请求匹配时禁用默认服务器。               |
    | `DISABLE_DEFAULT_SERVER_STRICT_SNI` | `no`   | global | no   | **严格 SNI：** 当设置为 `yes` 时，要求 HTTPS 连接使用 SNI，并拒绝没有有效 SNI 的连接。 |

    !!! warning "SNI 强制执行"
        启用严格的 SNI 验证可提供更强的安全性，但如果 BunkerWeb 位于一个转发 HTTPS 请求但未保留 SNI 信息的反向代理之后，可能会导致问题。在生产环境中启用之前请进行彻底测试。`DISABLE_DEFAULT_SERVER_STRICT_SNI` 只有在存在默认服务器时才能生效（`MULTISITE=yes`，或单站点下的 `DISABLE_DEFAULT_SERVER=yes`）——在纯单站点模式下它会静默失效，因为你自己服务的 server 块本身就已经是 NGINX 的默认块。

=== "服务模式"

    **声明服务的用途**

    | 设置 | 默认值 | 上下文 | 多个 | 描述 |
    | ---- | ------ | ------ | ---- | ---- |
    | `SERVICE_MODE` | `standard` | multisite | no | **服务模式：** 普通服务使用 `standard`，仅执行重定向的监听器使用 `redirect_only`。 |

    `SERVICE_MODE` 由中央 PRO 配额分类器读取。显式声明为 `redirect_only` 且仅携带重定向配置的服务（没有反向代理、自定义配置，以及重定向或证书之外的附加资源）原计划不计入 PRO 服务配额，也不限制数量。不会根据 `REDIRECT_TO` 或其他设置推断此豁免。

    !!! info "配额豁免尚未启用"
        分类规则和测试已完成，但豁免仍由将在后续版本开启的内部开关控制。目前有效的 `redirect_only` 服务仍与普通服务一样计费，声明仅为未来豁免做准备，不会改变当前计费。携带不允许能力的 `redirect_only` 服务无论开关状态如何都会计费；豁免需要操作员明确选择，不能借此直接退出计费。

=== "配置 Default Server"

    **Default Server 是一个可以编辑的服务**

    响应不匹配任何已配置服务的请求的那个 block——未知的主机名、裸 IP 地址、没有服务处理的 `Host`——被暴露为一个**名为 `default-server` 的保留服务**。它固定显示在 Web 界面服务列表的顶部，`GET /services` 返回时会标记 `reserved: true`。

    !!! warning "仅限多站点"
        这是一个**多站点功能**：本页的全部内容仅在 `MULTISITE` 为 `yes` 时生效。按服务的设置只有在多站点模式下才会被实例化并在运行时解析，因此当 `MULTISITE=no` 时，该保留服务是失效且不可见的——保留行不会出现在 `GET /services` 中，不会显示在 Web 界面中，也不会出现在 `SERVER_NAME` 里——你自己恰好使用该名字的服务是另一回事，参见本段末尾的升级说明——下面描述的三个阶段执行器也不会被渲染。Default Server 的行为与 1.7 之前完全一致，全局 `DEFAULT_SERVER_SSL_*` 证书覆盖会被存储，但只在存在默认服务器 block 的地方生效：`MULTISITE=no` 时意味着 `DISABLE_DEFAULT_SERVER=yes`，否则你唯一服务的 block 就是 NGINX 的默认 block，会用自己的证书响应未匹配的请求（job 会为此记录一条警告）。在已有的单站点部署上，该行根本不会被创建；在全新安装中，它可能在 `MULTISITE` 首次被写入之前就已创建，此时它只是静静地存在于数据库中，不做任何事。设置 `MULTISITE=yes` 后，保留服务会在下一次配置保存时出现，无需重启。如果你已经有一个名为 `default-server` 的服务，它**不会**被接管：系统会记录一条指名该服务的错误，并且——与保留服务不同——它仍然可以被重命名和删除，以便你将其移开。在 `MULTISITE=no` 下，它也会继续像你的任何其他服务一样被正常服务：名称保留在 `SERVER_NAME` 中，其 `server{}` block 会被渲染，并在每次生成时给出警告，提示你在开启 `MULTISITE` 之前重命名它。

    它是一条真实的服务记录，因此其证书、TLS 设置、响应头、错误页面和白名单都像其他任何服务一样被存储和编辑。它同时是永久性的：无法被创建、重命名、转为草稿或删除，永远不计入 PRO 服务配额，autoconf 部署移除其最后一个 ingress 时也不会移除它。

    它的页面上只提供在没有主机名的情况下仍然有意义的设置：证书提供方、TLS、`errors`、`headers`、`whitelist` 以及杂项设置。反向代理、gRPC、重定向、会话、antibot、mTLS、CORS 和 HTTP 基本认证则不提供——没有可路由的 `Host`，也没有可绑定的服务身份，因此这些设置即便保存了也永远不会生效。

    这些设置是真正生效的：Default Server 会执行该精选子集的 `set`、`access` 和 `header` 阶段，这是它此前从未做过的。为了让部署升级不改变其兜底 block 的响应内容，保留服务在创建时会**预设**为 `AUTO_REDIRECT_HTTP_TO_HTTPS=no`、`REDIRECT_HTTP_TO_HTTPS=no` 和 `USE_WHITELIST=no`——在其页面上可见，也可由你修改。仅在创建时如此：已存在的记录永远不会被重写。在**全新**安装中，该行可能在设置表尚未填充之前就被创建，此时它不带任何预设值，兜底行为遵循你的全局设置；而在需要保留既有行为的升级场景中，则始终会预设。

    有一个行为是刻意新增的：`ALLOWED_METHODS` 现在也适用于此处，因此对你未服务的主机名发起的、方法不在 `GET|POST|HEAD|QUERY` 范围内的请求会收到 `405` 而不是默认页面。封禁会在 Default Server 上生效，响应头也会在此处发出——这正是使其可配置的意义所在。

    !!! info "证书存放位置"
        Default Server 展示的证书由 [自定义 SSL 证书](#custom-ssl-certificate) 插件的四个**全局** `DEFAULT_SERVER_SSL_*` 设置决定，而不是按服务单独设置。Default Server 页面会直接链接到这些设置。

    **Stream（TCP）兜底**

    在 `stream` 中，纯 TCP 没有 SNI，UDP 则完全没有，因此 NGINX 仅按 `address:port` 选择 block：如果默认服务器占用了某个服务正在监听的端口，它会在那里胜出并响应该服务的流量。因此 Stream 的 Default Server 是可选启用的，并拥有自己独立的端口。

    | 设置                        | 默认值 | 上下文    | 多选 | 描述                                                                                                                                                             |
    | ------------------------------ | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `DEFAULT_SERVER_STREAM_PORTS`  |         | multisite | 是      | **Default Server Stream 端口：** Default Server 接受的、不匹配任何已配置服务的 stream（TCP）连接端口。为空则禁用，这是默认值。 |
    | `DEFAULT_SERVER_STREAM_PORTS_SSL` |      | multisite | 是      | **Default Server Stream 端口（TLS）：** 其中哪些端口以 TLS 提供服务。必须是 `DEFAULT_SERVER_STREAM_PORTS` 的子集；为空表示仅使用纯 TCP。               |

    在保留服务上设置它，例如 `default-server_DEFAULT_SERVER_STREAM_PORTS=9000`（还有 `_1`、`_2`……可设置更多端口）。它和其他任何多站点设置一样，因此**全局**设置它也会作用到 Default Server 并在那里开启监听——如果这不是你想要的，请将其限定到 `default-server`。

    在保留服务上保存这些端口时——无论是通过其 Web 界面页面，还是通过 `PATCH /services/default-server`——有三类端口会被**拒绝**，每一类都会指明已占用它的对象：某个 stream 服务正在监听的端口（没有 SNI 时 Default Server 会响应该服务的流量）、部署中任何位置的 HTTP 或 HTTPS 监听器占用的端口，以及 BunkerWeb 自身绑定的端口（健康检查服务器、内部 API，以及 all-in-one 镜像上的 Web 界面和 API 服务）。中间那一类不是偏好问题：`http{}` 和 `stream{}` 各自打开自己的 socket，因此两者使用同一端口会导致 NGINX 拒绝启动——默认的 `HTTP_PORT` 即 `8080` 正是这种情况。

    如果改为**全局**写入，同样的值会被接受——全局设置页面并不是保留服务的保存路径——并在生成时解析：冲突的端口会从 Default Server 的 block 中移除，并记录原因。当某个 stream 服务在你保存之后*才*声明同一端口时，也会发生同样的处理。无论哪种情况，真正的服务始终保留其端口。

    同时列在 `DEFAULT_SERVER_STREAM_PORTS_SSL` 中的端口会以 `ssl` 方式提供服务，并展示 `DEFAULT_SERVER_SSL_*` 证书。该列表是上述端口的 TLS 开关，而不是第二组监听器：其中若包含 `DEFAULT_SERVER_STREAM_PORTS` 未包含的端口，保存时会被拒绝，若通过其他途径进入数据库，也会被丢弃并记录日志。每个连接都会被响应后关闭；Stream 的 Default Server 从不做代理转发。

=== "拒绝 HTTP 状态"

    **HTTP 状态控制**

    处理被拒绝的客户端访问的第一步是定义适当的操作。这可以使用 `DENY_HTTP_STATUS` 设置进行配置。当 BunkerWeb 拒绝一个请求时，您可以使用此设置控制其响应。默认情况下，它返回一个 `403 Forbidden` 状态，并向客户端显示一个网页或自定义内容。

    或者，将其设置为 `444` 会立即关闭连接而不发送任何响应。这个[非标准状态码](https://http.dev/444)，特定于 NGINX，对于静默丢弃不需要的请求很有用。

    | 设置               | 默认值 | 上下文 | 多选 | 描述                                                                                     |
    | ------------------ | ------ | ------ | ---- | ---------------------------------------------------------------------------------------- |
    | `DENY_HTTP_STATUS` | `403`  | global | no   | **拒绝 HTTP 状态：** 请求被拒绝时发送的 HTTP 状态码（403 或 444）。代码 444 会关闭连接。 |

    !!! warning "444 状态码的注意事项"
        由于客户端收不到任何反馈，故障排查可能会更具挑战性。只有在您已彻底解决误报问题、对 BunkerWeb 有丰富经验并需要更高安全级别时，才建议设置为 `444`。

    !!! info "流模式"
        在**流模式**下，此设置始终强制为 `444`，这意味着无论配置的值如何，连接都将被关闭。

=== "HTTP 方法"

    **HTTP 方法控制**

    将 HTTP 方法限制为应用程序所需的那些方法，是遵循最小权限原则的一项基本安全措施。通过明确定义可接受的 HTTP 方法，您可以最大限度地降低通过未使用或危险的方法被利用的风险。

    此功能使用 `ALLOWED_METHODS` 设置进行配置，其中方法用 `|` 分隔（默认值：`GET|POST|HEAD|QUERY`）。如果客户端尝试使用未列出的方法，服务器将以 **405 - Method Not Allowed** 状态响应。

    对于大多数网站，默认的 `GET|POST|HEAD|QUERY` 就足够了。如果您的应用程序使用 RESTful API，您可能需要包含 `PUT` 和 `DELETE` 等方法。自定义的大写方法还可以包含下划线和连字符，以兼容非标准协议（例如 `CCM_POST`、`M-SEARCH`）。

    !!! success "安全优势"
        - 防止利用未使用或不必要的 HTTP 方法
        - 通过禁用可能有害的方法来减少攻击面
        - 阻止攻击者使用的 HTTP 方法枚举技术

    | 设置              | 默认值            | 上下文    | 多选 | 描述                                                   |
    | ----------------- | ----------------- | --------- | ---- | ------------------------------------------------------ |
    | `ALLOWED_METHODS` | `GET\|POST\|HEAD\|QUERY` | multisite | no   | **HTTP 方法：** 允许的 HTTP 方法列表，用竖线字符分隔。自定义大写方法可以包含下划线和连字符。 |

    !!! abstract "CORS 和预检请求"
        当 `USE_CORS` 为 `yes` 时，CORS 预检请求（带有 `Origin` 和 `Access-Control-Request-Method` 标头的 `OPTIONS` 请求）即使 `OPTIONS` 不在 `ALLOWED_METHODS` 中，也会到达 [CORS](#cors) 插件。其他任何 `OPTIONS` 请求仍需在此列表中包含 `OPTIONS`。

    !!! danger "安全注意事项"
        - **避免启用 `TRACE` 或 `CONNECT`：** 这些方法很少需要，并且可能引入重大的安全风险，例如启用跨站跟踪 (XST) 或隧道攻击。
        - **定期审查允许的方法：** 定期审核 `ALLOWED_METHODS` 设置，以确保其与您应用程序的当前要求保持一致。
        - **部署前进行彻底测试：** 对 HTTP 方法限制的更改可能会影响应用程序功能。在将其应用于生产环境之前，请在预演环境中验证您的配置。

=== "请求大小限制"

    **请求大小限制**

    最大请求体大小可以使用 `MAX_CLIENT_SIZE` 设置进行控制（默认值：`10m`）。接受的值遵循[此处](https://nginx.org/en/docs/syntax.html)描述的语法。

    !!! success "安全优势"
        - 防止由过大负载大小引起的拒绝服务攻击
        - 减轻缓冲区溢出漏洞
        - 防止文件上传攻击
        - 降低服务器资源耗尽的风险

    | 设置              | 默认值 | 上下文    | 多选 | 描述                                                                              |
    | ----------------- | ------ | --------- | ---- | --------------------------------------------------------------------------------- |
    | `MAX_CLIENT_SIZE` | `10m`  | multisite | no   | **最大请求大小：** 客户端请求体（例如文件上传）允许的最大大小。                   |
    | `MAX_HEADERS`     | `100`  | global    | no   | **最大请求头数：** 每个请求允许的最大请求头行数，超出此限制的请求将以 `400 Bad Request` 拒绝。 |

    !!! tip "请求大小配置最佳实践"
        如果您需要允许无限大小的请求体，可以将 `MAX_CLIENT_SIZE` 的值设置为 `0`。但是，由于潜在的安全和性能风险，**不推荐**这样做。

        **最佳实践：**

        - 始终将 `MAX_CLIENT_SIZE` 配置为满足您应用程序合法要求的最小值。
        - 定期审查和调整此设置，以适应您应用程序不断变化的需求。
        - 除非绝对必要，否则避免设置为 `0`，因为它可能使您的服务器面临拒绝服务攻击和资源耗尽的风险。

        通过仔细管理此设置，您可以确保应用程序的最佳安全性和性能。

=== "协议支持"

    **HTTP 协议设置**

    像 HTTP/2 和 HTTP/3 这样的现代 HTTP 协议可以提高性能和安全性。BunkerWeb 允许轻松配置这些协议。

    !!! success "安全和性能优势"
        - **安全优势：** 像 HTTP/2 和 HTTP/3 这样的现代协议默认强制使用 TLS/HTTPS，减少了对某些攻击的易感性，并通过加密头（HTTP/3）提高了隐私性。
        - **性能优势：** 多路复用、头部压缩、服务器推送和二进制数据传输等功能提高了速度和效率。

    | 设置                 | 默认值 | 上下文    | 多选 | 描述                                                           |
    | -------------------- | ------ | --------- | ---- | -------------------------------------------------------------- |
    | `LISTEN_HTTP`        | `yes`  | multisite | no   | **HTTP 监听：** 当设置为 `yes` 时，响应（不安全的）HTTP 请求。也可以通过将`HTTP_PORT`留空来禁用。 |
    | `HTTP2`              | `yes`  | multisite | no   | **HTTP2：** 当启用 HTTPS 时，支持 HTTP2 协议。                 |
    | `HTTP3`              | `yes`  | multisite | no   | **HTTP3：** 当启用 HTTPS 时，支持 HTTP3 协议。                 |
    | `HTTP3_ALT_SVC_PORT` | `443`  | multisite | no   | **HTTP3 Alt-Svc 端口：** 在 Alt-Svc 标头中用于 HTTP3 的端口。  |

    !!! example "关于 HTTP/3"
        HTTP/3 是超文本传输协议的最新版本，它使用 QUIC over UDP 而不是 TCP，解决了诸如队头阻塞等问题，以实现更快、更可靠的连接。

        NGINX 从 1.25.0 版本开始引入了对 HTTP/3 和 QUIC 的实验性支持。但是，此功能仍处于实验阶段，建议在生产中使用时保持谨慎。更多详情，请参阅 [NGINX 的官方文档](https://nginx.org/en/docs/quic.html)。

        建议在生产环境中启用 HTTP/3 之前进行彻底测试。

        当 `USE_PROXY_PROTOCOL` 设置为 `yes` 时，HTTP/3 会被静默禁用。NGINX 无法在 QUIC 监听器上读取 PROXY protocol 标头，因此即使 `HTTP3` 仍显示为 `yes`，也不会生成 `quic` 监听器或 `Alt-Svc` 标头，并且 `LIMIT_CONN_MAX_HTTP3` 不会生效。请在上游终止 PROXY protocol，或仅使用 HTTP/1.1 和 HTTP/2。

=== "静态文件服务"

    **文件服务配置**

    BunkerWeb 可以直接提供静态文件，也可以作为应用程序服务器的反向代理。默认情况下，文件从 `/var/www/html/{server_name}` 提供。

    | 设置          | 默认值                        | 上下文    | 多选 | 描述                                                                         |
    | ------------- | ----------------------------- | --------- | ---- | ---------------------------------------------------------------------------- |
    | `SERVE_FILES` | `yes`                         | multisite | no   | **提供文件：** 当设置为 `yes` 时，BunkerWeb 将从配置的根文件夹提供静态文件。 |
    | `ROOT_FOLDER` | `/var/www/html/{server_name}` | multisite | no   | **根文件夹：** 提供静态文件的目录。为空表示使用默认位置。                    |

    !!! tip "静态文件服务最佳实践"
        - **直接服务：** 当 BunkerWeb 负责直接提供静态文件时，启用文件服务 (`SERVE_FILES=yes`)。
        - **反向代理：** 如果 BunkerWeb 作为反向代理，**停用文件服务** (`SERVE_FILES=no`) 以减少攻击面并避免暴露不必要的目录。
        - **权限：** 确保正确的文件权限和路径配置，以防止未经授权的访问。
        - **安全：** 避免因配置不当而暴露敏感目录或文件。

        通过仔细管理静态文件服务，您可以在保持安全环境的同时优化性能。

=== "系统设置"

    **插件和系统管理**

    这些设置管理 BunkerWeb 与外部系统的交互，并通过可选的匿名使用统计信息为改进产品做出贡献。

    **匿名报告**

    匿名报告为 BunkerWeb 团队提供了有关软件使用情况的见解。这有助于确定需要改进的领域并优先开发功能。报告严格是统计性的，不包含任何敏感或个人可识别信息。它们涵盖：

    - 启用的功能
    - 通用配置模式

    如果您愿意，可以通过将 `SEND_ANONYMOUS_REPORT` 设置为 `no` 来禁用此功能。

    **外部插件**

    外部插件使您能够通过集成第三方模块来扩展 BunkerWeb 的功能。这允许进行额外的定制和高级用例。

    !!! danger "外部插件安全"
        **如果未经适当审查，外部插件可能会引入安全风险。** 请遵循以下最佳实践以最大限度地减少潜在威胁：

        - 仅使用来自可信来源的插件。
        - 在可用时使用校验和验证插件的完整性。
        - 定期审查和更新插件以确保安全性和兼容性。

        更多详情，请参阅[插件文档](plugins.md)。

    | 设置                    | 默认值 | 上下文 | 多选 | 描述                                                  |
    | ----------------------- | ------ | ------ | ---- | ----------------------------------------------------- |
    | `SEND_ANONYMOUS_REPORT` | `yes`  | global | no   | **匿名报告：** 向 BunkerWeb 维护者发送匿名使用报告。  |
    | `EXTERNAL_PLUGIN_URLS`  |        | global | no   | **外部插件：** 用于下载外部插件的 URL（以空格分隔）。每个 URL 最多 50 MiB；追加 `#sha256=<digest>` 可固定内容；纯 `http://` 已弃用，1.7.0 正式版将拒绝使用。移除某个 URL 会卸载它提供的插件及其已保存的值（前提是其余所有 URL 均下载成功）；手动添加或通过 Web 界面上传的插件不会被移除。 |

=== "文件缓存"

    **文件缓存优化**

    打开文件缓存通过在内存中存储文件描述符和元数据来提高性能，减少了重复文件系统操作的需求。

    !!! success "文件缓存的好处"
        - **性能：** 减少文件系统 I/O，降低延迟，并降低文件操作的 CPU 使用率。
        - **安全：** 通过缓存错误响应来减轻时序攻击，并减少针对文件系统的 DoS 攻击的影响。

    | 设置                       | 默认值                  | 上下文    | 多选 | 描述                                                              |
    | -------------------------- | ----------------------- | --------- | ---- | ----------------------------------------------------------------- |
    | `USE_OPEN_FILE_CACHE`      | `no`                    | multisite | no   | **启用缓存：** 启用文件描述符和元数据的缓存以提高性能。           |
    | `OPEN_FILE_CACHE`          | `max=1000 inactive=20s` | multisite | no   | **缓存配置：** 配置打开文件缓存（例如，最大条目数和非活动超时）。 |
    | `OPEN_FILE_CACHE_ERRORS`   | `yes`                   | multisite | no   | **缓存错误：** 缓存文件描述符查找错误以及成功查找。               |
    | `OPEN_FILE_CACHE_MIN_USES` | `2`                     | multisite | no   | **最少使用次数：** 在非活动期间，文件保持缓存所需的最少访问次数。 |
    | `OPEN_FILE_CACHE_VALID`    | `30s`                   | multisite | no   | **缓存有效期：** 缓存元素重新验证的时间。                         |

    **配置指南**

    要启用和配置文件缓存：
    1.  将 `USE_OPEN_FILE_CACHE` 设置为 `yes` 以激活该功能。
    2.  调整 `OPEN_FILE_CACHE` 参数以定义缓存条目的最大数量及其非活动超时。
    3.  使用 `OPEN_FILE_CACHE_ERRORS` 缓存成功和失败的查找，以减少重复的文件系统操作。
    4.  设置 `OPEN_FILE_CACHE_MIN_USES` 以指定文件保持缓存所需的最少访问次数。
    5.  使用 `OPEN_FILE_CACHE_VALID` 定义缓存有效期，以控制缓存元素的重新验证频率。

    !!! tip "最佳实践"
        - 为具有大量静态文件的网站启用文件缓存以提高性能。
        - 定期审查和微调缓存设置，以平衡性能和资源使用。
        - 在文件频繁更改的动态环境中，考虑缩短缓存有效期或禁用该功能以确保内容新鲜度。

### 配置示例

=== "默认服务器安全"

    禁用默认服务器并强制执行严格 SNI 的示例配置：

    ```yaml
    DISABLE_DEFAULT_SERVER: "yes"
    DISABLE_DEFAULT_SERVER_STRICT_SNI: "yes"
    ```

=== "拒绝 HTTP 状态"

    静默丢弃不需要的请求的示例配置：

    ```yaml
    DENY_HTTP_STATUS: "444"
    ```

=== "HTTP 方法"

    将 HTTP 方法限制为 RESTful API 所需方法的示例配置：

    ```yaml
    ALLOWED_METHODS: "GET|POST|PUT|DELETE"
    ```

=== "请求大小限制"

    限制最大请求体大小的示例配置：

    ```yaml
    MAX_CLIENT_SIZE: "5m"
    ```

=== "协议支持"

    启用 HTTP/2 和 HTTP/3 并使用自定义 Alt-Svc 端口的示例配置：

    ```yaml
    HTTP2: "yes"
    HTTP3: "yes"
    HTTP3_ALT_SVC_PORT: "443"
    ```

=== "静态文件服务"

    从自定义根文件夹提供静态文件的示例配置：

    ```yaml
    SERVE_FILES: "yes"
    ROOT_FOLDER: "/var/www/custom-folder"
    ```

=== "文件缓存"

    启用和优化文件缓存的示例配置：

    ```yaml
    USE_OPEN_FILE_CACHE: "yes"
    OPEN_FILE_CACHE: "max=2000 inactive=30s"
    OPEN_FILE_CACHE_ERRORS: "yes"
    OPEN_FILE_CACHE_MIN_USES: "3"
    OPEN_FILE_CACHE_VALID: "60s"
    ```

## ModSecurity

STREAM 支持 :x:

ModSecurity 插件将功能强大的 [ModSecurity](https://modsecurity.org) Web 应用程序防火墙 (WAF) 集成到 BunkerWeb 中。通过利用 [OWASP 核心规则集 (CRS)](https://coreruleset.org)，此集成可检测并阻止 SQL 注入、跨站脚本 (XSS)、本地文件包含等威胁，从而提供针对各种 Web 攻击的强大防护。

**工作原理：**

1.  当收到请求时，ModSecurity 会根据活动规则集对其进行评估。
2.  OWASP 核心规则集会检查标头、Cookie、URL 参数和正文内容。
3.  每个检测到的违规行为都会增加总体异常分数。
4.  如果此分数超过配置的阈值，则请求将被阻止。
5.  创建详细的日志以帮助诊断触发了哪些规则以及原因。

!!! success "主要优势"

      1. **行业标准保护：** 利用广泛使用的开源 ModSecurity 防火墙。
      2. **OWASP 核心规则集：** 采用社区维护的规则，涵盖 OWASP 十大漏洞及更多内容。
      3. **可配置的安全级别：** 调整偏执级别以在安全性与潜在的误报之间取得平衡。
      4. **详细日志记录：** 提供详尽的审计日志以进行攻击分析。
      5. **插件支持：** 通过为您的应用程序量身定制的可选 CRS 插件来扩展保护。

### 如何使用

请按照以下步骤配置和使用 ModSecurity：

1.  **启用该功能：** ModSecurity 默认启用。可以使用 `USE_MODSECURITY` 设置进行控制。
2.  **选择 CRS 版本：** 选择一个 OWASP 核心规则集版本（v3 或 v4）。
3.  **添加插件：** 可选择激活 CRS 插件以增强规则覆盖范围。
4.  **监控和调整：** 使用日志和 [Web UI](web-ui.md) 识别误报并调整设置。

### 配置设置

| 设置                                  | 默认值                                | 上下文    | 多选 | 描述                                                                                                                                        |
| ------------------------------------- | ------------------------------------- | --------- | ---- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MODSECURITY`                     | `yes`                                 | multisite | 否   | **启用 ModSecurity：** 开启 ModSecurity Web 应用程序防火墙保护。                                                                            |
| `USE_MODSECURITY_CRS`                 | `yes`                                 | multisite | 否   | **使用核心规则集：** 为 ModSecurity 启用 OWASP 核心规则集。                                                                                 |
| `MODSECURITY_CRS_VERSION`             | `4`                                   | multisite | 否   | **CRS 版本：** 要使用的 OWASP 核心规则集版本。选项：`3` 或 `4`。注意：`nightly` 已弃用，将默认使用 v4。                                     |
| `MODSECURITY_SEC_RULE_ENGINE`         | `On`                                  | multisite | 否   | **规则引擎：** 控制是否强制执行规则。选项：`On`、`DetectionOnly` 或 `Off`。                                                                 |
| `MODSECURITY_SEC_AUDIT_ENGINE`        | `RelevantOnly`                        | multisite | 否   | **审计引擎：** 控制审计日志的工作方式。选项：`On`、`Off` 或 `RelevantOnly`。                                                                |
| `MODSECURITY_SEC_AUDIT_LOG_PARTS`     | `BCFH`                                | multisite | 否   | **审计日志部分：** 审计日志中要包含的请求/响应的哪些部分。                                                                                  |
| `MODSECURITY_SEC_AUDIT_LOG`           | `/var/log/bunkerweb/modsec_audit.log` | multisite | 否   | **审计日志路径：** ModSecurity 写入审计条目的文件路径。必须是常规文件：Serial 审计写入器会锁定该文件，管道或流无法支持锁定。必须位于 `/var/log/bunkerweb/` 下并以 `.log` 结尾。                |
| `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` | `131072`                              | multisite | 否   | **请求体限制（无文件）：** 不含文件上传的请求体的最大大小。接受纯字节或人类可读的后缀（`k`、`m`、`g`），例如 `131072`、`256k`、`1m`、`2g`。 |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT` | | multisite | no | **请求体上限：** ModSecurity 检查的请求体最大大小，支持 `k`/`m`/`g` 后缀。超出时按 `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION` 处理。空值从 `MAX_CLIENT_SIZE` 推导；NGINX 先执行 `MAX_CLIENT_SIZE` 限制，因此设得比它更大无效。 |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION` | `Reject` | multisite | no | **超限动作：** `Reject` 返回 `403`（超过 `MAX_CLIENT_SIZE` 的请求会先从 NGINX 收到 `413`）；`ProcessPartial` 仅检查上限内的部分，其余转发给后端。适合大型上传，但会降低 JSON、表单等非文件内容的 WAF 检查覆盖范围。 |
| `USE_MODSECURITY_CRS_PLUGINS`         | `yes`                                 | multisite | 否   | **启用 CRS 插件：** 为核心规则集启用其他插件规则集。                                                                                        |
| `MODSECURITY_CRS_PLUGINS`             |                                       | multisite | 否   | **CRS 插件列表：** 要下载和安装的插件的空格分隔列表（`plugin-name[/tag]` 或 URL）。                                                         |
| `USE_MODSECURITY_GLOBAL_CRS`          | `no`                                  | global    | 否   | **全局 CRS：** 启用后，在 HTTP 级别而不是每个服务器上全局应用 CRS 规则。                                                                    |

!!! warning "ModSecurity 和 OWASP 核心规则集"
    **我们强烈建议同时启用 ModSecurity 和 OWASP 核心规则集 (CRS)**，以提供针对常见 Web 漏洞的强大保护。虽然偶尔可能会出现误报，但可以通过微调规则或使用预定义的排除项来解决。

    CRS 团队积极维护着针对 WordPress、Nextcloud、Drupal 和 Cpanel 等流行应用程序的排除项列表，从而更容易在不影响功能的情况下进行集成。其安全优势远远超过了解决误报所需的最低配置工作量。

!!! warning "大文件上传的安全建议"
    ModSecurity 会将完整请求体缓冲到内存中，并且无法为数 GB 的上传设置上限，这可能导致 worker OOM。如果——**并且仅当**——某个反向代理 URL *专门* 用于文件上传（例如专用的 `/upload` 端点），请在该 URL 上设置 `REVERSE_PROXY_MODSECURITY_N: "no"`，以便在其 `location` 块中生成 `modsecurity off;`。不要在混合用途的 URL 上禁用它：否则该 location 提供的所有内容都会失去 WAF 覆盖。

    为了在绕过 ModSecurity 后仍保护上传内容，请将其与文件扫描插件配合使用，例如 [ClamAV](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) 或 [VirusTotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal)——它们检查上传文件本身，而不是原始请求体。

!!! warning "Range 请求"
    启用 ModSecurity 期间，连接器会对 BunkerWeb 自身生成的响应（静态文件和缓存响应）忽略 `Range` 和 `If-Range` 请求头，并移除 `Accept-Ranges`。这些响应会完整返回（200 而不是 206），因此客户端无法选择其中哪些字节被检查。未缓存的反向代理请求仍会带着 `Range` 头到达后端，因此后端可以返回 206，且只有该部分可供检查。

    请保持该服务的 ModSecurity 开启。如果某个路径确实需要字节范围（视频、可续传下载），请仅为该路径关闭 ModSecurity：在专用于这些文件的反向代理 URL 上设置 `REVERSE_PROXY_MODSECURITY_N=no`，或添加一个 `server-http` 自定义配置，其中包含该路径的 `location`，并在其中写入 `modsecurity off;`。该路径之外的所有内容仍会被检查。

### 可用的 CRS 版本

选择一个 CRS 版本以最符合您的安全需求：

- **`3`**：稳定版 [v3.3.10](https://github.com/coreruleset/coreruleset/releases/tag/v3.3.10)。
- **`4`**：稳定版 [v4.32.0](https://github.com/coreruleset/coreruleset/releases/tag/v4.32.0) (**默认**)。

!!! warning "每日构建版已弃用"
    `MODSECURITY_CRS_VERSION` 的 `nightly` 选项已弃用，因为 OWASP 核心规则集项目已停止每日构建发布。如果您的配置仍使用 `nightly`，将改为使用 CRS v4。请将您的配置更新为 `MODSECURITY_CRS_VERSION=4`。

!!! tip "偏执级别"
    OWASP 核心规则集使用“偏执级别”(PL) 来控制规则的严格性：

    -   **PL1 (默认):** 基本保护，误报最少
    -   **PL2:** 更严格的安全性，具有更严格的模式匹配
    -   **PL3:** 增强的安全性，具有更严格的验证
    -   **PL4:** 最高安全性，规则非常严格（可能导致许多误报）

    您可以通过在 `/etc/bunkerweb/configs/modsec-crs/` 中添加自定义配置文件来设置偏执级别。

### 自定义配置 {#custom-configurations}

可以通过自定义配置来调整 ModSecurity 和 OWASP 核心规则集 (CRS)。这些配置允许您在安全规则处理的特定阶段自定义行为：

- **`modsec-crs`**：在加载 OWASP 核心规则集**之前**应用。
- **`modsec`**：在加载 OWASP 核心规则集**之后**应用。如果根本没有加载 CRS，也会使用此配置。
- **`crs-plugins-before`**：在加载 CRS 插件**之前**应用。
- **`crs-plugins-after`**：在加载 CRS 插件**之后**应用。

这种结构提供了灵活性，允许您根据应用程序的特定需求微调 ModSecurity 和 CRS 设置，同时保持清晰的配置流程。

#### 使用 `modsec-crs` 添加 CRS 排除项

您可以使用 `modsec-crs` 类型的自定义配置来为特定用例添加排除项，例如为 WordPress 启用预定义的排除项：

```conf
SecAction \
 "id:900130,\
  phase:1,\
  nolog,\
  pass,\
  t:none,\
  setvar:tx.crs_exclusions_wordpress=1"
```

在此示例中：

- 该操作在**阶段 1**（请求生命周期的早期）执行。
- 它通过设置变量 `tx.crs_exclusions_wordpress` 来启用 WordPress 特定的 CRS 排除项。

#### 使用 `modsec` 更新 CRS 规则

要微调已加载的 CRS 规则，您可以使用 `modsec` 类型的自定义配置。例如，您可以为某些请求路径删除特定的规则或标签：

```conf
SecRule REQUEST_FILENAME "/wp-admin/admin-ajax.php" "id:1,ctl:ruleRemoveByTag=attack-xss,ctl:ruleRemoveByTag=attack-rce"
SecRule REQUEST_FILENAME "/wp-admin/options.php" "id:2,ctl:ruleRemoveByTag=attack-xss"
SecRule REQUEST_FILENAME "^/wp-json/yoast" "id:3,ctl:ruleRemoveById=930120"
```

在此示例中：

- **规则 1**：为对 `/wp-admin/admin-ajax.php` 的请求删除标记为 `attack-xss` 和 `attack-rce` 的规则。
- **规则 2**：为对 `/wp-admin/options.php` 的请求删除标记为 `attack-xss` 的规则。
- **规则 3**：为匹配 `/wp-json/yoast` 的请求删除特定规则（ID `930120`）。

!!! info "执行顺序"
    BunkerWeb 中 ModSecurity 的执行顺序如下，确保了规则应用的清晰和逻辑性：

    1.  **OWASP CRS 配置**：OWASP 核心规则集的基础配置。
    2.  **自定义插件配置 (`crs-plugins-before`)**：特定于插件的设置，在任何 CRS 规则之前应用。
    3.  **自定义插件规则（在 CRS 规则之前）(`crs-plugins-before`)**：在 CRS 规则之前执行的插件自定义规则。
    4.  **下载的插件配置**：外部下载插件的配置。
    5.  **下载的插件规则（在 CRS 规则之前）**：在 CRS 规则之前执行的下载插件规则。
    6.  **自定义 CRS 规则 (`modsec-crs`)**：在加载 CRS 规则之前应用的用户定义规则。
    7.  **OWASP CRS 规则**：由 OWASP 提供的核心安全规则集。
    8.  **自定义插件规则（在 CRS 规则之后）(`crs-plugins-after`)**：在 CRS 规则之后执行的自定义插件规则。
    9.  **下载的插件规则（在 CRS 规则之后）**：在 CRS 规则之后执行的下载插件规则。
    10. **自定义规则 (`modsec`)**：在所有 CRS 和插件规则之后应用的用户定义规则。

    **关键说明**：

    -   **CRS 前的自定义**（`crs-plugins-before`、`modsec-crs`）允许您在加载核心 CRS 规则之前定义例外或准备性规则。
    -   **CRS 后的自定义**（`crs-plugins-after`、`modsec`）是在应用 CRS 和插件规则之后覆盖或扩展规则的理想选择。
    -   这种结构提供了最大的灵活性，能够在保持强大安全基线的同时，精确控制规则的执行和自定义。

### OWASP CRS 插件

OWASP 核心规则集还支持一系列**插件**，旨在扩展其功能并提高与特定应用程序或环境的兼容性。这些插件可以帮助微调 CRS，以用于 WordPress、Nextcloud 和 Drupal 等流行平台，甚至是自定义设置。有关更多信息和可用插件列表，请参阅 [OWASP CRS 插件注册表](https://github.com/coreruleset/plugin-registry)。

!!! tip "插件下载"
    `MODSECURITY_CRS_PLUGINS` 设置允许您下载和安装插件，以扩展 OWASP 核心规则集 (CRS) 的功能。此设置接受带有可选标签或 URL 的插件名称列表，从而可以轻松集成根据您的特定需求量身定制的其他安全功能。

    以下是 `MODSECURITY_CRS_PLUGINS` 设置接受的值的非详尽列表：

    *   `fake-bot` - 下载插件的最新版本。
    *   `wordpress-rule-exclusions/v1.0.0` - 下载插件的 1.0.0 版本。
    *   `https://github.com/coreruleset/dos-protection-plugin-modsecurity/archive/refs/heads/main.zip` - 直接从 URL 下载插件。

如果某个请求的插件无法解析或下载（例如其名称不在注册表中），任务会保留之前安装的整套插件并记录错误。在您更正或删除该条目之前，情况会一直如此。

!!! warning "误报"
    较高的安全设置可能会阻止合法流量。请从默认设置开始，并在提高安全级别之前监控日志。请准备好为您的特定应用程序需求添加排除规则。

### 配置示例

=== "基本配置"

    启用 ModSecurity 和 CRS v4 的标准配置：

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    ```

=== "仅检测模式"

    用于监控潜在威胁而不进行阻止的配置：

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "DetectionOnly"
    MODSECURITY_SEC_AUDIT_ENGINE: "On"
    MODSECURITY_SEC_AUDIT_LOG_PARTS: "BCEFHJK"
    ```

=== "带插件的高级配置"

    启用 CRS v4 和插件以提供额外保护的配置：

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    USE_MODSECURITY_CRS_PLUGINS: "yes"
    MODSECURITY_CRS_PLUGINS: "wordpress-rule-exclusions fake-bot"
    MODSECURITY_REQ_BODY_NO_FILES_LIMIT: "262144"
    ```

=== "旧版配置"

    使用 CRS v3 以与旧设置兼容的配置：

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "3"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    ```

=== "全局 ModSecurity"

    在所有 HTTP 连接上全局应用 ModSecurity 的配置：

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    USE_MODSECURITY_GLOBAL_CRS: "yes"
    ```

!!! note "人类可读的大小值"
    对于像 `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` 这样的 大小设置，支持 `k`、`m` 和 `g`（不区分大小写）后缀，分别代表 kibibytes、mebibytes 和 gibibytes（1024 的倍数）。例如：`256k` = 262144，`1m` = 1048576，`2g` = 2147483648。

### 无需重新加载即可应用的更改

以下内容的更改由正在运行的 NGINX worker 直接应用，无需重新加载：本页的设置、`SECURITY_MODE`、CRS 版本和插件，以及 `modsec`、`modsec-crs`、`crs-plugins-before` 和 `crs-plugins-after` 自定义配置。每个 worker 在现有规则旁构建新规则，然后进行替换。已经在处理中的请求仍使用开始时的规则完成。

以下情况 BunkerWeb 会改为重新加载：

- `USE_MODSECURITY`、`USE_MODSECURITY_GLOBAL_CRS`、`DENY_HTTP_STATUS` 或 `MAX_CLIENT_SIZE` 发生变化；
- 某个规则文件无法加载：重新加载会拒绝它，正在运行的配置保持不变；
- 某个 worker 自己持有的规则集会过多，例如某个全局设置改变了许多服务的规则：最多 4 个，`WORKER_PROCESSES` 较多时更少。在下一次重新加载之前，带 Core Rule Set 的一个规则集在每个 worker 中约占 30 MB；
- 这些自定义配置或某个 CRS 插件中的非 `.conf` 文件发生变化，且无法确定是否有规则读取它，例如移除一个附带脚本或数据文件的 CRS 插件时；
- BunkerWeb 无法确定你的规则包含了哪些文件（文件夹名称中的通配符、BunkerWeb 目录之外的通配符、这些目录之外的文件、`modsecurity_rules` 内的 `Include` 或数据文件），或者规则使用了 `modsecurity_rules_remote`。

NGINX 在此类更改之后启动的 worker 会先加载新规则，然后才处理请求。如果无法加载，它会对 ModSecurity 本应检查的每个请求返回 503，直到加载成功。

### Concurrent 审计日志

| 设置 | 默认值 | 说明 |
| --- | --- | --- |
| `MODSECURITY_SEC_AUDIT_LOG_TYPE` | `Serial` | 写入模式：`Serial`（默认）或 `Concurrent`。 |
| `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR` | | 默认为空；`Concurrent` 必须使用绝对存储目录。 |

设置 `MODSECURITY_SEC_AUDIT_LOG_TYPE=Concurrent` 和 `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR=/var/log/bunkerweb/audit`。目录缺失时，BunkerWeb 会在每个实例启动时以及每次重载之前创建它，所有者为 nginx 用户，权限为 `0750`（其他用户不可访问）。您自行提供的目录（例如持久化挂载）会保持原样，并且必须允许 nginx worker 写入和访问。需要保留日志时请使用持久化挂载。BunkerWeb 会在应用之前拒绝无效配置：无法创建或使用该目录的启动或重载会被拒绝，正在运行的配置保持不变。在全局 CRS 模式（`USE_MODSECURITY_GLOBAL_CRS=yes`）下，这两个设置必须在全局配置；服务级覆盖不会选择独立的写入模式。

`MODSECURITY_SEC_AUDIT_LOG` 仍为可加锁的普通 `.log` 文件：`Serial` 写入完整记录，`Concurrent` 写入指向各事务文件的索引。索引路径及其轮转规则保持不变。操作员负责磁盘容量、访问权限以及按日期创建的子目录的递归保留策略。轮转索引不会删除事务文件。切换之前请确认日志读取工具能够处理 Concurrent 索引，而非仅支持 Serial 记录。

Concurrent 改变记录的存储方式；它不会对请求进行采样，也不会减少 `MODSECURITY_SEC_AUDIT_LOG_PARTS` 选择的审计数据。请根据请求速率、所选记录部分和保留时间规划存储容量，并使用有代表性的流量测量记录大小，而不是假设每个被阻止的请求都有固定的开销。

### 审计日志格式

| 设置 | 默认值 | 描述 |
| --- | --- | --- |
| `MODSECURITY_SEC_AUDIT_LOG_FORMAT` | `Native` | 审计日志格式：`Native`（默认）或 `JSON`（每条记录一个 JSON 对象）。在全局 CRS 模式下须全局设置。 |

`Native` 不会生成 `SecAuditLogFormat` 指令，因此您自己的 `modsec` 自定义配置中的 `SecAuditLogFormat JSON` 仍然有效。`JSON` 为每条审计记录写入一个 JSON 对象，Splunk 等日志转发工具可直接解析（参见[将日志发送到 Splunk](advanced.md#send-logs-to-splunk)）。

## Monitoring <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM 支持 :x:

BunkerWeb monitoring pro system. This plugin is a prerequisite for some other plugins.

| 参数                           | 默认值 | 上下文 | 可重复 | 描述                                                                        |
| ------------------------------ | ------ | ------ | ------ | --------------------------------------------------------------------------- |
| `USE_MONITORING`               | `yes`  | global | 否     | Enable monitoring of BunkerWeb.                                             |
| `MONITORING_METRICS_DICT_SIZE` | `10M`  | global | 否     | Size of the dict to store monitoring metrics.                               |
| `MONITORING_IGNORE_URLS`       |        | global | 否     | List of URLs to ignore when monitoring separated with spaces (e.g. /health) |

## Mutual TLS

STREAM 支持 :warning:

Mutual TLS（mTLS）插件可在关键站点上强制执行客户端证书认证，确保只有受信任实体才能访问敏感资源。启用后，BunkerWeb 会在请求进入业务前完成身份鉴别，从而保护内部工具与合作伙伴集成。

BunkerWeb 会基于您配置的 CA 证书包和策略评估每一次 TLS 握手。未满足规则的客户端会被拦截，通过验证的连接则可以将证书细节传递给后端应用，以便执行更精细的授权控制。

**工作原理：**

1. 插件持续监控所选站点的 HTTPS 握手。
2. 在 TLS 交换阶段，BunkerWeb 检查客户端证书，并与指定的受信任存储进行链路校验。
3. 验证模式决定对未通过认证的客户端是拒绝、放行，还是仅为诊断目的而接受。参见下文“各模式保护什么”。
4. （可选）BunkerWeb 通过 `X-SSL-Client-*` 请求头暴露验证结果，便于上游应用实现自定义的访问逻辑。

!!! success "主要优势"

      1. **强化边界防护：** 只有完成身份验证的机器与用户才能访问核心路径。
      2. **灵活信任策略：** 可根据接入流程在严格与可选模式之间切换。
      3. **应用层可见性：** 将证书指纹和身份信息传递给下游服务，便于审计。
      4. **多层安全防护：** 将 mTLS 与 BunkerWeb 其他插件（如限流、黑白名单）组合使用，构建纵深防御。

### 使用步骤

遵循以下步骤安全部署 Mutual TLS：

1. **启用功能：** 在目标站点将 `USE_MTLS` 设置为 `yes`。
2. **提供 CA 证书包：** 将 `MTLS_CA_CERTIFICATE` 指向 Worker 可读取的 PEM 文件，或通过 `MTLS_CA_CERTIFICATE_DATA` 直接提供 base64/PEM 内联数据。Worker 会验证、缓存并将证书包分发到每个实例，无需逐实例挂载。
3. **选择验证模式：** `on` 强制要求证书，`optional` 放行未携带证书的客户端（仅在 `MTLS_URL` 列出的路径上要求证书），`optional_no_ca` 仅用于短期诊断。
4. **调节链路深度：** 若组织存在多级中间证书，可调整 `MTLS_VERIFY_DEPTH`。
5. **转发验证结果（可选）：** 若后端需要检查证书信息，请保持 `MTLS_FORWARD_CLIENT_HEADERS` 为 `yes`。
6. **维护吊销数据：** 若发布 CRL，请配置 `MTLS_CRL`（或 `MTLS_CRL_DATA`），使 BunkerWeb 能拒绝已吊销的证书。
7. **选择明文 HTTP 的处理方式：** `MTLS_HTTP_POLICY`（默认 `redirect`）决定本应受 mTLS 保护的明文 HTTP 请求如何处理。
8. **决定证书失败是否计入封禁（可选）：** `MTLS_COUNT_BAD_BEHAVIOR`（默认 `no`）可让 Bad Behavior 统计这些失败。

Worker 会先验证完整的候选 CA 证书包以及每个 CRL，再替换缓存文件。包含私钥的证书包或 CRL 来源会被拒绝，因为发布的文件会复制到每个实例。若 CRL 无法解析，或其签发者存在于证书包中而签名校验失败，该 CRL 会被拒绝；若签发 CRL 的 CA 不在证书包内，则记录警告后照常发布，因为 NGINX 会使用客户端提供的中间证书构建证书链。如果数据无法读取、格式无效或不匹配，则保留原有的 CA/CRL 配对并记录错误。请同时轮换 CA 和对应的 CRL，并及时修复无效来源，尤其要在 CRL 到期前完成。同时清空 `MTLS_CRL` 和 `MTLS_CRL_DATA` 表示主动移除吊销检查。移除 CA 配置、禁用 mTLS 或删除服务会移除相应的缓存文件；只要 `USE_MTLS` 仍为 `yes` 且模式不是 `optional_no_ca`，`ssl_verify_client` 就会继续针对内置的占位 CA 生效：`on` 模式下所有客户端都会收到 400，`optional` 模式下所有出示证书的客户端都会收到 400，直到重新配置 CA 为止。实际发生的移除会请求重新加载配置。

`client-cert` 任务每小时运行一次，因此您在磁盘上替换的 CA 证书包或 CRL 文件会在一小时内被读取生效。对于已过期的 CRL（在发布新的 CRL 之前，由该 CA 签发的所有客户端都会被拒绝）和已过期的 CA 证书，任务会记录错误。对于 7 天内到期的 CRL、30 天内到期的 CA 证书、证书包中不是 CA 的证书，以及（一旦配置了至少一个 CRL）证书包中没有 CRL 的每个 CA，任务会记录警告。缺少 CRL 的警告会点名每个没有 CRL 的 CA：证书链中每个签发证书的 CA（包括根 CA）都必须在 CRL 集合中有对应的 CRL，否则证书链包含其签发证书的客户端会被拒绝。上述各种情况下，任务仍会发布这些材料：无论如何 NGINX 都会拒绝受影响的客户端，保留旧材料也不会更好。

### 各模式保护什么

“到达您的后端”指其他 BunkerWeb 插件也接受该请求之后，请求被转发到服务。

- **`on`：** 每个 HTTPS 请求都需要能通过 CA 证书包验证的证书。没有证书或证书无效的请求会收到 NGINX 返回的 `400`，永远不会到达您的后端。明文 HTTP 遵循 `MTLS_HTTP_POLICY`，覆盖所有路径。
- **不带 `MTLS_URL` 的 `optional`：** 本身不强制任何内容。没有证书的客户端可到达您的后端，无论 HTTPS 还是明文 HTTP。出示无效证书的客户端在 HTTPS 上仍会被拒绝（`400`）。当您的应用读取转发的 `X-SSL-Client-*` 请求头并自行决定时，可使用该模式。
- **带 `MTLS_URL` 的 `optional`：** 在匹配的 HTTPS 路径上，如果客户端未出示证书，BunkerWeb 拒绝请求，默认返回 `403`；设置 `DENY_HTTP_STATUS=444` 时会关闭连接。在明文 HTTP 上，这些路径遵循 `MTLS_HTTP_POLICY`。其他明文 HTTP 路径可通过 mTLS 检查。对于其他 HTTPS 路径，mTLS 允许客户端出示有效证书或不出示证书。NGINX 会拒绝无效证书（`400`）。
- **`optional_no_ca`：** 用于诊断，而非保护。NGINX 会请求证书，并容忍信任链错误（自签名证书、未知颁发者、不受信任的证书链），因此没有任何 CA 担保的客户端仍能完成握手。其他任何验证错误仍会在 HTTPS 上以 `400` 拒绝客户端，例如已过期或已吊销的证书。不带 `MTLS_URL` 时不强制任何内容。带 `MTLS_URL` 时，匹配的路径仍需要能通过 CA 证书包验证的证书；若未配置 CA 证书包，则无法验证任何证书，这些路径会拒绝所有客户端。

在 `SECURITY_MODE=detect` 下，BunkerWeb 自身发出的拒绝和重定向（按路径规则、明文 HTTP 策略、无效的 `MTLS_URL` 规则）只会被记录而不会执行，请求会继续交给下一个插件。`on` 和 `optional` 在握手层面的检查由 NGINX 完成，不受安全模式影响。

### 明文 HTTP 请求

客户端证书只在 TLS 内传输，因此握手层面的检查无法保护明文 HTTP。对于 `USE_MTLS` 为 `yes` 的服务，`MTLS_HTTP_POLICY` 决定本应受 mTLS 保护的明文 HTTP 请求如何处理：`MTLS_VERIFY_CLIENT` 为 `on` 时是所有路径，否则是 `MTLS_URL` 匹配的路径。在不带 `MTLS_URL` 的 `optional` 或 `optional_no_ca` 下，mTLS 在 HTTPS 上不保护任何内容，因此在 HTTP 上同样不保护。

- `redirect`（默认）：客户端会收到一个 `301`，跳转到同一 URL 的 HTTPS 地址。没有可用 `Host` 请求头的请求则会被拒绝。该重定向会保留 `Host` 请求头中的端口；如果服务声明了自己的 HTTPS 端口，则使用该端口，与 SSL 插件的重定向一致：当 HTTP 与 HTTPS 端口不同、未作此声明且不是标准的 80/443 组合时，客户端会被通过 HTTPS 重定向到 HTTP 端口号，此时请使用 `MTLS_HTTP_POLICY=deny`，或在 BunkerWeb 前端做重定向。
- `deny`：请求以拒绝状态码被拒绝（`DENY_HTTP_STATUS`，默认 `403`）。
- `allow`：当 `MTLS_VERIFY_CLIENT` 为 `on` 时，明文 HTTP 像以前一样被提供服务。`MTLS_URL` 路径仍被拒绝。

SSL 插件已经发出的 HTTPS 重定向（`REDIRECT_HTTP_TO_HTTPS`，或其检测到 HTTPS 时的 `AUTO_REDIRECT_HTTP_TO_HTTPS`）优先生效，因此该策略只会看到这种重定向放行的明文 HTTP 请求。ACME HTTP-01 质询仍可访问：当某个 solver 拥有它时，对 `/.well-known/acme-challenge/<token>` 的明文 HTTP `GET` 或 `HEAD`，mTLS 不会干预，即存在令牌的本地 Let's Encrypt solver，或将 `LETS_ENCRYPT_PASSTHROUGH` 或 `ACME_PASSTHROUGH` 设为 `yes`。`/.well-known/acme-challenge/` 下的其他任何路径都遵循该策略。在服务上将 `LISTEN_HTTP` 设为 `no` 可完全关闭明文 HTTP 端口。

### 配置设置

| 设置                           | 默认值     | 上下文    | 多个 | 说明                                                                                                                                                                                                                                                                                                                                            |
| ------------------------------ | ---------- | --------- | ---- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MTLS`                     | `no`       | multisite | 否   | **启用 mutual TLS：** 为当前站点启用客户端证书认证。                                                                                                                                                                                                                                                                                            |
| `MTLS_CA_CERTIFICATE_PRIORITY` | `file`     | multisite | 否   | **客户端 CA 证书包优先级：** 客户端 CA 证书包的来源：`file`（路径）或 `data`（base64/PEM）。                                                                                                                                                                                                                                                    |
| `MTLS_CA_CERTIFICATE`          |            | multisite | 否   | **客户端 CA 证书包路径：** 受信任客户端 CA 证书包（PEM）的路径，需 Worker 可读。当 `MTLS_VERIFY_CLIENT` 为 `on` 或 `optional` 时必填。                                                                                                                                                                                                       |
| `MTLS_CA_CERTIFICATE_DATA`     |            | multisite | 否   | **客户端 CA 证书包数据：** 直接以 base64 或 PEM 提供的受信任客户端 CA 证书包（例如通过 Web UI）。                                                                                                                                                                                                                                               |
| `MTLS_VERIFY_CLIENT`           | `on`       | multisite | 否   | **验证模式：** `on` 要求每个 HTTPS 请求都带有效证书。`optional` 请求证书、拒绝无效证书，除非设置了 `MTLS_URL`，否则不再强制其他内容。`optional_no_ca` 请求证书但不对照 CA 验证（仅用于诊断）。参见“各模式保护什么”。                                                                                                                            |
| `MTLS_URL`                     |            | multisite | 是   | **mTLS URL：** 用于匹配规范化请求 URI 的正则表达式。匹配的 HTTPS 路径要求有效的客户端证书。匹配的明文 HTTP 请求按 `MTLS_HTTP_POLICY` 处理。按路径保护时请使用 `optional`。区分大小写，请锚定到目录。留空表示没有按路径的规则：在 `optional` 或 `optional_no_ca` 下不强制任何内容，要对整个站点要求证书，需将 `MTLS_VERIFY_CLIENT` 设置为 `on`。 |
| `MTLS_HTTP_POLICY`             | `redirect` | multisite | 否   | **HTTP 策略：** 对本应受 mTLS 保护的明文 HTTP 请求如何处理：`redirect` 重定向到 HTTPS，`deny` 拒绝，`allow` 放行（仅限全站模式，`MTLS_URL` 路径仍被拒绝）。                                                                                                                                                                                     |
| `MTLS_COUNT_BAD_BEHAVIOR`      | `no`       | multisite | 否   | **在 Bad Behavior 中统计 mTLS 失败：** 让 Bad Behavior 统计客户端证书缺失或无效时 NGINX 返回的 `400`，以及 mTLS 自身发出的拒绝。设为 `no` 时，没有有效证书的客户端不会仅因此被封禁。                                                                                                                                                            |
| `MTLS_VERIFY_DEPTH`            | `2`        | multisite | 否   | **验证深度：** 接受的客户端证书最大链深。                                                                                                                                                                                                                                                                                                       |
| `MTLS_FORWARD_CLIENT_HEADERS`  | `yes`      | multisite | 否   | **转发客户端请求头：** 传播验证结果（状态、DN、签发者、序列号、指纹和有效期等 `X-SSL-Client-*` 请求头）。客户端自行发送的 `X-SSL-*` 请求头总是在入口处被剥离，因此这些值无法被伪造。                                                                                                                                                            |
| `MTLS_CRL_PRIORITY`            | `file`     | multisite | 否   | **客户端 CRL 优先级：** CRL 的来源：`file`（路径）或 `data`（base64/PEM）。                                                                                                                                                                                                                                                                     |
| `MTLS_CRL`                     |            | multisite | 否   | **客户端 CRL 路径：** 指向 PEM 编码证书吊销列表的可选路径，需 Worker 可读。仅在成功加载 CA 证书包时生效。NGINX 要求链中每个签发证书的 CA（包括根 CA）都提供 CRL。过期的 CRL 会导致其 CA 的客户端被拒绝。                                                                                                                                     |
| `MTLS_CRL_DATA`                |            | multisite | 否   | **客户端 CRL 数据：** 直接以 base64 或 PEM 提供的吊销列表。                                                                                                                                                                                                                                                                                     |

!!! info "新的 CRL 或客户端 CA 变更会清除已缓存的 TLS 会话"
    CRL 或客户端 CA 证书包的变更会一次性清除实例中所有已缓存的 TLS 会话，因为会话缓存的名称包含已发布 CA 证书包和 CRL 的哈希值。已吊销的证书无法恢复之前的会话，其他客户端只需重新进行一次完整握手。

!!! tip "谨慎编写 `MTLS_URL` 规则"
    - 匹配区分大小写：`^/admin` 不匹配 `/Admin`。在表达式开头加上 `(?i)` 可忽略大小写。
    - 正则作用于经 NGINX 规范化后的 URI（已解码、点段已解析、重复斜杠已合并），不含查询字符串，因此 `/a/../admin` 和 `//admin` 已被覆盖。
    - 请锚定到目录，而不是文件名。请写 `^/admin(/|$)` 而不是 `^/admin$`，后者不匹配 `/admin/`。锚定到文件名的规则（如 `^/admin/index\.html$`）同样不覆盖 `/admin/`：NGINX 会通过内部重定向从该文件提供它。
    - 路径参数（如 `/admin;x=1`）以及您的后端在 NGINX 之外额外执行的任何规范化（例如 `..;/` 或反斜杠）需要由您自行在正则中覆盖。BunkerWeb 匹配的是 NGINX 看到的 URI。
    - 无效的正则会以关闭方式失败：任何此前没有规则匹配的请求都会被拒绝（默认返回 `403`，设置 `DENY_HTTP_STATUS=444` 时关闭连接），直到您修复它。BunkerWeb 会在启动时以及每次重新加载后记录一条指明服务和匹配表达式的错误。

!!! tip "配置一次，处处分发"
    CA 证书包和吊销列表无需挂载到 BunkerWeb 容器中。只需将文件路径或内联数据提供给 Worker；Worker 会验证、缓存并将其分发到每个实例。更新会在下一次任务运行时自动获取并重新分发。

!!! warning "严格模式需提供 CA 证书包"
    当 `MTLS_VERIFY_CLIENT` 为 `on` 或 `optional` 时，Worker 必须能够验证并缓存客户端 CA 证书包。在证书包通过验证并分发之前，每个实例都会回退到一个没有任何客户端能够构建信任链的占位 CA。在 `on` 模式下，所有客户端都会被拒绝。在 `optional` 模式下，不提供证书的客户端仍会被放行，这正是该模式的含义；对于此类请求，如果设置了 `MTLS_URL`，则由它提出证书要求；如果留空，则不做任何要求。而提供了证书的客户端会被拒绝，因为没有任何东西可以用来验证它。`optional_no_ca` 仅建议用于排查问题，因为它会降低认证强度。

!!! warning "mTLS 先于白名单运行"
    mTLS 在 SSL 插件之后、白名单之前被评估。匹配 `WHITELIST_IP`、`WHITELIST_URI`、`WHITELIST_USER_AGENT`（或 `WHITELIST_RDNS`、`WHITELIST_ASN` 的默认条目）的客户端，在 mTLS 要求证书的地方仍然需要证书。在之前的版本中，白名单会跳过 `MTLS_URL` 检查。若要恢复该优先级，请将 `PLUGINS_ORDER_ACCESS` 设置为 `ssl whitelist mtls`。如果您自行设置了 `PLUGINS_ORDER_ACCESS`（全局或按服务），您的值会被保留：若其中包含 `whitelist` 但未包含 `mtls`，mTLS 在该处仍会在白名单之后运行；若两者都未包含，则其余插件遵循默认顺序，其中 mTLS 在白名单之前运行。请在该值中将 `mtls` 紧跟在 `ssl` 之后。

!!! info "Bad Behavior 默认不统计证书失败"
    当 `MTLS_COUNT_BAD_BEHAVIOR` 为 `no` 时，Bad Behavior 插件不会统计客户端证书缺失或无效时 NGINX 返回的 `400`，也不会统计 mTLS 自身发出的拒绝（按路径规则、明文 HTTP 策略、无效的 `MTLS_URL` 正则），因此没有有效证书的客户端不会仅因此被封禁。同一服务上的其他 `400` 仍会计入。设为 `yes` 可重新统计。对证书缺失或无效的响应现在是 BunkerWeb 的 `400` 错误页面，前提是 Errors 插件处理 `400`（默认如此，除非 `ERRORS` 为 `400` 设置了自定义页面）；否则仍是 NGINX 的标准页面。

!!! info "Stream 服务"
    只有 `on` 要求每个 stream 客户端都出示证书。两种可选模式都会检查客户端出示的证书。`optional_no_ca` 允许某些信任链错误。`optional` 和 `optional_no_ca` 会放行没有证书的客户端，而 `MTLS_URL` 和 `MTLS_HTTP_POLICY` 仅适用于 HTTP。同时监听明文和 TLS stream 端口的服务只在 TLS 端口上要求证书：明文端口保持开放，因此对要求证书的服务请将 `LISTEN_STREAM` 设为 `no`。

!!! info "`X-SSL-Client-*` 请求头只会到达反向代理和 gRPC 上游"
    BunkerWeb 会把验证结果转发给使用反向代理或 gRPC 插件配置的服务。PHP/FastCGI 和自定义 location 不会收到它们：请在您的配置中自行传递 NGINX 的 `$ssl_client_*` 变量。

!!! info "受信证书与验证"
    `ssl_client_certificate` 与 `ssl_trusted_certificate` 都是用于校验客户端证书的信任库，唯一区别在于前者会在 CertificateRequest 中向客户端声明其 CA，后者不会。BunkerWeb 此前把两者指向同一个文件，因此后者没有任何额外作用，现已移除。它同时也是启用 `ssl_stapling` 时用来校验 OCSP 响应的信任库——而 BunkerWeb 从不启用该功能，所以指向*客户端* CA 证书包时它始终无效，但这是一个陷阱，如今已经消除。

!!! info "入站 `X-SSL-*` 请求头总是被剥离"
    在请求到达您的应用之前，BunkerWeb 会移除客户端自行发送的每一个 `X-SSL-*` 请求头：适用于所有站点，无论是否启用 mTLS，HTTP/1.1、HTTP/2 与 HTTP/3 一视同仁。只有 BunkerWeb 从已验证的 TLS 握手中导出的值才会被转发，且仅当 `MTLS_FORWARD_CLIENT_HEADERS` 为 `yes` 时才转发，因此客户端无法伪造 `X-SSL-Client-Verify: SUCCESS`。 您的应用仍须校验 `X-SSL-Client-Verify` 是否为 `SUCCESS`：在 `MTLS_VERIFY_CLIENT=optional` 下，匿名请求同样会被转发，其 `X-SSL-Client-Verify` 为 `NONE` 且 `X-SSL-Client-DN` 为空，若把 DN 当作认证凭据就会放行该请求。

    如果 BunkerWeb 位于另一个自行终结 mTLS 并注入这些请求头的代理之后，请在剥离之前捕获该值并重新发布。添加一份自定义的 `server-http` 配置：

    ```nginx
    set $trusted_ssl_verify $http_x_ssl_client_verify;
    ```

    然后通过 `REVERSE_PROXY_HEADERS: "X-SSL-Client-Verify $trusted_ssl_verify"` 转发。仅使用 `REVERSE_PROXY_HEADERS` 无效：`proxy_set_header` 求值时 `$http_x_ssl_client_verify` 已经为空，而 `set` 运行在 server-rewrite 阶段，早于剥离。

!!! warning "配置按路径的 mTLS"
    NGINX 的 `ssl_verify_client` 指令仅在 `server` 上下文有效，无法置于 `location` 块中。若只想在部分路径上要求证书，请将 `MTLS_VERIFY_CLIENT` 设为 `optional`，使所有路径都能完成握手，然后在 `MTLS_URL_n` 中列出受保护的路径。BunkerWeb 随后会在 Lua 中按请求对匹配的 URL 强制要求证书。要获得真正的强制效果请使用 `optional`：`optional_no_ca` 会在握手时跳过 CA 检查，而按路径的检查仍需要能通过 CA 证书包验证的证书，因此未配置 CA 证书包时，匹配的路径会拒绝所有客户端。如果在设置 `MTLS_URL_n` 的同时仍将 `MTLS_VERIFY_CLIENT` 保持为 `on`，NGINX 会在握手阶段直接拒绝无证书的客户端，按路径逻辑无从生效，强制仍是全站范围（此时 BunkerWeb 会在启动时记录一条警告）。

!!! info "可选模式下浏览器的证书提示"
    TLS 握手发生在 NGINX 获知请求 URL 之前，因此在 `optional` 模式下，NGINX 仍会在每次连接时发送 `CertificateRequest`。证书要求变为按路径生效，但握手阶段的证书请求并不区分路径：浏览器在未受保护的路径上仍可能提示选择证书（行为因浏览器而异）。对于其他 HTTPS 路径，mTLS 允许客户端出示有效证书或不出示证书。NGINX 会拒绝无效证书。

### 配置示例

=== "严格访问控制"

    要求客户端提供由您的私有 CA 签发的有效证书，并将验证信息转发给后端：

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/engineering-ca.pem"
    MTLS_VERIFY_CLIENT: "on"
    MTLS_VERIFY_DEPTH: "2"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

=== "可选客户端认证"

    允许匿名用户访问，但在客户端提供证书时转发证书详情。这本身不强制任何内容：由您的应用根据转发的请求头决定：

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/partner-ca.pem"
    MTLS_VERIFY_CLIENT: "optional"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

=== "无 CA 的诊断"

    即便证书无法链到受信任的 CA 证书包，也允许连接完成。仅用于排查问题：

    ```yaml
    USE_MTLS: "yes"
    MTLS_VERIFY_CLIENT: "optional_no_ca"
    MTLS_FORWARD_CLIENT_HEADERS: "no"
    ```

=== "按路径的 mTLS（例如仅 `/login`）"

    仅在选定路径上要求客户端证书，同时保持站点其余部分开放。验证以 `optional` 模式运行，使未认证路径能够完成握手；随后 BunkerWeb 会在 Lua 中按请求对匹配 `MTLS_URL_n` 的 URL 强制证书（每个条目一个正则）：

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/partner-ca.pem"
    MTLS_VERIFY_CLIENT: "optional"
    MTLS_URL_1: "^/login(/|$)"
    MTLS_URL_2: "^/admin(/|$)"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

    | 请求                 | 证书        | 结果                                                           |
    | -------------------- | ----------- | -------------------------------------------------------------- |
    | `GET /`              | 无          | 允许（路径不受 mTLS 约束）                                     |
    | `GET /login`         | 无          | 拒绝（默认返回 `403`，设置 `DENY_HTTP_STATUS=444` 时关闭连接） |
    | `GET /login`         | 有效        | 允许，转发 `X-SSL-Client-*`                                    |
    | 任意路径             | 无效 / 过期 | 被 NGINX 拒绝（`400`）                                         |
    | `GET /login`（HTTP） | 无          | 重定向到 HTTPS（`MTLS_HTTP_POLICY` 为 `redirect`）             |

## OpenAPI Validator <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/3oZOO1XdSlc' title='OpenAPI Validator' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

如需更详细的指南，请参阅[高级用法](advanced.md#openapi-validator-pro)文档。

STREAM 支持 :x:

Validates incoming HTTP requests against an OpenAPI / Swagger specification.

| 参数                         | 默认值                              | 上下文    | 可重复 | 描述                                                                                            |
| ---------------------------- | ----------------------------------- | --------- | ------ | ----------------------------------------------------------------------------------------------- |
| `USE_OPENAPI_VALIDATOR`      | `no`                                | multisite | 否     | Enable OpenAPI route validation for this site.                                                  |
| `OPENAPI_SPEC`               |                                     | multisite | 否     | Absolute path or HTTP(S) URL to the OpenAPI (swagger) document in JSON/YAML format.             |
| `OPENAPI_BASE_PATH`          |                                     | multisite | 否     | Optional base path prefix to prepend to every path in the spec (overrides servers[*].url path). |
| `OPENAPI_ALLOW_UNSPECIFIED`  | `no`                                | multisite | 否     | Allow requests to paths not listed in the specification (otherwise they are denied).            |
| `OPENAPI_ALLOW_INSECURE_URL` | `no`                                | multisite | 否     | Allow fetching the OpenAPI spec over plain HTTP (not recommended).                              |
| `OPENAPI_IGNORE_URLS`        | `^/docs$ ^/redoc$ ^/openapi\.json$` | multisite | 否     | List of URL regexes to bypass OpenAPI validation (space separated).                             |
| `OPENAPI_MAX_SPEC_SIZE`      | `2M`                                | global    | 否     | Maximum allowed size of the OpenAPI document (accepts suffix k/M/G).                            |
| `OPENAPI_VALIDATE_PARAMS`    | `yes`                               | multisite | 否     | Validate query, header, cookie, and path parameters against the OpenAPI specification.          |

## OpenID Connect <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/0e4lcXTIIfs' title='OpenID Connect' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

如需更详细的指南，请参阅[高级用法](advanced.md#openid-connect-pro)文档。

STREAM 支持 :x:

OpenID Connect authentication plugin providing SSO capabilities with identity providers.

| 参数                                      | 默认值                 | 上下文    | 可重复 | 描述                                                                                                                                                        |
| ----------------------------------------- | ---------------------- | --------- | ------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_OPENIDC`                             | `no`                   | multisite | 否     | Enable or disable OpenID Connect authentication.                                                                                                            |
| `OPENIDC_DISCOVERY`                       |                        | multisite | 否     | OpenID Connect discovery URL (e.g. https://idp.example.com/.well-known/openid-configuration).                                                               |
| `OPENIDC_CLIENT_ID`                       |                        | multisite | 否     | OAuth 2.0 client identifier registered with the IdP.                                                                                                        |
| `OPENIDC_CLIENT_SECRET`                   |                        | multisite | 否     | OAuth 2.0 client secret registered with the IdP.                                                                                                            |
| `OPENIDC_TOKEN_ENDPOINT_AUTH_METHOD`      | `basic`                | multisite | 否     | Token endpoint auth method: basic (recommended, HTTP Basic), post (POST body), secret_jwt (JWT with client secret), private_key_jwt (JWT with RSA key).     |
| `OPENIDC_CLIENT_RSA_PRIVATE_KEY`          |                        | multisite | 否     | PEM-encoded RSA private key for private_key_jwt authentication.                                                                                             |
| `OPENIDC_CLIENT_RSA_PRIVATE_KEY_ID`       |                        | multisite | 否     | Optional key ID (kid) for private_key_jwt authentication.                                                                                                   |
| `OPENIDC_CLIENT_JWT_ASSERTION_EXPIRES_IN` |                        | multisite | 否     | JWT assertion lifetime in seconds (empty to use library default).                                                                                           |
| `OPENIDC_REDIRECT_URI`                    | `/callback`            | multisite | 否     | URI path where the IdP redirects after authentication.                                                                                                      |
| `OPENIDC_SCOPE`                           | `openid email profile` | multisite | 否     | Space-separated list of OAuth 2.0 scopes to request.                                                                                                        |
| `OPENIDC_AUTHORIZATION_PARAMS`            |                        | multisite | 否     | Additional authorization params as comma-separated key=value pairs (e.g. audience=api,resource=xyz). URL-encode values if needed.                           |
| `OPENIDC_USE_NONCE`                       | `yes`                  | multisite | 否     | Use nonce in authentication requests to prevent replay attacks.                                                                                             |
| `OPENIDC_USE_PKCE`                        | `no`                   | multisite | 否     | Use PKCE (Proof Key for Code Exchange) for authorization code flow.                                                                                         |
| `OPENIDC_FORCE_REAUTHORIZE`               | `no`                   | multisite | 否     | Force re-authorization on every request (not recommended for production).                                                                                   |
| `OPENIDC_REFRESH_SESSION_INTERVAL`        |                        | multisite | 否     | Interval in seconds to silently re-authenticate (empty to disable).                                                                                         |
| `OPENIDC_IAT_SLACK`                       | `120`                  | multisite | 否     | Allowed clock skew in seconds for token validation.                                                                                                         |
| `OPENIDC_ACCESS_TOKEN_EXPIRES_IN`         | `3600`                 | multisite | 否     | Default access token lifetime (seconds) if not provided by IdP.                                                                                             |
| `OPENIDC_RENEW_ACCESS_TOKEN_ON_EXPIRY`    | `yes`                  | multisite | 否     | Automatically renew access token using refresh token when expired.                                                                                          |
| `OPENIDC_ACCEPT_UNSUPPORTED_ALG`          | `no`                   | multisite | 否     | Accept tokens signed with unsupported algorithms (not recommended).                                                                                         |
| `OPENIDC_LOGOUT_PATH`                     | `/logout`              | multisite | 否     | URI path for logout requests.                                                                                                                               |
| `OPENIDC_REVOKE_TOKENS_ON_LOGOUT`         | `no`                   | multisite | 否     | Revoke tokens at the IdP when logging out.                                                                                                                  |
| `OPENIDC_REDIRECT_AFTER_LOGOUT_URI`       |                        | multisite | 否     | URI to redirect after logout (leave empty for IdP default).                                                                                                 |
| `OPENIDC_POST_LOGOUT_REDIRECT_URI`        |                        | multisite | 否     | URI to redirect after IdP logout is complete.                                                                                                               |
| `OPENIDC_TIMEOUT_CONNECT`                 | `10000`                | multisite | 否     | Connection timeout in milliseconds for IdP requests.                                                                                                        |
| `OPENIDC_TIMEOUT_SEND`                    | `10000`                | multisite | 否     | Send timeout in milliseconds for IdP requests.                                                                                                              |
| `OPENIDC_TIMEOUT_READ`                    | `10000`                | multisite | 否     | Read timeout in milliseconds for IdP requests.                                                                                                              |
| `OPENIDC_SSL_VERIFY`                      | `yes`                  | multisite | 否     | Verify SSL certificates when communicating with the IdP.                                                                                                    |
| `OPENIDC_KEEPALIVE`                       | `yes`                  | multisite | 否     | Enable HTTP keepalive for connections to the IdP.                                                                                                           |
| `OPENIDC_HTTP_PROXY`                      |                        | multisite | 否     | HTTP proxy URL for IdP connections (e.g. http://proxy:8080).                                                                                                |
| `OPENIDC_HTTPS_PROXY`                     |                        | multisite | 否     | HTTPS proxy URL for IdP connections (e.g. http://proxy:8080).                                                                                               |
| `OPENIDC_USER_HEADER`                     | `X-User`               | multisite | 否     | Header to pass user info to upstream (empty to disable).                                                                                                    |
| `OPENIDC_USER_HEADER_CLAIM`               | `sub`                  | multisite | 否     | ID token claim to use for the user header (e.g. sub, email, preferred_username).                                                                            |
| `OPENIDC_DISPLAY_CLAIM`                   | `preferred_username`   | multisite | 否     | Claim to use for display in logs and metrics (e.g. preferred_username, name, email). Falls back to User Header Claim if not found.                          |
| `OPENIDC_EMAIL_HEADER`                    | `X-Email`              | multisite | 否     | Header to pass the user email to upstream (empty to disable).                                                                                               |
| `OPENIDC_EMAIL_CLAIM`                     | `email`                | multisite | 否     | ID token/userinfo claim used for the email header (e.g. email).                                                                                             |
| `OPENIDC_GROUPS_HEADER`                   | `X-Groups`             | multisite | 否     | Header to pass the user groups to upstream (empty to disable).                                                                                              |
| `OPENIDC_GROUPS_CLAIM`                    | `groups`               | multisite | 否     | ID token/userinfo claim used for the groups header (e.g. groups, roles).                                                                                    |
| `OPENIDC_GROUPS_SEPARATOR`                | `,`                    | multisite | 否     | Separator used to join multiple group values in the groups header.                                                                                          |
| `OPENIDC_NAME_HEADER`                     | `X-Name`               | multisite | 否     | Header to pass the user display name to upstream (empty to disable).                                                                                        |
| `OPENIDC_NAME_CLAIM`                      | `name`                 | multisite | 否     | ID token/userinfo claim used for the display name header (e.g. name).                                                                                       |
| `OPENIDC_DISCOVERY_DICT_SIZE`             | `1m`                   | global    | 否     | Size of the shared dictionary to cache discovery data.                                                                                                      |
| `OPENIDC_JWKS_DICT_SIZE`                  | `1m`                   | global    | 否     | Size of the shared dictionary to cache JWKS data.                                                                                                           |
| `OPENIDC_USE_ACL`                         | `no`                   | multisite | 否     | Enable claim-based access control (ACL) after OIDC authentication. When enabled, only users whose claims match the configured rules will be granted access. |
| `OPENIDC_ACL_MATCH_MODE`                  | `all`                  | multisite | 否     | How multiple ACL rules are evaluated. 'all' means every rule must pass (AND logic). 'any' means at least one rule must pass (OR logic).                     |
| `OPENIDC_ACL_DENIED_URL`                  |                        | multisite | 否     | URL to redirect to when access is denied by ACL. If empty, returns a 403 Forbidden response.                                                                |
| `OPENIDC_ACL_CLAIM`                       |                        | multisite | 是     | Name of the OIDC claim to check (e.g. groups, email, sub, preferred_username).                                                                              |
| `OPENIDC_ACL_CLAIM_VALUE`                 |                        | multisite | 是     | Expected value for the claim. For array claims (e.g. groups), checks if this value is a member. For string claims, checks strict equality.                  |

## PHP

STREAM 支持 :x:

PHP 插件为 BunkerWeb 提供了与 PHP-FPM 的无缝集成，从而为您的网站启用动态 PHP 处理。此功能支持在同一台机器上运行的本地 PHP-FPM 实例和远程 PHP-FPM 服务器，让您在配置 PHP 环境时拥有灵活性。

**工作原理：**

1.  当客户端从您的网站请求 PHP 文件时，BunkerWeb 会将请求路由到已配置的 PHP-FPM 实例。
2.  对于本地 PHP-FPM，BunkerWeb 通过 Unix 套接字文件与 PHP 解释器通信。
3.  对于远程 PHP-FPM，BunkerWeb 使用 FastCGI 协议将请求转发到指定的主机和端口。
4.  PHP-FPM 处理脚本并返回生成的内容给 BunkerWeb，然后由 BunkerWeb 将其交付给客户端。
5.  URL 重写会自动配置，以支持使用“美观 URL”的常见 PHP 框架和应用程序。

### 如何使用

请按照以下步骤配置和使用 PHP 功能：

1.  **选择您的 PHP-FPM 设置：** 决定您将使用本地还是远程 PHP-FPM 实例。
2.  **配置连接：** 对于本地 PHP，请指定套接字路径；对于远程 PHP，请提供主机名和端口。
3.  **设置文档根目录：** 使用适当的路径设置，配置包含您的 PHP 文件的根文件夹。
4.  **让 BunkerWeb 处理其余部分：** 配置完成后，BunkerWeb 会自动将 PHP 请求路由到您的 PHP-FPM 实例。

### 配置设置

| 设置              | 默认值 | 上下文    | 多选 | 描述                                                                          |
| ----------------- | ------ | --------- | ---- | ----------------------------------------------------------------------------- |
| `REMOTE_PHP`      |        | multisite | 否   | **远程 PHP 主机：** 远程 PHP-FPM 实例的主机名。留空以使用本地 PHP。           |
| `REMOTE_PHP_PATH` |        | multisite | 否   | **远程路径：** 远程 PHP-FPM 实例中包含文件的根文件夹。                        |
| `REMOTE_PHP_PORT` | `9000` | multisite | 否   | **远程端口：** 远程 PHP-FPM 实例的端口。                                      |
| `LOCAL_PHP`       |        | multisite | 否   | **本地 PHP 套接字：** PHP-FPM 套接字文件的路径。留空以使用远程 PHP-FPM 实例。 |
| `LOCAL_PHP_PATH`  |        | multisite | 否   | **本地路径：** 本地 PHP-FPM 实例中包含文件的根文件夹。                        |

!!! tip "本地与远程 PHP-FPM"
    选择最适合您基础架构的设置：

    -   **本地 PHP-FPM** 由于基于套接字的通信而提供更好的性能，并且在 PHP 与 BunkerWeb 在同一台机器上运行时是理想选择。
    -   **远程 PHP-FPM** 通过允许在单独的服务器上进行 PHP 处理，提供了更大的灵活性和可伸缩性。

!!! warning "路径配置"
    `REMOTE_PHP_PATH` 或 `LOCAL_PHP_PATH` 必须与存储 PHP 文件的实际文件系统路径匹配；否则，将发生“文件未找到”错误。

!!! info "URL 重写"
    PHP 插件会自动配置 URL 重写以支持现代 PHP 应用程序。对不存在的文件的请求将被定向到 `index.php`，原始请求 URI 将作为查询参数提供。

### 配置示例

=== "本地 PHP-FPM 配置"

    使用本地 PHP-FPM 实例的配置：

    ```yaml
    LOCAL_PHP: "/var/run/php/php8.1-fpm.sock"
    LOCAL_PHP_PATH: "/var/www/html"
    ```

=== "远程 PHP-FPM 配置"

    使用远程 PHP-FPM 实例的配置：

    ```yaml
    REMOTE_PHP: "php-server.example.com"
    REMOTE_PHP_PORT: "9000"
    REMOTE_PHP_PATH: "/var/www/html"
    ```

=== "自定义端口配置"

    在非标准端口上使用 PHP-FPM 的配置：

    ```yaml
    REMOTE_PHP: "php-server.example.com"
    REMOTE_PHP_PORT: "9001"
    REMOTE_PHP_PATH: "/var/www/html"
    ```

=== "WordPress 配置"

    为 WordPress 优化的配置：

    ```yaml
    LOCAL_PHP: "/var/run/php/php8.1-fpm.sock"
    LOCAL_PHP_PATH: "/var/www/html/wordpress"
    ```

## Pro

STREAM 支持 :x:

Pro 插件为 BunkerWeb 的企业部署捆绑了高级功能和增强功能。它解锁了额外的功能、高级插件和扩展功能，以补充核心 BunkerWeb 平台。它为企业级部署提供了增强的安全性、性能和管理选项。

**工作原理：**

1.  使用有效的 Pro 许可证密钥，BunkerWeb 会连接到 Pro API 服务器以验证您的订阅。
2.  一旦通过身份验证，该插件会自动下载并安装 Pro 专属插件和扩展。
3.  您的 Pro 状态会定期验证，以确保您能持续访问高级功能。
4.  高级插件会无缝集成到您现有的 BunkerWeb 配置中。
5.  所有 Pro 功能都与开源核心协调工作，是增强而非取代功能。

!!! success "主要优势"

      1. **高级扩展：** 访问社区版中没有的专属插件和功能。
      2. **增强性能：** 优化的配置和高级缓存机制。
      3. **企业支持：** 优先协助和专属支持渠道。
      4. **无缝集成：** Pro 功能与社区功能并行工作，不会产生配置冲突。
      5. **自动更新：** 高级插件会自动下载并保持最新状态。

### 如何使用

请按照以下步骤配置和使用 Pro 功能：

1.  **获取许可证密钥：** 从 [BunkerWeb 面板](https://panel.bunkerweb.io/store/bunkerweb-pro?language=chinese&utm_campaign=self&utm_source=doc)开始 30 天免费试用或购买 Pro 许可证（[分步指南](index.md#pro-version)）。
2.  **配置您的许可证密钥：** 使用 `PRO_LICENSE_KEY` 设置来配置您的许可证。
3.  **让 BunkerWeb 处理其余部分：** 一旦配置了有效的许可证，Pro 插件将自动下载并激活。
4.  **监控您的 Pro 状态：** 在 [Web UI](web-ui.md) 中检查健康指示器，以确认您的 Pro 订阅状态。

### 配置设置

| 设置              | 默认值 | 上下文 | 多选 | 描述                                                           |
| ----------------- | ------ | ------ | ---- | -------------------------------------------------------------- |
| `PRO_LICENSE_KEY` |        | global | 否   | **Pro 许可证密钥：** 用于身份验证的 BunkerWeb Pro 许可证密钥。 |

!!! tip "许可证管理"
    您的 Pro 许可证与您的特定部署环境相关联。如果您需要转移许可证或对您的订阅有疑问，请通过 [BunkerWeb 面板](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc) 联系支持。

!!! info "Pro 功能"
    随着新功能的增加，可用的具体 Pro 功能可能会随时间演变。Pro 插件会自动处理所有可用功能的安装和配置。

!!! warning "网络要求"
    Pro 插件需要出站互联网访问权限，以连接到 BunkerWeb API 进行许可证验证和下载高级插件。请确保您的防火墙允许连接到 `api.bunkerweb.io` 的 443 端口 (HTTPS)。

### 常见问题解答

**问：如果我的 Pro 许可证到期会怎样？**

答：如果您的 Pro 许可证到期，对高级功能和插件的访问将被禁用。但是，您的 BunkerWeb 安装将继续使用所有社区版功能正常运行。要重新获得对 Pro 功能的访问权限，只需续订您的许可证即可。

**问：Pro 功能会干扰我现有的配置吗？**

答：不会，Pro 功能旨在与您当前的 BunkerWeb 设置无缝集成。它们在不更改或干扰您现有配置的情况下增强功能，确保了平稳可靠的体验。

**问：我可以在购买前试用 Pro 功能吗？**

答：当然可以！BunkerWeb 提供两种 Pro 计划以满足您的需求：

- **BunkerWeb PRO Standard：** 完全访问 Pro 功能，但不提供技术支持。
- **BunkerWeb PRO Enterprise：** 完全访问 Pro 功能，并提供专属技术支持。

您可以免费试用 BunkerWeb PRO 的全部 Pro 功能 30 天。请前往 [BunkerWeb 面板](https://panel.bunkerweb.io/store/bunkerweb-pro?language=chinese&utm_campaign=self&utm_source=doc)开始试用，并了解根据受 BunkerWeb PRO 保护的服务数量灵活定价的方案：订购一个方案，然后在结账时保持选中 **Free 30 Days Trial** 作为付款方式（[分步指南](index.md#pro-version)）。

## Prometheus exporter <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM 支持 :x:

Prometheus exporter for BunkerWeb internal metrics.

| 参数                           | 默认值                                                | 上下文 | 可重复 | 描述                                                                     |
| ------------------------------ | ----------------------------------------------------- | ------ | ------ | ------------------------------------------------------------------------ |
| `USE_PROMETHEUS_EXPORTER`      | `no`                                                  | global | 否     | Enable the Prometheus export.                                            |
| `PROMETHEUS_EXPORTER_IP`       | `0.0.0.0`                                             | global | 否     | Listening IP of the Prometheus exporter.                                 |
| `PROMETHEUS_EXPORTER_PORT`     | `9113`                                                | global | 否     | Listening port of the Prometheus exporter.                               |
| `PROMETHEUS_EXPORTER_URL`      | `/metrics`                                            | global | 否     | HTTP URL of the Prometheus exporter.                                     |
| `PROMETHEUS_EXPORTER_ALLOW_IP` | `127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16` | global | 否     | List of IP/networks allowed to contact the Prometheus exporter endpoint. |

### Grafana 仪表板

插件将 Grafana 仪表板安装在 `/etc/bunkerweb/pro/plugins/prometheus_exporter/assets/dashboards/bunkerweb.json`。将其导入 Grafana，并选择一个抓取该导出器的 Prometheus 数据源。设置 `USE_MONITORING=yes` 和 `USE_PROMETHEUS_EXPORTER=yes`，并将 Prometheus 服务器地址加入 `PROMETHEUS_EXPORTER_ALLOW_IP`。如果允许列表不包含该地址，端点会拒绝抓取请求。

该仪表板显示请求速率和状态类别、攻击者 IP 和 URI 排名表、根据直方图桶计算的延迟百分位数、上游状态和延迟、TLS 协议分布、缓存结果以及 NGINX 共享字典利用率。预测行显示共享字典预计何时耗尽。模板变量 `job`、`instance` 和 `server_name` 用于筛选面板。

### Zabbix 模板

插件将采用 Zabbix 7.0 LTS 导出格式的模板安装在 `/etc/bunkerweb/pro/plugins/prometheus_exporter/assets/templates/zabbix/bunkerweb.yaml`。在 Zabbix 中打开 _Data collection → Templates → Import_ 并导入模板，然后为每个 BunkerWeb 实例创建一个主机。为每个主机添加一个地址指向对应实例的接口，并关联 _BunkerWeb by HTTP_ 模板。抓取 URL 使用 `{HOST.CONN}`，因此接口地址决定抓取哪个实例。每个主机必须对应一个实例，因为导出器提供每个实例各自的内存计数器，不会聚合整个集群的数据。

一个 HTTP agent 主监控项每个间隔抓取一次 `/metrics`，其他监控项都从该响应中获取值。BunkerWeb 端无需安装其他组件。低级别发现会为每个服务和 NGINX 共享字典创建监控项。Zabbix 会针对导出器不可达、Monitoring 插件未初始化、指标收集错误、持续的服务器错误、攻击率升高、后端故障、使用已弃用的 TLS 版本以及预计共享字典耗尽触发随附的触发器。

设置 `USE_MONITORING=yes` 和 `USE_PROMETHEUS_EXPORTER=yes`，并将 Zabbix 服务器或代理地址加入 `PROMETHEUS_EXPORTER_ALLOW_IP`。如果允许列表不包含该地址，端点会拒绝抓取请求。所有阈值都使用宏，包括 `{$BUNKERWEB.5XX.WARN}`、`{$BUNKERWEB.ATTACKS.MAX}` 和 `{$BUNKERWEB.SHM.TIMELEFT}`，因此无需编辑模板即可按主机覆盖阈值。如果更改了 `PROMETHEUS_EXPORTER_PORT` 或 `PROMETHEUS_EXPORTER_URL`，请相应设置 `{$BUNKERWEB.EXPORTER.PORT}` 和 `{$BUNKERWEB.EXPORTER.PATH}`。

## Real IP

STREAM 支持 :warning:

Real IP 插件可确保 BunkerWeb 即使在代理后面也能正确识别客户端的 IP 地址。这对于正确应用安全规则、速率限制和日志记录至关重要；没有它，所有请求都将看起来来自您的代理 IP，而不是客户端的实际 IP。

**工作原理：**

1.  启用后，BunkerWeb 会检查传入请求中是否包含特定标头（如 [`X-Forwarded-For`](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/X-Forwarded-For)），这些标头包含客户端的原始 IP 地址。
2.  BunkerWeb 会检查传入的 IP 是否在您的受信任代理列表 (`REAL_IP_FROM`) 中，确保只有合法的代理才能传递客户端 IP。
3.  从指定的标头 (`REAL_IP_HEADER`) 中提取原始客户端 IP，并用于所有安全评估和日志记录。
4.  对于递归 IP 链，BunkerWeb 可以追溯多个代理跃点以确定始发客户端 IP。
5.  此外，可以启用 [PROXY 协议](https://netnut.io/what-is-proxy-protocol-and-how-does-it-work/) 支持，以直接从兼容的代理（如 [HAProxy](https://www.haproxy.org/)）接收客户端 IP。
6.  受信任的代理 IP 列表可以通过 URL 从外部源自动下载和更新。

### 如何使用

请按照以下步骤配置和使用 Real IP 功能：

1.  **启用该功能：** 将 `USE_REAL_IP` 设置为 `yes` 以启用真实 IP 检测。
2.  **定义受信任的代理：** 使用 `REAL_IP_FROM` 设置列出您受信任的代理的 IP 地址或网络。
3.  **指定标头：** 使用 `REAL_IP_HEADER` 设置配置哪个标头包含真实 IP。
4.  **配置递归：** 使用 `REAL_IP_RECURSIVE` 设置决定是否递归地追溯 IP 链。
5.  **可选的 URL 源：** 使用 `REAL_IP_FROM_URLS` 设置自动下载受信任的代理列表。
6.  **PROXY 协议：** 对于直接的代理通信，如果您的上游支持，请使用 `USE_PROXY_PROTOCOL` 启用。

!!! danger "PROXY 协议警告"
    在未正确配置您的上游代理以发送 PROXY 协议标头的情况下启用 `USE_PROXY_PROTOCOL` 将**破坏您的应用程序**。仅当您确定您的上游代理已正确配置为发送 PROXY 协议信息时，才启用此设置。如果您的代理未发送 PROXY 协议标头，所有到 BunkerWeb 的连接都将因协议错误而失败。

### 配置设置

| 设置                 | 默认值                                    | 上下文    | 多选 | 描述                                                                                     |
| -------------------- | ----------------------------------------- | --------- | ---- | ---------------------------------------------------------------------------------------- |
| `USE_REAL_IP`        | `no`                                      | multisite | 否   | **启用真实 IP：** 设置为 `yes` 以启用从标头或 PROXY 协议中检索客户端的真实 IP。          |
| `REAL_IP_FROM`       | `192.168.0.0/16 172.16.0.0/12 10.0.0.0/8` | multisite | 否   | **受信任的代理：** 代理请求来源的受信任 IP 地址或网络列表，以空格分隔。                  |
| `REAL_IP_HEADER`     | `X-Forwarded-For`                         | multisite | 否   | **真实 IP 标头：** 包含真实 IP 的 HTTP 标头或用于 PROXY 协议的特殊值 `proxy_protocol`。  |
| `REAL_IP_RECURSIVE`  | `yes`                                     | multisite | 否   | **递归搜索：** 设置为 `yes` 时，在包含多个 IP 地址的标头中执行递归搜索。                 |
| `REAL_IP_FROM_URLS`  |                                           | multisite | 否   | **IP 列表 URL：** 包含要下载的受信任代理 IP/网络的 URL，以空格分隔。支持 file:// URL。   |
| `USE_PROXY_PROTOCOL` | `no`                                      | global    | 否   | **PROXY 协议：** 设置为 `yes` 以启用 PROXY 协议支持，用于直接的代理到 BunkerWeb 的通信。 |

!!! info "列表格式"
    URL 列表可以包含每行一个条目（以 `#` 或 `;` 开头的行是注释，每行只读取第一个词）、CSV、JSON 文档或 JSON Lines。IP 列表中，逗号也用于分隔字段；JSON 列表会保留每个值为 IP 地址或网络的字符串。添加片段可筛选 JSON 列表的一部分：`#key` 保留 `key` 下的值，`#key=value` 保留 `key` 等于或包含 `value` 的对象，`&` 用于组合条件。例如：`https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`。URL 带有片段时只保留片段选中的内容；如果列表不是 JSON 格式，则不会保留任何内容。


!!! tip "云提供商网络"
    如果您正在使用像 AWS、GCP 或 Azure 这样的云提供商，请考虑将其负载均衡器的 IP 范围添加到您的 `REAL_IP_FROM` 设置中，以确保正确的客户端 IP 识别。

!!! danger "安全注意事项"
    仅在您的配置中包含受信任的代理 IP。添加不受信任的源可能会允许 IP 欺骗攻击，恶意行为者可以通过操纵标头来伪造客户端 IP。

!!! info "多个 IP 地址"
    当 `REAL_IP_RECURSIVE` 启用并且标头包含多个 IP（例如，`X-Forwarded-For: client, proxy1, proxy2`）时，BunkerWeb 会将不在您受信任代理列表中的最右侧 IP 识别为客户端 IP。

### 配置示例

=== "基本配置"

    一个用于位于反向代理后面的站点的简单配置：

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.1.0/24 10.0.0.5"
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

=== "云负载均衡器"

    用于位于云负载均衡器后面的站点的配置：

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

=== "PROXY 协议"

    使用 PROXY 协议与兼容的负载均衡器的配置：

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.1.0/24"
    REAL_IP_HEADER: "proxy_protocol"
    USE_PROXY_PROTOCOL: "yes"
    ```

=== "带有 URL 的多个代理源"

    具有自动更新的代理 IP 列表的高级配置：

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_HEADER: "X-Real-IP"
    REAL_IP_RECURSIVE: "yes"
    REAL_IP_FROM_URLS: "https://example.com/proxy-ips.txt file:///etc/bunkerweb/custom-proxies.txt"
    ```

=== "CDN 配置"

    用于位于 CDN 后面的网站的配置：

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_FROM_URLS: "https://cdn-provider.com/ip-ranges.txt"
    REAL_IP_HEADER: "CF-Connecting-IP"  # Cloudflare 示例
    REAL_IP_RECURSIVE: "no"  # 对于单个 IP 标头不需要
    ```

=== "位于 Cloudflare 后面"

    用于位于 Cloudflare 后面的网站的配置：

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "" # 我们只信任 Cloudflare 的 IP
    REAL_IP_FROM_URLS: "https://www.cloudflare.com/ips-v4/ https://www.cloudflare.com/ips-v6/" # 自动下载 Cloudflare IP
    REAL_IP_HEADER: "CF-Connecting-IP"  # Cloudflare 用于客户端 IP 的标头
    REAL_IP_RECURSIVE: "yes"
    ```

=== "位于 AWS CloudFront 后面"

    用于位于 AWS CloudFront 后面的网站的配置：

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "" # We only trust CloudFront IPs
    REAL_IP_FROM_URLS: "https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT" # IPv4 and IPv6 CloudFront edges
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

## Redirect

STREAM 支持 :x:

重定向插件为受 BunkerWeb 保护的网站提供了简单高效的 HTTP 重定向功能。此功能使您能够轻松地将访问者从一个 URL 重定向到另一个 URL，支持全域名重定向、特定路径重定向和路径保留重定向。

**工作原理：**

1.  当访问者访问您的网站时，BunkerWeb 会验证是否配置了重定向。
2.  如果启用，BunkerWeb 会将访问者重定向到指定的目标 URL。
3.  您可以配置是保留原始请求路径（自动将其附加到目标 URL）还是重定向到确切的目标 URL。
4.  用于重定向的 HTTP 状态码可以在永久（301）和临时（302）重定向之间进行自定义。
5.  此功能非常适用于域名迁移、建立规范域名或重定向已弃用的 URL。

### 如何使用

请按照以下步骤配置和使用重定向功能：

1.  **设置源路径：** 使用 `REDIRECT_FROM` 设置配置要重定向的路径（例如 `/`、`/old-page`）。
2.  **设置目标 URL：** 使用 `REDIRECT_TO` 设置配置访问者应被重定向到的目标 URL。
3.  **选择重定向类型：** 使用 `REDIRECT_TO_REQUEST_URI` 设置决定是否保留原始请求路径。
4.  **选择状态码：** 使用 `REDIRECT_TO_STATUS_CODE` 设置设置适当的 HTTP 状态码，以指示是永久重定向还是临时重定向。
5.  **让 BunkerWeb 处理其余部分：** 配置完成后，所有对该站点的请求都将根据您的设置自动重定向。

### 可复用的重定向

除了下面这些按服务配置的设置之外，一条重定向还可以作为**具名、可复用的规则**只保存一次，然后从 Web 界面的**重定向**页面或通过 `/redirects` API 端点，附加到任意多个服务上。

- 一条规则携带与内联设置相同的四个值：源路径、目标 URL、状态码，以及是否附加请求 URI。
- 内联的 `REDIRECT_*` 设置的行为与以往完全一致。附加的规则在它们**之后**渲染，占用接下来空闲的后缀，因此现有配置不受影响，也不需要任何迁移。
- 没有附加到任何服务的规则不会渲染出任何内容。
- **一个路径，只有一个归属。** 重定向会向与反向代理和 gRPC 插件相同的 server 中渲染一个 `location`，而 NGINX 拒绝两个 URI 相同的 `location` 块。因此一个源路径会被这三者共同占用——无论占用它的是附加的规则、附加的上游池，还是内联 `REVERSE_PROXY_*`/`GRPC_*` 设置——冲突的改动会被拒绝，并给出说明是谁已经占用了该路径的消息。
- 只要规则仍附加在某个服务上，删除该规则就会被拒绝；请先解除附加。

### 配置设置

| 设置                      | 默认值 | 上下文    | 多选 | 描述                                                                                    |
| ------------------------- | ------ | --------- | ---- | --------------------------------------------------------------------------------------- |
| `REDIRECT_FROM`           | `/`    | multisite | 是   | **要重定向的源路径：** 将被重定向的路径。 以 `^` 开头或以 `$` 结尾的值将被视为正则表达式 location。 可选地以 `~`、`~*`、`=` 或 `^~` 加一个空格作为前缀，以显式设置 nginx location 修饰符；值的其余部分不允许包含空格、`;`、`{` 或 `}`。 |
| `REDIRECT_TO`             |        | multisite | 是   | **目标 URL：** 访问者将被重定向到的目标 URL。留空以禁用重定向。                         |
| `REDIRECT_TO_REQUEST_URI` | `no`   | multisite | 是   | **保留路径：** 设置为 `yes` 时，将原始请求 URI 附加到目标 URL。                         |
| `REDIRECT_TO_STATUS_CODE` | `301`  | multisite | 是   | **HTTP 状态码：** 用于重定向的 HTTP 状态码。选项：`301`、`302`、`303`、`307` 或 `308`。 |

!!! tip "选择正确的状态码"
    - **`301`（永久移动）：** 永久重定向，被浏览器缓存。可能将 POST 更改为 GET。适用于域名迁移。
    - **`302`（找到）：** 临时重定向。可能将 POST 更改为 GET。
    - **`303`（参见其他）：** 始终使用 GET 方法重定向。适用于表单提交后的重定向。
    - **`307`（临时重定向）：** 保留 HTTP 方法的临时重定向。适用于 API 重定向。
    - **`308`（永久重定向）：** 保留 HTTP 方法的永久重定向。适用于永久性 API 端点迁移。

!!! info "路径保留"
    当 `REDIRECT_TO_REQUEST_URI` 设置为 `yes` 时，BunkerWeb 会保留原始请求路径。例如，如果用户访问 `https://old-domain.com/blog/post-1`，并且您已设置为重定向到 `https://new-domain.com`，他们将被重定向到 `https://new-domain.com/blog/post-1`。

### 配置示例

=== "多路径重定向"

    一个将多个路径重定向到不同目标的配置：

    ```yaml
    # 将 /blog 重定向到一个新的博客域名
    REDIRECT_FROM: "/blog/"
    REDIRECT_TO: "https://blog.example.com/"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"

    # 将 /shop 重定向到另一个域名
    REDIRECT_FROM_2: "/shop/"
    REDIRECT_TO_2: "https://shop.example.com/"
    REDIRECT_TO_REQUEST_URI_2: "no"
    REDIRECT_TO_STATUS_CODE_2: "301"

    # 重定向网站的其余部分
    REDIRECT_FROM_3: "/"
    REDIRECT_TO_3: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI_3: "no"
    REDIRECT_TO_STATUS_CODE_3: "301"
    ```

=== "简单域名重定向"

    一个将所有访问者重定向到一个新域名的配置：

    ```yaml
    REDIRECT_TO: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "保留路径的重定向"

    一个将访问者重定向到一个新域名，同时保留所请求路径的配置：

    ```yaml
    REDIRECT_TO: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "临时重定向"

    一个用于临时重定向到维护站点的配置：

    ```yaml
    REDIRECT_TO: "https://maintenance.example.com"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "302"
    ```

=== "子域名整合"

    一个将子域名重定向到主域名上特定路径的配置：

    ```yaml
    REDIRECT_TO: "https://example.com/support"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "API 端点迁移"

    永久重定向 API 端点并保留 HTTP 方法的配置：

    ```yaml
    REDIRECT_FROM: "/api/v1/"
    REDIRECT_TO: "https://api.example.com/v2/"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "308"
    ```

=== "表单提交后重定向"

    使用 GET 方法在表单提交后重定向的配置：

    ```yaml
    REDIRECT_TO: "https://example.com/thank-you"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "303"
    ```

## Redis

STREAM 支持 :white_check_mark:

Redis 插件将 [Redis](https://redis.io/) 或 [Valkey](https://valkey.io/) 集成到 BunkerWeb 中，用于缓存和快速数据检索。此功能对于在需要跨多个节点访问会话数据、指标和其他共享信息的高可用性环境中部署 BunkerWeb 至关重要。

启用 `REDIS_SSL=yes` 和 `REDIS_SSL_VERIFY=yes` 时，按 IP 验证的 TLS 端点必须在 IP 类型的主题备用名称（SAN）中包含该地址。仅有 DNS SAN 或数字形式的通用名称不足以通过验证。这同样适用于独立 Redis 和 Sentinel 端点。升级前，请为受影响的证书重新签发正确的 IP SAN，或使用与证书匹配的 DNS 名称；请保持证书验证开启。

**工作原理：**

1.  启用后，BunkerWeb 会与您配置的 Redis 或 Valkey 服务器建立连接。
2.  会话信息、指标和安全相关数据等关键数据存储在 Redis/Valkey 中。
3.  多个 BunkerWeb 实例可以共享这些数据，从而实现无缝集群和负载均衡。
4.  该插件支持各种 Redis/Valkey 部署选项，包括独立服务器、密码验证、SSL/TLS 加密和用于高可用性的 Redis Sentinel。
5.  自动重新连接和可配置的超时可确保在生产环境中的稳健性。

### 如何使用

请按照以下步骤配置和使用 Redis 插件：

1.  **启用该功能：** 将 `USE_REDIS` 设置为 `yes` 以启用 Redis/Valkey 集成。
2.  **配置连接详细信息：** 指定您的 Redis/Valkey 服务器的主机名/IP 地址和端口。
3.  **设置安全选项：** 如果您的 Redis/Valkey 服务器需要，请配置身份验证凭据。
4.  **配置高级选项：** 根据需要设置数据库选择、SSL 选项和超时。
5.  **对于高可用性，**如果您正在使用 Redis Sentinel，请配置 Sentinel 设置。

### 配置设置

| 设置                      | 默认值     | 上下文 | 多选 | 描述                                                                             |
| ------------------------- | ---------- | ------ | ---- | -------------------------------------------------------------------------------- |
| `USE_REDIS`               | `no`       | global | 否   | **启用 Redis：** 设置为 `yes` 以启用 Redis/Valkey 集成以用于集群模式。           |
| `REDIS_HOST`              |            | global | 否   | **Redis/Valkey 服务器：** Redis/Valkey 服务器的 IP 地址或主机名。设置了 `REDIS_SENTINEL_HOSTS` 时无需配置（主节点通过 Sentinels 解析）。 |
| `REDIS_PORT`              | `6379`     | global | 否   | **Redis/Valkey 端口：** Redis/Valkey 服务器的端口号。                            |
| `REDIS_DATABASE`          | `0`        | global | 否   | **Redis/Valkey 数据库：** 在 Redis/Valkey 服务器上使用的数据库编号 (0-15)。      |
| `REDIS_SSL`               | `no`       | global | 否   | **Redis/Valkey SSL：** 设置为 `yes` 以启用 Redis/Valkey 连接的 SSL/TLS 加密。    |
| `REDIS_SSL_VERIFY`        | `yes`      | global | 否   | **Redis/Valkey SSL 验证：** 设置为 `yes` 以验证 Redis/Valkey 服务器的 SSL 证书。 |
| `REDIS_SSL_CA`            |            | global | 否   | **Redis/Valkey SSL CA 包：** 用于验证服务器证书（私有 CA）的 PEM CA 包路径。Python 客户端使用它，并通过生成的信任包供请求路径使用。文件缺失或无效会导致配置生成失败。 |
| `REDIS_TIMEOUT`           | `1s`       | global | 否   | **Redis/Valkey 超时：** Redis/Valkey 连接/读取/写入操作的超时时间（毫秒）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。 |
| `REDIS_USERNAME`          |            | global | 否   | **Redis/Valkey 用户名：** 用于 Redis/Valkey 身份验证的用户名 (Redis 6.0+)。      |
| `REDIS_PASSWORD`          |            | global | 否   | **Redis/Valkey 密码：** 用于 Redis/Valkey 身份验证的密码。                       |
| `REDIS_CLUSTER_NODES` | | global | 否 | 以空格分隔的 `host[:port]` 初始节点（省略端口时默认为 `6379`；IPv6 使用 `[ipv6]:port`）。留空保留独立或 Sentinel 模式。 |
| `REDIS_SENTINEL_HOSTS`    |            | global | 否   | **Sentinel 主机：** Redis Sentinel 主机的空格分隔列表 (hostname:port)。          |
| `REDIS_SENTINEL_USERNAME` |            | global | 否   | **Sentinel 用户名：** 用于 Redis Sentinel 身份验证的用户名。                     |
| `REDIS_SENTINEL_PASSWORD` |            | global | 否   | **Sentinel 密码：** 用于 Redis Sentinel 身份验证的密码。                         |
| `REDIS_SENTINEL_MASTER`   | `mymaster` | global | 否   | **Sentinel 主节点：** Redis Sentinel 配置中主节点的名称。                        |
| `REDIS_KEEPALIVE_IDLE`    | `30s`      | global | 否   | **Keepalive 空闲时间：** 关闭池中 Redis/Valkey 连接前的最大空闲时间（毫秒）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。 |
| `REDIS_KEEPALIVE_POOL`    | `64`       | global | 否   | **Keepalive 池：** 每个 NGINX worker 在池中保留的最大 Redis/Valkey 连接数。 |

!!! info "私有 CA：`REDIS_SSL_CA` 如何受信任"
    `REDIS_SSL_VERIFY: "yes"`（默认）使用系统/certifi 信任库，其中没有私有 CA，即使证书有效也会出现 `CERTIFICATE_VERIFY_FAILED`。`REDIS_SSL_CA` 指定受信任的 PEM CA 包，通过两条路径作用于产品：

    - **Python 客户端直接接收路径**：Celery 代理 URL（Worker 和 API）、`push-configs`/`sync-bans` 任务、API 限流器、`bwcli` 和 UI。代理 URL 与 API 限流器仅在启用验证时传递 CA；`REDIS_SSL_VERIFY: "no"` 时不验证，也不传递 CA。
    - **NGINX Lua 请求路径**（`USE_REDIS: "yes"` 时使用的 `clusterstore.lua`）将 CA 追加到信任包。OpenResty cosocket 没有逐连接信任库，只使用全局 `lua_ssl_trusted_certificate`。配置生成器把您的 CA 追加到内置根证书包，并把指令指向合并后的文件，随配置发给每个实例。追加而非替换，确保 Antibot、BunkerNet、CrowdSec 的 HTTPS 验证仍信任原有根证书。

    **文件位置：** 配置生成处（Worker）和每个 Python 客户端都从自身文件系统读取，因此请在调度器、Worker、API、UI 挂载相同路径。实例无需挂载，它们接收合并后的包。文件缺失、不可读或不是有效 PEM 时，配置生成会失败，避免 NGINX 因错误的 `lua_ssl_trusted_certificate` 无法启动；不推送新配置，集群继续使用已有配置。

    显式 `CELERY_BROKER_URL` 优先于推导值；自行设置 URL 时须自行加入 `ssl_cert_reqs=required&ssl_ca_certs=/path/to/ca.pem`。

!!! tip "使用 Redis Sentinel 实现高可用性"
    对于需要高可用性的生产环境，请配置 Redis Sentinel 设置。如果主 Redis 服务器不可用，这将提供自动故障转移功能。

!!! warning "安全注意事项"
    在生产环境中使用 Redis 时：

    -   始终为 Redis 和 Sentinel 身份验证设置强密码
    -   考虑为 Redis 连接启用 SSL/TLS 加密
    -   确保您的 Redis 服务器未暴露于公共互联网
    -   使用防火墙或网络分段限制对 Redis 端口的访问

!!! info "集群要求"
    在集群中部署 BunkerWeb 时：

    -   所有 BunkerWeb 实例都应连接到相同的 Redis 或 Valkey 服务器或 Sentinel 集群
    -   在所有实例中配置相同的数据库编号
    -   确保所有 BunkerWeb 实例与 Redis/Valkey 服务器之间的网络连接

### Redis Cluster

设置 `USE_REDIS=yes` 和 `REDIS_CLUSTER_NODES="redis1:7000 redis2:7001 redis3:7002"`。每个初始节点必须明确指定 1 至 65535 的端口。默认留空，保留独立或 Sentinel 模式。集群要求数值 `REDIS_DATABASE=0`；同时设置 Sentinel、无效节点或非零数据库时会记录错误并使用现有的本地回退机制。身份验证与 TLS 验证使用现有 Redis 设置。

封禁与 Bad Behavior 计数器按客户端 IP 共用一个槽；被阻止请求的报告及其分面共用一个槽。枚举封禁与分布式指标时会扫描所有主节点。集群必须宣告可访问的 IPv4 地址或主机名；不支持 IPv6 宣告与重定向。

切换模式会更改 Redis 键：会话与报告不会迁移。持久封禁保留在数据库中，调度器将有效封禁投影到新的 Redis 存储。Celery 消息代理独立配置；请单独配置独立或 Sentinel 代理（或明确指定 `CELERY_BROKER_URL`）。

### 配置示例

=== "基本配置"

    一个用于连接到本地计算机上的 Redis 或 Valkey 服务器的简单配置：

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "localhost"
    REDIS_PORT: "6379"
    ```

=== "安全配置"

    启用了密码身份验证和 SSL 的配置：

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "redis.example.com"
    REDIS_PORT: "6379"
    REDIS_PASSWORD: "your-strong-password"
    REDIS_SSL: "yes"
    REDIS_SSL_VERIFY: "yes"
    ```

=== "Redis Sentinel 配置"

    使用 Redis Sentinel 实现高可用性的配置：

    ```yaml
    USE_REDIS: "yes"
    # 无需 REDIS_HOST：主节点通过 Sentinels 解析
    REDIS_SENTINEL_HOSTS: "sentinel1:26379 sentinel2:26379 sentinel3:26379"
    REDIS_SENTINEL_MASTER: "mymaster"
    REDIS_SENTINEL_PASSWORD: "sentinel-password"
    REDIS_PASSWORD: "redis-password"
    ```

=== "高级调优"

    具有用于性能优化的高级连接参数的配置：

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "redis.example.com"
    REDIS_PORT: "6379"
    REDIS_PASSWORD: "your-strong-password"
    REDIS_DATABASE: "3"
    REDIS_TIMEOUT: "3000"
    REDIS_KEEPALIVE_IDLE: "60000"
    REDIS_KEEPALIVE_POOL: "5"
    ```

!!! info "Kubernetes 上的 Redis（由 scheduler 驱动的配置）"
    在 Kubernetes 上，由 **scheduler** 读取设置并将生成的配置推送到 BunkerWeb 实例——实例不会从自身的
    Pod 环境读取这些 Redis 设置。使用官方 Helm chart 时，请在 `settings.redis` 下配置 Redis，包括通过
    `settings.redis.redisSentinelHosts` 和 `settings.redis.redisSentinelMaster` 配置 Sentinel（chart ≥ v1.0.21）。
    对于没有专用 chart 键的任何设置，请使用 `scheduler.extraEnvs`。仅在 `bunkerweb.extraEnvs` 上设置它们将**不起作用**。

### Redis 最佳实践 {#redis-best-practices}

在使用 Redis 或 Valkey 与 BunkerWeb 时，请考虑以下最佳实践以确保最佳性能、安全性和可靠性：

#### 内存管理

- **监控内存使用情况：** 使用适当的 `maxmemory` 设置配置 Redis，以防止内存不足错误
- **设置淘汰策略：** 使用适合您用例的 `maxmemory-policy`（例如通用场景使用 `volatile-lru`，缓存密集型场景使用 `allkeys-lru`）
- **All-in-One 默认值：** AIO Docker 镜像默认将 Redis 配置为 `maxmemory=256mb` 和 `maxmemory-policy=volatile-lru`；可通过环境变量 `REDIS_MAXMEMORY` 和 `REDIS_MAXMEMORY_POLICY` 覆盖。在 `volatile-lru` 策略下，瞬时计数器（速率限制、不良行为）会先于会话和限时封禁等带 TTL 的关键键被淘汰，而无过期时间的键（永久封禁）则免于被淘汰。建议为 BunkerWeb 使用的外部 Redis 或 Valkey 服务器采用同样的策略。
- **让安全报告远离驱逐池：** 使用 `METRICS_REDIS_TTL` 的默认值时，被阻止请求的报告带有过期时间，正是该过期时间使它们在 `volatile-lru` 下成为可驱逐对象。该列表是保存整个保留窗口的单个键，因此一次驱逐会清除全部内容，而不是最旧的报告。请在共享同一服务器的每个实例上设置 `METRICS_REDIS_TTL=0`，否则仍使用默认值的实例会在数秒内重新设置过期时间。在 `allkeys-lru` 下这不起作用，那里没有键是免疫的；它也不会降低内存压力，只会把压力转移到仍会过期的键上，其中包括限时封禁、会话和缓存的判定结果。请按需要保留的报告数量规划 `maxmemory`，而不是依赖驱逐：`METRICS_MAX_BLOCKED_REQUESTS_REDIS` 设定该上限。
- **避免大键：** 确保将单个 Redis 键保持在合理的大小，以防止性能下降

#### 数据持久性

- **启用 RDB 快照：** 配置定期快照以实现数据持久性，而不会对性能产生重大影响
- **考虑 AOF：** 对于关键数据，启用具有适当 fsync 策略的 AOF（仅追加文件）持久性
- **备份策略：** 将定期 Redis 备份作为灾难恢复计划的一部分

#### 性能优化

- **连接池：** BunkerWeb 已经实现了这一点，但请确保其他应用程序遵循此实践。`REDIS_KEEPALIVE_POOL` 按每个 NGINX worker 生效：稳态下的连接数约为 `WORKER_PROCESSES x REDIS_KEEPALIVE_POOL x 实例数`。请将 Redis/Valkey 的 `maxclients` 上限设置在该值之上，否则被拒绝的连接会使该请求无法检查仅保存在 Redis 中的封禁
- **管道：** 如果可能，请使用管道进行批量操作以减少网络开销
- **避免昂贵的操作：** 在生产环境中谨慎使用像 KEYS 这样的命令
- **对您的工作负载进行基准测试：** 使用 redis-benchmark 测试您的特定工作负载模式

### 更多资源

- [Redis 文档](https://redis.io/documentation)
- [Redis 安全指南](https://redis.io/topics/security)
- [Redis 高可用性](https://redis.io/topics/sentinel)
- [Redis 持久性](https://redis.io/topics/persistence)

## Reporting <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM 支持 :x:

Regular reporting of important data from BunkerWeb (global, attacks, bans, requests, reasons, AS...). Monitoring pro plugin needed to work.

| 参数                           | 默认值             | 上下文 | 可重复 | 描述                                                                                                                                                                                   |
| ------------------------------ | ------------------ | ------ | ------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_REPORTING_SMTP`           | `no`               | global | 否     | Enable sending the report via email.                                                                                                                                                   |
| `USE_REPORTING_WEBHOOK`        | `no`               | global | 否     | Enable sending the report via webhook.                                                                                                                                                 |
| `REPORTING_SCHEDULE`           | `weekly`           | global | 否     | The frequency at which reports are sent.                                                                                                                                               |
| `REPORTING_TOP_N`              | `3`                | global | 否     | Number of entries shown in 'Top' tables (IPs, AS, reasons, countries, URIs and offenders). Range: 1-50. Values are clamped at runtime; the upstream metric caps at rank 50 per server. |
| `REPORTING_WEBHOOK_URLS`       |                    | global | 否     | List of webhook URLs to receive the report in Markdown (separated by spaces).                                                                                                          |
| `REPORTING_SMTP_EMAILS`        |                    | global | 否     | List of email addresses to receive the report in HTML format (separated by spaces).                                                                                                    |
| `REPORTING_SMTP_HOST`          |                    | global | 否     | The host server used for SMTP sending.                                                                                                                                                 |
| `REPORTING_SMTP_PORT`          | `465`              | global | 否     | The port used for SMTP. Please note that there are different standards depending on the type of connection (SSL = 465, TLS = 587).                                                     |
| `REPORTING_SMTP_FROM_EMAIL`    |                    | global | 否     | The email address used as the sender. Note that 2FA must be disabled for this email address.                                                                                           |
| `REPORTING_SMTP_FROM_USER`     |                    | global | 否     | The user authentication value for sending via the from email address.                                                                                                                  |
| `REPORTING_SMTP_FROM_PASSWORD` |                    | global | 否     | The password authentication value for sending via the from email address.                                                                                                              |
| `REPORTING_SMTP_SSL`           | `SSL`              | global | 否     | Determine whether or not to use a secure connection for SMTP.                                                                                                                          |
| `REPORTING_SMTP_SUBJECT`       | `BunkerWeb Report` | global | 否     | The subject line of the email.                                                                                                                                                         |

## Reverse proxy

STREAM 支持 :warning:

反向代理插件为 BunkerWeb 提供了无缝的代理功能，允许您将请求路由到后端服务器和服务。此功能使 BunkerWeb 能够充当您应用程序的安全前端，同时提供 SSL 终止和安全过滤等额外的好处。

**工作原理：**

1.  当客户端向 BunkerWeb 发送请求时，反向代理插件会将请求转发到您配置的后端服务器。
2.  在将请求传递给您的应用程序之前，BunkerWeb 会添加安全标头、应用 WAF 规则并执行其他安全检查。
3.  后端服务器处理请求并向 BunkerWeb 返回响应。
4.  BunkerWeb 在将响应发送回客户端之前，会对响应应用额外的安全措施。
5.  该插件支持 HTTP 和 TCP/UDP 流代理，从而支持包括 WebSockets 和其他非 HTTP 协议在内的广泛应用。

### 如何使用

请按照以下步骤配置和使用反向代理功能：

1.  **启用该功能：** 将 `USE_REVERSE_PROXY` 设置为 `yes` 以启用反向代理功能。
2.  **配置您的后端服务器：** 使用 `REVERSE_PROXY_HOST` 设置指定上游服务器。
3.  **调整代理设置：** 使用超时、缓冲区大小和其他参数的可选设置来微调行为。
4.  **配置特定于协议的选项：** 对于 WebSockets 或特殊的 HTTP 要求，请调整相应的设置。
5.  **设置缓存（可选）：** 启用和配置代理缓存，以提高频繁访问内容的性能。

### 可复用的上游池

下面这些设置把一个 `location` 指向单个后端。当多个后端服务于同一个应用，或多个服务共用同一批后端时，您可以改为声明一个**具名、可复用的池**——即上游（upstream）——可在 Web 界面的 **Upstreams** 页面或通过 `/upstreams` API 端点创建，并附加到任意多个服务上。修改池会同时更新所有附加了它的服务。

- 一个池带有名称、**协议**、负载均衡方法（`round_robin`、`least_conn` 或 `ip_hash`）、可选的 `keepalive` 连接数，以及一个或多个服务器。
- 每个服务器带有地址（`主机` 或 `主机:端口`，不含协议前缀）、`weight`，以及被动健康检查参数 `max_fails` 和 `fail_timeout`；还可以标记为 `backup`（仅在其他服务器失败时使用）或 `down`（临时摘除）。
- **协议**决定由哪个消费方使用该池以及如何附加：
    - `http` —— 反向代理（`proxy_pass`）。附加到一个**服务加一个路径**，因此同一个服务可以把 `/` 代理到一个池、把 `/api` 代理到另一个池。
    - `grpc` —— gRPC 插件（`grpc_pass`），附加方式相同。HTTP 与 gRPC 池共享同一个路径命名空间，因为二者都会向同一个 server 渲染 `location`。
    - `stream` —— TCP/UDP 服务。没有路径：池接管整个服务，取代 stream 配置根据 `REVERSE_PROXY_HOST` 构建的那个隐式单后端。一个服务只能带一个，且 `keepalive` 不适用。
- `backend_ssl` 开关决定是否对后端服务器使用 TLS：用 `https://` 代替 `http://`，用 `grpcs://` 代替 `grpc://`。
- 协议必须与服务匹配：HTTP 或 gRPC 池只能用于 `SERVER_TYPE` 为 `http` 的服务，stream 池只能用于 `SERVER_TYPE` 为 `stream` 的服务。Web 界面只列出匹配的服务；API 会拒绝其余的并给出说明。
- 内联的 `REVERSE_PROXY_HOST` 和 `GRPC_HOST` 设置的行为与以往完全一致。附加的池在它们**之后**渲染，占用接下来空闲的后缀，因此现有配置不受影响，也不需要任何迁移。附加了池的服务会自动启用 `USE_REVERSE_PROXY`（或 `USE_GRPC`）。
- **一个路径，只有一个归属。** 反向代理、gRPC 和**重定向**都会向同一个 server 渲染 `location`，而 NGINX 拒绝两个 URI 相同的 `location` 块。因此一个路径会被这三者共同占用——无论占用它的是附加的池、附加的重定向，还是内联设置——冲突的改动会被拒绝，并给出说明是谁已经占用了该路径的消息。
- 没有附加到任何服务的池不会渲染出任何内容；只要池仍附加在某个服务上，删除它就会被拒绝，请先解除附加。出于同样的原因，修改已附加池的协议也会被拒绝。
- 池名只接受字母、数字、连字符和下划线。点号是有意拒绝的：NGINX 会先在已声明的上游中解析名称，然后才走 DNS 解析器，因此一个与真实主机同名的池会截走本该发往该主机的流量。

### 与上游之间的双向 TLS

下面的 `REVERSE_PROXY_SSL_VERIFY` 系列设置校验的是*后端的*证书。若还要向后端出示证书——即双向 TLS——请配置客户端证书对：

- 使用 `REVERSE_PROXY_SSL_CLIENT_CERT` / `REVERSE_PROXY_SSL_CLIENT_KEY` 指定调度器可读的文件路径，或使用 `REVERSE_PROXY_SSL_CLIENT_CERT_DATA` / `REVERSE_PROXY_SSL_CLIENT_KEY_DATA` 直接给出 base64 或明文 PEM，由 `REVERSE_PROXY_SSL_CLIENT_CERT_PRIORITY`（`file` 或 `data`）决定取哪一种。
- 该证书对会用 OpenSSL 校验，并由处理受信任 CA 的同一个任务缓存并分发到每个实例，写入时权限仅限属主与属组。BunkerWeb 会校验 CA 证书包中的每一张证书，并检查上游客户端证书是否与其私钥匹配；临时的文件读取失败会保留已缓存的 TLS 材料并报告任务失败，而清空设置或提供无效材料则会移除受影响的缓存。
- **两半都必须提供。** 只有证书而没有对应的私钥（或反之）会被拒绝，而不会只应用一半，因为 NGINX 要么需要这两条指令，要么一条都不要。
- 反向代理的客户端身份按服务生效，供其 HTTP 和 stream 反向代理使用。gRPC 拥有自己的身份，通过 `GRPC_SSL_CLIENT_CERT` / `GRPC_SSL_CLIENT_KEY` 或其 `_DATA` 对应项配置，由 `GRPC_SSL_CLIENT_CERT_PRIORITY` 选择来源。
- 在 stream 上下文中，已缓存的客户端证书/私钥对、`REVERSE_PROXY_SSL_VERIFY=yes`、非空的协议或加密套件设置都会启用到后端的 TLS（`proxy_ssl on`）。未配置以上任何一项的服务会保持其现有的明文行为。仅设置 CA 路径或 SNI 不会启用 stream TLS。
- 清空这些设置后，下一次运行会删除这些文件，双向 TLS 随之关闭。

这与 `mtls` 插件无关，后者认证的是*连接到 BunkerWeb 的客户端*——方向正好相反。

!!! warning "无法解析的后端会导致重载失败"
    NGINX 在加载配置时会解析上游服务器的地址。如果已附加池中的某个服务器无法解析，整份配置都会被拒绝，BunkerWeb 会继续使用上一份有效配置。请使用在重载时可解析的地址，或在服务器不可用期间将其标记为 `down`。

!!! info "无需重新加载即可更改后端地址"
    仅更改 `REVERSE_PROXY_HOST` 中的地址或端口时，可以[无需重新加载 NGINX 即生效](concepts.md#applying-a-change)。TCP/UDP 服务仍会重新加载。包含 NGINX 变量或反斜杠的值不适用。已缓存的 DNS 应答在过期前仍然有效。在更改期间被 NGINX 内部重定向的请求可能会到达新后端。对协议、路径、上游池或 TLS 设置的更改如果改变了生成的配置，仍会重新加载。

### 配置指南

=== "基本配置"

    **核心设置**

    基本的配置设置启用并控制反向代理功能的基本功能。

    !!! success "反向代理的好处"
        - **安全增强：** 所有流量在到达您的应用程序之前都会经过 BunkerWeb 的安全层
        - **SSL 终止：** 集中管理 SSL/TLS 证书，而后端服务可以使用未加密的连接
        - **协议处理：** 支持 HTTP、HTTPS、WebSockets 和其他协议
        - **错误拦截：** 自定义错误页面以获得一致的用户体验

    | 设置                              | 默认值 | 上下文    | 多选 | 描述                                                                                                                                               |
    | --------------------------------- | ------ | --------- | ---- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_REVERSE_PROXY`               | `no`   | multisite | 否   | **启用反向代理：** 设置为 `yes` 以启用反向代理功能。                                                                                               |
    | `REVERSE_PROXY_HOST`              |        | multisite | 是   | **后端主机：** 代理资源的完整 URL (proxy_pass)。                                                                                                   |
    | `REVERSE_PROXY_URL`               | `/`    | multisite | 是   | **位置 URL：** 将被代理到后端服务器的路径。以 `^` 开头或以 `$` 结尾的值将被视为正则表达式 location。 可选地以 `~`、`~*`、`=` 或 `^~` 加一个空格作为前缀，以显式设置 nginx location 修饰符；值的其余部分不允许包含空格、`;`、`{` 或 `}`。                                                 |
    | `REVERSE_PROXY_BUFFERING`         | `yes`  | multisite | 是   | **响应缓冲：** 启用或禁用来自代理资源的响应缓冲。                                                                                                  |
    | `REVERSE_PROXY_REQUEST_BUFFERING` | `yes`  | multisite | 是   | **请求缓冲：** 启用或禁用向代理资源发送请求时的缓冲。                                                                                              |
    | `REVERSE_PROXY_KEEPALIVE`         | `no`   | multisite | 是   | **保持连接：** 向代理资源发送已配置的 HTTP 版本（默认 `1.1`）和空的 `Connection` 标头。它本身不会创建连接池：要复用连接，请让 `REVERSE_PROXY_HOST` 指向在 `http` 自定义配置中声明的、带 `keepalive` 的具名 `upstream`。                     |
    | `REVERSE_PROXY_HTTP_VERSION`      | `1.1`  | multisite | 是   | **HTTP 版本：** 用于与上游通信的 HTTP 协议版本（`1.0`、`1.1` 或 `2`）。设为 `2` 可在上游连接上启用 HTTP/2 多路复用。WebSocket 位置始终固定为 1.1。 |
    | `REVERSE_PROXY_CUSTOM_HOST`       |        | multisite | 否   | **自定义主机：** 覆盖发送到上游服务器的 Host 标头。                                                                                                |
    | `REVERSE_PROXY_INTERCEPT_ERRORS`  | `yes`  | multisite | 否   | **拦截错误：** 是否拦截和重写来自后端的错误响应。 参见[保留上游 API 的错误响应体](#errors)。                                                                                                  |

    !!! tip "最佳实践"
        - 始终在 `REVERSE_PROXY_HOST` 中指定完整的 URL，包括协议（http:// 或 https://）
        - 使用 `REVERSE_PROXY_INTERCEPT_ERRORS` 在您所有服务中提供一致的错误页面
        - 当配置多个后端时，使用带编号的后缀格式（例如，`REVERSE_PROXY_HOST_2`、`REVERSE_PROXY_URL_2`）

    !!! warning "请求缓冲行为"
        禁用 `REVERSE_PROXY_REQUEST_BUFFERING` 仅在 ModSecurity 被禁用时才会生效，因为否则会强制执行请求缓冲。

    !!! info "复用后端连接"
        `REVERSE_PROXY_KEEPALIVE=yes` 只会让 BunkerWeb 向后端发送已配置的 HTTP 版本（默认 `1.1`）和空的 `Connection` 标头，并不会创建连接池：使用普通的 `REVERSE_PROXY_HOST` URL 时，NGINX 会为每个请求新建一条到后端的连接。

        要复用后端连接，请在 [`http` 自定义配置](advanced.md#custom-configurations)中声明一个带 `keepalive` 的具名 `upstream`，再让 `REVERSE_PROXY_HOST` 指向该组名，**不带端口**：端口写在 `upstream` 的 `server` 行中。

        ```nginx
        upstream app_pool {
            server backend.internal:8443;
            keepalive 32;
        }
        ```

        ```conf
        REVERSE_PROXY_HOST=https://app_pool
        REVERSE_PROXY_KEEPALIVE=yes
        # 仅 HTTPS：将源站名称作为 SNI 发送，并据此验证
        REVERSE_PROXY_SSL_SNI=yes
        REVERSE_PROXY_SSL_SNI_NAME=backend.example.com
        # 仅当后端检查 Host 标头时才需要
        REVERSE_PROXY_CUSTOM_HOST=backend.example.com
        ```

        - `upstream` 名称必须唯一，且 `server` 行中的主机名在 NGINX 加载配置时必须能够解析。
        - 使用 HTTPS 时，只要 `REVERSE_PROXY_SSL_SNI_NAME` 为空，NGINX 就会把组名同时用作 SNI 名称和验证名称；而 `REVERSE_PROXY_SSL_SNI` 为 `no` 时，该设置会被忽略。请像上面这样同时设置两者，让后端看到其真实名称。
        - `Host` 标头仍为客户端的 `$host`；如果后端期望其他名称，请设置 `REVERSE_PROXY_CUSTOM_HOST`。

        也可以使用上述可复用上游：设置连接池的 `keepalive` 数量，将其关联到服务，并为该位置启用 `REVERSE_PROXY_KEEPALIVE`。自定义 `Connection` 标头和 WebSocket 设置优先。

=== "连接设置"

    **连接和超时配置**

    这些设置控制代理连接的连接行为、缓冲和超时值。

    !!! success "好处"
        - **优化性能：** 根据您的应用程序需求调整缓冲区大小和连接设置
        - **资源管理：** 通过适当的缓冲区配置控制内存使用
        - **可靠性：** 配置适当的超时以处理慢速连接或后端问题

    | 设置                            | 默认值 | 上下文    | 多选 | 描述                                                            |
    | ------------------------------- | ------ | --------- | ---- | --------------------------------------------------------------- |
    | `REVERSE_PROXY_CONNECT_TIMEOUT` | `60s`  | multisite | 是   | **连接超时：** 建立到后端服务器连接的最长时间。                 |
    | `REVERSE_PROXY_STREAM_HALF_CLOSE` | `no` | multisite | 是 | **Stream 半关闭：** 设为 `yes` 时，在客户端关闭其写方向后仍保持与后端的连接。某些 TCP 协议要求客户端先半关闭再等待响应，而 nginx 默认会同时关闭两个方向。仅适用于 stream（TCP/UDP）服务。 |
    | `REVERSE_PROXY_READ_TIMEOUT`    | `60s`  | multisite | 是   | **读取超时：** 从后端服务器传输两个连续数据包之间的最长时间。   |
    | `REVERSE_PROXY_SEND_TIMEOUT`    | `60s`  | multisite | 是   | **发送超时：** 向后端服务器传输两个连续数据包之间的最长时间。   |
    | `PROXY_BUFFERS`                 |        | multisite | 否   | **缓冲区：** 用于从后端服务器读取响应的缓冲区的数量和大小。     |
    | `PROXY_BUFFER_SIZE`             |        | multisite | 否   | **缓冲区大小：** 用于从后端服务器读取响应第一部分的大小。       |
    | `PROXY_BUSY_BUFFERS_SIZE`       |        | multisite | 否   | **繁忙缓冲区大小：** 可用于向客户端发送响应的繁忙缓冲区的大小。 |

    !!! warning "超时注意事项"
        - 设置过低的超时可能会导致合法但缓慢的连接被终止
        - 设置过高的超时可能会不必要地保持连接打开，从而可能耗尽资源
        - 对于 WebSocket 应用程序，请显著增加读取和发送超时（建议 300 秒或更长）

=== "SSL/TLS 配置"

    **后端连接的 SSL/TLS 设置**

    这些设置控制 BunkerWeb 如何与后端服务器建立安全连接。

    !!! success "好处"
        - **端到端加密：** 保持从客户端到后端的加密连接
        - **证书验证：** 控制如何验证后端服务器证书
        - **SNI 支持：** 为托管多个站点的后端指定服务器名称指示

    | 设置                         | 默认值 | 上下文    | 多选 | 描述                                                                  |
    | ---------------------------- | ------ | --------- | ---- | --------------------------------------------------------------------- |
    | `REVERSE_PROXY_SSL_SNI`      | `no`   | multisite | 否   | **SSL SNI：** 启用或禁用向上游发送 SNI（服务器名称指示）。            |
    | `REVERSE_PROXY_SSL_SNI_NAME` |        | multisite | 否   | **SSL SNI 名称：** 当启用 SSL SNI 时，设置要发送到上游的 SNI 主机名。 |
    | `REVERSE_PROXY_SSL_VERIFY`                       | `no`   | multisite | 否   | **SSL 验证：** 启用或禁用对上游服务器 SSL 证书的验证。                  |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_PRIORITY` | `file` | multisite | 否   | **受信任证书优先级：** 受信任 CA 的来源：`file`（路径）或 `data`（base64/PEM）。 |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE`          |        | multisite | 否   | **SSL 受信任证书路径：** 用于验证上游的 PEM CA 包路径（需调度器可读）。 |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_DATA`     |        | multisite | 否   | **SSL 受信任证书数据：** 以 base64 或 PEM 直接提供的受信任 CA（例如通过 Web UI）。 |
    | `REVERSE_PROXY_SSL_VERIFY_DEPTH`                 | `1`    | multisite | 否   | **SSL 验证深度：** 上游服务器证书链中的验证深度。                       |
    | `REVERSE_PROXY_SSL_CLIENT_CERT_PRIORITY` | `file` | multisite | 否 | **客户端证书优先级：** 向上游出示的证书与私钥的来源：`file`（路径）或 `data`（base64/PEM）。 |
    | `REVERSE_PROXY_SSL_CLIENT_CERT` | | multisite | 否 | **客户端证书路径：** BunkerWeb 向上游出示的 PEM 客户端证书路径，需可被调度器读取。必须同时提供配对的私钥。 |
    | `REVERSE_PROXY_SSL_CLIENT_CERT_DATA` | | multisite | 否 | **客户端证书数据：** 直接以 base64 或 PEM 形式提供的客户端证书（例如通过 Web 界面）。 |
    | `REVERSE_PROXY_SSL_CLIENT_KEY` | | multisite | 否 | **客户端私钥路径：** 与客户端证书配对的 PEM 私钥路径，需可被调度器读取。 |
    | `REVERSE_PROXY_SSL_CLIENT_KEY_DATA` | | multisite | 否 | **客户端私钥数据：** 直接以 base64 或 PEM 形式提供的客户端私钥。条件允许时请优先使用文件路径：在此填入的私钥会作为设置值存储。 |
    | `REVERSE_PROXY_SSL_CRL` | | multisite | 否 | **CRL 路径：** worker 可读的 PEM 证书吊销列表路径。优先于 `REVERSE_PROXY_SSL_CRL_DATA`；路径已设置但文件缺失时视为错误，不会回退使用数据；仅在启用上游证书验证时生效。 |
    | `REVERSE_PROXY_SSL_CRL_DATA` | | multisite | 否 | **CRL 数据：** 以 base64 或明文 PEM 形式提供的证书吊销列表。仅在 `REVERSE_PROXY_SSL_CRL` 为空时使用。 |
    | `REVERSE_PROXY_SSL_PROTOCOLS` | | multisite | 否 | **上游 TLS 协议：** 提供给上游的 TLS 版本，以空格分隔，例如 `TLSv1.2 TLSv1.3`。留空则保持 NGINX 默认值。 |
    | `REVERSE_PROXY_SSL_CIPHERS` | | multisite | 否 | **上游 TLS 加密套件：** 提供给上游的 OpenSSL 加密套件字符串，例如 `HIGH:!MD5`。留空则保持 NGINX 默认值。 |

    !!! info "证书验证"
        当 `REVERSE_PROXY_SSL_VERIFY` 设置为 `yes` 时，NGINX 会同时验证上游证书链及其名称：

        - **受信任 CA：** 以文件路径（`REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE`，需调度器可读）或 base64/PEM 数据（`REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_DATA`）提供，由 `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_PRIORITY` 选择。调度器会验证、缓存并将其分发到每个实例，因此只需配置一次，无需逐实例挂载。
        - **必需：** 必须提供受信任证书；NGINX 对上游验证没有隐式的系统存储。要验证公共上游，请将路径指向系统 CA 包（例如 `/etc/ssl/certs/ca-certificates.crt`）。
        - **名称：** 默认针对从 `REVERSE_PROXY_HOST` 获取的主机进行检查。如果后端证书的 CN/SAN 不同，请将 `REVERSE_PROXY_SSL_SNI` 设置为 `yes`，并将 `REVERSE_PROXY_SSL_SNI_NAME` 设置为预期名称。
        - **故障安全：** 如果没有可用的有效受信任证书，则会为该服务器禁用验证，而不是中断每个上游连接。
        - **吊销：** 将 `REVERSE_PROXY_SSL_CRL` 设为 PEM 吊销列表路径，或通过 `REVERSE_PROXY_SSL_CRL_DATA` 提供 base64/明文 PEM。两者都设置时路径优先，没有单独的 CRL 优先级设置。worker 会验证并分发该 CRL。仅当 `REVERSE_PROXY_SSL_VERIFY=yes` 且存在有效的已缓存受信任 CA 时，NGINX 才会应用它。

        这些设置按服务生效：一个服务的所有上游条目（`REVERSE_PROXY_HOST`、`REVERSE_PROXY_HOST_1`、……）共享相同的验证配置。

        TLS 协议、加密套件和吊销设置同样按服务生效，覆盖该服务的所有反向代理 location 及其挂载的上游池，无法为单个池分别选择不同的 TLS 策略。

    !!! info "SNI 解释"
        服务器名称指示 (SNI) 是 TLS 的一个扩展，它允许客户端在握手过程中指定它试图连接的主机名。这使服务器能够在同一个 IP 地址和端口上呈现多个证书，从而允许从单个 IP 地址提供多个安全 (HTTPS) 网站，而无需所有这些网站都使用相同的证书。

=== "协议支持"

    **协议特定配置**

    配置特殊的协议处理，特别是对于 WebSockets 和其他非 HTTP 协议。

    !!! success "好处"
        - **协议灵活性：** 支持 WebSockets 使实时应用程序成为可能
        - **现代 Web 应用：** 启用需要双向通信的交互式功能

    | 设置               | 默认值 | 上下文    | 多选 | 描述                                               |
    | ------------------ | ------ | --------- | ---- | -------------------------------------------------- |
    | `REVERSE_PROXY_WS` | `no`   | multisite | 是   | **WebSocket 支持：** 在资源上启用 WebSocket 协议。 |

    !!! tip "WebSocket 配置"
        - 当使用 `REVERSE_PROXY_WS: "yes"` 启用 WebSockets 时，请考虑增加超时值
        - WebSocket 连接的保持时间比典型的 HTTP 连接更长
        - 对于 WebSocket 应用程序，推荐的配置是：
          ```yaml
          REVERSE_PROXY_WS: "yes"
          REVERSE_PROXY_READ_TIMEOUT: "300s"
          REVERSE_PROXY_SEND_TIMEOUT: "300s"
          ```
        - 重新加载会关闭超过 `WORKER_SHUTDOWN_TIMEOUT`（默认 `30s`）仍打开的会话。只要某项更改[无法在不重新加载的情况下应用](concepts.md#applying-a-change)，就会重新加载，无论它是你保存的还是计划任务做出的。如果长会话必须保留，请调大该值（例如 `4h`）：此时每个旧 worker 会一直占用内存，直到最后一个连接结束或超时到期，频繁的重新加载会累积多个旧 worker。
        - NGINX 仅在 `info` 级别记录升级连接的超时：添加 `ERROR_LOG_1=/var/log/bunkerweb/error-info.log` 和 `LOG_LEVEL_1=info` 即可看到。由 `WORKER_SHUTDOWN_TIMEOUT` 导致的关闭仅在 `debug` 级别记录，因此请将中断时间与重新加载日志行对照。

=== "标头管理"

    **HTTP 标头配置**

    控制哪些标头发送到后端服务器和客户端，允许您添加、修改或保留 HTTP 标头。

    !!! success "好处"
        - **信息控制：** 精确管理在客户端和后端之间共享的信息
        - **安全增强：** 添加与安全相关的标头或删除可能泄露敏感信息的标头
        - **集成支持：** 为身份验证和正常的后端操作提供必要的标头

    | 设置                                   | 默认值    | 上下文    | 多选 | 描述                                                              |
    | -------------------------------------- | --------- | --------- | ---- | ----------------------------------------------------------------- |
    | `REVERSE_PROXY_HEADERS`                |           | multisite | 是   | **自定义标头：** 发送到后端的 HTTP 标头，用分号分隔；匹配的生成标头（Host、转发的客户端信息、转发的 mTLS 标头、Upgrade/Connection 等）会被不区分大小写地替换，而不是重复添加。显式设为空值会抑制该标头。 |
    | `REVERSE_PROXY_HIDE_HEADERS`           | `Upgrade` | multisite | 是   | **隐藏标头：** 从后端接收时向客户端隐藏的 HTTP 标头。             |
    | `REVERSE_PROXY_HEADERS_CLIENT`         |           | multisite | 是   | **客户端标头：** 发送给客户端的 HTTP 标头，用分号分隔。           |
    | `REVERSE_PROXY_UNDERSCORES_IN_HEADERS` | `no`      | multisite | 否   | **标头中使用下划线：** 启用或禁用 `underscores_in_headers` 指令。该指令在服务器范围内与 gRPC 和 misc 插件共享：只要某个服务为其中一个 location 启用，就会对整个服务生效。 |

    !!! warning "安全注意事项"
        使用反向代理功能时，请谨慎转发哪些标头到您的后端应用程序。某些标头可能会暴露有关您的基础架构的敏感信息或绕过安全控制。

    !!! example "标头格式示例"
        发送到后端服务器的自定义标头：
        ```
        REVERSE_PROXY_HEADERS: "X-Real-IP $remote_addr;X-Forwarded-For $proxy_add_x_forwarded_for;X-Forwarded-Proto $scheme"
        ```

        发送给客户端的自定义标头：
        ```
        REVERSE_PROXY_HEADERS_CLIENT: "X-Powered-By BunkerWeb;X-Frame-Options SAMEORIGIN"
        ```

=== "认证"

    **外部认证配置**

    与外部认证系统集成，以集中管理您应用程序的授权逻辑。

    !!! success "好处"
        - **集中式认证：** 为多个应用程序实现单一认证点
        - **一致的安全性：** 在不同服务之间应用统一的认证策略
        - **增强的控制：** 通过标头或变量将认证详细信息转发到后端应用程序

    | 设置                                    | 默认值 | 上下文    | 多选 | 描述                                                    |
    | --------------------------------------- | ------ | --------- | ---- | ------------------------------------------------------- |
    | `REVERSE_PROXY_AUTH_REQUEST`            |        | multisite | 是   | **认证请求：** 使用外部提供商启用认证。                 |
    | `REVERSE_PROXY_AUTH_REQUEST_SIGNIN_URL` |        | multisite | 是   | **登录 URL：** 当认证失败时，将客户端重定向到登录 URL。 |
    | `REVERSE_PROXY_AUTH_REQUEST_SET`        |        | multisite | 是   | **认证请求设置：** 从认证提供商设置的变量。             |

    !!! tip "认证集成"
        - 认证请求功能可以实现集中式认证微服务
        - 您的认证服务应在成功认证时返回 200 状态码，失败时返回 401/403
        - 使用 auth_request_set 指令从认证服务中提取并转发信息

=== "高级配置"

    **附加配置选项**

    这些设置为特殊场景提供了对反向代理行为的进一步定制。

    !!! success "好处"
        - **定制化：** 为复杂需求包含额外的配置片段
        - **性能优化：** 针对特定用例微调请求处理
        - **灵活性：** 通过专门的配置适应独特的应用程序需求

    | 设置                              | 默认值 | 上下文    | 多选 | 描述                                                                                                                                                  |
    | --------------------------------- | ------ | --------- | ---- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_INCLUDES`          |        | multisite | 是   | **附加配置：** 在 location 块中包含额外的配置。                                                                                                       |
    | `REVERSE_PROXY_PASS_REQUEST_BODY` | `yes`  | multisite | 是   | **传递请求体：** 启用或禁用传递请求体。                                                                                                               |
    | `REVERSE_PROXY_MODSECURITY`       | `yes`  | multisite | 是   | **ModSecurity（按 location）：** 设置为 `no` 可在此 location 中生成 `modsecurity off;`，从而在大文件上传端点上绕过 WAF 以避免 OOM（请参阅下方说明）。 |
    | `REVERSE_PROXY_MAX_CLIENT_SIZE`   |        | multisite | 是   | **最大请求体大小（按 location）：** 此 location 的最大请求体大小（`0` 表示不限制）。为空时使用服务的 `MAX_CLIENT_SIZE`。                           |
    | `REVERSE_PROXY_SEND_PROXY_PROTOCOL` | `auto` | multisite | 否 | **发送 PROXY 协议：** 向 stream 上游发送 PROXY 协议头。`auto` 跟随全局的 `USE_PROXY_PROTOCOL`，也就是该设置出现之前 BunkerWeb 的行为；`yes` 和 `no` 则与入站监听器无关地独立决定。仅适用于 stream（TCP/UDP）服务。 |

    !!! warning "安全注意事项"
        包含自定义配置片段时请小心，因为如果配置不当，它们可能会覆盖 BunkerWeb 的安全设置或引入漏洞。

    !!! warning "大文件上传的安全建议"
        ModSecurity 会将完整请求体缓冲到内存中，并且无法为数 GB 的上传设置上限，这可能导致 worker OOM。如果**（并且仅当）**某个反向代理 URL *专门* 用于文件上传（例如专用的 `/upload` 端点），请在该 URL 上设置 `REVERSE_PROXY_MODSECURITY_N: "no"`。不要在混合用途的 URL 上禁用它：否则该 location 提供的所有内容都会失去 WAF 覆盖。

        为了在绕过 ModSecurity 后仍保护上传内容，请将其与文件扫描插件配合使用，例如 [ClamAV](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) 或 [VirusTotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal)，它们检查上传文件本身，而不是原始请求体。

    !!! tip "按 URL 的请求体大小"
        `REVERSE_PROXY_MAX_CLIENT_SIZE_N` 仅限制单个 URL 的请求体，因此专用的上传端点可以接收大文件，而服务的其余部分仍保持更严格的 `MAX_CLIENT_SIZE`。它还会设置该 location 的 ModSecurity 请求体限制，并覆盖服务级取值以及显式设置的 `MODSECURITY_SEC_REQUEST_BODY_LIMIT`，因此上传不会被 WAF 拒绝，而其他每个 URL 都保留自己的限制。有两个限制不受影响：JSON、XML 和表单编码的请求体仍受 `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` 限制（默认 `131072`，超出返回 `400`），而 `0` 会关闭该 location 的 ModSecurity 限制，此时它会缓冲任意大小的请求体。ModSecurity 会在请求被转发前读取完整的请求体，因此请将该值设置为端点实际需要的大小。

=== "缓存配置"

    **响应缓存设置**

    通过缓存来自后端服务器的响应来提高性能，减少负载并改善响应时间。

    !!! success "好处"
        - **性能：** 通过提供缓存内容来减少后端服务器的负载
        - **减少延迟：** 对频繁请求的内容响应时间更快
        - **节省带宽：** 通过缓存响应来最小化内部网络流量
        - **定制化：** 精确配置缓存的内容、时间和方式

    | 设置                         | 默认值                             | 上下文    | 多选 | 描述                                                    |
    | ---------------------------- | ---------------------------------- | --------- | ---- | ------------------------------------------------------- |
    | `USE_PROXY_CACHE`            | `no`                               | multisite | 否   | **启用缓存：** 设置为 `yes` 以启用后端响应的缓存。      |
    | `PROXY_CACHE_PATH_LEVELS`    | `1:2`                              | global    | 否   | **缓存路径级别：** 如何构建缓存目录层次结构。           |
    | `PROXY_CACHE_PATH_ZONE_SIZE` | `10m`                              | global    | 否   | **缓存区域大小：** 用于缓存元数据的共享内存区域的大小。 |
    | `PROXY_CACHE_PATH_PARAMS`    | `max_size=100m`                    | global    | 否   | **缓存路径参数：** 缓存路径的附加参数。                 |
    | `PROXY_CACHE_METHODS`        | `GET HEAD`                         | multisite | 否   | **缓存方法：** 可以被缓存的 HTTP 方法。                 |
    | `PROXY_CACHE_MIN_USES`       | `2`                                | multisite | 否   | **缓存最小使用次数：** 响应被缓存前的最小请求次数。     |
    | `PROXY_CACHE_KEY`            | `$scheme$host$request_uri`         | multisite | 否   | **缓存键：** 用于唯一标识缓存响应的键。                 |
    | `PROXY_CACHE_VALID`          | `200=24h 301=1h 302=24h`           | multisite | 否   | **缓存有效期：** 特定响应码的缓存时间。                 |
    | `PROXY_NO_CACHE`             | `$http_pragma $http_authorization` | multisite | 否   | **不缓存：** 即使通常可缓存也不缓存响应的条件。         |
    | `PROXY_CACHE_BYPASS`         | `0`                                | multisite | 否   | **绕过缓存：** 绕过缓存的条件。                         |

    !!! tip "缓存最佳实践"
        - 只缓存不经常更改或非个性化的内容
        - 根据内容类型使用适当的缓存持续时间（静态资源可以缓存更长时间）
        - 配置 `PROXY_NO_CACHE` 以避免缓存敏感或个性化内容
        - 监控缓存命中率并相应地调整设置

    !!! warning "缓存需要启用响应缓冲"
        代理缓存只对启用了响应缓冲的位置生效。当 `USE_PROXY_CACHE=yes` 时，请为每个要缓存的位置设置 `REVERSE_PROXY_BUFFERING=yes`，带编号的设置（如 `REVERSE_PROXY_BUFFERING_1`）也一样。响应缓冲关闭期间，新的响应不会被缓存，除非上游通过 `X-Accel-Buffering` 启用它；之前已缓存的响应仍可能被返回。`REVERSE_PROXY_REQUEST_BUFFERING` 控制的是请求正文，不会启用响应缓存。当 BunkerWeb 生成的配置中某个位置启用了代理缓存但响应缓冲已关闭时，会记录一条警告。

!!! danger "Docker Compose 用户 - NGINX 变量"
    当在 Docker Compose 中使用 NGINX 变量进行配置时，您必须通过使用双美元符号 (`$$`) 来转义美元符号 (`$`)。这适用于所有包含 NGINX 变量的设置，如 `$remote_addr`、`$proxy_add_x_forwarded_for` 等。

    如果不进行此转义，Docker Compose 将尝试用环境变量替换这些变量，而这些环境变量通常不存在，导致您的 NGINX 配置中出现空值。

### 配置示例

=== "基本 HTTP 代理"

    一个用于将 HTTP 请求代理到后端应用服务器的简单配置：

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"
    REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
    REVERSE_PROXY_SEND_TIMEOUT: "60s"
    REVERSE_PROXY_READ_TIMEOUT: "60s"
    ```

=== "WebSocket 应用"

    为 WebSocket 应用程序优化的配置，具有更长的超时时间：

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://websocket-app:8080"
    REVERSE_PROXY_URL: "/"
    REVERSE_PROXY_WS: "yes"
    REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
    REVERSE_PROXY_SEND_TIMEOUT: "300s"
    REVERSE_PROXY_READ_TIMEOUT: "300s"
    ```

=== "多个位置"

    将不同路径路由到不同后端服务的配置：

    ```yaml
    USE_REVERSE_PROXY: "yes"

    # API 后端
    REVERSE_PROXY_HOST: "http://api-server:8080"
    REVERSE_PROXY_URL: "/api/"

    # 管理后端
    REVERSE_PROXY_HOST_2: "http://admin-server:8080"
    REVERSE_PROXY_URL_2: "/admin/"

    # 前端应用
    REVERSE_PROXY_HOST_3: "http://frontend:3000"
    REVERSE_PROXY_URL_3: "/"
    ```

=== "缓存配置"

    启用了代理缓存以提高性能的配置：

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"
    USE_PROXY_CACHE: "yes"
    PROXY_CACHE_VALID: "200=24h 301=1h 302=24h"
    PROXY_CACHE_METHODS: "GET HEAD"
    PROXY_NO_CACHE: "$http_authorization"
    ```

=== "高级标头管理"

    具有自定义标头操作的配置：

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"

    # 发送到后端的自定义标头
    REVERSE_PROXY_HEADERS: "X-Real-IP $remote_addr;X-Forwarded-For $proxy_add_x_forwarded_for;X-Forwarded-Proto $scheme"

    # 发送给客户端的自定义标头
    REVERSE_PROXY_HEADERS_CLIENT: "X-Powered-By BunkerWeb;X-Frame-Options SAMEORIGIN"
    ```

=== "认证集成"

    与外部认证集成的配置：

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"

    # 认证配置
    REVERSE_PROXY_AUTH_REQUEST: "/auth"
    REVERSE_PROXY_AUTH_REQUEST_SIGNIN_URL: "https://login.example.com"
    REVERSE_PROXY_AUTH_REQUEST_SET: "$auth_user $upstream_http_x_user;$auth_role $upstream_http_x_role"

    # 认证服务后端
    REVERSE_PROXY_HOST_2: "http://auth-service:8080"
    REVERSE_PROXY_URL_2: "/auth"
    ```

## Reverse scan

STREAM 支持 :white_check_mark:

反向扫描插件通过扫描客户端端口来检测其是否正在运行代理服务器或其他网络服务，从而有力地防止代理绕过企图。此功能有助于识别和阻止可能试图隐藏其真实身份或来源的客户端带来的潜在威胁，从而增强您网站的安全状况。

**工作原理：**

1.  当客户端连接到您的服务器时，BunkerWeb 会尝试扫描客户端 IP 地址上的特定端口。
2.  该插件会检查客户端上是否有任何常见的代理端口（例如 80、443、8080 等）处于打开状态。
3.  如果检测到打开的端口，表明客户端可能正在运行代理服务器，则连接将被拒绝。
4.  这为防止自动化工具、机器人和试图掩盖其身份的恶意用户增加了一层额外的安全保障。

!!! success "主要优势"

      1. **增强安全性：** 识别可能运行用于恶意目的的代理服务器的客户端。
      2. **代理检测：** 帮助检测并阻止试图隐藏其真实身份的客户端。
      3. **可配置设置：** 根据您的特定安全要求自定义要扫描的端口。
      4. **性能优化：** 智能扫描，具有可配置的超时，以最大限度地减少对合法用户的影响。
      5. **无缝集成：** 与您现有的安全层透明地协同工作。

### 如何使用

请按照以下步骤配置和使用反向扫描功能：

1.  **启用该功能：** 将 `USE_REVERSE_SCAN` 设置为 `yes` 以启用客户端端口扫描。
2.  **配置要扫描的端口：** 自定义 `REVERSE_SCAN_PORTS` 设置以指定应检查哪些客户端端口。
3.  **设置扫描超时：** 调整 `REVERSE_SCAN_TIMEOUT` 以在彻底扫描和性能之间取得平衡。
4.  **监控扫描活动：** 检查日志和 [Web UI](web-ui.md) 以审查扫描结果和潜在的安全事件。

### 配置设置

| 设置                   | 默认值                     | 上下文    | 多选 | 描述                                                    |
| ---------------------- | -------------------------- | --------- | ---- | ------------------------------------------------------- |
| `USE_REVERSE_SCAN`     | `no`                       | multisite | 否   | **启用反向扫描：** 设置为 `yes` 以启用客户端端口扫描。  |
| `REVERSE_SCAN_PORTS`   | `22 80 443 3128 8000 8080` | multisite | 否   | **要扫描的端口：** 要在客户端检查的端口的空格分隔列表。 |
| `REVERSE_SCAN_TIMEOUT` | `500ms`                    | multisite | 否   | **扫描超时：** 允许扫描端口的最长时间（毫秒）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为毫秒。 |

!!! warning "性能注意事项"
    扫描多个端口会增加客户端连接的延迟。请使用适当的超时值并限制扫描的端口数量以保持良好的性能。

!!! info "常见代理端口"
    默认配置包括代理服务器（80、443、8080、3128）和 SSH（22）使用的常见端口。您可能需要根据您的威胁模型自定义此列表。

### 配置示例

=== "基本配置"

    一个用于启用客户端端口扫描的简单配置：

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "500"
    REVERSE_SCAN_PORTS: "80 443 8080"
    ```

=== "全面扫描"

    一个更彻底的配置，检查其他端口：

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "1000"
    REVERSE_SCAN_PORTS: "22 80 443 3128 8080 8000 8888 1080 3333 8081"
    ```

=== "性能优化配置"

    通过检查更少的端口和更低的超时来调整以获得更好性能的配置：

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "250"
    REVERSE_SCAN_PORTS: "80 443 8080"
    ```

=== "高安全性配置"

    专注于最大安全性并进行扩展扫描的配置：

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "1500"
    REVERSE_SCAN_PORTS: "22 25 80 443 1080 3128 3333 4444 5555 6588 6666 7777 8000 8080 8081 8800 8888 9999"
    ```

## Robots.txt

STREAM 支持 :white_check_mark:

Robots.txt 插件为您的网站管理 [robots.txt](https://www.robotstxt.org/) 文件。此文件告知网络爬虫和机器人它们可以或不可以访问您网站的哪些部分。

**工作原理：**

启用后，BunkerWeb 会在您网站的根目录下动态生成 `/robots.txt` 文件。此文件中的规则按以下顺序从多个来源聚合而成：

1.  **DarkVisitors API：** 如果提供了 `ROBOTSTXT_DARKVISITORS_TOKEN`，规则将从 [DarkVisitors](https://darkvisitors.com/) API 获取，从而可以根据配置的代理类型和不允许的用户代理动态阻止恶意机器人和 AI 爬虫。
2.  **社区列表：** 包含来自预定义、社区维护的 `robots.txt` 列表（由 `ROBOTSTXT_COMMUNITY_LISTS` 指定）的规则。
3.  **自定义 URL：** 规则从用户提供的 URL（由 `ROBOTSTXT_URLS` 指定）获取。
4.  **手动规则：** 添加直接通过 `ROBOTSTXT_RULE` 环境变量定义的规则。

所有这些来源的规则都会被合并。聚合后，将应用 `ROBOTSTXT_IGNORE_RULE` 来使用 PCRE 正则表达式模式过滤掉任何不需要的规则。最后，如果整个过程后没有任何规则剩下，将自动应用默认的 `User-agent: *` 和 `Disallow: /` 规则，以确保基本级别的保护。可选的站点地图 URL（由 `ROBOTSTXT_SITEMAP` 指定）也会包含在最终的 `robots.txt` 输出中。

### 使用 DarkVisitors API 动态规避机器人

[DarkVisitors](https://darkvisitors.com/) 是一项提供动态 `robots.txt` 文件的服务，以帮助阻止已知的恶意机器人和 AI 爬虫。通过与 DarkVisitors 集成，BunkerWeb 可以自动获取并提供最新的 `robots.txt`，帮助保护您的网站免受不必要的自动化流量。

要启用此功能，您需要在 [darkvisitors.com](https://darkvisitors.com/docs/robots-txt) 注册并获取一个 bearer 令牌。

### 如何使用

1.  **启用该功能：** 将 `USE_ROBOTSTXT` 设置为 `yes`。
2.  **配置规则：** 选择一种或多种方法来定义您的 `robots.txt` 规则：
    - **DarkVisitors API：** 提供 `ROBOTSTXT_DARKVISITORS_TOKEN`，并可选择性地提供 `ROBOTSTXT_DARKVISITORS_AGENT_TYPES` 和 `ROBOTSTXT_DARKVISITORS_DISALLOW`。
    - **社区列表：** 指定 `ROBOTSTXT_COMMUNITY_LISTS`（以空格分隔的 ID）。
    - **自定义 URL：** 提供 `ROBOTSTXT_URLS`（以空格分隔的 URL）。
    - **手动规则：** 使用 `ROBOTSTXT_RULE` 定义单个规则（可以使用 `ROBOTSTXT_RULE_N` 指定多个规则）。
3.  **过滤规则（可选）：** 使用 `ROBOTSTXT_IGNORE_RULE_N` 通过正则表达式模式排除特定规则。
4.  **添加站点地图（可选）：** 使用 `ROBOTSTXT_SITEMAP_N` 定义站点地图 URL。
5.  **获取生成的 robots.txt 文件：** 在 BunkerWeb 使用上述设置运行后，您可以通过向 `http(s)://your-domain.com/robots.txt` 发出 HTTP GET 请求来访问动态生成的 `robots.txt` 文件。

### 配置设置

| 设置                                 | 默认值 | 上下文    | 多选 | 描述                                                                                                          |
| ------------------------------------ | ------ | --------- | ---- | ------------------------------------------------------------------------------------------------------------- |
| `USE_ROBOTSTXT`                      | `no`   | multisite | 否   | 启用或禁用 `robots.txt` 功能。                                                                                |
| `ROBOTSTXT_DARKVISITORS_TOKEN`       |        | multisite | 否   | 用于 DarkVisitors API 的 Bearer 令牌。                                                                        |
| `ROBOTSTXT_DARKVISITORS_AGENT_TYPES` |        | multisite | 否   | 从 DarkVisitors 包含的代理类型（例如 `AI Data Scraper`）的逗号分隔列表。                                      |
| `ROBOTSTXT_DARKVISITORS_DISALLOW`    | `/`    | multisite | 否   | 指定不允许哪些 URL 的字符串。在联系 DarkVisitors API 时，此值将作为 disallow 字段发送。                       |
| `ROBOTSTXT_COMMUNITY_LISTS`          |        | multisite | 否   | 要包含的社区维护规则集 ID 的空格分隔列表。                                                                    |
| `ROBOTSTXT_URLS`                     |        | multisite | 否   | 用于获取额外 `robots.txt` 规则的 URL 的空格分隔列表。支持 `file://` 和基本身份验证 (`http://user:pass@url`)。 |
| `ROBOTSTXT_RULE`                     |        | multisite | 是   | `robots.txt` 的单条规则。                                                                                     |
| `ROBOTSTXT_HEADER`                   |        | multisite | 是   | `robots.txt` 文件的页眉（在规则之前）。可以是 Base64 编码。                                                   |
| `ROBOTSTXT_FOOTER`                   |        | multisite | 是   | `robots.txt` 文件的页脚（在规则之后）。可以是 Base64 编码。                                                   |
| `ROBOTSTXT_IGNORE_RULE`              |        | multisite | 是   | 用于忽略规则的单个 PCRE 正则表达式模式。                                                                      |
| `ROBOTSTXT_SITEMAP`                  |        | multisite | 是   | 单个站点地图 URL。                                                                                            |

### 配置示例

**基本手动规则**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_RULE: "User-agent: *"
ROBOTSTXT_RULE_1: "Disallow: /private"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

**使用动态源 (DarkVisitors & 社区列表)**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_DARKVISITORS_TOKEN: "your-darkvisitors-token-here"
ROBOTSTXT_DARKVISITORS_AGENT_TYPES: "AI Data Scraper"
ROBOTSTXT_COMMUNITY_LISTS: "robots-disallowed"
ROBOTSTXT_IGNORE_RULE: "User-agent: Googlebot-Image"
```

**组合配置**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_DARKVISITORS_TOKEN: "your-darkvisitors-token-here"
ROBOTSTXT_COMMUNITY_LISTS: "ai-robots-txt"
ROBOTSTXT_URLS: "https://example.com/my-custom-rules.txt"
ROBOTSTXT_RULE: "User-agent: MyOwnBot"
ROBOTSTXT_RULE_1: "Disallow: /admin"
ROBOTSTXT_IGNORE_RULE: "User-agent: Googlebot-Image"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

**带页眉和页脚**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_HEADER: "# 这是一个自定义页眉"
ROBOTSTXT_RULE: "User-agent: *"
ROBOTSTXT_RULE_1: "Disallow: /private"
ROBOTSTXT_FOOTER: "# 这是一个自定义页脚"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

---

更多信息，请参阅 [robots.txt 文档](https://www.robotstxt.org/robotstxt.html)。

## SAML <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


如需更详细的指南，请参阅[高级用法](advanced.md#saml-pro)文档。

STREAM 支持 :x:

SAML 2.0 authentication, identity forwarding and attribute-based access control.

| 参数                            | 默认值           | 上下文    | 可重复 | 描述                                                                                                                                                       |
| ------------------------------- | ---------------- | --------- | ------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_SAML`                      | `no`             | multisite | 否     | Enable SAML authentication                                                                                                                                 |
| `SAML_SP_ENTITY_ID`             |                  | multisite | 否     | Service provider entity ID                                                                                                                                 |
| `SAML_SP_BASE_URL`              |                  | multisite | 否     | Public HTTPS origin of this service                                                                                                                        |
| `SAML_IDP_ENTITY_ID`            |                  | multisite | 否     | Identity provider entity ID                                                                                                                                |
| `SAML_IDP_SSO_URL`              |                  | multisite | 否     | Identity provider HTTPS SSO URL                                                                                                                            |
| `SAML_IDP_SLO_URL`              |                  | multisite | 否     | Identity provider HTTPS logout URL (empty uses SSO URL)                                                                                                    |
| `SAML_SP_CERT`                  |                  | multisite | 否     | Service provider certificate (PEM)                                                                                                                         |
| `SAML_SP_PRIVATE_KEY`           |                  | multisite | 否     | Service provider private key (PEM, unencrypted)                                                                                                            |
| `SAML_IDP_CERT`                 |                  | multisite | 否     | Trusted identity provider signing certificate (PEM)                                                                                                        |
| `SAML_ACS_PATH`                 | `/saml/acs`      | multisite | 否     | Assertion consumer path                                                                                                                                    |
| `SAML_LOGOUT_PATH`              | `/saml/logout`   | multisite | 否     | Local logout path                                                                                                                                          |
| `SAML_SLS_PATH`                 | `/saml/sls`      | multisite | 否     | Single logout callback path                                                                                                                                |
| `SAML_METADATA_PATH`            | `/saml/metadata` | multisite | 否     | SP metadata path                                                                                                                                           |
| `SAML_LOGOUT_REDIRECT`          | `/`              | multisite | 否     | Local path after logout                                                                                                                                    |
| `SAML_CLOCK_SKEW`               | `60`             | multisite | 否     | Allowed clock skew (seconds)                                                                                                                               |
| `SAML_SESSION_IDLE_TIMEOUT`     | `900`            | multisite | 否     | Session idle timeout (seconds)                                                                                                                             |
| `SAML_SESSION_ABSOLUTE_TIMEOUT` | `3600`           | multisite | 否     | Absolute session timeout (seconds)                                                                                                                         |
| `SAML_USER_HEADER`              | `X-User`         | multisite | 否     | User identity header (empty disables)                                                                                                                      |
| `SAML_USER_ATTRIBUTE`           | `NameID`         | multisite | 否     | SAML attribute for user (NameID uses the subject identifier)                                                                                               |
| `SAML_EMAIL_HEADER`             |                  | multisite | 否     | Email identity header (empty disables)                                                                                                                     |
| `SAML_EMAIL_ATTRIBUTE`          | `email`          | multisite | 否     | SAML attribute for email (NameID uses the subject identifier)                                                                                              |
| `SAML_GROUPS_HEADER`            |                  | multisite | 否     | Groups identity header (empty disables)                                                                                                                    |
| `SAML_GROUPS_ATTRIBUTE`         | `groups`         | multisite | 否     | SAML attribute for groups (NameID uses the subject identifier)                                                                                             |
| `SAML_NAME_HEADER`              |                  | multisite | 否     | Name identity header (empty disables)                                                                                                                      |
| `SAML_NAME_ATTRIBUTE`           | `name`           | multisite | 否     | SAML attribute for name (NameID uses the subject identifier)                                                                                               |
| `SAML_GROUPS_SEPARATOR`         | `,`              | multisite | 否     | Separator for multivalued identity attributes                                                                                                              |
| `SAML_ACL_RULE_COUNT`           |                  | multisite | 否     | Number of rules in an explicit ACL list (0 clears the list). Leave empty to discover numbered rules. Managed automatically by the SAML configuration page. |
| `SAML_USE_ACL`                  | `no`             | multisite | 否     | Enable attribute-based access control                                                                                                                      |
| `SAML_ACL_MATCH_MODE`           | `all`            | multisite | 否     | How access-control rules are combined                                                                                                                      |
| `SAML_ACL_DENIED_URL`           |                  | multisite | 否     | Redirect after ACL denial (empty returns the deny status)                                                                                                  |
| `SAML_ACL_ATTRIBUTE`            |                  | multisite | 是     | Attribute name to check (NameID uses the subject identifier)                                                                                               |
| `SAML_ACL_VALUE`                |                  | multisite | 是     | Required attribute value                                                                                                                                   |
| `SAML_REPLAY_DICT_SIZE`         | `10m`            | global    | 否     | Shared-memory capacity for single-instance replay protection                                                                                               |

## 安全工作流

STREAM 支持 :x:

工作流插件在单项设置与 Lua 防护之间增加策略层：可附加到服务的可复用有序规则，每条规则由条件树和一个动作组成。

规则能够表达单项设置无法独立表达的条件：

> **如果**请求来自法国、访问 `/login`，**并且**每分钟超过 10 次请求，**则**显示 hCaptcha 挑战。

工作流协调现有防护：`challenge` 将请求交给 Antibot，速率阈值复用 Limit 的计数机制。现有设置继续有效。

### 规则如何计算

每个服务按附加顺序计算工作流，工作流内按您安排的顺序计算规则。**第一条实际匹配的规则生效**，执行其唯一动作，后续规则不再计算。

条件树由 `ALL` / `ANY` / `NOT` 节点组成：

| 条件 | 匹配内容 |
| ---- | -------- |
| IP / CIDR | Real-IP 解析后的有效客户端 IP |
| 国家 | GeoIP 数据库解析的 ISO 国家 |
| ASN | 客户端 IP 的自治系统编号 |
| URI | 规范化路径，支持精确、前缀或正则表达式 |
| HTTP 方法 | 请求方法 |
| 资源组 | 在其他页面维护的 IP、国家或 ASN 组，通过 ID 引用 |
| CrowdSec 判定 | CrowdSec 的来源 (`appsec` 或 `lapi`) 及请求的处置 (`ban` 或 `captcha`) |

条件采用三值逻辑：真、假，或所需信息不可用时的未知（例如 GeoIP 数据库缺失）。只有整棵树为真才匹配，所以数据库故障会停止匹配，而不会意外变成匹配。

CrowdSec 未检查该服务时，**CrowdSec 判定**为未知；已检查且无异常的请求为假，两者均不匹配。需要工作流代替 CrowdSec 执行响应时，在服务上设 `CROWDSEC_DEFER_TO_WORKFLOWS=yes`：CrowdSec 交出判定，若没有任何规则匹配，仍原样执行其原判定。

### 速率阈值是匹配条件

规则可带阈值，它决定规则是否匹配，并不是“随后限速”。未超过阈值时继续计算下一条规则。

因此可以用相同条件的两条有序规则表示“每分钟超过 10 次则返回 429，否则显示挑战”：第一条带阈值和阻断动作，第二条不带阈值。

计数器按服务 + 规则 + 客户端 IP 隔离，不会影响 `LIMIT_REQ_*` 计数器。

### 动作

- **challenge**：显示指定 Antibot 提供者的挑战（`captcha`、`hcaptcha`、`turnstile` 等）。即使服务设置 `USE_ANTIBOT=no` 也有效，并覆盖 Antibot 的忽略列表；所需例外应放在规则条件中。服务必须已配置该提供者的凭据。
- **block**：返回实例的拒绝状态码；用于限制速率的规则可返回 `429`。
- **redirect**：用 301/302/303/307/308 将客户端重定向到固定 URL。

### 检测模式

`SECURITY_MODE=detect` 使用相同条件树、顺序和速率计数器，但不执行动作。原本会执行的动作记录在报告中，便于启用前用真实流量评估策略。

### 失败行为

尚未收到编译策略的实例（首次启动或推送未送达）记录一次错误，然后继续使用原有防护。控制平面无法编译的策略不会分发：放弃推送，各实例保留已有策略。规则存在期间不能删除它引用的资源组。

### 正则表达式预算

| 设置 | 默认值 | 上下文 | 多个 | 描述 |
| ---- | ------ | ------ | ---- | ---- |
| `WORKFLOWS_REGEX_BUDGET` | `512` | global | no | **正则表达式预算：** 所有工作流规则可编译的不同正则表达式总数上限。所有插件共享 NGINX 正则缓存，超过预算的规则会被禁用，避免悄然降低整个实例的性能。 |

编译按排序后的工作流 ID 顺序消耗预算；中途耗尽时禁用剩余规则，不影响整个实例。此顺序是确定的，加载相同制品的实例会停用相同规则。

### 管理工作流

通过 Web UI 的**工作流**页面或 `/workflows` API 端点管理。规则集中存储，编译为单个制品，通过常规配置推送分发到所有实例。

## Security.txt

STREAM 支持 :white_check_mark:

Security.txt 插件为您的网站实施 [Security.txt](https://securitytxt.org/) 标准 ([RFC 9116](https://www.rfc-editor.org/rfc/rfc9116))。此功能可帮助安全研究人员访问您的安全策略，并为他们提供一种标准化的方式来报告他们在您的系统中发现的安全漏洞。

**工作原理：**

1.  启用后，BunkerWeb 会在您网站的根目录下创建一个 `/.well-known/security.txt` 文件。
2.  此文件包含有关您的安全策略、联系人和其他相关详细信息。
3.  安全研究人员和自动化工具可以轻松地在标准位置找到此文件。
4.  内容使用简单的设置进行配置，允许您指定联系信息、加密密钥、策略和致谢。
5.  BunkerWeb 会自动根据 RFC 9116 格式化该文件。

### 如何使用

请按照以下步骤配置和使用 Security.txt 功能：

1.  **启用该功能：** 将 `USE_SECURITYTXT` 设置为 `yes` 以启用 security.txt 文件。
2.  **配置联系信息：** 使用 `SECURITYTXT_CONTACT` 设置至少指定一种联系方式。
3.  **设置附加信息：** 配置可选字段，如到期日期、加密、致谢和策略 URL。
4.  **让 BunkerWeb 处理其余部分：** 配置完成后，BunkerWeb 将自动在标准位置创建并提供 security.txt 文件。

### 配置设置

| 设置                           | 默认值                      | 上下文    | 多选 | 描述                                                                             |
| ------------------------------ | --------------------------- | --------- | ---- | -------------------------------------------------------------------------------- |
| `USE_SECURITYTXT`              | `no`                        | multisite | 否   | **启用 Security.txt：** 设置为 `yes` 以启用 security.txt 文件。                  |
| `SECURITYTXT_URI`              | `/.well-known/security.txt` | multisite | 否   | **Security.txt URI：** 指示 security.txt 文件可访问的 URI。                      |
| `SECURITYTXT_CONTACT`          |                             | multisite | 是   | **联系信息：** 安全研究人员如何与您联系（例如，`mailto:security@example.com`）。 |
| `SECURITYTXT_EXPIRES`          |                             | multisite | 否   | **到期日期：** 此 security.txt 文件应被视为到期的日期（ISO 8601 格式）。         |
| `SECURITYTXT_ENCRYPTION`       |                             | multisite | 是   | **加密：** 指向用于安全通信的加密密钥的 URL。                                    |
| `SECURITYTXT_ACKNOWLEDGEMENTS` |                             | multisite | 是   | **致谢：** 认可安全研究人员报告的 URL。                                          |
| `SECURITYTXT_POLICY`           |                             | multisite | 是   | **安全策略：** 指向描述如何报告漏洞的安全策略的 URL。                            |
| `SECURITYTXT_HIRING`           |                             | multisite | 是   | **安全职位：** 指向与安全相关的职位空缺的 URL。                                  |
| `SECURITYTXT_CANONICAL`        |                             | multisite | 是   | **规范 URL：** 此 security.txt 文件的规范 URI。                                  |
| `SECURITYTXT_PREFERRED_LANG`   | `en`                        | multisite | 否   | **首选语言：** 通信中使用的语言。指定为 ISO 639-1 语言代码。                     |
| `SECURITYTXT_CSAF`             |                             | multisite | 是   | **CSAF：** 指向您的通用安全咨询框架提供商的 provider-metadata.json 的链接。      |

!!! warning "需要到期日期"
    根据 RFC 9116，`Expires` 字段是必需的。如果您没有为 `SECURITYTXT_EXPIRES` 提供值，BunkerWeb 会自动将到期日期设置为从当前日期算起的一年。

!!! info "联系信息至关重要"
    `Contact` 字段是 security.txt 文件中最重要的部分。您应该至少提供一种方式让安全研究人员与您联系。这可以是电子邮件地址、Web 表单、电话号码或任何其他适合您组织的方式。

!!! warning "URL 必须使用 HTTPS"
    根据 RFC 9116，security.txt 文件中的所有 URL（`mailto:` 和 `tel:` 链接除外）都必须使用 HTTPS。非 HTTPS URL 将被 BunkerWeb 自动转换为 HTTPS，以确保符合标准。

### 配置示例

=== "基本配置"

    一个仅包含联系信息的最小配置：

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    ```

=== "综合配置"

    一个包含所有字段的更完整的配置：

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_CONTACT_2: "https://example.com/security-contact-form"
    SECURITYTXT_EXPIRES: "2023-12-31T23:59:59+00:00"
    SECURITYTXT_ENCRYPTION: "https://example.com/pgp-key.txt"
    SECURITYTXT_ACKNOWLEDGEMENTS: "https://example.com/hall-of-fame"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    SECURITYTXT_HIRING: "https://example.com/jobs/security"
    SECURITYTXT_CANONICAL: "https://example.com/.well-known/security.txt"
    SECURITYTXT_PREFERRED_LANG: "en"
    SECURITYTXT_CSAF: "https://example.com/provider-metadata.json"
    ```

=== "多联系人配置"

    具有多种联系方式的配置：

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_CONTACT_2: "tel:+1-201-555-0123"
    SECURITYTXT_CONTACT_3: "https://example.com/security-form"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    SECURITYTXT_EXPIRES: "2024-06-30T23:59:59+00:00"
    ```

## Self-signed certificate

STREAM 支持 :white_check_mark:

自签名证书插件可直接在 BunkerWeb 中自动生成和管理 SSL/TLS 证书，无需外部证书颁发机构即可启用安全的 HTTPS 连接。此功能在开发环境、内部网络或需要快速部署 HTTPS 而无需配置外部证书时特别有用。

**工作原理：**

1.  启用后，BunkerWeb 会为您的已配置域名自动生成一个自签名 SSL/TLS 证书。
2.  该证书包含您配置中定义的所有服务器名称，确保每个域名的 SSL 验证正确无误。
3.  证书被安全地存储，并用于加密所有到您网站的 HTTPS 流量。
4.  证书在到期前会自动续订，确保 HTTPS 的持续可用性。

!!! warning "浏览器安全警告"
    当用户访问使用自签名证书的网站时，浏览器会显示安全警告，因为这些证书未经受信任的证书颁发机构验证。对于生产环境，请考虑改用 [Let's Encrypt](#lets-encrypt)。

### 如何使用

请按照以下步骤配置和使用自签名证书功能：

1.  **启用该功能：** 将 `GENERATE_SELF_SIGNED_SSL` 设置为 `yes` 以启用自签名证书生成。
2.  **选择加密算法：** 使用 `SELF_SIGNED_SSL_ALGORITHM` 设置选择您偏好的算法。
3.  **配置有效期：** 可选地使用 `SELF_SIGNED_SSL_EXPIRY` 设置证书的有效时长。
4.  **设置证书主题：** 使用 `SELF_SIGNED_SSL_SUBJ` 设置配置证书主题。
5.  **让 BunkerWeb 处理其余部分：** 配置完成后，证书会自动生成并应用于您的域名。

!!! tip "流模式配置"
    对于流模式，请配置 `LISTEN_STREAM_PORT_SSL` 设置以指定 SSL/TLS 监听端口。此步骤对于在流模式下正常运行至关重要。

### 配置设置

| 设置                        | 默认值                 | 上下文    | 多选 | 描述                                                                                           |
| --------------------------- | ---------------------- | --------- | ---- | ---------------------------------------------------------------------------------------------- |
| `GENERATE_SELF_SIGNED_SSL`  | `no`                   | multisite | 否   | **启用自签名：** 设置为 `yes` 以启用自动自签名证书生成。                                       |
| `SELF_SIGNED_SSL_ALGORITHM` | `ec-prime256v1`        | multisite | 否   | **证书算法：** 用于证书生成的算法：`ec-prime256v1`、`ec-secp384r1`、`rsa-2048` 或 `rsa-4096`。 |
| `SELF_SIGNED_SSL_EXPIRY`    | `1y`                   | multisite | 否   | **证书有效期：** 自签名证书的有效天数（默认为 1 年）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为天。 |
| `SELF_SIGNED_SSL_SUBJ`      | `/CN=www.example.com/` | multisite | 否   | **证书主题：** 证书的主题字段，用于标识域名。                                                  |

!!! tip "开发环境"
    自签名证书非常适合开发和测试环境，在这些环境中您需要 HTTPS，但不需要受公共浏览器信任的证书。

!!! info "证书信息"
    生成的自签名证书使用指定的算法（默认为使用 prime256v1 曲线的椭圆曲线加密），并包含配置的主题，确保您的域名功能正常。

### 配置示例

=== "基本配置"

    一个使用默认设置的自签名证书的简单配置：

    ```yaml
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "ec-prime256v1"
    SELF_SIGNED_SSL_EXPIRY: "365"
    SELF_SIGNED_SSL_SUBJ: "/CN=mysite.local/"
    ```

=== "短期证书"

    证书过期更频繁的配置（用于定期测试证书续订流程）：

    ```yaml
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "ec-prime256v1"
    SELF_SIGNED_SSL_EXPIRY: "90"
    SELF_SIGNED_SSL_SUBJ: "/CN=dev.example.com/"
    ```

=== "使用 RSA 证书进行测试"

    一个测试环境的配置，其中域名使用自签名的 RSA 证书：

    ```yaml
    SERVER_NAME: "test.example.com"
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "rsa-4096"
    SELF_SIGNED_SSL_EXPIRY: "365"
    SELF_SIGNED_SSL_SUBJ: "/CN=test.example.com/"
    ```

## Sessions

STREAM 支持 :white_check_mark:

会话插件为 BunkerWeb 提供了强大的 HTTP 会话管理功能，可在请求之间实现安全可靠的用户会话跟踪。此核心功能对于维护用户状态、身份验证持久性以及支持需要身份连续性的其他功能（例如[反机器人](#antibot)保护和用户身份验证系统）至关重要。

**工作原理：**

1. 当用户首次与您的网站互动时，BunkerWeb 会创建一个唯一的会话标识符。
2. 此标识符安全地存储在用户浏览器的 Cookie 中。
3. 在后续请求中，BunkerWeb 从 Cookie 中检索会话标识符，并使用它来访问用户的会话数据。
4. 对于具有多个 BunkerWeb 实例的分布式环境，会话数据可以本地存储或存储在 [Redis](#redis) 中。
5. 会话通过可配置的超时进行自动管理，在保持可用性的同时确保安全性。
6. 会话的加密安全性通过用于签署会话 Cookie 的密钥来保证。

### 如何使用

请按照以下步骤配置和使用会话功能：

1. **配置会话安全性：** 设置一个强大的、唯一的 `SESSIONS_SECRET`，以确保会话 Cookie 无法被伪造。（默认值为“random”，这会触发 BunkerWeb 生成一个随机的密钥。）
2. **选择会话名称：** 可选地自定义 `SESSIONS_NAME`，以定义您的会话 Cookie 在浏览器中的名称。（默认值为“random”，这会触发 BunkerWeb 生成一个随机的名称。）
3. **设置会话超时：** 使用超时设置（`SESSIONS_IDLING_TIMEOUT`、`SESSIONS_ROLLING_TIMEOUT`、`SESSIONS_ABSOLUTE_TIMEOUT`）配置会话的有效时长。
4. **在子域之间共享 Cookie（可选，按服务器配置）：** 默认情况下，会话 Cookie 仅作用于主机本身。如果某个服务器托管了同一可注册域名下的多个子域（例如 `a.example.com` 和 `b.example.com`），并且您希望反机器人/挑战状态能够共用，请仅在该服务器上将 `SESSIONS_DOMAIN` 设置为父域名（`example.com`）。`SESSIONS_DOMAIN` 是一项 multisite 设置，因此同一 BunkerWeb 实例上的无关租户不会收到跨租户共享的 `Domain` 属性。
5. **配置 Redis 集成：** 对于分布式环境，将 `USE_REDIS` 设置为“yes”，并配置您的 [Redis 连接](#redis) 以在多个 BunkerWeb 节点之间共享会话数据。
6. **让 BunkerWeb 处理其余部分：** 配置完成后，您的网站会自动进行会话管理。

### 配置设置

| 设置                        | 默认值   | 上下文    | 多选 | 描述                                                                                                                                                                                                                  |
| --------------------------- | -------- | --------- | ---- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SESSIONS_SECRET`           | `random` | global    | 否   | **会话密钥：** 用于签署会话 Cookie 的加密密钥。应该是一个强大的、随机的、对您的站点唯一的字符串。                                                                                                                   |
| `SESSIONS_NAME`             | `random` | global    | 否   | **Cookie 名称：** 将存储会话标识符的 Cookie 的名称。                                                                                                                                                                  |
| `SESSIONS_DOMAIN`           |          | multisite | 否   | **Cookie 域：** 应用于会话 Cookie 的可选 `Domain` 属性（例如 `example.com`）。留空则保持 Cookie 仅作用于主机。按服务器配置它，以便在同一可注册域名下的同级子域之间共享会话状态（反机器人、挑战等）。             |
| `SESSIONS_IDLING_TIMEOUT`   | `30m`    | global    | 否   | **空闲超时：** 会话在失效前允许保持不活动的最长时间（以秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。                                                                                   |
| `SESSIONS_ROLLING_TIMEOUT`  | `1h`     | global    | 否   | **滚动超时：** 会话在必须续订之前允许存在的最长时间（以秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。                                                                                   |
| `SESSIONS_ABSOLUTE_TIMEOUT` | `1d`     | global    | 否   | **绝对超时：** 无论活动情况如何，会话在被销毁前允许存在的最长时间（以秒为单位）。 支持时间后缀（ms、s、m、h、d、w、M、y）；无后缀的数字单位为秒。                                                                     |
| `SESSIONS_CHECK_IP`         | `yes`    | global    | 否   | **检查 IP：** 设置为 `yes` 时，如果客户端 IP 地址发生变化，则销毁会话。                                                                                                                                               |
| `SESSIONS_CHECK_USER_AGENT` | `yes`    | global    | 否   | **检查 User-Agent：** 设置为 `yes` 时，如果客户端 User-Agent 发生变化，则销毁会话。                                                                                                                                   |

!!! warning "安全注意事项"
    `SESSIONS_SECRET` 设置对安全至关重要。在生产环境中：

    1. 使用一个强大的、随机的值（至少 32 个字符）
    2. 对此值保密
    3. 在集群中的所有 BunkerWeb 实例中使用相同的值
    4. 考虑使用环境变量或密钥管理，以避免以纯文本形式存储此值

    手动设置的 `SESSIONS_SECRET` 应至少包含 16 个字符，或保持为 `random`。较短的值仍会被接受，并在启动时记录一条警告。

!!! tip "集群环境"
    如果您在负载均衡器后面运行多个 BunkerWeb 实例：

    1. 将 `USE_REDIS` 设置为 `yes` 并配置您的 Redis 连接
    2. 确保所有实例使用完全相同的 `SESSIONS_SECRET` 和 `SESSIONS_NAME`
    3. 这确保了无论哪个 BunkerWeb 实例处理用户的请求，他们都能保持其会话

!!! info "会话吊销"
    未启用 Redis 时，会话数据保存在 Cookie 本身中，因此销毁会话只会清除浏览器中的 Cookie，已签名的 Cookie 在超时前仍然有效。BunkerWeb 会在共享内存中维护一份已销毁会话标识符的拒绝列表，被销毁的 Cookie 在下次使用时会被拒绝。

    - 仅在会话数据存储于 Cookie 时生效。将 `USE_REDIS` 设为 `yes` 后，会话数据保存在服务端，销毁会话本身就会将其删除。
    - 拒绝列表仅在单个 BunkerWeb 实例内有效。如需在集群范围内吊销会话，请使用 Redis。
    - 通过 `SESSIONS_REVOCATION_MEMORY_SIZE` 调整其大小。若存储写满或不可用，会话将被视为有效，并记录一条警告。

### 配置示例

=== "基本配置"

    单个 BunkerWeb 实例的简单配置：

    ```yaml
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "myappsession"
    SESSIONS_IDLING_TIMEOUT: "1800"
    SESSIONS_ROLLING_TIMEOUT: "3600"
    SESSIONS_ABSOLUTE_TIMEOUT: "86400"
    ```

=== "增强安全性"

    具有更高安全设置的配置：

    ```yaml
    SESSIONS_SECRET: "your-very-strong-random-secret-key-here"
    SESSIONS_NAME: "securesession"
    SESSIONS_IDLING_TIMEOUT: "900"  # 15 分钟
    SESSIONS_ROLLING_TIMEOUT: "1800"  # 30 分钟
    SESSIONS_ABSOLUTE_TIMEOUT: "43200"  # 12 小时
    SESSIONS_CHECK_IP: "yes"
    SESSIONS_CHECK_USER_AGENT: "yes"
    ```

=== "带 Redis 的集群环境"

    用于多个 BunkerWeb 实例共享会话数据的配置：

    ```yaml
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "clustersession"
    SESSIONS_IDLING_TIMEOUT: "1800"
    SESSIONS_ROLLING_TIMEOUT: "3600"
    SESSIONS_ABSOLUTE_TIMEOUT: "86400"
    USE_REDIS: "yes"
    # 确保 Redis 连接配置正确
    ```

=== "长效会话"

    用于需要延长会话持久性的应用程序的配置：

    ```yaml
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "persistentsession"
    SESSIONS_IDLING_TIMEOUT: "86400"  # 1 天
    SESSIONS_ROLLING_TIMEOUT: "172800"  # 2 天
    SESSIONS_ABSOLUTE_TIMEOUT: "604800"  # 7 天
    ```

=== "跨子域会话（单一租户）"

    在 `example.com` 的所有子域之间共享会话 Cookie，这样整个站点的反机器人/挑战状态只需解决一次：

    ```yaml
    SERVER_NAME: "app.example.com api.example.com shop.example.com"
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "crossdomainsession"
    # SESSIONS_DOMAIN 是一项 multisite 设置：使用服务器名作为前缀，使其仅应用于匹配的主机
    app.example.com_SESSIONS_DOMAIN: "example.com"
    api.example.com_SESSIONS_DOMAIN: "example.com"
    shop.example.com_SESSIONS_DOMAIN: "example.com"
    USE_ANTIBOT: "turnstile"
    ```

=== "跨子域会话（混合租户）"

    当同一个 BunkerWeb 实例托管多个彼此无关的可注册域名时，只应在需要共享 Cookie 的服务器上设置 `SESSIONS_DOMAIN`。未设置的服务器将保留默认的仅主机 Cookie，从而确保租户隔离：

    ```yaml
    SERVER_NAME: "app.example.com api.example.com billing.acme.org www.unrelated.io"
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "tenantsession"
    # 仅在 example.com 子域之间共享 Cookie
    app.example.com_SESSIONS_DOMAIN: "example.com"
    api.example.com_SESSIONS_DOMAIN: "example.com"
    # billing.acme.org 和 www.unrelated.io 有意保持为仅主机 Cookie
    USE_ANTIBOT: "turnstile"
    ```

    !!! note
        `SESSIONS_DOMAIN` 必须始终是其所应用服务器的父域名。例如，`example.com` 对 `example.com` 本身以及任意 `*.example.com` 主机都有效，而前导点（`.example.com`）也会因兼容旧配置而被接受。如果将其设置为无关的可注册域名，浏览器将拒绝该 Cookie。

## SSL

STREAM 支持 :white_check_mark:

SSL 插件为您的 BunkerWeb 保护的网站提供强大的 SSL/TLS 加密功能。这个核心组件通过配置和优化加密协议、密码套件以及相关的安全设置来启用安全的 HTTPS 连接，以保护客户端和您的 Web 服务之间传输中的数据。

**工作原理：**

1.  当客户端向您的网站发起 HTTPS 连接时，BunkerWeb 会使用您配置的设置处理 SSL/TLS 握手。
2.  该插件强制使用现代加密协议和强大的密码套件，同时禁用已知的易受攻击的选项。
3.  优化的 SSL 会话参数可在不牺牲安全性的情况下提高连接性能。
4.  证书的呈现根据最佳实践进行配置，以确保兼容性和安全性。

!!! success "安全优势"
    - **数据保护：** 加密传输中的数据，防止窃听和中间人攻击
    - **身份验证：** 向客户端验证您服务器的身份
    - **完整性：** 确保数据在传输过程中未被篡改
    - **现代标准：** 配置符合行业最佳实践和安全标准

### 如何使用

请按照以下步骤配置和使用 SSL 功能：

1.  **配置协议：** 使用 `SSL_PROTOCOLS` 设置选择要支持的 SSL/TLS 协议版本。
2.  **选择密码套件：** 使用 `SSL_CIPHERS_LEVEL` 设置指定加密强度，或使用 `SSL_CIPHERS_CUSTOM` 提供自定义密码。
3.  **配置 HTTP 到 HTTPS 重定向：** 使用 `AUTO_REDIRECT_HTTP_TO_HTTPS` 或 `REDIRECT_HTTP_TO_HTTPS` 设置来设置自动重定向。

### 配置设置

| 设置                          | 默认值            | 上下文    | 多选 | 描述                                                                                               |
| ----------------------------- | ----------------- | --------- | ---- | -------------------------------------------------------------------------------------------------- |
| `REDIRECT_HTTP_TO_HTTPS`      | `no`              | multisite | 否   | **HTTP 重定向到 HTTPS：** 当设置为 `yes` 时，所有 HTTP 请求都会重定向到 HTTPS。                    |
| `AUTO_REDIRECT_HTTP_TO_HTTPS` | `yes`             | multisite | 否   | **自动 HTTP 重定向到 HTTPS：** 当设置为 `yes` 时，如果检测到 HTTPS，则自动将 HTTP 重定向到 HTTPS。 |
| `SSL_PROTOCOLS`               | `TLSv1.2 TLSv1.3` | multisite | 否   | **SSL 协议：** 要支持的 SSL/TLS 协议的空格分隔列表。                                               |
| `SSL_CIPHERS_LEVEL`           | `modern`          | multisite | 否   | **SSL 密码级别：** 密码套件的预设安全级别（`modern`、`intermediate` 或 `old`）。                   |
| `SSL_CIPHERS_CUSTOM`          |                   | multisite | 否   | **自定义 SSL 密码：** 用于 SSL/TLS 连接的密码套件的冒号分隔列表（覆盖级别）。                      |
| `SSL_ECDH_CURVE`              | `auto`            | multisite | 否   | **SSL ECDH 曲线：** 以 `:` 分隔的 ECDH 曲线（TLS 组）列表，或 `auto` 启用智能选择（OpenSSL 3.5+ 的 PQC 组）。 |
| `SSL_SESSION_CACHE_SIZE`      | `10m`             | multisite | 否   | **SSL 会话缓存大小：** SSL 会话缓存的大小（例如 `10m`、`512k`）。设置为 `off` 或 `none` 以禁用。   |

!!! tip "SSL Labs 测试"
    配置 SSL 设置后，请使用 [Qualys SSL Labs 服务器测试](https://www.ssllabs.com/ssltest/) 来验证您的配置并检查潜在的安全问题。一个正确的 BunkerWeb SSL 配置应该能获得 A+ 评级。

!!! warning "协议选择"
    由于已知的漏洞，默认情况下有意禁用了对 SSLv3、TLSv1.0 和 TLSv1.1 等旧协议的支持。只有在您绝对需要支持旧版客户端并了解这样做的安全隐患时，才启用这些协议。

### 后量子密钥交换

在默认的 `SSL_ECDH_CURVE=auto` 下，只要生成配置的 OpenSSL 接受，BunkerWeb 就会把混合组 `X25519MLKEM768`（X25519 加 ML-KEM-768）排在经典组之前提供。混合交换保留 X25519 的保护，并增加后量子部分，因此被记录的流量在未来量子计算机面前依然受到保护。它只在 TLS 1.3 下、且仅与提供该组的客户端协商；其他客户端会回退到经典组。

`auto` 的选择方式：

- 生成配置时，BunkerWeb 使用与 NGINX 应用 `ssl_ecdh_curve` 相同的调用，询问本地 OpenSSL 接受 `X25519MLKEM768`、`X25519`、`prime256v1`、`secp384r1`、`secp521r1` 和 `X448` 中的哪些，并按此顺序写入被接受的组。拒绝 X25519 和 X448 的 FIPS OpenSSL 最终只会得到 NIST 组。
- 如果没有任何组被接受，则写入 `prime256v1:secp384r1` 并记录一条警告。
- 除 `auto` 之外的任何值都会原样写入。

该检测在生成配置的主机（Scheduler）上运行，而不是在提供流量的主机上运行，生成的值会发送给所有实例。在 Docker 镜像中两者都使用 OpenSSL 3.5。使用 Linux 软件包时，较新发行版上的 Scheduler 可能生成较旧发行版上的实例不认识的组，此时 NGINX 会拒绝该配置。请让 Scheduler 及其实例使用同一代 OpenSSL，或自行设置 `SSL_ECDH_CURVE`。

| 目标 | OpenSSL | `auto` 是否提供 `X25519MLKEM768` |
| --- | --- | --- |
| BunkerWeb、Scheduler 和 all-in-one 镜像（Debian 13 基础） | 3.5.x | 是 |
| Debian 13 | 3.5.x | 是 |
| Debian 12 | 3.0.x | 否 |
| Ubuntu 26.04 | 3.5.x | 是 |
| Ubuntu 24.04 | 3.0.x | 否 |
| Ubuntu 22.04 | 3.0.x | 否 |
| Fedora 44 | 3.5.x | 是 |
| RHEL 10 | 3.5.x | 是 |
| RHEL 9 | 3.5.x | 需检查 |
| RHEL 8 | 1.1.1 | 否 |

RHEL 9 自 9.7 起提供 OpenSSL 3.5，但 Red Hat 在系统加密策略中将混合组设为可选（`update-crypto-policies --set DEFAULT:PQ`）。请按下文方法检查实际协商的组。Linux 软件包使用主机自带的 OpenSSL。

!!! warning "固定取值会移除混合组"
    诸如 `SSL_ECDH_CURVE=X25519:prime256v1:secp384r1` 这样在加固指南中常见的值会被原样写入，因此不再提供 `X25519MLKEM768`。若要固定自己的列表并保留混合组，请以 `X25519MLKEM768` 开头，且仅限 OpenSSL 接受它的主机。

要检查服务器协商的结果，请在装有 OpenSSL 3.5 或更新版本的机器上运行以下命令。出现 `Negotiated TLS1.3 group: X25519MLKEM768` 一行即表示使用了混合交换：

```bash
openssl s_client -connect example.com:443 -tls1_3 -groups X25519MLKEM768 </dev/null 2>&1 | grep 'Negotiated TLS1.3 group'
```

### 配置示例

=== "现代安全（默认）"

    默认配置提供了强大的安全性，同时保持了与现代浏览器的兼容性：

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "最高安全"

    专注于最高安全性的配置，可能会降低对旧版客户端的兼容性：

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "yes"
    ```

=== "旧版兼容性"

    为旧版客户端提供更广泛兼容性的配置（仅在必要时使用）：

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "old"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "自定义密码"

    使用自定义密码规范的配置：

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_CUSTOM: "ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    ```

## Templates

STREAM 支持 :white_check_mark:

Templates 插件用于安装可复用的服务模板——一组设置、自定义配置和默认值，可以一步应用到某个服务上。模板可随 BunkerWeb 一同提供，也可以来自社区目录，或通过 Web UI 和 API 导出/导入；该插件唯一的设置在启动时直接从 URL 下载模板。

`low` 模板将 `CROSS_ORIGIN_EMBEDDER_POLICY` 设置为 `unsafe-none`，允许跨源资源而无需明确选择加入。

### 配置项

| 设置                      | 默认值 | 上下文 | 多选 | 描述                                                                                                                                                   |
| ------------------------- | ------ | ------ | ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `EXTERNAL_TEMPLATE_URLS`  |        | global | 否   | 以空格分隔的服务模板 URL 列表，用于下载并安装。每个 URL 对应一个模板：一个 `bunkerweb-template/1` JSON 包，或包含 `<id>/template.json` 及其配置的 `.zip`/`.tar.gz`。仅接受 `https://` 和 `file:///`，每个 URL 最大 1 MiB。在 URL 后追加 `#sha256=<digest>` 可固定其内容。移除 URL 后，对应模板会被删除，除非仍有服务在使用它。 |

## UI

STREAM 支持 :x:

Integrate easily the BunkerWeb UI.

|  参数   |默认值| 上下文  |可重复|                    描述                    |
|---------|------|---------|------|--------------------------------------------|
|`USE_UI` |`no`  |multisite|否    |Use UI                                      |
|`UI_HOST`|      |global   |否    |Address of the web UI used for initial setup|

## UI Single Sign-On <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


如需更详细的指南，请参阅[高级用法](advanced.md#ui-single-sign-on-pro)文档。

STREAM 支持 :x:

Enable SSO authentication for the BunkerWeb web interface by reading headers set by upstream authentication proxies (Authentik, Authelia, Keycloak, Traefik Forward Auth, etc.)

| 参数                              | 默认值              | 上下文 | 可重复 | 描述                                                                                                                                        |
| --------------------------------- | ------------------- | ------ | ------ | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_UI_SSO`                      | `no`                | global | 否     | Enable or disable UI Single Sign-On authentication for the web interface                                                                    |
| `UI_SSO_PROVIDER`                 | `custom`            | global | 否     | Select your SSO provider to auto-configure headers and group parsing. Use 'Custom' for manual header configuration.                         |
| `UI_SSO_HEADER_USERNAME`          | `X-User`            | global | 否     | HTTP header containing the authenticated username                                                                                           |
| `UI_SSO_HEADER_EMAIL`             | `X-Email`           | global | 否     | HTTP header containing the user's email address                                                                                             |
| `UI_SSO_HEADER_GROUPS`            | `X-Groups`          | global | 否     | HTTP header containing the user's groups (comma or space separated)                                                                         |
| `UI_SSO_HEADER_NAME`              | `X-Name`            | global | 否     | HTTP header containing the user's display name                                                                                              |
| `UI_SSO_TRUSTED_IPS`              | `127.0.0.1,::1`     | global | 否     | Comma-separated list of trusted IP addresses or CIDR ranges that are allowed to send SSO headers                                            |
| `UI_SSO_AUTO_CREATE_USERS`        | `yes`               | global | 否     | Automatically create new users when they authenticate via SSO for the first time                                                            |
| `UI_SSO_DEFAULT_ROLE`             | `reader`            | global | 否     | Default role assigned to new SSO users when no group mapping matches                                                                        |
| `UI_SSO_GROUP_ADMIN`              |                     | global | 否     | Group name that grants admin role (highest priority)                                                                                        |
| `UI_SSO_GROUP_WRITER`             |                     | global | 否     | Group name that grants writer role                                                                                                          |
| `UI_SSO_GROUP_READER`             |                     | global | 否     | Group name that grants reader role                                                                                                          |
| `UI_SSO_FALLBACK_TO_LOGIN`        | `yes`               | global | 否     | Allow users to fall back to normal login when SSO headers are not present                                                                   |
| `UI_SSO_UPDATE_USER_ON_LOGIN`     | `yes`               | global | 否     | Update user information (email) from SSO headers on each login                                                                              |
| `UI_SSO_SYNC_ROLES`               | `no`                | global | 否     | Synchronize user roles from SSO group mappings on each login when the groups header is present and at least one group mapping is configured |
| `UI_SSO_SYNC_ROLES_PROTECT_ADMIN` | `yes`               | global | 否     | Prevent SSO role sync from downgrading users who currently have the admin role                                                              |
| `UI_SSO_ACCOUNT_LINKING`          | `username_or_email` | global | 否     | How to match incoming SSO users to local accounts                                                                                           |
| `UI_SSO_LOGOUT_REDIRECT_URL`      |                     | global | 否     | URL to redirect users to after logout (e.g., SSO provider logout endpoint)                                                                  |

## User Manager <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/EIohiUf9Fg4' title='User Manager' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

如需更详细的指南，请参阅[高级用法](advanced.md#user-manager-pro)文档。

STREAM 支持 :x:

Add the possibility to manage users on the web interface

| 参数                | 默认值 | 上下文 | 可重复 | 描述                                            |
| ------------------- | ------ | ------ | ------ | ----------------------------------------------- |
| `USERS_REQUIRE_2FA` | `no`   | global | 否     | Require two-factor authentication for all users |

## Whitelist

STREAM 支持 :warning:

白名单插件允许您定义一个受信任的 IP 地址列表，这些地址可以绕过其他安全过滤器。
要阻止不需要的客户端，请参考 [黑名单插件](#blacklist)。

白名单插件提供了一种全面的方法，可以根据各种客户端属性明确允许访问您的网站。此功能提供了一种安全机制：符合特定条件的访问者将被授予立即访问权限，而所有其他访问者则必须通过常规的安全检查。

**工作原理：**

1.  您定义应被“列入白名单”的访问者的标准（_IP 地址、网络、反向 DNS、ASN、用户代理或 URI 模式_）。
2.  当访问者尝试访问您的网站时，BunkerWeb 会检查他们是否符合任何这些白名单标准。
3.  如果访问者符合任何白名单规则（并且不符合任何忽略规则），他们将被授予访问您网站的权限，并**绕过所有其他安全检查**。[mTLS](#mutual-tls) 仍然要求客户端证书。在 HTTP 上，白名单访问者不计入[连接限制](#limit)；在 TCP/UDP 服务上仍会计数，仅通过反向 DNS 匹配的访问者在首次请求时计数（对于带 `rdns:` 条件的组合规则，每个请求都计数）。请求体大小限制（`MAX_CLIENT_SIZE`）适用于所有人。
4.  如果访问者不符合任何白名单标准，他们将照常通过所有正常的安全检查。
5.  白名单可以按计划从外部来源自动更新。

### 如何使用

请按照以下步骤配置和使用白名单功能：

1.  **启用该功能：** 白名单功能默认被禁用。将 `USE_WHITELIST` 设置为 `yes` 以启用它。
2.  **配置允许规则：** 定义哪些 IP、网络、反向 DNS 模式、ASN、用户代理或 URI 应被列入白名单。
3.  **设置忽略规则：** 指定任何应绕过白名单检查的例外情况。
4.  **添加外部来源：** 配置用于自动下载和更新白名单数据的 URL。
5.  **监控访问：** 检查 [Web UI](web-ui.md) 以查看哪些访问者被允许或拒绝。

!!! info "流模式"
    当使用流模式时，仅执行 IP、反向 DNS 和 ASN 检查。

!!! info "反向 DNS 与首个请求"
    反向 DNS 匹配仅在访问阶段应用，因此当白名单缓存为空时（重载后、无需重载即应用更改后，或条目过期后），通过反向 DNS 列入白名单的客户端的第一个请求仍可能被 ModSecurity 拦截。

### 配置设置

**通用**

| 设置            | 默认值 | 上下文    | 多选 | 描述                                             |
| --------------- | ------ | --------- | ---- | ------------------------------------------------ |
| `USE_WHITELIST` | `no`   | multisite | 否   | **启用白名单：** 设置为 `yes` 以启用白名单功能。 |
| `WHITELIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | 否 | **URL 刷新间隔：** 再次下载前缓存必须达到的最短时间。接受不带单位的秒数或时间后缀（`ms`、`s`、`m`、`h`、`d`、`w`、`M`、`y`）。 |

=== "IP 地址"
    **功能说明：** 根据访问者的 IP 地址或网络将其列入白名单。这些访问者将绕过所有安全检查。

    | 设置                       | 默认值 | 上下文    | 多选 | 描述                                                                          |
    | -------------------------- | ------ | --------- | ---- | ----------------------------------------------------------------------------- |
    | `WHITELIST_IP`             |        | multisite | 否   | **IP 白名单：** 允许的 IP 地址或网络（CIDR 表示法）列表，以空格分隔。         |
    | `WHITELIST_IGNORE_IP`      |        | multisite | 否   | **IP 忽略列表：** 应绕过 IP 白名单检查的 IP 地址或网络列表。                  |
    | `WHITELIST_IP_URLS`        |        | multisite | 否   | **IP 白名单 URL：** 包含要列入白名单的 IP 地址或网络的 URL 列表，以空格分隔。 |
    | `WHITELIST_IGNORE_IP_URLS` |        | multisite | 否   | **IP 忽略列表 URL：** 包含要忽略的 IP 地址或网络的 URL 列表。                 |
    !!! info "列表格式"
        URL 列表可以包含每行一个条目（以 `#` 或 `;` 开头的行是注释，每行只读取第一个词）、CSV、JSON 文档或 JSON Lines。IP 列表中，逗号也用于分隔字段；JSON 列表会保留每个值为 IP 地址或网络的字符串。添加片段可筛选 JSON 列表的一部分：`#key` 保留 `key` 下的值，`#key=value` 保留 `key` 等于或包含 `value` 的对象，`&` 用于组合条件。例如：`https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`。URL 带有片段时只保留片段选中的内容；如果列表不是 JSON 格式，则不会保留任何内容。


=== "反向 DNS"
    **功能说明：** 根据访问者的域名（反向）将其列入白名单。这对于允许来自特定组织或网络的访问者按其域名访问非常有用。

    | 设置                         | 默认值 | 上下文    | 多选 | 描述                                                                           |
    | ---------------------------- | ------ | --------- | ---- | ------------------------------------------------------------------------------ |
    | `WHITELIST_RDNS`             |        | multisite | 否   | **rDNS 白名单：** 允许的反向 DNS 后缀列表，以空格分隔。                        |
    | `WHITELIST_RDNS_GLOBAL`      | `yes`  | multisite | 否   | **仅限全局 rDNS：** 当设置为 `yes` 时，仅对全局 IP 地址执行 rDNS 白名单检查。  |
    | `WHITELIST_IGNORE_RDNS`      |        | multisite | 否   | **rDNS 忽略列表：** 应绕过 rDNS 白名单检查的反向 DNS 后缀列表。                |
    | `WHITELIST_RDNS_URLS`        |        | multisite | 否   | **rDNS 白名单 URL：** 包含要列入白名单的反向 DNS 后缀的 URL 列表，以空格分隔。 |
    | `WHITELIST_IGNORE_RDNS_URLS` |        | multisite | 否   | **rDNS 忽略列表 URL：** 包含要忽略的反向 DNS 后缀的 URL 列表。                 |

=== "ASN"
    **功能说明：** 使用自治系统编号（ASN）将来自特定网络提供商的访问者列入白名单。ASN 标识 IP 属于哪个提供商或组织。

    | 设置                        | 默认值 | 上下文    | 多选 | 描述                                                                  |
    | --------------------------- | ------ | --------- | ---- | --------------------------------------------------------------------- |
    | `WHITELIST_ASN`             |        | multisite | 否   | **ASN 白名单：** 允许的自治系统编号列表，以空格分隔。                 |
    | `WHITELIST_IGNORE_ASN`      |        | multisite | 否   | **ASN 忽略列表：** 应绕过 ASN 白名单检查的 ASN 列表。                 |
    | `WHITELIST_ASN_URLS`        |        | multisite | 否   | **ASN 白名单 URL：** 包含要列入白名单的 ASN 的 URL 列表，以空格分隔。 |
    | `WHITELIST_IGNORE_ASN_URLS` |        | multisite | 否   | **ASN 忽略列表 URL：** 包含要忽略的 ASN 的 URL 列表。                 |

=== "用户代理"
    **功能说明：** 根据访问者声称使用的浏览器或工具将其列入白名单。这对于允许访问特定的已知工具或服务非常有效。

    | 设置                               | 默认值 | 上下文    | 多选 | 描述                                                                         |
    | ---------------------------------- | ------ | --------- | ---- | ---------------------------------------------------------------------------- |
    | `WHITELIST_USER_AGENT`             |        | multisite | 否   | **用户代理白名单：** 允许的用户代理模式（PCRE 正则表达式）列表，以空格分隔。 |
    | `WHITELIST_IGNORE_USER_AGENT`      |        | multisite | 否   | **用户代理忽略列表：** 应绕过用户代理白名单检查的用户代理模式列表。          |
    | `WHITELIST_USER_AGENT_URLS`        |        | multisite | 否   | **用户代理白名单 URL：** 包含要列入白名单的用户代理模式的 URL 列表。         |
    | `WHITELIST_IGNORE_USER_AGENT_URLS` |        | multisite | 否   | **用户代理忽略列表 URL：** 包含要忽略的用户代理模式的 URL 列表。             |

=== "URI"
    **功能说明：** 将对您网站上特定 URL 的请求列入白名单。这对于允许访问特定端点而不考虑其他因素很有帮助。

    | 设置                        | 默认值 | 上下文    | 多选 | 描述                                                                      |
    | --------------------------- | ------ | --------- | ---- | ------------------------------------------------------------------------- |
    | `WHITELIST_URI`             |        | multisite | 否   | **URI 白名单：** 允许的 URI 模式（PCRE 正则表达式）列表，以空格分隔。     |
    | `WHITELIST_IGNORE_URI`      |        | multisite | 否   | **URI 忽略列表：** 应绕过 URI 白名单检查的 URI 模式列表。                 |
    | `WHITELIST_URI_URLS`        |        | multisite | 否   | **URI 白名单 URL：** 包含要列入白名单的 URI 模式的 URL 列表，以空格分隔。 |
    | `WHITELIST_IGNORE_URI_URLS` |        | multisite | 否   | **URI 忽略列表 URL：** 包含要忽略的 URI 模式的 URL 列表。                 |

=== "复合规则（AND）"
    **作用：** 同时满足多项条件。上面的平面列表使用 OR，任意一项匹配即可加入白名单访客。规则使用 AND，只有所有条件都匹配才生效。白名单会跳过之后的安全检查；复合规则可缩小豁免范围。

    | 设置 | 默认值 | 上下文 | 多个 | 描述 |
    | ---- | ------ | ------ | ---- | ---- |
    | `WHITELIST_RULE` | | multisite | yes | **白名单规则：** 条件以 ` AND ` 连接，必须全部匹配。 |

    条件使用字面量 ` AND ` 分隔：大写，左右各一个空格。语法为：

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` 是 `ua` 的别名。`<value>` 可以是 `@office` 等资源组标记，按条件类型解析。规则使用数字后缀，例如 `WHITELIST_RULE_1`、`WHITELIST_RULE_2`。

    ```yaml
    USE_WHITELIST: "yes"
    # the monitoring probe, but only from the monitoring network
    WHITELIST_RULE_1: "ip:10.20.0.0/16 AND ua:^HealthCheck/"
    # the office network, except the guest VLAN's ASN
    WHITELIST_RULE_2: "ip:@office AND NOT asn:64500"
    ```

    !!! warning "规则之间是 OR，单条规则内部是 AND"
        多条规则彼此之间，以及规则与平面列表之间都是 **OR**：匹配 `WHITELIST_IP` 或任意一条规则即可加入白名单。单条规则内的条件是 **AND**，必须全部匹配。把两个条件写成两条规则是 OR；把它们放进同一规则才是 AND。

    !!! info "限制"
        * 请求无法提供所需信息时，条件为 **unknown**；含未知条件的规则永不匹配，`NOT` 也不能改变这一点。stream 模式中 `ua:` 和 `uri:` 始终未知；没有 `User-Agent` 头时 `ua:` 也未知。GeoIP 数据库缺失或解析错误同样未知；私网客户端 IP 则不是未知：它确定没有 ASN，国家为 `local`，因此 `NOT asn:…` 可以合法匹配。
        * 含 `ua:` 或 `uri:` 的规则在 stream 服务中无法匹配。由于同一配置也可能服务 HTTP，不会拒绝该规则，但加载配置时会记录带规则名的警告。
        * 只含 `NOT` 的规则有效，但会匹配几乎所有请求；也会通过相同日志渠道警告。
        * 不支持转义语法。由于 ` AND ` 是分隔符，`ua:` 或 `uri:` 正则表达式不能包含任何大小写形式的 " and "；保存时会拒绝这样的规则。
        * `rdns:` 与平面 `WHITELIST_RDNS` 一样进行正向确认：把匹配的 PTR 主机名再次解析，只有结果包含客户端 IP 才为真。

    !!! warning "规则命中跳过后续检查，不会关闭 ModSecurity"
        白名单规则与平面列表一样跳过之后的 BunkerWeb 检查，但不会关闭 ModSecurity。

        ModSecurity 的 phase-1 `ctl:ruleEngine=Off` 规则读取 `is_whitelisted` 变量。该变量在更早的 `set` 阶段写入；此阶段不能让出执行权，而 `rdns:` 需要解析，所以它只查询逐访客白名单缓存，不自行计算条件。平面列表命中会填充该缓存，从第二次请求起即可影响 ModSecurity。规则结果从不缓存（仅缓存每个条件的真值，使用独立命名空间），因此仅由规则放行的请求每次仍完整执行 ModSecurity 和 OWASP CRS。

        这通常是期望的行为：精细规则放行流量，同时保留 WAF 检查。需要平面列表行为时，请使用平面列表。

=== "请求头"
    **功能说明：** 将携带指定请求头的请求列入白名单，按名称匹配，并可选地用 PCRE 正则匹配其值。适用于能够发送共享密钥的可信探针或网关。

    | 设置                     | 默认值 | 上下文    | 多选 | 描述                                                                                    |
    | ------------------------ | ------ | --------- | ---- | --------------------------------------------------------------------------------------- |
    | `WHITELIST_HEADER_NAME`  |        | multisite | 是   | **请求头名称：** 使请求加入白名单的请求头名称。成对编号：`_NAME_1` 与 `_VALUE_1` 配对。 |
    | `WHITELIST_HEADER_VALUE` |        | multisite | 是   | **请求头值：** 请求头值必须匹配的 PCRE 正则表达式。留空则仅检查该请求头是否存在。       |

    !!! warning "请求头规则是共享密钥"
        任何客户端都能发送请求头，因此请求头规则是一种持有者令牌，而非网络层控制。请仅通过 HTTPS 提供，用 `^` 和 `$` 锚定正则（默认不锚定，`abc` 也会匹配 `xabcx`），并定期轮换其值。若 BunkerWeb 位于代理之后，该代理必须覆盖客户端自行发送的同名请求头。 这些规则仅适用于 HTTP：stream 服务不携带请求头，因此在那里不会有任何匹配。 它也不会解除已有的封禁：被封禁的 IP 在白名单执行之前就已被拒绝。

!!! info "URL 格式支持"
    所有 `*_URLS` 设置都支持 HTTP/HTTPS URL 以及使用 `file:///` 前缀的本地文件路径。支持使用 `http://user:pass@url` 格式进行基本身份验证。

!!! tip "定期更新"
    任务每小时运行一次。`WHITELIST_URLS_REFRESH_INTERVAL` 设置再次下载前 URL 缓存必须达到的最短时间（默认：`1h`）。对于每天最多允许下载一次的提供商，请使用 `24h`；设置为 `0` 则每次任务运行时都下载。缓存仍有效或下载失败时，会保留上次的有效条目。在此插件内，各服务共享 URL 缓存：最短的间隔可能触发下载，因此对于有下载频率限制的同一 URL，请在所有使用它的服务上设置相同的间隔。

!!! warning "安全绕过"
    被列入白名单的访问者将完全**绕过 BunkerWeb 中的所有其他安全检查**，包括 WAF 规则、速率限制、恶意机器人检测以及任何其他安全机制。仅对您绝对信任的来源使用白名单。

### 配置示例

=== "基本组织访问"

    一个简单的配置，将公司办公室的 IP 列入白名单：

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_IP: "192.168.1.0/24 10.0.0.0/8 203.0.113.42"
    ```

=== "高级配置"

    一个更全面的配置，具有多个白名单标准：

    ```yaml
    USE_WHITELIST: "yes"

    # 公司和受信任的合作伙伴资产
    WHITELIST_IP: "192.168.1.0/24 203.0.113.0/24"
    WHITELIST_RDNS: ".company.com .partner-company.org"
    WHITELIST_ASN: "12345 67890"  # 公司和合作伙伴的 ASN
    WHITELIST_USER_AGENT: "(?:\b)CompanyBot(?:\b) (?:\b)PartnerCrawler(?:\b)"

    # 外部受信任的来源
    WHITELIST_IP_URLS: "https://example.com/trusted-networks.txt"
    WHITELIST_USER_AGENT_URLS: "https://example.com/trusted-crawlers.txt"
    ```

=== "使用本地文件"

    使用本地文件进行白名单的配置：

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_IP_URLS: "file:///path/to/ip-whitelist.txt"
    WHITELIST_RDNS_URLS: "file:///path/to/rdns-whitelist.txt"
    WHITELIST_ASN_URLS: "file:///path/to/asn-whitelist.txt"
    WHITELIST_USER_AGENT_URLS: "file:///path/to/user-agent-whitelist.txt"
    WHITELIST_URI_URLS: "file:///path/to/uri-whitelist.txt"
    ```

=== "API 访问模式"

    一个专注于仅允许访问特定 API 端点的配置：

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_URI: "^/api/v1/public/ ^/api/v1/status"
    WHITELIST_IP: "192.168.1.0/24"  # 适用于所有端点的内部网络
    ```

=== "知名爬虫"

    一个将常见的搜索引擎和社交媒体爬虫列入白名单的配置：

    ```yaml
    USE_WHITELIST: "yes"

    # 使用反向 DNS 进行验证以增加安全性
    WHITELIST_RDNS: ".googlebot.com .search.msn.com .crawl.yahoo.net .yandex.com .baidu.com .facebook.com"
    WHITELIST_RDNS_GLOBAL: "yes"  # 仅检查全局 IP
    ```

    此配置允许合法的爬虫索引您的网站，而不会受到可能阻止它们的速率限制或其他安全措施的影响。rDNS 检查有助于验证爬虫是否确实来自其声称的公司。

### 使用本地列表文件

Whitelist、Greylist 和 Blacklist 插件提供的 `*_URLS` 设置共用同一个下载器。当你引用 `file:///` URL 时：

- 路径会在 **scheduler** 容器内解析（Docker 部署通常为 `bunkerweb-scheduler`）。请将文件挂载到该容器，并确保 scheduler 用户拥有读取权限。
- 每个文件都是 UTF-8 编码的纯文本，每行一个条目。空行会被忽略，注释行必须以 `#` 或 `;` 开头。不支持 `//` 注释。
- 各类列表的条目要求：
  - **IP 列表** 接受 IPv4/IPv6 地址或 CIDR 网段（例如 `192.0.2.10` 或 `2001:db8::/48`）。
  - **rDNS 列表** 需要没有空格的后缀（例如 `.search.msn.com`），并会自动转换为小写。
  - **ASN 列表** 可以仅包含编号（`32934`），或带 `AS` 前缀的编号（`AS15169`）。
  - **User-Agent 列表** 视为 PCRE 模式，整行（包括空格）都会保留。请把注释放在独立行，避免被当成模式。
  - **URI 列表** 必须以 `/` 开头，可以使用 `^`、`$` 等 PCRE 标记。

符合格式的示例文件：

```text
# /etc/bunkerweb/lists/ip-whitelist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-whitelist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## Wildcard <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


如需更详细的指南，请参阅[高级用法](advanced.md#wildcard-pro)文档。

STREAM 支持 :x:

Adds wildcard server_name support (*.domain) for services, and serves the matching certificate to all sub-domains.

| 参数           | 默认值 | 上下文    | 可重复 | 描述                                                                                              |
| -------------- | ------ | --------- | ------ | ------------------------------------------------------------------------------------------------- |
| `USE_WILDCARD` | `no`   | multisite | 否     | Enable wildcard server_name for this service (adds *.domain for the first domain in SERVER_NAME). |
